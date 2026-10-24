"""搜索引擎适配测试（M2-T2；TC-M2-05~10）。

快照表驱动：bing_cn.html / yandex.html（真实 captcha 页，台账裁定）均来自云上实测。
yandex 真实 SERP 不可得（细化 §5），解析用例用测试内构造的最小 SERP。
"""
import base64
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from apps.collector.base import CollectorError
from apps.collector.engines import ENGINE_FUNCS, SerpResult

FIXTURES = Path(__file__).parent / "fixtures" / "search"
EPOCH = date(1970, 1, 1)


def _b64url(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def _bing_item(href: str, title: str = "政策标题", snippet: str = "政策摘要文本") -> str:
    return (f'<li class="b_algo"><h2><a href="{href}">{title}</a></h2>'
            f'<div class="b_caption"><p>{snippet}</p></div></li>')


def _bing_page(items: str) -> str:
    return f"<html><body><ol>{items}</ol></body></html>"


def test_registry_shape():
    """注册表含 bing/yandex 两组函数对（接线与形状锚）。"""
    assert set(ENGINE_FUNCS) == {"bing", "yandex"}
    for name, f in ENGINE_FUNCS.items():
        assert callable(f.build_url) and callable(f.parse_serp), name


def test_bing_snapshot_parses():
    """TC-M2-05：云上真实 SERP 快照 → 10 条，title/url/snippet 齐备。"""
    results = ENGINE_FUNCS["bing"].parse_serp(
        (FIXTURES / "bing_cn.html").read_text(encoding="utf-8"))
    assert len(results) == 10
    assert all(isinstance(r, SerpResult) for r in results)
    assert all(r.url.startswith("http") and r.title for r in results)
    assert all(r.snippet for r in results)


def test_bing_ck_a_three_states():
    """TC-M2-06/B6：ck/a 还原、直链直用、坏 u 跳过。"""
    real = "https://www.gov.cn/zhengce/content_1.htm"
    html = _bing_page(
        _bing_item(f"https://www.bing.com/ck/a?u=a1{_b64url(real)}")      # ck/a 还原
        + _bing_item("https://www.mofcom.gov.cn/direct.html")              # 直链直用
        + _bing_item("https://www.bing.com/ck/a?u=a1not-base64-@@@"))      # 坏串跳过
    results = ENGINE_FUNCS["bing"].parse_serp(html)
    assert [r.url for r in results] == [real, "https://www.mofcom.gov.cn/direct.html"]


def test_bing_build_url_params():
    """TC-M2-07：中文 urlencode、count、recency ez5 epoch-day；无 recency 不带 filters。"""
    f = ENGINE_FUNCS["bing"]
    url = f.build_url("跨境电商 政策", max_results=20)
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://cn.bing.com/search")
    assert q["q"] == ["跨境电商 政策"]
    assert q["count"] == ["20"]
    assert "filters" not in q

    url2 = f.build_url("跨境电商 政策", recency_days=7, max_results=10)
    q2 = parse_qs(urlparse(url2).query)
    end = (date.today() - EPOCH).days
    assert q2["filters"] == [f'ex1:"ez5_{end - 7}_{end}"']


def test_yandex_parses_constructed_serp():
    """TC-M2-08：构造 yandex SERP（真实快照不可得，细化 §5 裁定）→ 逐条解析。"""
    html = (
        "<html><body><ul>"
        '<li class="serp-item">'
        '<a class="OrganicTitle-Link" href="https://www.gov.cn/a.html">'
        '<span class="OrganicTitle-LinkText">标题甲</span></a>'
        '<span class="OrganicTextContentSpan">摘要甲内容</span>'
        "</li>"
        '<li class="serp-item">'
        '<a class="OrganicTitle-Link" href="https://www.mofcom.gov.cn/b.html">'
        '<span class="OrganicTitle-LinkText">标题乙</span></a>'
        '<span class="OrganicTextContentSpan">摘要乙内容</span>'
        "</li>"
        "</ul></body></html>")
    results = ENGINE_FUNCS["yandex"].parse_serp(html)
    assert [r.url for r in results] == [
        "https://www.gov.cn/a.html", "https://www.mofcom.gov.cn/b.html"]
    assert results[0].title == "标题甲"
    assert "摘要甲" in results[0].snippet


def test_yandex_build_url_params():
    """TC-M2-07 伴生：yandex 只拼 text（新鲜度无 URL 形态可标，细化 §5）。"""
    url = ENGINE_FUNCS["yandex"].build_url("出海 政策", recency_days=7, max_results=10)
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://yandex.com/search")
    assert q["text"] == ["出海 政策"]
    assert "filters" not in q


def test_yandex_captcha_real_fixture_raises():
    """TC-M2-09：云上真实 captcha 页 → CollectorError（引擎失败语义）。"""
    html = (FIXTURES / "yandex.html").read_text(encoding="utf-8")
    with pytest.raises(CollectorError):
        ENGINE_FUNCS["yandex"].parse_serp(html)


def test_zero_result_pages_return_empty():
    """TC-M2-10：空结果页两引擎均返回空列表不抛（换引擎判定归编排层）。"""
    empty = "<html><body><div>没有找到结果</div></body></html>"
    for name in ENGINE_FUNCS:
        assert ENGINE_FUNCS[name].parse_serp(empty) == []
