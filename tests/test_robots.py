"""robots.txt 遵守测试（v2.2 小补丁）：仅 html/playwright 生效；dev 默认关、按源可开。

不打真实网络：robots/list/detail 全走 httpx_mock；playwright 侧按替身纪律
monkeypatch browser.robots_disallows（同 PlaywrightFetcher 注入口径）。
"""
import logging
from types import SimpleNamespace

import httpx
import pytest
from django.conf import settings

from apps.collector.base import CollectorError, build_client

LIST_URL = "https://e.com/information/web_news/"
ROBOTS_URL = "https://e.com/robots.txt"
LIST_HTML = (
    "<html>"
    '<div class="it"><a class="t" href="/p/1">标题一</a>'
    '<span class="d">导语一</span></div>'
    '<div class="it"><a class="t" href="/p/2">标题二</a>'
    '<span class="d">导语二</span></div>'
    "</html>")
DETAIL_HTML = "<html><div class='c'>这是正文第一段。这是正文第二段。</div></html>"

RULE_YAML = (
    "list:\n"
    "  item: '.it'\n"
    "  fields:\n"
    "    title: '.t'\n"
    "    link: '.t@href'\n"
    "    excerpt: '.d'\n"
    "detail:\n"
    "  content: '.c'\n")

DISALLOW_ALL = "User-agent: *\nDisallow: /\n"
PERMISSIVE = "User-agent: *\nDisallow:\n"
DISALLOW_P1 = "User-agent: *\nDisallow: /p/1\n"


@pytest.fixture(autouse=True)
def _clear_global_state():
    """robots 缓存与限速键是模块级状态，用例间必须清零（否则用例顺序依赖）。"""
    from apps.collector import base, robots
    base._last_request_at.clear()
    robots._cache.clear()
    yield
    robots._cache.clear()


@pytest.fixture
def web_source(section_dir, monkeypatch):
    """rules=t1 的 html 源（config.respect_robots=True 单开，dev 默认关）。"""
    pages = section_dir / "ai" / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    (pages / "t1.yaml").write_text(RULE_YAML, encoding="utf-8")
    monkeypatch.setattr(settings, "INFORADAR_SECTIONS_DIR", section_dir)
    return SimpleNamespace(
        url=LIST_URL, name="测试源", etag="", last_modified="",
        config={"rules": "t1", "respect_robots": True},
        section=SimpleNamespace(slug="ai"))


def _client(robots_text=None, robots_status=200, seen=None):
    """httpx_mock 客户端：robots.txt 按 (text,status) 应答，其余按 list/detail 应答。"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if seen is not None:
            seen.append(url)
        if url == ROBOTS_URL:
            return httpx.Response(
                robots_status,
                text=robots_text if robots_text is not None else "")
        if url == LIST_URL:
            return httpx.Response(200, text=LIST_HTML)
        return httpx.Response(200, text=DETAIL_HTML)

    return build_client(transport=httpx.MockTransport(handler))


def test_disallow_all_blocks_list_fetch(web_source):
    """列表页被 Disallow: / 禁 → CollectorError 带 escape 提示，且不发列表请求。"""
    from apps.collector.html import HtmlCollector

    seen = []
    with pytest.raises(CollectorError) as ei:
        HtmlCollector().fetch(web_source, client=_client(DISALLOW_ALL, seen=seen),
                              sleeper=lambda s: None)
    assert "robots.txt 禁止采集" in str(ei.value)
    assert "respect_robots" in str(ei.value)
    assert seen == [ROBOTS_URL]  # 只探了 robots，没碰列表


def test_permissive_robots_allows_and_probes_first(web_source):
    """空 Disallow = 全允许：正常产出条目，且 robots 探测先于列表请求。"""
    from apps.collector.html import HtmlCollector

    seen = []
    result = HtmlCollector().fetch(web_source, client=_client(PERMISSIVE, seen=seen),
                                   sleeper=lambda s: None)
    assert [i.title for i in result.items] == ["标题一", "标题二"]
    assert seen[0] == ROBOTS_URL


def test_missing_robots_404_allows_and_caches(web_source):
    """robots.txt 404 = 无规则全允许；结果按域缓存，第二轮不再探测。"""
    from apps.collector.html import HtmlCollector

    seen = []
    client = _client(robots_status=404, seen=seen)
    HtmlCollector().fetch(web_source, client=client, sleeper=lambda s: None)
    HtmlCollector().fetch(web_source, client=client, sleeper=lambda s: None)
    assert seen.count(ROBOTS_URL) == 1
    assert seen.count(LIST_URL) == 2


def test_robots_5xx_fails_open(web_source):
    """robots.txt 5xx = 临时不可用，fail-open 放行采集（礼貌机制不自我杀伤）。"""
    from apps.collector.html import HtmlCollector

    result = HtmlCollector().fetch(web_source, client=_client(robots_status=500),
                                   sleeper=lambda s: None)
    assert len(result.items) == 2


def test_disallowed_detail_falls_back_to_excerpt(web_source, caplog):
    """仅 /p/1 被禁：该条兜底列表导语 + warning，/p/2 详情照常抓。"""
    from apps.collector.html import HtmlCollector

    seen = []
    with caplog.at_level(logging.WARNING):
        result = HtmlCollector().fetch(web_source, client=_client(DISALLOW_P1, seen=seen),
                                       sleeper=lambda s: None)
    assert result.items[0].raw_content == "导语一"
    assert result.items[1].raw_content == "这是正文第一段。这是正文第二段。"
    assert "https://e.com/p/2" in seen and "https://e.com/p/1" not in seen
    assert any("robots" in r.getMessage() and "/p/1" in r.getMessage()
               for r in caplog.records)


def test_escape_hatch_config_overrides_global(web_source, monkeypatch):
    """config.respect_robots=false 压过全局开：完全不发 robots 请求。"""
    from apps.collector.html import HtmlCollector

    monkeypatch.setattr(settings, "INFORADAR_RESPECT_ROBOTS", True)
    web_source.config = {"rules": "t1", "respect_robots": False}
    seen = []
    HtmlCollector().fetch(web_source, client=_client(DISALLOW_ALL, seen=seen),
                          sleeper=lambda s: None)
    assert ROBOTS_URL not in seen


def test_global_default_enables_check(web_source, monkeypatch):
    """config 缺省时随全局开关：INFORADAR_RESPECT_ROBOTS=True 即生效探测。"""
    from apps.collector.html import HtmlCollector

    monkeypatch.setattr(settings, "INFORADAR_RESPECT_ROBOTS", True)
    web_source.config = {"rules": "t1"}
    seen = []
    HtmlCollector().fetch(web_source, client=_client(PERMISSIVE, seen=seen),
                          sleeper=lambda s: None)
    assert ROBOTS_URL in seen


# ---------- playwright 侧（robots_disallows 注入替身，同 PlaywrightFetcher 口径） ----------

@pytest.fixture
def pw_with_rules(section_dir, monkeypatch):
    from apps.collector import browser as browser_module
    pages = section_dir / "ai" / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    (pages / "t1.yaml").write_text(RULE_YAML, encoding="utf-8")
    monkeypatch.setattr(settings, "INFORADAR_SECTIONS_DIR", section_dir)
    return browser_module


def _pw_source(**config):
    return SimpleNamespace(
        url=LIST_URL, name="测试源", config={"rules": "t1", **config},
        section=SimpleNamespace(slug="ai"))


def test_playwright_list_disallowed(pw_with_rules, fake_fetcher, monkeypatch):
    """列表被禁 → CollectorError（进正常退避体系），不起浏览器抓列表。"""
    calls = []

    def fake_robots(url, **kw):
        calls.append(url)
        return True

    monkeypatch.setattr(pw_with_rules, "robots_disallows", fake_robots)
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML})
    monkeypatch.setattr(pw_with_rules, "PlaywrightFetcher", lambda headers=None: fake)
    with pytest.raises(CollectorError) as ei:
        pw_with_rules.PlaywrightCollector().fetch(_pw_source(respect_robots=True))
    assert "robots.txt 禁止采集" in str(ei.value)
    assert calls == [LIST_URL]
    assert not any(c.startswith("html:") for c in fake.calls)


def test_playwright_disallowed_detail_falls_back(pw_with_rules, fake_fetcher,
                                                 monkeypatch, caplog):
    """详情被禁 → 该条兜底导语 + warning，其余详情照常渲染。"""
    state = {"urls": []}

    def fake_robots(url, **kw):
        state["urls"].append(url)
        return url.endswith("/p/1")

    monkeypatch.setattr(pw_with_rules, "robots_disallows", fake_robots)
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML,
                               "https://e.com/p/2": DETAIL_HTML})
    monkeypatch.setattr(pw_with_rules, "PlaywrightFetcher", lambda headers=None: fake)
    with caplog.at_level(logging.WARNING):
        result = pw_with_rules.PlaywrightCollector().fetch(_pw_source(respect_robots=True))
    assert result.items[0].raw_content == "导语一"
    assert result.items[1].raw_content == "这是正文第一段。这是正文第二段。"
    assert "https://e.com/p/1" not in [c[5:] for c in fake.calls if c.startswith("html:")]
    assert any("robots" in r.getMessage() for r in caplog.records)


def test_playwright_escape_hatch_skips_probe(pw_with_rules, fake_fetcher, monkeypatch):
    """respect_robots=false：不调 robots 探测，直接抓。"""
    def boom(url, **kw):
        raise AssertionError("escape hatch 下不应探测 robots")

    monkeypatch.setattr(pw_with_rules, "robots_disallows", boom)
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML})
    monkeypatch.setattr(pw_with_rules, "PlaywrightFetcher", lambda headers=None: fake)
    result = pw_with_rules.PlaywrightCollector().fetch(
        _pw_source(respect_robots=False), sleeper=lambda s: None)
    assert len(result.items) == 2
