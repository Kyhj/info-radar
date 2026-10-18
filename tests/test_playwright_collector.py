"""playwright 采集器测试（v1.1 P2-T1/T2；TC-P2-01~07）。

fake 驱动注入不起真浏览器（替身纪律）；B8 等价性用 P1-T1 固化的 36kr 真实快照。
"""
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from django.conf import settings

from apps.collector import base
from apps.collector import browser as browser_module
from apps.collector.base import CollectorError, build_client, get_collector
from apps.collector.html import HtmlCollector
from tests.conftest import FakeFetcherWaitSelector

FIXTURES = Path(__file__).parent / "fixtures" / "pages"

LIST_URL = "https://36kr.com/information/web_news/"
LIST_HTML = (
    "<html>"
    '<div class="it"><a class="t" href="/p/1">标题一</a>'
    '<span class="d">导语一</span></div>'
    '<div class="it"><a class="t" href="/p/2">标题二</a>'
    '<span class="d">导语二</span></div>'
    "</html>")
DETAIL_HTML = (
    "<html><div class='c'>这是正文第一段。这是正文第二段。</div>"
    "<i class='x'>广告</i></html>")

T1_RULE = (
    "list:\n"
    "  item: '.it'\n"
    "  fields:\n"
    "    title: '.t'\n"
    "    link: '.t@href'\n"
    "    excerpt: '.d'\n"
    "detail:\n"
    "  content: '.c'\n"
    "  drop: ['.x']\n")
KR36_RULE = (
    "list:\n"
    "  item: '.kr-flow-article-item'\n"
    "  fields:\n"
    "    title: '.article-item-title'\n"
    "    link: '.article-item-title@href'\n"
    "    excerpt: '.article-item-description'\n"
    "detail:\n"
    "  content: '.articleDetailContent'\n"
    "  drop: ['.editor-note']\n")


def _source(rules="t1", url=LIST_URL):
    return SimpleNamespace(
        url=url, name="测试源", config={"rules": rules},
        section=SimpleNamespace(slug="ai"))


@pytest.fixture
def with_rules(section_dir, monkeypatch):
    """临时版块带 t1/kr 两份规则 + settings 指向临时目录。"""
    pages = section_dir / "ai" / "pages"
    pages.mkdir(parents=True, exist_ok=True)  # 仓库 ai 版块已带 pages/（kr36），copytree 随行
    (pages / "t1.yaml").write_text(T1_RULE, encoding="utf-8")
    (pages / "kr.yaml").write_text(KR36_RULE, encoding="utf-8")
    monkeypatch.setattr(settings, "INFORADAR_SECTIONS_DIR", section_dir)


def _inject(monkeypatch, fake):
    monkeypatch.setattr(browser_module, "PlaywrightFetcher", lambda headers=None: fake)


def test_registry_wired(with_rules):
    """TC-P2-07：REGISTRY 含 html/playwright，分派正确；rss/api 不受影响。"""
    from apps.collector.browser import PlaywrightCollector

    assert isinstance(get_collector("playwright"), PlaywrightCollector)
    assert isinstance(get_collector("html"), HtmlCollector)
    assert get_collector("rss").type == "rss"
    assert get_collector("api").type == "api"


def test_open_close_exactly_once(with_rules, fake_fetcher, monkeypatch):
    """TC-P2-01/B7：一轮抓取起停各恰好一次；异常路径也 close（finally 语义）。"""
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML})
    _inject(monkeypatch, fake)
    browser_module.PlaywrightCollector().fetch(_source())
    assert fake.opened == 1 and fake.closed == 1
    assert fake.calls[0] == "open" and fake.calls[-1] == "close"

    boom = fake_fetcher(pages={LIST_URL: LIST_HTML}, error=RuntimeError("x"))
    _inject(monkeypatch, boom)
    with pytest.raises(CollectorError):
        browser_module.PlaywrightCollector().fetch(_source())
    assert boom.opened == 1 and boom.closed == 1


def test_waits_for_rule_selectors(with_rules, monkeypatch):
    """SMOKE-01 修复回归：html() 等规则选择器出现再取内容（挑战页/SPA 渲染时序）。"""
    fake = FakeFetcherWaitSelector(pages={
        LIST_URL: LIST_HTML,
        "https://36kr.com/p/1": DETAIL_HTML,
        "https://36kr.com/p/2": DETAIL_HTML,
    })
    _inject(monkeypatch, fake)
    browser_module.PlaywrightCollector().fetch(_source())
    assert fake.waits[0] == ".it"                       # 列表页等条目选择器
    assert fake.waits[1:] == [".c", ".c"]               # 详情页等正文选择器


def test_driver_error_wrapped_with_cause(with_rules, fake_fetcher, monkeypatch):
    """TC-P2-02：html() 抛连接错 → CollectorError 带原因链，close 已被调。"""
    fake = fake_fetcher(error=ConnectionError("网络不可达"))
    _inject(monkeypatch, fake)
    with pytest.raises(CollectorError) as ei:
        browser_module.PlaywrightCollector().fetch(_source())
    assert isinstance(ei.value.__cause__, ConnectionError)
    assert fake.closed == 1


def test_rate_limit_between_pages(with_rules, fake_fetcher, monkeypatch):
    """TC-P2-03/B10：页间限速，sleeper 次数 = 页请求数 - 1（同 TC-P1-24 口径）。"""
    monkeypatch.setattr(base, "_last_request_at", {})
    fake = fake_fetcher(pages={
        LIST_URL: LIST_HTML,
        "https://36kr.com/p/1": DETAIL_HTML,
        "https://36kr.com/p/2": DETAIL_HTML,
    })
    _inject(monkeypatch, fake)
    sleeps = []
    browser_module.PlaywrightCollector().fetch(_source(), sleeper=sleeps.append)
    html_calls = [c for c in fake.calls if c.startswith("html:")]
    assert len(html_calls) == 3
    assert len(sleeps) == 2


def test_same_parse_as_html_collector(with_rules, fake_fetcher, monkeypatch, httpx_mock):
    """TC-P2-04/B8：同一 36kr 快照经 playwright 采集器与 html 采集器产出等价条目。"""
    snapshot = (FIXTURES / "kr36_list.html").read_text(encoding="utf-8")
    detail = (FIXTURES / "kr36_detail.html").read_text(encoding="utf-8")

    import yaml

    from apps.collector.page_rules import PageRule
    from apps.collector.parse import parse_list

    rule = PageRule.model_validate(yaml.safe_load(KR36_RULE))
    detail_urls = [i.url for i in parse_list(snapshot, rule.list, LIST_URL)]
    fake = fake_fetcher(pages={LIST_URL: snapshot,
                               **{u: detail for u in detail_urls}})
    _inject(monkeypatch, fake)
    pw_result = browser_module.PlaywrightCollector().fetch(_source(rules="kr"))

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        return httpx.Response(200, text=snapshot if url == LIST_URL else detail)

    html_result = HtmlCollector().fetch(
        _source(rules="kr"), client=build_client(transport=httpx_mock(handler)))

    assert fake.opened == 1
    assert [(i.url, i.title) for i in pw_result.items] == \
        [(i.url, i.title) for i in html_result.items]
    assert len(pw_result.items) == 29
    assert pw_result.items[0].raw_content == html_result.items[0].raw_content
    assert pw_result.items[0].raw_content


def test_empty_render_errors(with_rules, fake_fetcher, monkeypatch):
    """TC-P2-05：列表页渲染 0 条 → CollectorError 文案含「渲染失败或选择器失效」。"""
    fake = fake_fetcher(pages={LIST_URL: "<html><p>挑战页</p></html>"})
    _inject(monkeypatch, fake)
    with pytest.raises(CollectorError) as ei:
        browser_module.PlaywrightCollector().fetch(_source())
    assert "渲染失败或选择器失效" in str(ei.value)
    assert fake.closed == 1


def test_fetch_result_has_no_etag(with_rules, fake_fetcher, monkeypatch):
    """TC-P2-06：FetchResult.etag/last_modified 恒空（设计口径：判重消化重复）。"""
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML})
    _inject(monkeypatch, fake)
    result = browser_module.PlaywrightCollector().fetch(_source())
    assert result.etag == "" and result.last_modified == ""
    assert not result.not_modified


def test_detail_failure_falls_back_to_excerpt(
        with_rules, fake_fetcher, monkeypatch, caplog):
    """细化坑 8：单条详情失败不拖垮整轮，兜底列表导语 + warning。"""
    fake = fake_fetcher(pages={LIST_URL: LIST_HTML})  # 详情页全部缺 key → html 返回空
    _inject(monkeypatch, fake)
    with caplog.at_level(logging.WARNING):
        result = browser_module.PlaywrightCollector().fetch(_source())
    assert [i.raw_content for i in result.items] == ["导语一", "导语二"]
    assert any("详情页" in r.getMessage() for r in caplog.records)


def test_driver_error_message_carries_cause(with_rules, fake_fetcher, monkeypatch):
    """转译文案携带原因（FetchLog 只存 str(e)，吞掉原因会瞎排查——P3-T2 第二轮教训）。"""
    fake = fake_fetcher(error=TimeoutError("等待选择器超时"))
    _inject(monkeypatch, fake)
    with pytest.raises(CollectorError) as ei:
        browser_module.PlaywrightCollector().fetch(_source())
    assert "等待选择器超时" in str(ei.value)


class _FakePage:
    """最小 page 替身：goto 只回状态码，走到等待选择器即失败（证明 4xx 提前抛）。"""

    def __init__(self, status):
        self._status = status

    def goto(self, url, timeout=None, wait_until=None):
        return SimpleNamespace(status=self._status)

    def wait_for_selector(self, *args, **kwargs):
        raise AssertionError("HTTP 错误态应提前抛出，不应走到等待选择器")

    def content(self):
        return "<html></html>"

    def close(self):
        pass


@pytest.mark.parametrize("status, needle", [(403, "WAF"), (404, "HTTP 404"), (500, "HTTP 500")])
def test_http_error_status_raises_immediately(status, needle):
    """goto 不因 HTTP 错误态抛错：403/429 报 WAF 文案，其余 4xx/5xx 也须立即抛（对齐
    html 采集器 raise_for_status 口径），而非白等选择器超时后报「渲染失败」。"""
    from apps.collector.drivers import PlaywrightFetcher

    fetcher = PlaywrightFetcher()
    fetcher._context = SimpleNamespace(new_page=lambda: _FakePage(status))
    with pytest.raises(CollectorError) as ei:
        fetcher.html(LIST_URL, wait_selector=".it")
    assert needle in str(ei.value)
