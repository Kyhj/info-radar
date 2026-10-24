"""批处理测试（M2-T4；TC-M2-09~15、23、24、29、30）+ 消费循环编排（M2-T6）。LLM 一律 llm_mock。"""
import json
from decimal import Decimal

import pytest
from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from apps.catalog.models import Item, LLMUsage, Section, Source
from apps.pipeline import llm
from apps.pipeline.processor import consume_once, process_batch

FROZEN = timezone.now()
TAX_ITEM = {"companies": ["OpenAI"], "people": [], "products": []}


@pytest.fixture(autouse=True)
def _no_connection_close(monkeypatch):
    """consume_once 入口的 close_old_connections 会杀 pytest 事务连接（同 test_scheduler 先例）。"""
    from apps.pipeline import processor as proc

    monkeypatch.setattr(proc, "close_old_connections", lambda: None)


@pytest.fixture(autouse=True)
def _es_stub(monkeypatch):
    """M3-T2 起写回会同步 ES：本文件不测 ES，一律换成哑 client 防 REAL 写入。"""
    from apps.pipeline import es_sync

    class _NoopIndices:
        def exists(self, index):
            return False

        def create(self, index, body):
            pass

    class _NoopES:
        indices = _NoopIndices()

        def index(self, index, id, body):
            pass

    monkeypatch.setattr(es_sync, "get_client", lambda: _NoopES())


def make_item(section, source, title, snip="正文内容", **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, content_snip=snip, published_at=FROZEN, status=Item.Status.PROCESSING)
    defaults.update(kw)
    return Item.objects.create(**defaults)


def out_entry(i, **kw):
    entry = {
        "index": i, "hook": f"导读{i}", "summary_zh": f"摘要{i}" * 20, "category": "模型发布",
        "importance": 3, "entities": TAX_ITEM, "relevant": True,
    }
    entry.update(kw)
    return entry


def raw_of(entries):
    return json.dumps({"items": entries}, ensure_ascii=False)


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/rss")
    return section, source


def test_full_flow_writes_all_fields(env, ai_section, llm_mock):
    """TC-M2-09：10 条 + mock 好输出 → 全部 processed，全字段落库。"""
    section, source = env
    items = [make_item(section, source, f"条目{i}") for i in range(10)]
    llm_mock(lambda entries, prompt, taxonomy: raw_of([out_entry(e["index"]) for e in entries]))
    process_batch(items, ai_section)
    for i, item in enumerate(items):
        item.refresh_from_db()
        assert item.status == Item.Status.PROCESSED
        assert item.hook == f"导读{i}"
        assert item.summary_zh.startswith("摘要")
        assert item.category == "模型发布"
        assert item.importance == 3
        assert item.entities == TAX_ITEM
        assert item.relevant is True


@override_settings(LLM_PRICE_IN=Decimal("0.8"), LLM_PRICE_OUT=Decimal("2.8"))
def test_usage_recorded_not_blocking(env, ai_section, llm_mock):
    """TC-M2-10：LLMUsage 记账（tokens 取响应 usage、单价折算、只记账不拦截）。"""
    section, source = env
    items = [make_item(section, source, f"条目{i}") for i in range(3)]
    llm_mock(lambda entries, prompt, taxonomy: raw_of([out_entry(e["index"]) for e in entries]))
    process_batch(items, ai_section)
    row = LLMUsage.objects.get()
    assert row.section == section
    assert row.model == settings.LLM_MODEL
    assert row.prompt_tokens == 100 and row.completion_tokens == 50
    assert row.items_count == 3
    assert row.cost_cny == Decimal("0.0002")  # (100×0.8 + 50×2.8)/1e6 = 0.00022 → 0.0002


def test_heat_written_by_formula(env, ai_section, fake_now, llm_mock):
    """TC-M2-11：weight=2 × importance=4 × Δt=0 衰减 1 → heat=8.00。"""
    section, source = env
    source.weight = Decimal("2.00")
    source.save()
    item = make_item(section, source, "热条")
    fake_now(FROZEN)
    llm_mock(lambda e, p, t: raw_of([out_entry(0, importance=4)]))
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.heat_score == Decimal("8.00")


def test_missing_index_only_that_item_reviews(env, ai_section, llm_mock):
    """TC-M2-12：批内缺 index=3 → 该条 human_review，其余 9 条照常写回。"""
    section, source = env
    items = [make_item(section, source, f"条目{i}") for i in range(10)]
    outs = [out_entry(i) for i in range(10) if i != 3]
    llm_mock(lambda e, p, t: raw_of(outs))
    process_batch(items, ai_section)
    statuses = {it.pk: it.status for it in Item.objects.filter(section=section)}
    assert sum(1 for s in statuses.values() if s == Item.Status.PROCESSED) == 9
    items[3].refresh_from_db()
    assert items[3].status == Item.Status.HUMAN_REVIEW


def test_repair_retry_with_error_feedback(env, ai_section, llm_mock):
    """TC-M2-13a：第 1 次校验错、第 2 次（错误串附回 prompt）通过 → 写回。"""
    section, source = env
    item = make_item(section, source, "修复")
    calls = []

    def fake(entries, prompt, taxonomy):
        calls.append(prompt)
        if len(calls) == 1:
            return raw_of([out_entry(0, importance=6)])
        return raw_of([out_entry(0)])

    llm_mock(fake)
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.status == Item.Status.PROCESSED
    assert len(calls) == 2
    assert "上次输出存在以下错误" in calls[1]
    assert "importance" in calls[1]


def test_repair_exhausted_goes_human_review(env, ai_section, llm_mock):
    """TC-M2-13b：3 次全败 → 该条 human_review（共 3 次调用）。"""
    section, source = env
    item = make_item(section, source, "三败")
    calls = []
    llm_mock(lambda e, p, t: (calls.append(p), raw_of([out_entry(0, importance=0)]))[1])
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.status == Item.Status.HUMAN_REVIEW
    assert len(calls) == 3


def test_relevant_false_still_processed(env, ai_section, llm_mock):
    """TC-M2-14：relevant:false 照常落库（留库可审计）。"""
    section, source = env
    item = make_item(section, source, "无关")
    llm_mock(lambda e, p, t: raw_of([out_entry(0, relevant=False)]))
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.status == Item.Status.PROCESSED
    assert item.relevant is False


def test_content_truncated_to_4k_chars(env, ai_section, llm_mock):
    """TC-M2-15：8k 字符正文 → 组装请求时截到 4k（按字符）。"""
    section, source = env
    item = make_item(section, source, "长文", snip="字" * 8000)
    seen = {}
    llm_mock(lambda e, p, t: (seen.update(entries=e), raw_of([out_entry(0)]))[1])
    process_batch([item], ai_section)
    assert len(seen["entries"][0]["content"]) == 4000


def test_category_outside_taxonomy_is_repairable(env, ai_section, llm_mock):
    """TC-M2-23：类型合法但 category 不在 taxonomy → 修复性重试（分层：schema 不感知版块）。"""
    section, source = env
    item = make_item(section, source, "跨类")
    calls = []

    def fake(entries, prompt, taxonomy):
        calls.append(prompt)
        if len(calls) == 1:
            return raw_of([out_entry(0, category="体育新闻")])
        return raw_of([out_entry(0)])

    llm_mock(fake)
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.status == Item.Status.PROCESSED
    assert "不在版块分类体系" in calls[1]


def test_hallucinated_index_ignored(env, ai_section, llm_mock, caplog):
    """TC-M2-24：index=99 不在输入集 → 忽略 + 日志，不写库不报错；缺失的 index=1 照走人审。"""
    section, source = env
    item0 = make_item(section, source, "有条目0")
    item1 = make_item(section, source, "有条目1")
    llm_mock(lambda e, p, t: raw_of([out_entry(0), out_entry(99)]))
    process_batch([item0, item1], ai_section)
    item0.refresh_from_db()
    item1.refresh_from_db()
    assert item0.status == Item.Status.PROCESSED
    assert item1.status == Item.Status.HUMAN_REVIEW
    assert any("幻觉 index=99" in r.message for r in caplog.records)


def test_relevant_false_heat_still_computed(env, ai_section, fake_now, llm_mock):
    """TC-M2-29：relevant=false 条目照常算 heat（两字段独立）。"""
    section, source = env
    item = make_item(section, source, "无 热")
    fake_now(FROZEN)
    llm_mock(lambda e, p, t: raw_of([out_entry(0, relevant=False, importance=3)]))
    process_batch([item], ai_section)
    item.refresh_from_db()
    assert item.relevant is False
    assert item.heat_score == Decimal("3.00")


def test_4000_chinese_chars_exact(env, ai_section, llm_mock):
    """TC-M2-30：4000 个中文字符 → 截断后长度=4000，无编码错误。"""
    section, source = env
    item = make_item(section, source, "中文", snip="汉" * 4000)
    seen = {}
    llm_mock(lambda e, p, t: (seen.update(entries=e), raw_of([out_entry(0)]))[1])
    process_batch([item], ai_section)
    content = seen["entries"][0]["content"]
    assert len(content) == 4000 and content == "汉" * 4000


def test_consume_once_drains_queue(env, llm_mock):
    """M2-T6：消费一轮 = 认领→处理直到队列空；process 命令与 worker 共用同一函数。"""
    section, source = env
    for i in range(3):
        make_item(section, source, f"队列{i}", status=Item.Status.LLM_PENDING)
    llm_mock(lambda e, p, t: raw_of([out_entry(x["index"]) for x in e]))
    assert consume_once() == 3
    assert Item.objects.filter(section=section, status=Item.Status.PROCESSED).count() == 3


def test_consume_once_marks_failed_on_request_error(env, llm_mock):
    """M2-T6：请求级失败 → 该批 llm_failed（attempts+1），本轮不再继续重试。"""
    section, source = env
    make_item(section, source, "会炸", status=Item.Status.LLM_PENDING)

    def boom(entries, prompt, taxonomy):
        raise llm.LLMError("模拟超时")

    llm_mock(boom)
    assert consume_once() == 0
    item = Item.objects.get(section=section)
    assert item.status == Item.Status.LLM_FAILED
    assert item.llm_attempts == 1


def test_human_review_logs_raw_output(env, ai_section, llm_mock, caplog):
    """TC-M2-20：校验三次仍败 → human_review 且原始返回写日志（留证可审计）。"""
    import logging

    section, source = env
    item = make_item(section, source, "留证")
    bad = raw_of([out_entry(0, importance=0)])
    llm_mock(lambda e, p, t: bad)
    with caplog.at_level(logging.WARNING, logger="apps.pipeline.processor"):
        process_batch([item], ai_section)
    item.refresh_from_db()  # mark_human_review 走 .update()，内存对象是旧的
    assert item.status == Item.Status.HUMAN_REVIEW
    assert '"importance": 0' in caplog.text  # 原始返回片段进了日志


def test_parse_failure_error_includes_raw(env, ai_section, llm_mock):
    """TC-M2-20 镜像面：解析失败（请求级）的错误串也要带原始返回片段。"""
    from apps.pipeline.processor import LLMRequestError

    section, source = env
    item = make_item(section, source, "坏 JSON")
    llm_mock(lambda e, p, t: "乱七八糟不是 JSON 的返回")
    with pytest.raises(LLMRequestError) as ei:
        process_batch([item], ai_section)
    assert "乱七八糟不是 JSON 的返回" in str(ei.value)


# ------------------------------------------------ v2.1 extra 写回（M2-T5；TC-M2-26~28）
POLICY_SCHEMA = """\
version: 1
fields:
  - {name: issuer,         type: string,   title: 发文机关}
  - {name: level,          type: enum,     title: 政策级别, options: [国家, 省, 外国/国际]}
  - {name: effective_date, type: date,     title: 实施日期}
  - {name: deadline,       type: datetime, title: 申报截止日期}
"""


@pytest.fixture
def policy_cfg(section_dir):
    """ai 副本换政策 schema（含 enum/date/datetime）——processor 侧变异构造。"""
    (section_dir / "ai" / "schema.yaml").write_text(POLICY_SCHEMA, encoding="utf-8")
    from apps.collector.core import load_section
    return load_section("ai", base_dir=section_dir)


def test_extra_written_back_and_generated_column(env, policy_cfg, llm_mock):
    """TC-M2-26：LLM 输出带 extra → Item.extra 落库；生成列 deadline 与 extra.deadline 一致。"""
    from datetime import UTC, datetime

    section, source = env
    items = [make_item(section, source, "政策条目0")]
    llm_mock(lambda entries, prompt, taxonomy: raw_of(
        [out_entry(e["index"], extra={
            "issuer": "商务部", "level": "国家",
            "effective_date": "2026-01-05",
            "deadline": "2026-02-01T09:00:00+08:00"}) for e in entries]))
    process_batch(items, policy_cfg)
    item = items[0]
    item.refresh_from_db()
    assert item.status == Item.Status.PROCESSED
    assert item.extra == {"issuer": "商务部", "level": "国家",
                          "effective_date": "2026-01-05",
                          "deadline": "2026-02-01T01:00:00"}
    assert item.deadline == datetime(2026, 2, 1, 1, 0, tzinfo=UTC)  # 生成列 CAST + USE_TZ 回读


def test_missing_extra_degrades_to_empty(env, ai_section, llm_mock):
    """TC-M2-27：LLM 不给 extra → extra={}，流程正常、不进 human_review。"""
    section, source = env
    items = [make_item(section, source, "条目0")]
    llm_mock(lambda entries, prompt, taxonomy: raw_of([out_entry(e["index"]) for e in entries]))
    process_batch(items, ai_section)
    items[0].refresh_from_db()
    assert items[0].status == Item.Status.PROCESSED
    assert items[0].extra == {}
    assert items[0].deadline is None
