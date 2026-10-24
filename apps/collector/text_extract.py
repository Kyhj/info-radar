"""通用正文抽取纯函数（M2-T1）：任意 HTML → 正文文本 + meta 发布时间。

与搜索采集解耦的通用层：任何通道想用通用抽取都能 import（细化 §1.2）。
时间链四级（台账裁定，政府站实测形态）：article:published_time → og:updated_time
→ meta name=PubDate → None；naive 值按 UTC 语义转 aware（对齐 parse.py 口径）。
"""
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from selectolax.lexbor import LexborHTMLParser

# 噪音块先剔再取正文（细化 §M2-T1：script/style/nav/aside 等）
STRIP_SELECTORS = (
    "script", "style", "noscript", "template", "iframe",
    "nav", "aside", "header", "footer",
)
# 正文优先容器：语义化标签优先，退化到 body/html
PRIORITY_CONTAINERS = ("article", "main", '[role="main"]', "body", "html")
TIME_METAS = (
    'meta[property="article:published_time"]',
    'meta[property="og:updated_time"]',
    'meta[name="PubDate"]',
)


@dataclass
class Extracted:
    """抽取产物：text 为空串表示页面无有效正文（兜底 snippet 归编排层）。"""

    text: str
    published_at: datetime | None


def _parse_dt(raw: str) -> datetime | None:
    """ISO/常见 meta 时间 → aware；naive 按 UTC；解析失败返回 None。"""
    raw = raw.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _meta_published(tree) -> datetime | None:
    for sel in TIME_METAS:
        node = tree.css_first(sel)
        raw = (node.attributes.get("content") or "").strip() if node else ""
        if raw and (dt := _parse_dt(raw)) is not None:
            return dt
    return None


def extract_text(html: str) -> Extracted:
    """HTML → 正文文本 + 发布时间；无正文返回空串不抛（细化 §M2-T1 纯函数契约）。"""
    tree = LexborHTMLParser(html)
    for sel in STRIP_SELECTORS:
        for node in tree.css(sel):
            node.decompose()
    published = _meta_published(tree)
    node = next((n for sel in PRIORITY_CONTAINERS if (n := tree.css_first(sel))), None)
    if node is None:
        return Extracted(text="", published_at=published)
    text = re.sub(r"\s+", " ", node.text(deep=True, separator=" ", strip=True)).strip()
    return Extracted(text=text, published_at=published)
