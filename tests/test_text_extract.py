"""text_extract 通用正文抽取测试（M2-T1；TC-M2-01~04）。

快照驱动：policy_detail.html 为云上抓的真实商务部文章页（含 script/style 噪音）。
时间链四级（台账裁定：政府站实测用 meta name=PubDate）：article:published_time
→ og:updated_time → PubDate → None；naive 值按 UTC 语义转 aware（对齐 parse_time 口径）。
"""
from datetime import UTC, datetime
from pathlib import Path

from apps.collector.text_extract import Extracted, extract_text

FIXTURES = Path(__file__).parent / "fixtures" / "search"


def test_fixture_policy_detail_extracts_body():
    """TC-M2-01：真实政策文章快照 → 非空长文本，且不含 script 内容噪音。"""
    html = (FIXTURES / "policy_detail.html").read_text(encoding="utf-8")
    out = extract_text(html)
    assert isinstance(out, Extracted)
    assert len(out.text) > 300
    assert "帝力" in out.text          # 正文关键词（中国—东帝汀经贸联委会新闻）
    assert "matomo" not in out.text    # 统计脚本内容不得混入
    assert "_paq" not in out.text


def test_published_time_four_level_chain():
    """TC-M2-02：发布时间逐级取值，前者优先；皆无 → None；naive → UTC aware。"""
    body = "<html><head>%s</head><body><p>正文内容。</p></body></html>"
    art = '<meta property="article:published_time" content="2026-01-01T08:00:00+08:00">'
    og = '<meta property="og:updated_time" content="2026-02-01T00:00:00Z">'
    pub = '<meta name="PubDate" content="2026-10-22 09:34">'

    assert extract_text(body % art).published_at == datetime(
        2026, 1, 1, 0, 0, tzinfo=UTC)              # 带偏移 → 换算 UTC
    assert extract_text(body % og).published_at == datetime(
        2026, 2, 1, tzinfo=UTC)                    # Z 后缀 → UTC
    assert extract_text(body % (art + og)).published_at == datetime(
        2026, 1, 1, 0, 0, tzinfo=UTC)              # article 优先于 og
    assert extract_text(body % pub).published_at == datetime(
        2026, 10, 22, 9, 34, tzinfo=UTC)           # PubDate 兜底，naive 按 UTC
    assert extract_text(body % "").published_at is None


def test_fixture_pubdate_picked_up():
    """TC-M2-01 伴生：快照页发布时间取到 PubDate（2026-10-22 09:34，UTC aware）。"""
    html = (FIXTURES / "policy_detail.html").read_text(encoding="utf-8")
    assert extract_text(html).published_at == datetime(2026, 10, 22, 9, 34, tzinfo=UTC)


def test_strips_noise_blocks():
    """TC-M2-03：script/style/aside/nav/iframe 内容不进正文。"""
    html = (
        "<html><body>"
        "<nav>导航栏目关于我们联系方式</nav>"
        "<aside>推荐阅读热榜</aside>"
        "<script>var evil = '脚本内容';</script>"
        "<style>.a { color: red; }</style>"
        "<main><p>这是正文第一段。</p><p>这是正文第二段。</p></main>"
        "</body></html>")
    out = extract_text(html)
    assert "正文第一段" in out.text and "正文第二段" in out.text
    for noise in ("导航栏目", "推荐阅读", "脚本内容", "color"):
        assert noise not in out.text


def test_empty_body_no_raise():
    """TC-M2-04：占位/WAF 最小构造（正文区无有效文本）→ 空串 + None，不抛。"""
    html = ("<html><head><title>校验中</title></head>"
            "<body><script>challenge()</script></body></html>")
    out = extract_text(html)
    assert out.text == ""
    assert out.published_at is None
