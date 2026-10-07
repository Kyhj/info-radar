"""ES 同步测试（M3-T1/T2；TC-M3-17~25；测试用例 §4.3：mock elasticsearch）。

patch 源头 es_sync.get_client——谁 from-import 谁绕过 patch。
"""
import json
from datetime import datetime, timedelta

import pytest
from django.utils import timezone as dj_tz

from apps.catalog.models import Item, Section, Source
from apps.pipeline import es_sync


class FakeIndices:
    """最小 ES indices 接口：exists/create/delete/get_mapping，记录调用供断言。"""

    def __init__(self, exists=False, mapping=None):
        self._exists = exists
        self._mapping = mapping if mapping is not None else {"properties": {}}
        self.created = None
        self.deleted = False

    def exists(self, index):
        return self._exists

    def create(self, index, body):
        self.created = (index, body)
        self._exists = True

    def delete(self, index):
        self.deleted = True
        self._exists = False

    def get_mapping(self, index):
        return {index: {"mappings": self._mapping}}


class FakeES:
    """最小 ES client：index/search 记录入参；search 返回调用方预置的 canned 响应。"""

    def __init__(self, exists=False, search_resp=None, broken=False):
        self.indices = FakeIndices(exists)
        self.indexed = []
        self.searched = []
        self.search_resp = search_resp or {"hits": {"total": {"value": 0}, "hits": []}}
        self.broken = broken

    def index(self, index, id, body):
        if self.broken:
            raise ConnectionError("ES 不可用")
        self.indexed.append((index, id, body))

    def search(self, index, body):
        self.searched.append((index, body))
        return self.search_resp


@pytest.fixture(autouse=True)
def _clean_retry_set():
    """RETRY_SET 是模块级内存态，测试间必须清空防串扰。"""
    es_sync.RETRY_SET.clear()
    yield
    es_sync.RETRY_SET.clear()


@pytest.fixture
def es_mock(monkeypatch):
    """空库假 client：patch 源头 es_sync.get_client（谁 from-import 谁绕过 patch）。"""
    fake = FakeES()
    monkeypatch.setattr(es_sync, "get_client", lambda: fake)
    return fake


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/rss")
    return section, source


def _item(section, source, title="标题", **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, summary_zh="中文摘要", category="模型发布", importance=4,
        published_at=dj_tz.now(), status=Item.Status.PROCESSED)
    defaults.update(kw)
    return Item.objects.create(**defaults)


def test_init_creates_ik_mapping(es_mock):
    """TC-M3-17：init 建 index → mapping 七字段：title/summary_zh index=ik_max_word、
    search=ik_smart；item_id long / section category keyword / importance short /
    published_at date；无 dense_vector。"""
    es_sync.init_index()
    index, body = es_mock.indices.created
    assert index == es_sync.INDEX
    props = body["mappings"]["properties"]
    assert set(props) == {"item_id", "section", "title", "summary_zh",
                          "category", "importance", "published_at"}
    for field in ("title", "summary_zh"):
        assert props[field]["type"] == "text"
        assert props[field]["analyzer"] == "ik_max_word"
        assert props[field]["search_analyzer"] == "ik_smart"
    assert props["item_id"]["type"] == "long"
    assert props["section"]["type"] == "keyword"
    assert props["category"]["type"] == "keyword"
    assert props["importance"]["type"] == "short"
    assert props["published_at"]["type"] == "date"
    assert "dense_vector" not in str(body)


def test_init_idempotent_existing(es_mock):
    """TC-M3-18：索引已存在 → 校验 mapping（读一次 get_mapping）并提示，不重建不报错。"""
    es_mock.indices._exists = True
    assert es_sync.init_index() is False
    assert es_mock.indices.created is None and not es_mock.indices.deleted


# ---- M3-T2：同步钩子 / 重试清单 / search / rebuild（TC-M3-19~25）----

GOOD_ENTRIES = [{"index": 0, "hook": "导读", "summary_zh": "摘要" * 30,
                 "category": "模型发布", "importance": 4,
                 "entities": {"companies": [], "people": [], "products": []},
                 "relevant": True}]


def test_processed_hook_indexes_seven_fields(env, ai_section, llm_mock, es_mock):
    """TC-M3-19：置 processed → 钩子写入 body 恰含七字段，值是写回后的新值。"""
    from apps.pipeline.processor import process_batch

    section, source = env
    item = _item(section, source, status=Item.Status.PROCESSING, summary_zh="")
    llm_mock(lambda e, p, t: json.dumps({"items": GOOD_ENTRIES}, ensure_ascii=False))
    process_batch([item], ai_section)
    assert len(es_mock.indexed) == 1
    _, doc_id, body = es_mock.indexed[0]
    assert doc_id == item.pk
    assert set(body) == {"item_id", "section", "title", "summary_zh",
                         "category", "importance", "published_at"}
    assert body["item_id"] == item.pk and body["section"] == "ai"
    assert body["summary_zh"] == "摘要" * 30   # LLM 写回后的摘要，非落库前空串
    assert body["importance"] == 4


def test_sync_failure_enters_retry_then_flush(env, ai_section, llm_mock, monkeypatch):
    """TC-M3-20：写入抛错 → pk 进内存重试清单；重投成功 → 移出并落 ES。"""
    from apps.pipeline.processor import process_batch

    section, source = env
    item = _item(section, source, status=Item.Status.PROCESSING, summary_zh="")
    monkeypatch.setattr(es_sync, "get_client", lambda: FakeES(broken=True))
    llm_mock(lambda e, p, t: json.dumps({"items": GOOD_ENTRIES}, ensure_ascii=False))
    process_batch([item], ai_section)
    assert item.pk in es_sync.RETRY_SET

    ok = FakeES()
    monkeypatch.setattr(es_sync, "get_client", lambda: ok)
    assert es_sync.flush_retry_set() == 1
    assert item.pk not in es_sync.RETRY_SET
    assert ok.indexed[0][1] == item.pk


def test_flush_retry_set_failure_stays_and_gone_leaves(env, monkeypatch):
    """TC-M3-20 补：重投仍失败留在清单；条目已消失（DoesNotExist）直接移出。"""
    section, source = env
    item = _item(section, source)
    es_sync.RETRY_SET.add(item.pk)
    monkeypatch.setattr(es_sync, "get_client", lambda: FakeES(broken=True))
    assert es_sync.flush_retry_set() == 0
    assert item.pk in es_sync.RETRY_SET

    es_sync.RETRY_SET.add(424242)  # 无对应条目
    monkeypatch.setattr(es_sync, "get_client", lambda: FakeES())
    es_sync.flush_retry_set()
    assert 424242 not in es_sync.RETRY_SET


def test_search_query_assembly(es_mock):
    """TC-M3-21：search 组装 multi_match(title+summary_zh) + section/category/days 过滤 + 分页。"""
    es_mock.search_resp = {"hits": {"total": {"value": 1}, "hits": [
        {"_source": {"item_id": 7}, "highlight": {"title": ["<em>llm</em>"]}}]}}
    out = es_sync.search("大模型", "ai", days=7, category="模型发布", page=2)
    index, body = es_mock.searched[0]
    assert index == es_sync.INDEX
    assert (body["from"], body["size"]) == (20, 20)      # page=2 × 默认页大小 20
    mm = body["query"]["bool"]["must"][0]["multi_match"]
    assert mm["query"] == "大模型"
    assert set(mm["fields"]) == {"title", "summary_zh"}
    assert mm["minimum_should_match"] == "75%"  # 防单 token（如 GPT-6 的"6"）过匹配
    flt = body["query"]["bool"]["filter"]
    assert {"term": {"section": "ai"}} in flt
    assert {"term": {"category": "模型发布"}} in flt
    rng = next(f for f in flt if "range" in f)["range"]["published_at"]["gte"]
    gte = datetime.fromisoformat(rng)  # ISO 串自带 +00:00，已是 aware
    assert abs(gte - (dj_tz.now() - timedelta(days=7))) < timedelta(minutes=1)
    assert out == {"total": 1, "hits": [{"item_id": 7, "highlight": {"title": ["<em>llm</em>"]}}]}


def test_search_highlight_config(es_mock):
    """TC-M3-23：请求带 title/summary_zh highlight 配置（部署验收「高亮相关」靠它）。"""
    es_sync.search("kw", "ai")
    fields = es_mock.searched[0][1]["highlight"]["fields"]
    assert set(fields) == {"title", "summary_zh"}


def test_rebuild_full_volume_idempotent(env, es_mock, monkeypatch):
    """TC-M3-24：rebuild 删索引重建、bulk 恰含全部 processed（不翻倍）；非 processed 不进。"""
    section, source = env
    pks = sorted(_item(section, source, f"条目{i}").pk for i in range(3))
    _item(section, source, "未处理", status=Item.Status.LLM_PENDING)
    bulks = []

    def fake_bulk(client, actions):
        actions = list(actions)
        bulks.append(actions)
        return len(actions), []

    monkeypatch.setattr(es_sync.helpers, "bulk", fake_bulk)
    es_mock.indices._exists = True  # rebuild 语义：对既有索引删了重建
    es_sync.rebuild()
    assert es_mock.indices.deleted and es_mock.indices.created
    assert [a["_id"] for a in bulks[-1]] == pks
    assert set(bulks[-1][0]["_source"]) == {
        "item_id", "section", "title", "summary_zh", "category", "importance", "published_at"}
    es_sync.rebuild()
    assert len(bulks) == 2 and sum(len(b) for b in bulks) == 6  # 重复重建不翻倍


def test_index_item_idempotent_same_id(env, es_mock):
    """TC-M3-25：同一 item 两次写入 → 同 _id 覆盖（ES 中仍 1 条）。"""
    section, source = env
    item = _item(section, source)
    es_sync.index_item(item)
    es_sync.index_item(item)
    assert [i[1] for i in es_mock.indexed] == [item.pk, item.pk]
