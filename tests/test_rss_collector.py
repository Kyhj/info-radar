"""RSS 采集器产品级测试（M1-T2；TC-M1-01~06、24、31 采集侧）。

不打真实网络：httpx.MockTransport 注入；fixtures 为保存的真实样例。
"""
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from apps.collector import rss as rss_module
from apps.collector.base import (
    CollectorError,
    FetchResult,
    build_client,
    enforce_rate_limit,
    get_collector,
)
from apps.collector.rss import RssCollector

FIXTURES = Path(__file__).parent / "fixtures"

MINIMAL_FEED = (
    b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
    b"<item><title>A</title><link>http://e.com/a</link></item>"
    b"<item><title>B</title><link>http://e.com/b</link></item>"
    b"</channel></rss>"
)


def test_registry_wired():
    """import apps.collector 即注册 rss 采集器（生产路径接线回归——REGISTRY 空过一次）。"""
    assert isinstance(get_collector("rss"), RssCollector)


def _source(url="http://e.com/feed", **kw):
    defaults = dict(name="量子位", etag="", last_modified="")
    defaults.update(kw)
    return SimpleNamespace(url=url, **defaults)


def test_parses_real_fixture(httpx_mock):
    """TC-M1-01/06：真实样例 → FetchResult.items；UA 带项目标识；published_at aware 或 None。"""
    feed = (FIXTURES / "rss" / "qbitai.xml").read_bytes()
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("user-agent", "")
        return httpx.Response(200, content=feed)

    client = build_client(transport=httpx_mock(handler))
    result = RssCollector().fetch(_source(), client=client)
    assert isinstance(result, FetchResult)
    assert not result.not_modified
    assert len(result.items) > 0
    assert all(i.url and i.title for i in result.items)
    assert "InfoRadar/0.1" in seen["ua"]
    for i in result.items:
        assert i.published_at is None or i.published_at.tzinfo is not None


def test_rate_limit_keyed_by_domain_across_sources(httpx_mock, monkeypatch):
    """v2.2：限速 key 是抓取 URL 的域名而非源 URL 整串——同域两源连续抓，
    第二源首个请求也按域补差（旧口径 keyed source.url 时互不约束）。"""
    from apps.collector import base

    monkeypatch.setattr(base, "_last_request_at", {})
    sleeps = []
    client = build_client(transport=httpx_mock(
        lambda r: httpx.Response(200, content=MINIMAL_FEED)))
    RssCollector().fetch(_source(url="http://e.com/feed"),
                         client=client, sleeper=sleeps.append)
    assert sleeps == []  # 该域第一请求不睡
    RssCollector().fetch(_source(url="http://e.com/other-feed"),
                         client=client, sleeper=sleeps.append)
    assert len(sleeps) == 1  # 同域异源：首请求也补差


def test_missing_field_entries_skipped(httpx_mock, caplog):
    """TC-M1-02：坏例 fixture——缺 title/url 的 entry 跳过并计数，好 entry 照常产出。"""
    feed = (FIXTURES / "rss" / "bad_missing_fields.xml").read_bytes()
    client = build_client(transport=httpx_mock(
        lambda request: httpx.Response(200, content=feed)))
    result = RssCollector().fetch(_source(), client=client)
    assert [i.url for i in result.items] == ["http://e.com/good-entry"]
    assert any("跳过" in r.getMessage() and "2" in r.getMessage() for r in caplog.records)


def test_conditional_headers_sent_and_304(httpx_mock):
    """TC-M1-03/04a：带 If-None-Match/If-Modified-Since 请求；304 → not_modified 短路。"""
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["inm"] = request.headers.get("if-none-match", "")
        seen["ims"] = request.headers.get("if-modified-since", "")
        return httpx.Response(304)

    src = _source(etag='"w/abc"', last_modified="Mon, 05 Oct 2026 08:00:00 GMT")
    result = RssCollector().fetch(src, client=build_client(transport=httpx_mock(handler)))
    assert seen["inm"] == '"w/abc"'
    assert seen["ims"] == "Mon, 05 Oct 2026 08:00:00 GMT"
    assert result.not_modified and result.items == []


def test_response_negotiation_headers_returned(httpx_mock):
    """TC-M1-04a：200 响应的 ETag/Last-Modified 经 FetchResult 带回（编排层写回 Source）。"""

    def handler(request):
        return httpx.Response(
            200, content=MINIMAL_FEED,
            headers={"ETag": '"v2"', "Last-Modified": "Tue, 06 Oct 2026 09:00:00 GMT"})

    result = RssCollector().fetch(
        _source(), client=build_client(transport=httpx_mock(handler)))
    assert result.etag == '"v2"'
    assert result.last_modified == "Tue, 06 Oct 2026 09:00:00 GMT"


def test_bozo_with_entries_continues(httpx_mock, caplog):
    """M0 评审遗留：bozo 但有条目 → 继续解析 + 记日志，不抛不静默丢条目。"""
    body = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
            b"<item><title>A</title><link>http://e.com/a</link></item>")
    client = build_client(transport=httpx_mock(lambda request: httpx.Response(200, content=body)))
    result = RssCollector().fetch(_source(), client=client)
    assert [i.title for i in result.items] == ["A"]
    assert any("告警" in r.getMessage() for r in caplog.records)


def test_collector_owned_client_closed(httpx_mock, monkeypatch):
    """M0 评审遗留：采集器自建 client 用完关闭（worker 常驻防泄漏）。"""

    class CloseSpy:
        def __init__(self):
            self.inner = build_client(transport=httpx_mock(
                lambda request: httpx.Response(200, content=MINIMAL_FEED)))
            self.closed = False

        def get(self, *a, **kw):
            return self.inner.get(*a, **kw)

        def close(self):
            self.closed = True

    spy = CloseSpy()
    monkeypatch.setattr(rss_module, "build_client", lambda: spy)
    RssCollector().fetch(_source())
    assert spy.closed


def test_http_error_wrapped_as_collector_error(httpx_mock):
    """TC-M1-05：HTTP 失败抛 CollectorError 且保留原因链（契约：不吞异常）。"""
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(CollectorError) as ei:
        RssCollector().fetch(_source(), client=build_client(transport=httpx_mock(handler)))
    assert isinstance(ei.value.__cause__, httpx.ConnectTimeout)


def test_rate_limit_sleeper_injected(httpx_mock, monkeypatch):
    """TC-M1-24：同源两次请求间隔 <3s → 第二次 sleeper 补差；不同源不互限；不真 sleep。"""
    from apps.collector import base

    monkeypatch.setattr(base, "_last_request_at", {})
    sleeps = []
    client = build_client(transport=httpx_mock(
        lambda request: httpx.Response(200, content=MINIMAL_FEED)))
    collector = RssCollector()
    collector.fetch(_source(), client=client, sleeper=sleeps.append)
    assert sleeps == []  # 首次不限
    collector.fetch(_source(), client=client, sleeper=sleeps.append)
    assert 0 < sleeps[0] <= 4  # 同源立即二抓 → 补差 ≈3s
    # v2.2：限速 key 是域名——异域不互限；同域异源互限见下方 keyed_by_domain 用例
    collector.fetch(_source("http://other.com/feed"), client=client, sleeper=sleeps.append)
    assert len(sleeps) == 1  # 不同域不互限


def test_enforce_rate_limit_elapsed_no_sleep(monkeypatch):
    """TC-M1-24 补充：距上次请求已超间隔 → 不 sleep。"""
    from apps.collector import base

    sleeps = []
    from collections import deque

    clock = deque([1000.0, 1100.0, 1100.0]).popleft  # last 存在时每次调用取两次时刻
    monkeypatch.setattr(base, "_last_request_at", {})
    enforce_rate_limit("k", sleeper=sleeps.append, clock=clock)
    enforce_rate_limit("k", sleeper=sleeps.append, clock=clock)
    assert sleeps == []
    # 时间不流逝（同一时刻）→ 补满 3s
    enforce_rate_limit("k", sleeper=sleeps.append, clock=lambda: 1100.0)
    assert sleeps == [3.0]
