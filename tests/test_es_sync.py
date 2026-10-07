"""ES 同步测试（M3-T1/T2；TC-M3-17~25；测试用例 §4.3：mock elasticsearch）。

patch 源头 es_sync.get_client——谁 from-import 谁绕过 patch。
"""
import pytest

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
    def __init__(self, exists=False, mapping=None):
        self.indices = FakeIndices(exists, mapping)


@pytest.fixture
def es_mock(monkeypatch):
    """空库假 client：patch 源头 es_sync.get_client（谁 from-import 谁绕过 patch）。"""
    fake = FakeES()
    monkeypatch.setattr(es_sync, "get_client", lambda: fake)
    return fake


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
