"""html 采集器测试（v1.1 P1-T5；TC-P1-18~24）。

httpx_mock 注入不打真网；规则经 section_dir 临时目录的 pages/t1.yaml 提供
（get_rule_for 走真实 loader 路径，settings.INFORADAR_SECTIONS_DIR monkeypatch）。
"""
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from django.conf import settings

from apps.collector.base import CollectorError, FetchResult, build_client, get_collector

FIXTURES = Path(__file__).parent / "fixtures" / "pages"

LIST_URL = "https://e.com/information/web_news/"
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

RULE_YAML = (
    "list:\n"
    "  item: '.it'\n"
    "  fields:\n"
    "    title: '.t'\n"
    "    link: '.t@href'\n"
    "    excerpt: '.d'\n"
    "detail:\n"
    "  content: '.c'\n"
    "  drop: ['.x']\n")


@pytest.fixture
def web_source(section_dir, monkeypatch):
    """带 pages/t1.yaml 的临时版块 + html 源对象；settings 指向临时目录。"""
    pages = section_dir / "ai" / "pages"
    pages.mkdir(parents=True, exist_ok=True)  # 仓库 ai 版块已带 pages/（kr36），copytree 随行
    (pages / "t1.yaml").write_text(RULE_YAML, encoding="utf-8")
    monkeypatch.setattr(settings, "INFORADAR_SECTIONS_DIR", section_dir)
    return SimpleNamespace(
        url=LIST_URL, name="测试源", etag="", last_modified="",
        config={"rules": "t1"}, section=SimpleNamespace(slug="ai"))


def _mock(seen, list_status=200, list_headers=None, detail_status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if url == LIST_URL:
            if isinstance(list_status, dict):  # 按 If-None-Match 决定 304
                inm = request.headers.get("if-none-match", "")
                return httpx.Response(list_status.get(inm, 200))
            return httpx.Response(list_status, text=LIST_HTML, headers=list_headers or {})
        if url == "https://e.com/p/1" and detail_status != 200:
            return httpx.Response(detail_status)
        return httpx.Response(200, text=DETAIL_HTML)

    return handler


def test_registry_wired():
    """import apps.collector 即注册 html 采集器（接线回归）。"""
    from apps.collector.html import HtmlCollector

    assert isinstance(get_collector("html"), HtmlCollector)


def test_full_flow_two_pages(web_source, httpx_mock):
    """TC-P1-18/B4：列表 + 2 条详情 → items=2，raw_content 是正文非导语。"""
    from apps.collector.html import HtmlCollector

    seen = []
    client = build_client(transport=httpx_mock(_mock(seen)))
    result = HtmlCollector().fetch(web_source, client=client)
    assert isinstance(result, FetchResult)
    assert [i.title for i in result.items] == ["标题一", "标题二"]
    assert all(i.raw_content == "这是正文第一段。这是正文第二段。" for i in result.items)
    assert seen == [LIST_URL, "https://e.com/p/1", "https://e.com/p/2"]


def test_detail_failure_falls_back_to_excerpt(web_source, httpx_mock, caplog):
    """TC-P1-19/B5：1 条详情 500 → 该条用导语兜底 + warning，其余条目照常。"""
    from apps.collector.html import HtmlCollector

    seen = []
    client = build_client(transport=httpx_mock(_mock(seen, detail_status=500)))
    with caplog.at_level(logging.WARNING):
        result = HtmlCollector().fetch(web_source, client=client)
    assert len(result.items) == 2
    assert result.items[0].raw_content == "导语一"
    assert result.items[1].raw_content == "这是正文第一段。这是正文第二段。"
    assert any("详情页" in r.getMessage() and "/p/1" in r.getMessage()
               for r in caplog.records)


def test_etag_304_short_circuits(web_source, httpx_mock):
    """TC-P1-20/B9：预置 etag 命中 304 → not_modified，无详情请求（总数=1）。"""
    from apps.collector.html import HtmlCollector

    web_source.etag = '"v1"'
    seen = []
    client = build_client(transport=httpx_mock(_mock(seen, list_status={'"v1"': 304})))
    result = HtmlCollector().fetch(web_source, client=client)
    assert result.not_modified and result.items == []
    assert seen == [LIST_URL]


def test_negotiation_headers_roundtrip(web_source, httpx_mock):
    """TC-P1-21：请求带 If-None-Match/If-Modified-Since；200 响应头回传 FetchResult。"""
    from apps.collector.html import HtmlCollector

    web_source.etag, web_source.last_modified = '"v1"', "Tue, 01 Jan 2026 00:00:00 GMT"
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[str(request.url)] = {
            "inm": request.headers.get("if-none-match", ""),
            "ims": request.headers.get("if-modified-since", "")}
        return httpx.Response(200, text=LIST_HTML, headers={
            "etag": '"v2"', "last-modified": "Wed, 02 Jan 2026 00:00:00 GMT"})

    result = HtmlCollector().fetch(web_source, client=build_client(transport=httpx_mock(handler)))
    assert seen[LIST_URL]["inm"] == '"v1"'
    assert seen[LIST_URL]["ims"] == "Tue, 01 Jan 2026 00:00:00 GMT"
    assert result.etag == '"v2"'
    assert result.last_modified == "Wed, 02 Jan 2026 00:00:00 GMT"


@pytest.mark.parametrize("status", [403, 429])
def test_blocked_status_waf_hint(web_source, httpx_mock, status):
    """TC-P1-22/B6：403/429 → CollectorError 文案含「疑似需 playwright 类型」。"""
    from apps.collector.html import HtmlCollector

    client = build_client(transport=httpx_mock(lambda r: httpx.Response(status)))
    with pytest.raises(CollectorError) as ei:
        HtmlCollector().fetch(web_source, client=client)
    assert "疑似需 playwright 类型" in str(ei.value)


def test_zero_parsed_waf_page_hint(web_source, httpx_mock):
    """TC-P1-23/B6：200 + 真实 WAF 挑战页（解析 0 条）→ 同款文案两因并列。"""
    from apps.collector.html import HtmlCollector

    waf_html = (FIXTURES / "bad_waf_36kr.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=waf_html)

    with pytest.raises(CollectorError) as ei:
        HtmlCollector().fetch(
            web_source, client=build_client(transport=httpx_mock(handler)))
    msg = str(ei.value)
    assert "疑似需 playwright 类型" in msg and "选择器失效" in msg


def test_rate_limit_covers_detail_pages(web_source, httpx_mock, monkeypatch):
    """TC-P1-24/B10：计数 sleeper 调用次数 = 请求数 - 1（列表 + 每条详情之间）。"""
    from apps.collector import base

    monkeypatch.setattr(base, "_last_request_at", {})  # 限速键全局状态，测试间隔离
    seen = []
    sleeps = []
    client = build_client(transport=httpx_mock(_mock(seen)))
    get_collector("html").fetch(web_source, client=client, sleeper=sleeps.append)
    assert len(seen) == 3          # 列表 + 2 详情
    assert len(sleeps) == 2        # 首请求不 sleep，详情各补一次


LIST_HTML_CROSS_DOMAIN = (
    "<html>"
    '<div class="it"><a class="t" href="https://other.com/p/1">标题一</a>'
    '<span class="d">导语一</span></div>'
    '<div class="it"><a class="t" href="/p/2">标题二</a>'
    '<span class="d">导语二</span></div>'
    "</html>")


def test_rate_limit_keyed_by_fetch_domain(web_source, httpx_mock, monkeypatch):
    """v2.2：限速 key 按实际抓取 URL 的域名（非 source.url 整串）——跨域详情
    各按各的域记账：other.com 详情不应因 e.com 列表刚抓过而等待。"""
    from apps.collector import base

    monkeypatch.setattr(base, "_last_request_at", {})
    seen, sleeps = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if url == LIST_URL:
            return httpx.Response(200, text=LIST_HTML_CROSS_DOMAIN)
        return httpx.Response(200, text=DETAIL_HTML)

    get_collector("html").fetch(
        web_source, client=build_client(transport=httpx_mock(handler)),
        sleeper=sleeps.append)
    assert seen == [LIST_URL, "https://other.com/p/1", "https://e.com/p/2"]
    assert len(sleeps) == 1  # 只有 e.com/p/2 与同域列表间隔不足补差；other.com 首见免睡


def test_invalid_selector_translated_to_collector_error(web_source, httpx_mock):
    """评审 I-1：lexbor 对坏语法选择器（'.it >'、含 @、::text）抛 SelectolaxError——
    必须转译成 CollectorError，否则穿透 fetch 只被 scheduler 兜底日志吃掉：
    无 FetchLog、无退避、无连败禁用，源每 30 分钟静默重试。"""
    from apps.collector.html import HtmlCollector

    pages = section_dir_pages(web_source)
    (pages / "t1.yaml").write_text(
        RULE_YAML.replace("item: '.it'", "item: '.it >'"), encoding="utf-8")
    client = build_client(transport=httpx_mock(lambda r: httpx.Response(200, text=LIST_HTML)))
    with pytest.raises(CollectorError) as ei:
        HtmlCollector().fetch(web_source, client=client)
    assert "playwright 采集失败" not in str(ei.value)  # 转译发生且带定位


def test_invalid_detail_selector_falls_back_not_kills_round(web_source, httpx_mock, caplog):
    """评审 I-1 同族：坏 detail 选择器只丢该条正文（兜底导语 + warning），不炸整轮。"""
    import logging as _logging

    from apps.collector.html import HtmlCollector

    pages = section_dir_pages(web_source)
    (pages / "t1.yaml").write_text(
        RULE_YAML.replace("content: '.c'", "content: '.c >'"), encoding="utf-8")
    client = build_client(transport=httpx_mock(
        lambda r: httpx.Response(200, text=LIST_HTML if str(r.url).endswith('/web_news/')
                                 else DETAIL_HTML)))
    with caplog.at_level(_logging.WARNING):
        result = HtmlCollector().fetch(web_source, client=client)
    assert [i.title for i in result.items] == ["标题一", "标题二"]
    assert all(i.raw_content == f"导语{'一' if i.title.endswith('一') else '二'}"
               for i in result.items)


def section_dir_pages(source):
    """web_source 的规则目录（评审 I-1 用例辅助：变异规则文件后复用同源对象）。"""
    from pathlib import Path

    from django.conf import settings

    return Path(settings.INFORADAR_SECTIONS_DIR) / "ai" / "pages"


def test_unreadable_rule_file_translated_to_collector_error(web_source):
    """评审：规则文件存成 GBK → UnicodeDecodeError（及 OSError）同样转译 CollectorError；
    runner 只捕获 CollectorError 走退避，裸异常会穿透炸 worker 循环、无 FetchLog。"""
    from apps.collector.page_rules import get_rule_for

    pages = section_dir_pages(web_source)
    # 规则主体 ASCII + 注释是 GBK 字节（"这行是 GBK"），合起来不是合法 UTF-8
    (pages / "t1.yaml").write_bytes(
        RULE_YAML.encode("utf-8") + "# 这行是 GBK\n".encode("gbk"))
    with pytest.raises(CollectorError) as ei:
        get_rule_for(web_source)
    assert "读取失败" in str(ei.value)
