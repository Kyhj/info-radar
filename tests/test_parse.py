"""解析纯函数测试（v1.1 P1-T4；TC-P1-10~17）。

fixtures 是 P1-T1 固化的 36kr 真实快照（kr36_list/kr36_detail.html）与真实 WAF 挑战页
（bad_waf_36kr.html）；坏例最小构造。parse 不碰网络不碰 DB，表驱动。
"""
import logging
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from apps.collector.page_rules import PageRule

TZ8 = timezone(timedelta(hours=8))

FIXTURES = Path(__file__).parent / "fixtures" / "pages"

KR36_RULE = {
    "list": {
        "item": ".kr-flow-article-item",
        "fields": {
            "title": ".article-item-title",
            "link": ".article-item-title@href",
            "excerpt": ".article-item-description",
        },
    },
    "detail": {"content": ".articleDetailContent", "drop": [".editor-note"]},
}

BASE_URL = "https://36kr.com/information/web_news/"


def _rule(**overrides) -> PageRule:
    import copy

    data = copy.deepcopy(KR36_RULE)
    data.update(overrides)
    return PageRule.model_validate(data)


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# ==================== parse_list ====================

def test_snapshot_list_parses_all_good_items():
    """TC-P1-10：真实快照 + 规则 → 29 条 RawItem（快照固化时 30 条目含 1 坏），
    title/link/excerpt 齐备、link 绝对 URL、相对时间无 time_format → published_at 全 None。"""
    from apps.collector.parse import parse_list

    items = parse_list(_fixture("kr36_list.html"), _rule().list, BASE_URL)
    assert len(items) == 29
    first = items[0]
    assert first.title == "许愿式编程发布，谁说梁文锋不宠“小白”？"
    assert first.url == "https://36kr.com/p/4030781004502915"
    assert first.raw_content  # excerpt 兜底进了 raw_content
    assert all(i.url.startswith("https://36kr.com/p/") for i in items)
    assert all(i.published_at is None for i in items)


@pytest.mark.parametrize(
    "href, expected",
    [
        ("/p/123", "https://36kr.com/p/123"),
        ("//36kr.com/p/123", "https://36kr.com/p/123"),
        ("https://36kr.com/p/123", "https://36kr.com/p/123"),
    ],
)
def test_relative_links_joined_absolute(href, expected):
    """TC-P1-11：相对/协议相对链接经 urljoin → 绝对 URL。"""
    from apps.collector.parse import parse_list

    html = f'<html><div class="it"><a class="t" href="{href}">标题</a></div></html>'
    rule = _rule(**{"list": {
        "item": ".it", "fields": {"title": ".t", "link": ".t@href"}}})
    items = parse_list(html, rule.list, BASE_URL)
    assert [i.url for i in items] == [expected]


def test_missing_title_or_link_skipped_with_count(caplog):
    """TC-P1-12：缺 title/link 的条目不产出，按 RSS 口径 warning 跳过计数。"""
    from apps.collector.parse import parse_list

    html = (
        '<html>'
        '<div class="it"><a class="t" href="/p/1">有标题</a></div>'
        '<div class="it"><a class="t" href="/p/2"></a></div>'  # title 空
        '<div class="it"><a class="t">只有文字没有链接</a></div>'  # link 缺
        '</html>')
    rule = _rule(**{"list": {
        "item": ".it", "fields": {"title": ".t", "link": ".t@href"}}})
    with caplog.at_level(logging.WARNING):
        items = parse_list(html, rule.list, BASE_URL)
    assert [i.url for i in items] == ["https://36kr.com/p/1"]
    assert any("跳过 2 条" in r.message for r in caplog.records)


@pytest.mark.parametrize(
    "text, fmt, expected",
    [
        ("2026年10月18日 10:55", "%Y年%m月%d日 %H:%M",
         datetime(2026, 10, 18, 10, 55, tzinfo=UTC)),
        ("2026-10-18T10:55:00+08:00", "",
         datetime(2026, 10, 18, 10, 55, tzinfo=TZ8)),
        ("2026-10-18 10:55:00 +0800", "%Y-%m-%d %H:%M:%S %z",
         datetime(2026, 10, 18, 10, 55, tzinfo=TZ8)),  # %z 真实偏移保留，不得覆盖成 UTC
        ("8分钟前", "%Y年%m月%d日 %H:%M", None),  # 格式不符不抛，链尾 None
    ],
)
def test_time_parse_formats(text, fmt, expected):
    """TC-P1-13：time_format 命中 → aware datetime；不符 → None（不抛）。"""
    from apps.collector.parse import parse_time

    assert parse_time(text, fmt) == expected


def test_time_iso_without_format():
    """TC-P1-17：未配 time_format，ISO 文本 → aware datetime；非 ISO → None。"""
    from apps.collector.parse import parse_time

    got = parse_time("2026-10-18T10:55:00+08:00", "")
    assert got is not None and got.tzinfo is not None
    assert parse_time("8分钟前", "") is None


def test_waf_page_and_empty_list_return_empty():
    """TC-P1-16：空 HTML / 真实 WAF 挑战页 → 空列表不抛（抛错语义归采集器层）。"""
    from apps.collector.parse import parse_list

    assert parse_list("", _rule().list, BASE_URL) == []
    assert parse_list(_fixture("bad_waf_36kr.html"), _rule().list, BASE_URL) == []


# ==================== parse_detail ====================

def test_detail_extracts_body_and_drops_note():
    """TC-P1-14：真实详情快照 → 正文含正文标记、不含被 drop 的版权声明。"""
    from apps.collector.parse import parse_detail

    text = parse_detail(_fixture("kr36_detail.html"), _rule().detail)
    assert "梁文锋" in text
    assert "本文来自微信公众号" not in text  # .editor-note 已剔


def test_detail_text_normalized_keeps_full_length():
    """TC-P1-15：连续空白/换行折叠单空格；函数返回全文（4000 截断归 ingest，TC-M0-30）。"""
    from apps.collector.page_rules import DetailRule
    from apps.collector.parse import parse_detail

    text = parse_detail(_fixture("kr36_detail.html"), DetailRule.model_validate(
        {"content": ".articleDetailContent"}))
    assert len(text) > 4000  # 快照正文 4471 字，未被截断
    assert "\n" not in text and "  " not in text

    mini = parse_detail(
        "<html><div class='c'>a\n\n b&nbsp; c</div></html>",
        DetailRule.model_validate({"content": ".c"}))
    assert mini == "a b c"


# ==================== v2.1 policy pages 规则（M3-T1；借 TC-P1-10/14 快照模式） ====================
# 规则来自仓库 config/sections/policy/pages/（非测试内嵌，同 test_smoke_pages 口径）；
# 快照来源：mofcom_xwfb 云上抓（细化 §5 修正，见台账 M3 pre-flight）、
# cifnews_list / policy_detail 为 M2-T0 固化。

SEARCH_PAGES = Path(__file__).parent / "fixtures" / "search" / "pages"


def _policy_rule(key: str) -> "PageRule":
    from apps.collector.core.loader import load_page_rule

    return PageRule.model_validate(load_page_rule("policy", key))


def test_mofcom_xwfb_list_snapshot():
    """商务部新闻发布列表快照 + 仓库规则 → 42 条（30 art 详情 + 6 例行发布会专题 +
    6 国新办直播，云上 2026-10-23 固化）；链接绝对化，span 方括号日期可解
    （无 span 的专题条目 None 落抓取时刻，属预期）。"""
    from apps.collector.parse import parse_list

    rule = _policy_rule("mofcom")
    items = parse_list(
        (SEARCH_PAGES / "mofcom_xwfb.html").read_text(encoding="utf-8"),
        rule.list, "https://www.mofcom.gov.cn/xwfb/")
    assert len(items) == 42
    assert sum("/art_" in i.url for i in items) == 30
    assert all(i.title for i in items)
    assert all(i.url.startswith(("https://", "http://")) for i in items)
    dated = [i for i in items if i.published_at is not None]
    assert len(dated) == 36  # 30 art + 6 scio 带 [YYYY-MM-DD]；6 专题无 span
    assert dated[0].published_at.year == 2026 and dated[0].published_at.month == 10


def test_mofcom_detail_snapshot():
    """商务部详情快照（policy_detail.html）→ .art-con 正文完整，段落文本非空。"""
    from apps.collector.parse import parse_detail

    rule = _policy_rule("mofcom")
    assert rule.detail is not None
    text = parse_detail(
        (Path(__file__).parent / "fixtures" / "search" / "policy_detail.html")
        .read_text(encoding="utf-8"), rule.detail)
    assert "东帝汶" in text and len(text) > 100


def test_cifnews_home_list_snapshot():
    """雨果跨境首页快照 + 仓库规则 → 20 条真实文章卡（150 卡位中约 20 张水合），
    标题取 data-fetch-title、链接 article 形态、desc 兜底可用；
    130 张空壳卡缺 href 被 parse_list 跳过（warning 属预期）。"""
    from apps.collector.parse import parse_list

    rule = _policy_rule("cifnews")
    items = parse_list(
        (SEARCH_PAGES / "cifnews_list.html").read_text(encoding="utf-8"),
        rule.list, "https://www.cifnews.com/")
    assert len(items) == 20
    assert all(i.title for i in items)
    assert all(i.url.startswith("https://www.cifnews.com/article/") for i in items)
    assert any(i.raw_content for i in items)  # desc 兜底可用
