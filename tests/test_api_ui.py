"""UI 公开组端点契约测试（v2.0 P1-T2；TC-P1-01~12；测试用例 §1.1）。

公开组不调 authenticate（无 X-API-Key 直达）；外部组契约继续由 test_api.py 守。
写路径（PATCH/me）用例与 csrf_client/owner_user fixture 随 P2-T3 追加本文件。
"""
import json
from datetime import datetime, timedelta

import pytest
from django.test import Client, override_settings
from django.utils import timezone

from apps.catalog.models import FetchLog, Item, Section, Source
from apps.pipeline import es_sync

KEY = "test-key-123"


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    return section, source


def _item(section, source, title, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook="导读", summary_zh="摘要", content_snip="正文",
        category="模型发布", importance=3, published_at=timezone.now(),
        status=Item.Status.PROCESSED, heat_score=1)
    defaults.update(kw)
    return Item.objects.create(**defaults)


@pytest.fixture
def client():
    return Client()


def body(resp):
    return json.loads(resp.content)


def titles(resp):
    return [i["title"] for i in body(resp)["data"]["items"]]


# ---- TC-P1-01：公开组免 key ----

def test_public_group_no_key(client, env):
    """TC-P1-01：无 X-API-Key GET /api/ui/ai/items → 200 code=0 data.items 数组。"""
    section, source = env
    _item(section, source, "条目")
    resp = client.get("/api/ui/ai/items")
    assert resp.status_code == 200
    data = body(resp)
    assert data["code"] == 0
    assert isinstance(data["data"]["items"], list)


@override_settings(INFORADAR_API_KEY=KEY)
def test_external_group_still_authed(client, env):
    """TC-P1-02：无 key 打外部组 → 2001；带 key → 200（契约逐字不变）。"""
    section, source = env
    _item(section, source, "条目")
    resp = client.get("/api/ai/items")
    assert resp.status_code == 401 and body(resp)["code"] == 2001
    resp = client.get("/api/ai/items", HTTP_X_API_KEY=KEY)
    assert resp.status_code == 200 and body(resp)["code"] == 0


# ---- TC-P1-03：items 筛选参数 ----

def test_items_filter_params(client, env):
    """TC-P1-03：category/source/min_importance/order 分别过滤；include_irrelevant
    默认滤、=1 放行；order=bogus → 1001。"""
    section, source = env
    other_src = Source.objects.create(section=section, name="源B", type="rss", url="http://e.com/b")
    base = timezone.now()
    _item(section, source, "甲", category="模型发布", importance=4, heat_score=3,
          published_at=base - timedelta(hours=1))
    _item(section, source, "乙", category="研究进展", importance=2, heat_score=2,
          published_at=base - timedelta(hours=2))
    _item(section, other_src, "丙", category="模型发布", importance=4, heat_score=1,
          published_at=base - timedelta(hours=3))
    _item(section, source, "噪", relevant=False, heat_score=5)

    assert titles(client.get("/api/ui/ai/items?category=模型发布")) == ["甲", "丙"]
    assert titles(client.get(f"/api/ui/ai/items?source={other_src.pk}")) == ["丙"]
    assert titles(client.get("/api/ui/ai/items?min_importance=4")) == ["甲", "丙"]
    assert titles(client.get("/api/ui/ai/items?order=time")) == ["甲", "乙", "丙"]
    assert titles(client.get("/api/ui/ai/items")) == ["甲", "乙", "丙"]  # heat 序
    assert "噪" not in titles(client.get("/api/ui/ai/items"))
    assert "噪" in titles(client.get("/api/ui/ai/items?include_irrelevant=1"))

    resp = client.get("/api/ui/ai/items?order=bogus")
    assert resp.status_code == 400 and body(resp)["code"] == 1001


# ---- TC-P1-04：h 时间窗（fake_now 邻近数据进出集合） ----

def test_items_h_windows(client, env, fake_now):
    """TC-P1-04：h=24/72/all since 口径正确；h=bogus 回默认 24 不报错；无参数同默认 24。"""
    section, source = env
    base = timezone.make_aware(datetime(2026, 10, 19, 12, 0))
    fake_now(base)
    _item(section, source, "新", published_at=base - timedelta(hours=2))
    _item(section, source, "中", published_at=base - timedelta(hours=30))
    _item(section, source, "老", published_at=base - timedelta(hours=100))

    assert titles(client.get("/api/ui/ai/items?order=time&h=24")) == ["新"]
    assert titles(client.get("/api/ui/ai/items?order=time&h=72")) == ["新", "中"]
    assert titles(client.get("/api/ui/ai/items?order=time&h=all")) == ["新", "中", "老"]
    assert titles(client.get("/api/ui/ai/items?order=time&h=bogus")) == ["新"]  # 回默认 24
    assert titles(client.get("/api/ui/ai/items?order=time")) == ["新"]  # 无参数 = 默认 24


# ---- TC-P1-05：d 优先互斥 ----

def test_items_d_overrides_h(client, env, fake_now):
    """TC-P1-05：d=今天 & h=72 → 只返回今天本地日的条目（d 优先）。"""
    section, source = env
    base = timezone.make_aware(datetime(2026, 10, 19, 12, 0))
    fake_now(base)
    today_local = timezone.localtime(base).date()
    _item(section, source, "今日", published_at=base - timedelta(hours=2))
    _item(section, source, "昨日", published_at=base - timedelta(hours=26))

    resp = client.get(f"/api/ui/ai/items?d={today_local:%Y-%m-%d}&h=72")
    assert titles(resp) == ["今日"]


# ---- TC-P1-06：starred/unread 筛选（端点层；kwargs 层在 test_query_services.py） ----

def test_items_starred_unread(client, env):
    """TC-P1-06：starred=1/unread=1 → 仅收藏 / 仅未读。"""
    section, source = env
    kept = _item(section, source, "已藏")
    read = _item(section, source, "已读")
    _item(section, source, "全新")
    Item.objects.filter(pk=kept.pk).update(starred=True)
    Item.objects.filter(pk=read.pk).update(read_at=timezone.now())

    assert titles(client.get("/api/ui/ai/items?starred=1")) == ["已藏"]
    assert titles(client.get("/api/ui/ai/items?unread=1")) == ["已藏", "全新"]


# ---- TC-P1-07：分页边界 ----

def test_items_pagination(client, env):
    """TC-P1-07：page<1 → 1001；page_size>100 → 1001；第 2 页错位正确且 total 不变。"""
    section, source = env
    base = timezone.now()
    for i in range(3):
        _item(section, source, f"p{i}", published_at=base - timedelta(hours=i))

    assert client.get("/api/ui/ai/items?page=0").status_code == 400
    assert body(client.get("/api/ui/ai/items?page=0"))["code"] == 1001
    assert client.get("/api/ui/ai/items?page_size=101").status_code == 400

    p1 = body(client.get("/api/ui/ai/items?order=time&page=1&page_size=2"))["data"]
    p2 = body(client.get("/api/ui/ai/items?order=time&page=2&page_size=2"))["data"]
    assert [i["title"] for i in p1["items"]] == ["p0", "p1"]
    assert [i["title"] for i in p2["items"]] == ["p2"]
    assert p1["total"] == p2["total"] == 3


# ---- TC-P1-08：详情 Schema ----

def test_item_detail_schema(client, env):
    """TC-P1-08：详情含 content_snip/extra/entities/starred/read_at；他版块 id → 3002。"""
    section, source = env
    it = _item(section, source, "详情")
    Item.objects.filter(pk=it.pk).update(starred=True, read_at=timezone.now())
    resp = client.get(f"/api/ui/ai/items/{it.pk}")
    data = body(resp)["data"]
    assert data["title"] == "详情"
    assert data["content_snip"] == "正文"
    assert data["extra"] == {} and data["entities"] == {}
    assert data["starred"] is True
    assert data["read_at"] is not None

    other = Section.objects.create(slug="beta", name="Beta")
    other_item = _item(other, source, "别家")
    resp = client.get(f"/api/ui/ai/items/{other_item.pk}")
    assert resp.status_code == 404 and body(resp)["code"] == 3002


# ---- TC-P1-09：search 主路径与降级 ----

def test_search_ok_and_down(client, env, monkeypatch):
    """TC-P1-09：q 缺失 → 1001；正常 → 条目带 highlight；es_sync.search 抛异常 → 5000/503。"""
    section, source = env
    assert client.get("/api/ui/ai/search").status_code == 400
    assert body(client.get("/api/ui/ai/search"))["code"] == 1001

    it = _item(section, source, "可搜")
    monkeypatch.setattr(es_sync, "search", lambda *a, **kw: {
        "total": 1,
        "hits": [{"item_id": it.pk,
                  "highlight": {"title": ["<em>可搜</em>", "第二段"], "summary_zh": []}}]})
    resp = client.get("/api/ui/ai/search?q=可搜")
    data = body(resp)["data"]
    assert data["total"] == 1
    # ES 片段列表取首段（views.py _hl 口径）；空列表 → None
    assert data["items"][0]["highlight"] == {"title": "<em>可搜</em>", "summary_zh": None}

    def boom(*a, **kw):
        raise RuntimeError("es down")

    monkeypatch.setattr(es_sync, "search", boom)
    resp = client.get("/api/ui/ai/search?q=可搜")
    assert resp.status_code == 503 and body(resp)["code"] == 5000


# ---- TC-P1-10：search h/d 换算（patch es_sync 断言入参） ----

def test_search_window_conversion(client, env, monkeypatch, fake_now):
    """TC-P1-10：h24→days=1、h72→3、all→9999；d → since/until 传参（days 为 None）。"""
    section, _ = env
    seen = {}

    def fake_search(q, slug, **kw):
        seen.update(kw)
        return {"total": 0, "hits": []}

    monkeypatch.setattr(es_sync, "search", fake_search)
    client.get("/api/ui/ai/search?q=x")  # 无参数 = 镜像看板 h 默认 24 → days=1
    assert seen["days"] == 1
    client.get("/api/ui/ai/search?q=x&h=24")
    assert seen["days"] == 1
    client.get("/api/ui/ai/search?q=x&h=72")
    assert seen["days"] == 3
    client.get("/api/ui/ai/search?q=x&h=all")
    assert seen["days"] == 9999
    client.get("/api/ui/ai/search?q=x&days=30")  # 搜索视图 seg 显式 days
    assert seen["days"] == 30
    client.get("/api/ui/ai/search?q=x&d=2026-10-19&h=72")
    assert seen["days"] is None and seen["since"] is not None and seen["until"] is not None


# ---- TC-P1-11：counts zero-fill ----

def test_counts_zero_filled(client, env):
    """TC-P1-11：taxonomy 七类只有一类有条目 → 七类齐出、缺项 n=0、total=Σ、序=taxonomy。"""
    section, source = env
    _item(section, source, "一", category="模型发布")
    _item(section, source, "二", category="模型发布")

    data = body(client.get("/api/ui/ai/counts"))["data"]
    names = [c["name"] for c in data["categories"]]
    assert names == ["模型发布", "研究进展", "产品动态", "行业融资", "政策监管",
                     "教程资源", "观点讨论"]
    ns = {c["name"]: c["n"] for c in data["categories"]}
    assert ns["模型发布"] == 2 and ns["研究进展"] == 0
    assert data["total"] == 2

    other = Source.objects.create(section=section, name="源B", type="rss", url="http://e.com/b")
    _item(section, other, "三", category="政策监管")
    data = body(client.get(f"/api/ui/ai/counts?source={other.pk}"))["data"]
    assert data["total"] == 1
    ns = {c["name"]: c["n"] for c in data["categories"]}
    assert ns["政策监管"] == 1 and ns["模型发布"] == 0


# ---- TC-P1-12：sources / sections / overview ----

def test_sources_sections_overview(client, env):
    """TC-P1-12：sources=enabled 按 name 序；sections=enabled 按 id 序；overview 四键同源。"""
    section, source = env
    Source.objects.create(section=section, name="源C", type="rss", url="http://e.com/c")
    Source.objects.create(section=section, name="源B", type="rss", url="http://e.com/b",
                          enabled=False)

    sources = body(client.get("/api/ui/ai/sources"))["data"]
    # 2026-10-20 owner 裁决：信源配置面下线，GET 回 P1 形态=enabled 仅 id/name
    assert [s["name"] for s in sources] == ["源A", "源C"]
    assert set(sources[0].keys()) == {"id", "name"}

    Section.objects.create(slug="beta", name="Beta", enabled=False)
    sections = body(client.get("/api/ui/sections"))["data"]
    assert [s["slug"] for s in sections] == ["ai"]
    assert set(sections[0].keys()) == {"slug", "name", "layout"}  # layout v2.3 M1-T1

    FetchLog.objects.create(source=source, status=FetchLog.Status.OK,
                            items_new=3, items_dup=2)
    src_c = Source.objects.get(name="源C")
    FetchLog.objects.create(source=src_c, status=FetchLog.Status.NOT_MODIFIED,
                            items_new=0, items_dup=0)
    overview = body(client.get("/api/ui/ai/overview"))["data"]
    assert overview == {"captured": 5, "merged": 2, "kept": 3, "sources": 2}


# ---- P2-T3 写端点 + me（TC-P2-09~15；csrf_client/owner_user 上场）----

@pytest.fixture
def csrf_client():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def owner_user(db):
    from django.contrib.auth.models import User

    return User.objects.create_superuser("owner", "o@example.com", "pw-12345")


def _login(client, owner_user):
    client.force_login(owner_user)
    return client


def _patch(client, path, payload):
    return client.patch(path, data=json.dumps(payload), content_type="application/json")


def test_anon_patch_401(client, env):
    """TC-P2-09：匿名 PATCH star/read → 401 code=2001，字段不变。"""
    section, source = env
    item = _item(section, source, "未登录写")
    resp = _patch(client, f"/api/ui/ai/items/{item.id}", {"starred": True})
    assert resp.status_code == 401
    assert body(resp)["code"] == 2001
    item.refresh_from_db()
    assert item.starred is False and item.read_at is None


def test_patch_csrf_403(csrf_client, env, owner_user):
    """TC-P2-10：已登录无 CSRF token PATCH → 403，数据不变。"""
    section, source = env
    item = _item(section, source, "缺token")
    _login(csrf_client, owner_user)
    resp = _patch(csrf_client, f"/api/ui/ai/items/{item.id}", {"starred": True})
    assert resp.status_code == 403
    item.refresh_from_db()
    assert item.starred is False


def test_patch_starred_explicit(client, env, owner_user):
    """TC-P2-11：{starred:true}→True；同态重发不变；{starred:false}→False，响应随动。"""
    section, source = env
    item = _item(section, source, "星标态")
    _login(client, owner_user)
    for expected in (True, True, False):
        resp = _patch(client, f"/api/ui/ai/items/{item.id}", {"starred": expected})
        assert resp.status_code == 200 and body(resp)["code"] == 0
        assert body(resp)["data"]["starred"] is expected
        item.refresh_from_db()
        assert item.starred is expected


def test_patch_read_idempotent(client, env, owner_user):
    """TC-P2-12：首写记 T1；再 PATCH {read:true} 仍 T1；响应含 read_at。"""
    section, source = env
    item = _item(section, source, "已读幂等")
    _login(client, owner_user)
    first = body(_patch(client, f"/api/ui/ai/items/{item.id}", {"read": True}))
    assert first["code"] == 0 and first["data"]["read_at"]
    item.refresh_from_db()
    t1 = item.read_at
    assert t1 is not None
    second = body(_patch(client, f"/api/ui/ai/items/{item.id}", {"read": True}))
    item.refresh_from_db()
    assert item.read_at == t1
    assert second["data"]["read_at"] == first["data"]["read_at"]


def test_patch_boundaries(client, env, owner_user):
    """TC-P2-13：他版块 id→3002；section 不存在→3001；read:false→1001（已读单向）。"""
    section, source = env
    other = Section.objects.create(slug="tech", name="Tech")
    other_item = _item(other, source, "隔壁条目")
    mine = _item(section, source, "本版块条目")
    _login(client, owner_user)
    assert body(_patch(client, f"/api/ui/tech/items/{other_item.id}",
                       {"read": True}))["code"] == 0  # 自身版块可写（对照）
    assert body(_patch(client, f"/api/ui/ai/items/{other_item.id}",
                       {"read": True}))["code"] == 3002  # 他版块 id
    assert body(_patch(client, f"/api/ui/nope/items/{mine.id}",
                       {"read": True}))["code"] == 3001  # section 不存在
    assert body(_patch(client, f"/api/ui/ai/items/{mine.id}",
                       {"read": False}))["code"] == 1001  # 已读单向


def test_me_endpoint(client, env, owner_user):
    """TC-P2-14：匿名 → authenticated:false 且 set csrftoken cookie；已登录 → true。"""
    anon = body(client.get("/api/ui/me"))
    assert anon["code"] == 0 and anon["data"]["authenticated"] is False
    assert any(c.key == "csrftoken" for c in client.cookies.values())

    _login(client, owner_user)
    authed = body(client.get("/api/ui/me"))
    assert authed["data"]["authenticated"] is True


def test_write_then_read_visible(client, env, owner_user):
    """TC-P2-15：star 落库后 GET items starred=1 可见该条（读写同层证据）。"""
    section, source = env
    item = _item(section, source, "写后读")
    _login(client, owner_user)
    _patch(client, f"/api/ui/ai/items/{item.id}", {"starred": True})
    titles_starred = titles(client.get("/api/ui/ai/items?starred=1"))
    assert "写后读" in titles_starred


# ---- P2-T2 统计（TC-P2-08 扩：importance 直方图）----

def test_counts_importance_histogram(client, env):
    """TC-P2-08 扩：counts 返回 importance 直方图（与分类同基过滤、5→1 zero-fill）。"""
    section, source = env
    _item(section, source, "i5", importance=5)
    _item(section, source, "i3", importance=3)
    _item(section, source, "n3", importance=3, relevant=False)  # 不入基
    data = body(client.get("/api/ui/ai/counts"))["data"]
    assert data["importance"] == [
        {"star": 5, "n": 1}, {"star": 4, "n": 0}, {"star": 3, "n": 1},
        {"star": 2, "n": 0}, {"star": 1, "n": 0}]
    data4 = body(client.get("/api/ui/ai/counts?min_importance=4"))["data"]
    assert data4["importance"][0] == {"star": 5, "n": 1}
    assert data4["importance"][2] == {"star": 3, "n": 0}  # 同基过滤收窄


# ---- P3-T1 日报端点（TC-P3-01~04）----

def _digest(section, period, key, title, **kw):
    from apps.catalog.models import Digest

    defaults = dict(section=section, period=period, period_key=key, title=title,
                    lead="导读", content_md="# 正文", item_ids=[1, 2, 3])
    defaults.update(kw)
    return Digest.objects.create(**defaults)


def test_digest_list(client, env):
    """TC-P3-01：两期 daily + 一期 weekly → period_key 倒序；字段齐全。"""
    section, _ = env
    _digest(section, "daily", "2026-10-18", "日报 1018")
    _digest(section, "daily", "2026-10-19", "日报 1019")
    _digest(section, "weekly", "2026-W42", "周报 W42")
    data = body(client.get("/api/ui/ai/digests"))["data"]
    assert data["total"] == 3
    # period_key 字符串倒序（TC 口径）：同年内周报 key（W>数字）排在日期前
    assert [i["period_key"] for i in data["items"]] == ["2026-W42", "2026-10-19", "2026-10-18"]
    first = data["items"][0]
    assert set(first.keys()) >= {"id", "period", "period_key", "title", "lead",
                                 "item_count", "pushed_channels"}
    assert first["item_count"] == 3


def test_digest_pushed_channels(client, env):
    """TC-P3-02：PushLog(feishu/sent) → pushed_channels 含 feishu；无推送 → 空数组。"""
    from apps.catalog.models import PushLog

    section, _ = env
    d1 = _digest(section, "daily", "2026-10-19", "有推送")
    d2 = _digest(section, "daily", "2026-10-18", "无推送")
    PushLog.objects.create(digest=d1, channel="feishu", status=PushLog.Status.SENT)
    PushLog.objects.create(digest=d2, channel="email", status=PushLog.Status.FAILED)
    items = {i["title"]: i["pushed_channels"]
             for i in body(client.get("/api/ui/ai/digests"))["data"]["items"]}
    assert items["有推送"] == ["feishu"]
    assert items["无推送"] == []  # failed 不算已推送


def test_digest_detail(client, env):
    """TC-P3-03：content_md 原样返回；他版块 id → 3002；section 不存在 → 3001。"""
    section, _ = env
    Section.objects.create(slug="tech2", name="Tech2")
    d = _digest(section, "daily", "2026-10-19", "全文期", content_md="# 全文正文")
    assert body(client.get(f"/api/ui/ai/digests/{d.id}"))["data"]["content_md"] == "# 全文正文"
    assert body(client.get(f"/api/ui/tech2/digests/{d.id}"))["code"] == 3002
    assert client.get("/api/ui/nope/digests/1").status_code == 404


def test_digest_pagination(client, env):
    """TC-P3-04：page=2 返回次期；total 不随分页变。"""
    section, _ = env
    _digest(section, "daily", "2026-10-19", "第一期")
    _digest(section, "daily", "2026-10-18", "第二期")
    p1 = body(client.get("/api/ui/ai/digests?page=1&page_size=1"))["data"]
    p2 = body(client.get("/api/ui/ai/digests?page=2&page_size=1"))["data"]
    assert p1["total"] == p2["total"] == 2
    assert p1["items"][0]["title"] == "第一期"
    assert p2["items"][0]["title"] == "第二期"


# ---- 终审修复：counts/importance 同基过滤须消费 starred/unread（细化 §1.2 口径）----

def test_counts_starred_same_base(client, env):
    """counts 与列表同基：starred=1 时分类计数与直方图只算已收藏。"""
    section, source = env
    _item(section, source, "藏A", importance=5)
    star = _item(section, source, "藏B", importance=4)
    star.starred = True
    star.save()
    plain = body(client.get("/api/ui/ai/counts"))["data"]
    assert plain["total"] == 2
    starred = body(client.get("/api/ui/ai/counts?starred=1"))["data"]
    assert starred["total"] == 1
    assert starred["importance"] == [
        {"star": 5, "n": 0}, {"star": 4, "n": 1}, {"star": 3, "n": 0},
        {"star": 2, "n": 0}, {"star": 1, "n": 0}]
    _item(section, source, "已读项", importance=2).save()
    Item.objects.filter(title="已读项").update(read_at=timezone.now())
    unread = body(client.get("/api/ui/ai/counts?unread=1"))["data"]
    assert unread["total"] == 2  # 已读项不计入
