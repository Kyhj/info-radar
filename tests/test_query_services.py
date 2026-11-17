"""catalog 查询服务测试（M3-T3/T7；TC-M3-01~07、22、27；测试用例 §4.1）。

搜索分发经 patch apps.pipeline.es_sync（源头），LLM 无关。
"""
from datetime import UTC, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone as dj_tz

from apps.catalog import query_services
from apps.catalog.models import FetchLog, Item, Section, Source
from apps.pipeline import es_sync


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    return section, source


def _item(section, source, title, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook="导读", summary_zh="摘要", content_snip="正文",
        category="模型发布", importance=3, published_at=dj_tz.now(),
        status=Item.Status.PROCESSED, heat_score=1)
    defaults.update(kw)
    return Item.objects.create(**defaults)


# ---- TC-M3-01/02/03：列表过滤、排序、筛选组合 ----

def test_default_filters_and_include_irrelevant(env):
    """TC-M3-01：relevant=False 与 duplicate_of 非空默认不可见；
    include_irrelevant=True 放行 relevant=False，duplicate 始终滤。"""
    section, source = env
    ok = _item(section, source, "正常")
    _item(section, source, "无关", relevant=False)
    _item(section, source, "重复", duplicate_of=ok)

    titles = [it.title for it in query_services.list_items(section)["items"]]
    assert titles == ["正常"]

    titles = [it.title for it in
              query_services.list_items(section, include_irrelevant=True)["items"]]
    assert sorted(titles) == ["无关", "正常"]  # duplicate 始终滤，relevant=False 放行


def test_order_heat_and_time(env):
    """TC-M3-02：order=heat 按 heat_score 降序；order=time 按 published_at 降序。"""
    section, source = env
    _item(section, source, "低热度", heat_score=1, published_at=dj_tz.now() - timedelta(hours=1))
    _item(section, source, "高热度", heat_score=9, published_at=dj_tz.now() - timedelta(hours=9))
    heat = [it.title for it in query_services.list_items(section, order="heat")["items"]]
    assert heat == ["高热度", "低热度"]
    latest = [it.title for it in query_services.list_items(section, order="time")["items"]]
    assert latest == ["低热度", "高热度"]


def test_filter_combinations_intersect(env):
    """TC-M3-03：category / source / min_importance / since 组合 → 结果集为交集。"""
    section, source_a = env
    source_b = Source.objects.create(section=section, name="源B", type="rss",
                                     url="http://e.com/b")
    recent = dj_tz.now() - timedelta(hours=1)
    _item(section, source_a, "全中", category="模型发布", importance=5, published_at=recent)
    _item(section, source_a, "类不符", category="开源项目", importance=5, published_at=recent)
    _item(section, source_a, "分不够", category="模型发布", importance=2, published_at=recent)
    _item(section, source_b, "源不符", category="模型发布", importance=5, published_at=recent)
    _item(section, source_a, "太旧", category="模型发布", importance=5,
          published_at=dj_tz.now() - timedelta(days=2))

    got = [it.title for it in query_services.list_items(
        section, category="模型发布", source=source_a.pk, min_importance=4,
        since=dj_tz.now() - timedelta(days=1))["items"]]
    assert got == ["全中"]


def test_pagination_and_select_related(env):
    """TC-M3-04：page=1 默认取前 20；page_size 上限 100；卡片取 source 不增查询数。"""
    section, source = env
    for i in range(25):
        _item(section, source, f"条目{i:02d}")
    page1 = query_services.list_items(section)
    assert len(page1["items"]) == 20 and page1["total"] == 25
    big = query_services.list_items(section, page_size=500)
    assert len(big["items"]) == 25  # 25 条全出但单页上限 100 生效于 SQL limit（25<100）
    with CaptureQueriesContext(connection) as ctx:
        out = query_services.list_items(section)
        names = [it.source.name for it in out["items"]]
    assert names[0] == "源A"
    assert len(ctx) <= 3  # count + 取页（source 已 join），无逐条 N+1


def test_get_item_found_and_missing(env):
    """TC-M3-05：存在 → 返回条目（content_snip/extra/entities 可取）；不存在 → None。"""
    section, source = env
    item = _item(section, source, "详情", content_snip="正文引文")
    got = query_services.get_item(section, item.pk)
    assert got.pk == item.pk
    assert got.content_snip == "正文引文" and got.extra == {} and got.entities == {}
    assert query_services.get_item(section, 99999) is None


# ---- TC-M3-06：搜索分发与降级哨兵 ----

def test_search_dispatch_ok(env, monkeypatch):
    """TC-M3-06 前半：es_sync.search 正常 → 返回其结果（ids 回 MySQL 补详情、保 ES 序）。"""
    section, source = env
    hit = _item(section, source, "命中")
    monkeypatch.setattr(
        es_sync, "search",
        lambda q, slug, days=30, category=None, page=1, **kw: {
            "total": 1, "hits": [{"item_id": hit.pk, "highlight": {"title": ["<em>命中</em>"]}}]})
    out = query_services.search_items("命中", section)
    assert out["total"] == 1
    assert out["results"][0]["item"].pk == hit.pk
    assert out["results"][0]["highlight"] == {"title": ["<em>命中</em>"]}


def test_search_dispatch_down_returns_sentinel(env, monkeypatch):
    """TC-M3-06 后半：ES 连接异常 → 返回 SEARCH_DOWN 哨兵，不抛 500。"""
    section, source = env

    def boom(*a, **kw):
        raise ConnectionError("ES down")

    monkeypatch.setattr(es_sync, "search", boom)
    assert query_services.search_items("q", section) is query_services.SEARCH_DOWN


# ---- TC-M3-07/22/27：四数字 ----

def _log(source, status="ok", new=0, dup=0, at=None):
    log = FetchLog.objects.create(source=source, status=status, items_new=new, items_dup=dup)
    if at is not None:
        FetchLog.objects.filter(pk=log.pk).update(created_at=at)
    return log


def test_today_overview_counts(env):
    """TC-M3-07：捕获=Σ(new+dup)；去重=Σdup；筛出=Σnew；源数=distinct ok/not_modified。
    Σ 不滤 status（§7.4 SQL 与 stats 同口径）；error 只是不计入源数。"""
    section, source_a = env
    source_b = Source.objects.create(section=section, name="源B", type="rss",
                                     url="http://e.com/b")
    _log(source_a, "ok", new=5, dup=1)
    _log(source_a, "not_modified", new=0, dup=0)
    _log(source_b, "error", new=9, dup=9)          # error：不进源数（Σ 按 §7.4 不滤 status）
    _log(source_a, "ok", new=3, dup=2)             # 同源两行只算一个源
    got = query_services.today_overview(section)
    assert got == {"captured": 29, "merged": 12, "kept": 17, "sources": 1}


def test_today_overview_localdate_boundary(env):
    """TC-M3-22：昨天 UTC 23:30=北京今天 07:30 → 计入今日；昨天 UTC 12:00=北京昨天
    20:00 → 不计（localdate 切日，容器 TZ=Asia/Shanghai）。"""
    section, source = env
    yesterday = dj_tz.now() - timedelta(days=1)
    midnight = yesterday.replace(hour=0, minute=0, second=0, microsecond=0)
    _log(source, "ok", new=7, at=midnight.replace(hour=23, minute=30))  # 昨天 23:30 UTC
    _log(source, "ok", new=99, at=midnight.replace(hour=12))            # 昨天 12:00 UTC
    got = query_services.today_overview(section)
    assert got["kept"] == 7 and got["captured"] == 7


def test_today_overview_empty_day(env):
    """TC-M3-27：当日无 FetchLog → 四数字全 0，不抛错。"""
    section, _ = env
    assert query_services.today_overview(section) == {
        "captured": 0, "merged": 0, "kept": 0, "sources": 0}


# ---- v2.0 P1-T2：list_items starred/unread kwargs（TC-P1-06 kwargs 层）----

def test_list_items_starred_unread_kwargs(env):
    """TC-P1-06：starred=True→仅收藏；unread=True→仅未读；None（默认）不过滤。"""
    section, source = env
    kept = _item(section, source, "已藏")
    read = _item(section, source, "已读")
    _item(section, source, "全新")
    Item.objects.filter(pk=kept.pk).update(starred=True)
    Item.objects.filter(pk=read.pk).update(read_at=dj_tz.now())

    def titles(**kw):
        return [i.title for i in query_services.list_items(section, **kw)["items"]]

    assert titles(order="time", starred=True) == ["已藏"]
    assert titles(order="time", unread=True) == ["全新", "已藏"]  # time 序最新在前
    assert titles(order="time") == ["全新", "已读", "已藏"]  # 默认不受影响  # 默认不受影响
# ---- v2.5 M1-T1：trend / source_health 聚合（TC-M1-01/02/04/05/06）----

def test_trend_days_sorted_zero_filled_derived(env, fake_now):
    """TC-M1-01：日期升序、空日零填充、captured=Σ(new+dup) 派生；末日三数与
    today_overview 同源（B18：捕获/合并/筛出同一口径）。"""
    fake_now(dj_tz.make_aware(datetime(2026, 11, 17, 12, 0)))  # 北京 11-17 正午
    section, source = env
    _log(source, "ok", new=2, dup=1, at=dj_tz.make_aware(datetime(2026, 11, 14, 8, 0)))
    _log(source, "ok", new=3, dup=2, at=dj_tz.make_aware(datetime(2026, 11, 17, 9, 0)))

    got = query_services.daily_trend(section, days=4)

    assert [r["date"] for r in got] == ["2026-11-14", "2026-11-15",
                                        "2026-11-16", "2026-11-17"]  # 升序 + 缺日补齐
    assert got[0] == {"date": "2026-11-14", "captured": 3, "merged": 1, "kept": 2}
    assert got[1] == {"date": "2026-11-15", "captured": 0, "merged": 0, "kept": 0}
    assert got[2] == {"date": "2026-11-16", "captured": 0, "merged": 0, "kept": 0}
    assert got[3] == {"date": "2026-11-17", "captured": 5, "merged": 2, "kept": 3}
    ov = query_services.today_overview(section)
    assert (got[-1]["captured"], got[-1]["merged"], got[-1]["kept"]) == (
        ov["captured"], ov["merged"], ov["kept"])  # B18 同源断言


def test_trend_local_tz_day_boundary(env, fake_now):
    """TC-M1-02：本地时区切日——UTC 16 日 23:30=北京 17 日 07:30 落末柱；
    UTC 16 日 12:00=北京 16 日 20:00 落前柱（坑 10：显式 tzinfo）。"""
    fake_now(dj_tz.make_aware(datetime(2026, 11, 17, 12, 0)))
    section, source = env
    _log(source, "ok", new=7, at=dj_tz.make_aware(datetime(2026, 11, 16, 23, 30), UTC))
    _log(source, "ok", new=9, at=dj_tz.make_aware(datetime(2026, 11, 16, 12, 0), UTC))

    got = query_services.daily_trend(section, days=2)

    assert [r["date"] for r in got] == ["2026-11-16", "2026-11-17"]
    assert got[0]["kept"] == 9 and got[1]["kept"] == 7


def test_sources_health_all_rows_field_allowlist(env):
    """TC-M1-04：全量含 disabled 行（CoinDesk 场景）+ 字段白名单六字段——
    url/config/parser 不出函数返回（坑 11：运行态边界）。"""
    section, source = env
    Source.objects.create(section=section, name="CoinDesk", type="rss",
                          url="http://e.com/off", parser="leak", config={"token": "x"},
                          enabled=False, note="云端被墙")
    Source.objects.filter(pk=source.pk).update(last_run_at=dj_tz.now())

    got = query_services.source_health(section)

    assert {r["name"] for r in got} == {"源A", "CoinDesk"}  # disabled 行也在
    for r in got:
        assert set(r) == {"id", "name", "status", "last_run_at", "note", "today_count"}


def test_sources_health_status_matrix(db):
    """TC-M1-05：三态矩阵——enabled 且 0 失败=ok；enabled 且失败>0=failing；
    not enabled=disabled（disabled 优先于 failing）。"""
    section = Section.objects.create(slug="matrix", name="矩阵")

    def mk(name, *, enabled, failures):
        return Source.objects.create(
            section=section, name=name, type="rss", url=f"http://e.com/{name}",
            enabled=enabled, consecutive_failures=failures)

    mk("正常", enabled=True, failures=0)
    mk("故障", enabled=True, failures=2)
    mk("禁用", enabled=False, failures=0)
    mk("禁用优先", enabled=False, failures=3)

    got = {r["name"]: r["status"] for r in query_services.source_health(section)}
    assert got == {"正常": "ok", "故障": "failing",
                   "禁用": "disabled", "禁用优先": "disabled"}


def test_sources_health_today_count_local_day(env, fake_now):
    """TC-M1-06：today_count=今日（本地日）Σ(new+dup)；北京今晨 07:30 计入、
    昨 20:00 不计；他版块日志不串。"""
    fake_now(dj_tz.make_aware(datetime(2026, 11, 17, 12, 0)))
    section, source = env
    _log(source, "ok", new=2, dup=1, at=dj_tz.make_aware(datetime(2026, 11, 16, 23, 30), UTC))
    _log(source, "ok", new=9, dup=9, at=dj_tz.make_aware(datetime(2026, 11, 16, 12, 0), UTC))
    other = Section.objects.create(slug="other", name="他版块")
    s2 = Source.objects.create(section=other, name="他源", type="rss", url="http://e.com/o")
    _log(s2, "ok", new=5, dup=5, at=dj_tz.make_aware(datetime(2026, 11, 17, 10, 0)))

    got = {r["name"]: r["today_count"] for r in query_services.source_health(section)}

    assert got["源A"] == 3 and "他源" not in got
