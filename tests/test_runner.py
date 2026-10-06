"""单源抓取编排测试（M1-T2；TC-M1-03b/04b/31：FetchLog + Source 状态三写同事务）。"""
import httpx
import pytest

from apps.catalog.models import FetchLog, Section, Source
from apps.collector.base import build_client
from apps.collector.runner import fetch_source

MINIMAL_FEED = (
    b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
    b"<item><title>A</title><link>http://e.com/a</link></item>"
    b"<item><title>B</title><link>http://e.com/b</link></item>"
    b"</channel></rss>"
)


@pytest.fixture
def ai_models(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(
        section=section, name="测试源", type="rss", url="http://e.com/rss",
        consecutive_failures=2)
    return section, source


def _client(httpx_mock, handler):
    return build_client(transport=httpx_mock(handler))


def test_ok_run_writes_fetchlog_and_resets_failures(ai_models, httpx_mock):
    """成功轮：FetchLog(ok, new=2) + Source 连败清零、last_run_at 刷新。"""
    _, source = ai_models
    log = fetch_source(source, client=_client(
        httpx_mock, lambda r: httpx.Response(200, content=MINIMAL_FEED)))
    assert log.status == FetchLog.Status.OK
    assert log.items_new == 2 and log.items_dup == 0
    src = Source.objects.get(pk=source.pk)
    assert src.consecutive_failures == 0
    assert src.last_run_at is not None


def test_not_modified_writes_log_and_resets_failures(ai_models, httpx_mock):
    """TC-M1-03：304 → FetchLog(not_modified)、无条目产出，连败同成功口径清零。"""
    _, source = ai_models
    source.etag = '"w/abc"'
    source.save()
    log = fetch_source(source, client=_client(httpx_mock, lambda r: httpx.Response(304)))
    assert log.status == FetchLog.Status.NOT_MODIFIED
    src = Source.objects.get(pk=source.pk)
    assert src.consecutive_failures == 0
    assert src.etag == '"w/abc"'  # 304 无新响应头，原值保留


def test_error_writes_log_and_increments_failures(ai_models, httpx_mock):
    """TC-M1-31：采集异常 → FetchLog(error) 带原因摘要，Source 连败 +1，不抛顶层。"""

    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    _, source = ai_models
    log = fetch_source(source, client=_client(httpx_mock, handler))
    assert log.status == FetchLog.Status.ERROR
    assert "测试源" in log.error
    assert Source.objects.get(pk=source.pk).consecutive_failures == 3


def test_negotiation_headers_written_back(ai_models, httpx_mock):
    """TC-M1-04：200 响应的 ETag/Last-Modified 回写 Source。"""
    _, source = ai_models
    fetch_source(source, client=_client(
        httpx_mock,
        lambda r: httpx.Response(
            200, content=MINIMAL_FEED,
            headers={"ETag": '"v9"', "Last-Modified": "Tue, 06 Oct 2026 09:00:00 GMT"})))
    src = Source.objects.get(pk=source.pk)
    assert src.etag == '"v9"'
    assert src.last_modified == "Tue, 06 Oct 2026 09:00:00 GMT"


def test_fetchlog_items_dup_counts_all_paths(ai_models, httpx_mock):
    """M1-T5 记账闭环：URL 重复 + 标题相似两条 dup 路径都进 FetchLog.items_dup。"""
    from apps.collector.base import RawItem
    from apps.pipeline.ingest import ingest

    section, source = ai_models
    # 预置：一条旧条目（供 URL 命中）与一条相似标题条目（供标题命中），经 ingest 得真实 url_hash
    ingest(section, source, [
        RawItem(url="http://e.com/old", title="DeepMind 发布 Gemini 3.0 Pro"),
        RawItem(url="http://e.com/sim", title="DeepMind 发布 Gemini 3.5 Pro"),
    ])
    feed = (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
        "<item><title>旧闻重发</title><link>http://e.com/old</link></item>"
        "<item><title>DeepMind 发布 Gemini 3.9 Pro</title><link>http://e.com/x1</link></item>"
        "<item><title>全新消息</title><link>http://e.com/fresh</link></item>"
        "</channel></rss>"
    ).encode()
    log = fetch_source(source, client=build_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=feed))))
    assert log.status == FetchLog.Status.OK
    assert log.items_new == 1 and log.items_dup == 2
