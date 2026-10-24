"""SearchCollector 编排测试（M2-T3；TC-M2-11~20）。

httpx_mock 按 URL 分发 SERP/详情，不打真网；限速经 monkeypatch spy 记 key 不真睡。
SERP HTML 用与 test_engines 同构的 b_algo/serp-item 最小构造。
"""
import logging
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from apps.collector import search as search_mod
from apps.collector.base import CollectorError, FetchResult, build_client
from apps.collector.search import SearchCollector

BING = "cn.bing.com/search"
YANDEX = "yandex.com/search"


def bing_item(href, title, snippet="摘要内容"):
    return (f'<li class="b_algo"><h2><a href="{href}">{title}</a></h2>'
            f'<div class="b_caption"><p>{snippet}</p></div></li>')


def bing_serp(items):
    return f"<html><body><ol>{''.join(items)}</ol></body></html>"


def yandex_serp(items):
    return ("<html><body><ul>" + "".join(
        f'<li class="serp-item"><a class="OrganicTitle-Link" href="{h}">'
        f'<span class="OrganicTitle-LinkText">{t}</span></a></li>'
        for h, t in items) + "</ul></body></html>")


DETAIL_HTML = (
    '<html><head><meta property="article:published_time" '
    'content="2026-10-20T09:00:00+08:00"></head>'
    "<body><main><p>这是详情正文第一段，内容足够长。</p></main></body></html>")


def make_client(handler):
    return build_client(transport=httpx.MockTransport(handler))


def route(source, handler_serp=None, handler_detail=None, serp_status=200):
    """按 URL 分发：SERP（bing/yandex search）或详情页；返回 (client, counters)。"""
    counters = {"serp": 0, "detail": {}}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        host = urlparse(url).hostname
        if BING in url or YANDEX in url:
            counters["serp"] += 1
            counters.setdefault(host, 0)
            counters[host] = counters.get(host, 0) + 1
            if handler_serp:
                return handler_serp(request, url)
            return httpx.Response(serp_status, text=bing_serp([]))
        counters["detail"][url] = counters["detail"].get(url, 0) + 1
        if handler_detail:
            return handler_detail(request, url)
        return httpx.Response(200, text=DETAIL_HTML)

    return make_client(handler), counters


def run(source, client, sleeper=None):
    return SearchCollector().fetch(source, client=client, sleeper=sleeper)


def cfg_override(source, **kw):
    source.config = {**source.config, **kw}
    return source


# ---------------------------------------------------------------- TC-M2-11
def test_full_chain_produces_items(search_source, httpx_mock):
    """B1/TC-M2-11：1 query × 2 结果全链 → items=2，raw_content=抽取正文、published_at 取到。"""
    serp = bing_serp([
        bing_item("https://www.gov.cn/a.html", "出海政策发布通知"),
        bing_item("https://www.mofcom.gov.cn/b.html", "企业出海政策解读"),
    ])
    client, counters = route(
        search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp))
    result = run(search_source, client)
    assert isinstance(result, FetchResult)
    assert result.not_modified is False and result.etag == ""
    assert len(result.items) == 2
    first = result.items[0]
    assert first.url == "https://www.gov.cn/a.html"
    assert "详情正文第一段" in first.raw_content
    assert first.published_at is not None
    assert counters["detail"]["https://www.gov.cn/a.html"] == 1


# ---------------------------------------------------------------- TC-M2-12
def test_engine_fallback_on_failure(search_source, httpx_mock):
    """B2/TC-M2-12：bing 500 → yandex 接住；bing 恰被调 1 次。"""
    cfg_override(search_source, engines=["bing", "yandex"])

    def serp(request, url):
        if BING in url:
            return httpx.Response(500)
        return httpx.Response(200, text=yandex_serp(
            [("https://www.gov.cn/a.html", "出海政策发布")]))

    client, counters = route(search_source, handler_serp=serp)
    result = run(search_source, client)
    assert [i.url for i in result.items] == ["https://www.gov.cn/a.html"]
    assert counters["cn.bing.com"] == 1


# ---------------------------------------------------------------- TC-M2-13
def test_query_level_isolation(search_source, httpx_mock, caplog):
    """B3/TC-M2-13：q1 两引擎全失败只 warning；q2 条目照常、不抛。"""
    cfg_override(search_source, queries=[["出海", "政策"], ["企业", "出海"]])

    def serp(request, url):
        q = parse_qs(urlparse(url).query).get("q", [""])[0]
        if q.startswith("出海"):
            return httpx.Response(500)   # q1 两个引擎都失败
        return httpx.Response(200, text=bing_serp(
            [bing_item("https://www.gov.cn/c.html", "企业出海政策")]))

    client, _ = route(search_source, handler_serp=serp)
    with caplog.at_level(logging.WARNING, logger="apps.collector.search"):
        result = run(search_source, client)
    assert [i.url for i in result.items] == ["https://www.gov.cn/c.html"]
    assert "出海 政策" in caplog.text


# ---------------------------------------------------------------- TC-M2-14
def test_all_engines_all_queries_fail_raises(search_source, httpx_mock):
    """B4/TC-M2-14：全部 query 全引擎失败 → CollectorError（进退避），不静默空返回。"""
    client, _ = route(search_source, serp_status=500)
    with pytest.raises(CollectorError):
        run(search_source, client)


# ---------------------------------------------------------------- TC-M2-15
def test_unknown_engine_warns_and_falls_through(search_source, httpx_mock, caplog):
    """B5/TC-M2-15：engines 含未实现名 → warning 顺延，已实现引擎照常产出。"""
    cfg_override(search_source, engines=["tavily", "bing"])
    serp = bing_serp([bing_item("https://www.gov.cn/a.html", "出海政策发布")])
    client, _ = route(search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp))
    with caplog.at_level(logging.WARNING, logger="apps.collector.search"):
        result = run(search_source, client)
    assert len(result.items) == 1
    assert "tavily" in caplog.text


# ---------------------------------------------------------------- TC-M2-16
def test_title_filter_threshold_and_site_terms(search_source, httpx_mock):
    """B7/TC-M2-16：2 词命中 1 保留、0 命中剔除；site: 词不计分母。"""
    cfg_override(search_source, queries=[["跨境电商", "关税"]],
                 site_limits=["site:gov.cn"])
    serp = bing_serp([
        bing_item("https://www.gov.cn/1.html", "跨境电商综合试验区新政"),   # 命中1/2 → 保留
        bing_item("https://www.gov.cn/2.html", "完全无关的娱乐新闻"),       # 0 命中 → 剔除
    ])
    client, _ = route(search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp))
    result = run(search_source, client)
    # 标题无 gov 字样仍保留 = site: 运算符未计入分母（计入则 1/3 < 0.5 被剔）
    assert [i.url for i in result.items] == ["https://www.gov.cn/1.html"]


# ---------------------------------------------------------------- TC-M2-17
def test_in_run_dedup_across_queries(search_source, httpx_mock):
    """B8/TC-M2-17：同 URL 出现在两 query → 详情恰抓 1 次、仅 1 条产出。"""
    cfg_override(search_source, queries=[["出海", "政策"], ["政策", "解读"]])

    def serp(request, url):
        return httpx.Response(200, text=bing_serp(
            [bing_item("https://www.gov.cn/same.html", "出海政策解读发布")]))

    client, counters = route(search_source, handler_serp=serp)
    result = run(search_source, client)
    assert counters["detail"]["https://www.gov.cn/same.html"] == 1
    assert len(result.items) == 1


# ---------------------------------------------------------------- TC-M2-18
def test_detail_failure_falls_back_to_snippet(search_source, httpx_mock, caplog):
    """B9/TC-M2-18：单条详情 500 → 该条 raw_content=snippet，其余正常。"""
    serp = bing_serp([
        bing_item("https://bad.gov.cn/x.html", "出海政策发布", snippet="SERP摘要兜底"),
        bing_item("https://www.gov.cn/y.html", "出海政策第二条"),
    ])

    def detail(request, url):
        if "bad.gov.cn" in url:
            return httpx.Response(500)
        return httpx.Response(200, text=DETAIL_HTML)

    client, _ = route(search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp),
                      handler_detail=detail)
    with caplog.at_level(logging.WARNING, logger="apps.collector.search"):
        result = run(search_source, client)
    assert result.items[0].raw_content == "SERP摘要兜底"
    assert "详情正文第一段" in result.items[1].raw_content


# ---------------------------------------------------------------- TC-M2-19
def test_rate_limit_two_key_kinds(search_source, monkeypatch):
    """B10/TC-M2-19：SERP 前 engine:<name> key、详情按 hostname key；不真睡。"""
    keys = []
    real = search_mod.enforce_rate_limit

    def spy(key, sleeper=None):
        keys.append(key)
        real(key, sleeper=lambda _w: None)   # 记账走真实现但不真睡

    monkeypatch.setattr(search_mod, "enforce_rate_limit", spy)
    serp = bing_serp([bing_item("https://www.gov.cn/a.html", "出海政策发布")])
    client, _ = route(search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp))
    run(search_source, client)
    assert keys == ["engine:bing", "www.gov.cn"]


# ---------------------------------------------------------------- TC-M2-20
def test_gbk_detail_redecoded(search_source, httpx_mock):
    """B12/TC-M2-20：GBK 详情无 charset 头 → 正文非乱码（U+FFFD 触发重解）。"""
    body = "<html><body><main><p>海关总署公告正文内容测试。</p></main></body></html>"

    def detail(request, url):
        return httpx.Response(200, content=body.encode("gbk"),
                              headers={"content-type": "text/html"})

    serp = bing_serp([bing_item("https://www.customs.gov.cn/g.html", "出海政策公告")])
    client, _ = route(search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp),
                      handler_detail=detail)
    result = run(search_source, client)
    assert "海关总署公告正文内容测试" in result.items[0].raw_content
    assert "�" not in result.items[0].raw_content


# ------------------------------------------------------- 细化 §1.4 口径 1
def test_filter_zero_keeps_engine(search_source, httpx_mock):
    """过滤后 0 条不换引擎（避免双倍请求追噪）：yandex handler 不应被调。"""
    cfg_override(search_source, engines=["bing", "yandex"])
    serp = bing_serp([bing_item("https://www.gov.cn/1.html", "完全无关的娱乐新闻")])
    client, counters = route(search_source, handler_serp=lambda r, u: httpx.Response(
        200, text=serp if BING in str(u) else ""))
    result = run(search_source, client)
    assert result.items == []
    assert counters.get("yandex.com", 0) == 0


# ------------------------------------------------------- 细化 §1.4 口径 5
def test_engine_domain_links_skipped(search_source, httpx_mock):
    """指向引擎自身域名的结果跳过（不产条目、不抓详情）。"""
    serp = bing_serp([
        bing_item("https://cn.bing.com/videos", "出海政策视频"),
        bing_item("https://www.gov.cn/a.html", "出海政策发布"),
    ])
    client, counters = route(
        search_source, handler_serp=lambda r, u: httpx.Response(200, text=serp))
    result = run(search_source, client)
    assert [i.url for i in result.items] == ["https://www.gov.cn/a.html"]
    assert "https://cn.bing.com/videos" not in counters["detail"]


# --------------------------------------------- 2026-10-24 审查 H1（契约补齐）
def test_parse_zero_falls_through_to_next_engine(search_source, httpx_mock):
    """解析 0 条（200 非 SERP 坏页）也顺延：契约「请求失败/解析 0 条/captcha」
    三触发之一；bing 返挑战页 → yandex 接住，bing 恰被调 1 次。"""
    cfg_override(search_source, engines=["bing", "yandex"])

    def serp(request, url):
        if BING in url:
            return httpx.Response(200, text="<html><body>挑战页</body></html>")
        return httpx.Response(200, text=yandex_serp(
            [("https://www.gov.cn/a.html", "出海政策发布")]))

    client, counters = route(search_source, handler_serp=serp)
    result = run(search_source, client)
    assert [i.url for i in result.items] == ["https://www.gov.cn/a.html"]
    assert counters["cn.bing.com"] == 1
