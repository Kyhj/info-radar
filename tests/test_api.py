"""API 契约测试（M3-T4；TC-M3-08~16、26；测试用例 §4.2）。

鉴权用 override_settings 切 key 有/无；search 降级 patch 源头 es_sync.search。
"""
import json

import pytest
from django.test import Client, override_settings

from apps.catalog.models import Item, Section, Source
from apps.pipeline import es_sync

KEY = "test-key-123"


def _now():
    from django.utils import timezone

    return timezone.now()


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    return section, source


def _item(section, source, title, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook="导读", summary_zh="摘要", content_snip="正文",
        category="模型发布", importance=3, published_at=_now(),
        status=Item.Status.PROCESSED, heat_score=1)
    defaults.update(kw)
    return Item.objects.create(**defaults)


@pytest.fixture
def client():
    return Client()


def get(client, path, key=KEY):
    return client.get(path, HTTP_X_API_KEY=key) if key is not None else client.get(path)


def body(resp):
    return json.loads(resp.content)


# ---- 鉴权（TC-M3-08/09）----

@override_settings(INFORADAR_API_KEY="")
def test_empty_key_closes_whole_api(client, env):
    """TC-M3-08：settings key 为空 → 任意端点一律 2001 信封。"""
    for path in ("/api/ai/items", "/api/ai/search?q=x"):
        resp = get(client, path, key=None)
        assert resp.status_code == 401
        assert body(resp)["code"] == 2001


@override_settings(INFORADAR_API_KEY=KEY)
def test_auth_right_wrong_missing(client, env):
    """TC-M3-09：正确 X-API-Key → 200；缺失/错误 → 2001。"""
    section, source = env
    _item(section, source, "条目")
    assert get(client, "/api/ai/items").status_code == 200
    resp = get(client, "/api/ai/items", key="wrong")
    assert resp.status_code == 401 and body(resp)["code"] == 2001
    resp = get(client, "/api/ai/items", key=None)
    assert resp.status_code == 401 and body(resp)["code"] == 2001


# ---- 信封与路径（TC-M3-10/11/12）----

@override_settings(INFORADAR_API_KEY=KEY)
def test_success_envelope(client, env):
    """TC-M3-10：成功响应 → {"code":0,"message":"ok","data":{...}}。"""
    section, source = env
    _item(section, source, "条目")
    data = body(get(client, "/api/ai/items"))
    assert data["code"] == 0 and data["message"] == "ok"
    assert set(data["data"]) == {"total", "page", "page_size", "items"}


@override_settings(INFORADAR_API_KEY=KEY)
def test_section_not_found_3001(client, env):
    """TC-M3-11：/api/nosuch/items → 3001 信封。"""
    resp = get(client, "/api/nosuch/items")
    assert resp.status_code == 404 and body(resp)["code"] == 3001


@override_settings(INFORADAR_API_KEY=KEY)
def test_item_not_found_3002(client, env):
    """TC-M3-12：/api/ai/items/99999 → 3002 信封。"""
    resp = get(client, "/api/ai/items/99999")
    assert resp.status_code == 404 and body(resp)["code"] == 3002


# ---- 参数校验与分页（TC-M3-13/14/26）----

@override_settings(INFORADAR_API_KEY=KEY)
def test_param_validation_1001(client, env):
    """TC-M3-13：order=nosuch、page=0、page_size=101、search 缺 q → 1001。"""
    for path in ("/api/ai/items?order=nosuch", "/api/ai/items?page=0",
                 "/api/ai/items?page_size=101", "/api/ai/search"):
        resp = get(client, path)
        assert resp.status_code == 400, path
        assert body(resp)["code"] == 1001, path


@override_settings(INFORADAR_API_KEY=KEY)
def test_pagination_bounds(client, env):
    """TC-M3-14：page_size=100 通过；返回分页元信息，page 从 1。"""
    section, source = env
    for i in range(3):
        _item(section, source, f"条目{i}")
    data = body(get(client, "/api/ai/items?page_size=100"))["data"]
    assert data["page"] == 1 and data["page_size"] == 100 and len(data["items"]) == 3


@override_settings(INFORADAR_API_KEY=KEY)
def test_since_non_iso_1001(client, env):
    """TC-M3-26：since=昨天（非 ISO8601）→ 1001。"""
    resp = get(client, "/api/ai/items?since=昨天")
    assert resp.status_code == 400 and body(resp)["code"] == 1001


# ---- 搜索降级与默认过滤（TC-M3-15/16）----

@override_settings(INFORADAR_API_KEY=KEY)
def test_search_es_down_5000(client, env, monkeypatch):
    """TC-M3-15：ES 连接异常 → {"code":5000,"message":"搜索暂不可用"}。"""

    def boom(*a, **kw):
        raise ConnectionError("ES down")

    monkeypatch.setattr(es_sync, "search", boom)
    resp = get(client, "/api/ai/search?q=llm")
    assert resp.status_code == 503
    assert body(resp) == {"code": 5000, "message": "搜索暂不可用"}


@override_settings(INFORADAR_API_KEY=KEY)
def test_items_default_filters(client, env):
    """TC-M3-16：items 端点与看板同口径——relevant=false 与 duplicate 默认滤；
    include_irrelevant=1 只放行 relevant=False。"""
    section, source = env
    ok = _item(section, source, "正常")
    _item(section, source, "无关", relevant=False)
    _item(section, source, "重复", duplicate_of=ok)
    titles = [it["title"] for it in body(get(client, "/api/ai/items"))["data"]["items"]]
    assert titles == ["正常"]
    titles = [it["title"] for it in
              body(get(client, "/api/ai/items?include_irrelevant=1"))["data"]["items"]]
    assert sorted(titles) == ["无关", "正常"]


@override_settings(INFORADAR_API_KEY=KEY)
def test_non_int_path_param_1001(client, env):
    """评审 I4：非整数路径参数不得裸 422，须 1001 信封。"""
    resp = get(client, "/api/ai/items/abc")
    assert resp.status_code == 400
    assert body(resp)["code"] == 1001


# ---- v2.5 M1-T2：trend / sources/health 端点（TC-M1-03/07 + health 契约冒烟）----

def test_trend_days_param_bounds(client, env):
    """TC-M1-03：days 缺省 7；0/31/非整数 → 400（细化定案 #8：[1,30]）。"""
    for q in ("days=0", "days=31", "days=abc"):
        resp = client.get(f"/api/ui/ai/trend?{q}")
        assert resp.status_code == 400, q
        assert body(resp)["code"] == 1001, q
    data = body(client.get("/api/ui/ai/trend"))["data"]
    assert len(data) == 7  # 缺省 7 天零填充
    assert set(data[0]) == {"date", "captured", "merged", "kept"}


def test_ui_sources_health_endpoint(client, env):
    """M1 契约冒烟：/sources/health 信封 + 全量行 + JSON 白名单
    （disabled 如实呈现；url/config 经序列化也不出参——坑 11）。"""
    section, source = env
    Source.objects.create(section=section, name="CoinDesk", type="rss",
                          url="http://e.com/off", config={"token": "x"},
                          enabled=False, note="云端被墙")
    Source.objects.filter(pk=source.pk).update(last_run_at=_now(), consecutive_failures=2)

    resp = client.get("/api/ui/ai/sources/health")
    data = body(resp)["data"]
    by_name = {r["name"]: r for r in data}

    assert set(by_name) == {"源A", "CoinDesk"}  # 全量含 disabled
    assert by_name["源A"]["status"] == "failing"
    assert by_name["CoinDesk"]["status"] == "disabled"
    assert by_name["CoinDesk"]["note"] == "云端被墙"
    for r in data:
        assert set(r) == {"id", "name", "status", "last_run_at", "note", "today_count"}


def test_ui_sources_shape_unchanged(client, env):
    """TC-M1-07：旧 /ui/{slug}/sources 回归锚——enabled-only + 仅 id/name，一字不变。"""
    section, source = env
    Source.objects.create(section=section, name="A禁用", type="rss",
                          url="http://e.com/off", enabled=False)

    data = body(client.get("/api/ui/ai/sources"))["data"]

    assert data == [{"id": source.pk, "name": "源A"}]  # disabled 不出、无多余字段
