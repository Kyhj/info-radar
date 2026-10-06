"""RSS 采集器测试（M0-T5 最小版；不打真实网络，fixtures 为保存的真实样例）。"""
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from apps.collector.base import CollectorError, build_client, get_collector
from apps.collector.rss import RssCollector

FIXTURES = Path(__file__).parent / "fixtures"


def test_registry_wired():
    """import apps.collector 即注册 rss 采集器（生产路径接线回归——REGISTRY 空过一次）。"""
    assert isinstance(get_collector("rss"), RssCollector)


def _source(url="http://e.com/feed"):
    return SimpleNamespace(name="量子位", url=url)


def test_parses_real_fixture(httpx_mock):
    """真实 RSS 样例经 build_client(transport=MockTransport) 解析为 RawItem；UA 带项目标识。"""
    feed = (FIXTURES / "rss" / "qbitai.xml").read_bytes()
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("user-agent", "")
        return httpx.Response(200, content=feed)

    client = build_client(transport=httpx_mock(handler))
    items = RssCollector().fetch(_source(), client=client)
    assert len(items) > 0
    assert all(i.url and i.title for i in items)
    assert "InfoRadar/0.1" in seen["ua"]
    for i in items:
        assert i.published_at is None or i.published_at.tzinfo is not None


def test_bozo_without_entries_raises(httpx_mock):
    """bozo 且 entries 为空 → CollectorError（防坑 #14）。"""
    client = build_client(transport=httpx_mock(
        lambda request: httpx.Response(200, content=b"<html>not-a-feed</html>")))
    with pytest.raises(CollectorError):
        RssCollector().fetch(_source("http://e.com/bad"), client=client)


def test_http_error_wrapped_as_collector_error(httpx_mock):
    """HTTP 失败抛 CollectorError 且保留原因链（契约：不吞异常）。"""
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(CollectorError) as ei:
        RssCollector().fetch(_source(), client=build_client(transport=httpx_mock(handler)))
    assert isinstance(ei.value.__cause__, httpx.ConnectTimeout)
