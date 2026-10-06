"""API 采集器与三 parser 测试（M1-T3；TC-M1-07~09）。

fixtures 为保存的真实样例（HN Algolia / arXiv Atom / HF Daily Papers）。
"""
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from apps.collector.api import ApiCollector
from apps.collector.base import CollectorError, build_client, get_collector
from apps.collector.parsers import arxiv_atom, get_parser, hf_papers, hn_algolia

FIXTURES = Path(__file__).parent / "fixtures" / "api"


def _api_source(parser="hn_algolia", url="http://e.com/api"):
    return SimpleNamespace(name="测试源", url=url, parser=parser, etag="", last_modified="")


def test_registry_wired():
    """import apps.collector 即注册 rss+api 采集器（新增采集器类型须在包 __init__ 加 import）。"""
    assert isinstance(get_collector("api"), ApiCollector)


def test_hn_algolia_real_fixture():
    """TC-M1-07：真实 HN 响应 → RawItem；空 title 过滤；无 url 用 HN 讨论页。"""
    items = hn_algolia((FIXTURES / "hn_algolia.json").read_bytes(), "HN")
    assert len(items) == 50
    assert all(i.title.strip() for i in items)
    fallbacks = [i for i in items if i.url.startswith("https://news.ycombinator.com/item?id=")]
    assert fallbacks, "真实样例含 7 条无 url hit，至少一条应落讨论页"
    for i in items:
        assert i.published_at is not None and i.published_at.tzinfo is not None


def test_hn_algolia_filters_empty_title():
    """TC-M1-07 补充：title 为空的 hit 被过滤（真实样例可能没有空 title）。"""
    body = ('{"hits":[{"objectID":"1","title":"","url":"http://e.com/a","created_at":"2026-10-06T09:00:59Z"},'
            '{"objectID":"2","title":"有标题","url":null,"created_at":"2026-10-06T09:00:59Z"}]}').encode()
    items = hn_algolia(body, "HN")
    assert [i.url for i in items] == ["https://news.ycombinator.com/item?id=2"]


def test_arxiv_atom_real_fixture():
    """TC-M1-08：arXiv Atom 经 feedparser 解析（走 RSS 解析路径）→ RawItem 列表。"""
    items = arxiv_atom((FIXTURES / "arxiv.atom").read_bytes(), "arXiv")
    assert len(items) > 0
    for i in items:
        assert i.url and i.title
        assert i.published_at is None or i.published_at.tzinfo is not None


def test_hf_papers_real_fixture():
    """TC-M1-09：HF Daily Papers JSON → url 拼 https://huggingface.co/papers/{id}。"""
    items = hf_papers((FIXTURES / "hf_papers.json").read_bytes(), "HF")
    assert len(items) == 3
    for i in items:
        assert i.url.startswith("https://huggingface.co/papers/")
        assert i.title
        assert i.published_at is not None and i.published_at.tzinfo is not None


def test_api_collector_dispatch(httpx_mock, monkeypatch):
    """ApiCollector 按 source.parser 分派；产出 FetchResult 契约同 RSS；自建 client 用完关闭。"""

    class CloseSpy:
        def __init__(self):
            body = (FIXTURES / "hf_papers.json").read_bytes()
            self.inner = build_client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, content=body)))
            self.closed = False

        def get(self, *a, **kw):
            return self.inner.get(*a, **kw)

        def close(self):
            self.closed = True

    spy = CloseSpy()
    from apps.collector import api as api_module
    monkeypatch.setattr(api_module, "build_client", lambda: spy)
    result = ApiCollector().fetch(_api_source(parser="hf_papers"))
    assert spy.closed
    assert result.items and result.items[0].url.startswith("https://huggingface.co/papers/")


def test_unknown_parser_raises(httpx_mock):
    client = build_client(transport=httpx_mock(
        lambda request: httpx.Response(200, content=b"{}")))
    with pytest.raises(CollectorError):
        ApiCollector().fetch(_api_source(parser="nosuch"), client=client)


def test_bad_json_wrapped_as_collector_error(httpx_mock):
    """契约：解析失败抛 CollectorError 族并带原因链，不裸抛。"""
    client = build_client(transport=httpx_mock(
        lambda request: httpx.Response(200, content=b"not-json")))
    with pytest.raises(CollectorError) as ei:
        ApiCollector().fetch(_api_source(parser="hn_algolia"), client=client)
    assert ei.value.__cause__ is not None


def test_get_parser_unknown_name():
    with pytest.raises(CollectorError):
        get_parser("nosuch")
