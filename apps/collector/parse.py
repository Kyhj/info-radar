"""网页列表/详情解析纯函数（v1.1 P1-T4）：规则驱动，不碰网络不碰 DB（TDD 主战场）。

选择器语法（pages/<key>.yaml 注释模板同款）："selector" 取 text，
"selector@attr" 尾部取属性（只支持尾部一个 @，selector 部分不得含 @）。
"""
import logging
import re
from datetime import UTC, datetime
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from .base import RawItem
from .page_rules import DetailRule, ListRule

logger = logging.getLogger(__name__)


def _extract(node, spec: str) -> str:
    """按规则语法从条目节点取值；选择器无命中或值为空返回空串。"""
    if not spec:
        return ""
    sel, _, attr = spec.rpartition("@")
    if not sel:  # 无 @：rpartition 返回 ("", "", 原串)，此时原串是选择器
        found = node.css_first(attr)
        return found.text(separator="", strip=True) if found else ""
    found = node.css_first(sel)
    if found is None:
        return ""
    return (found.attributes.get(attr) or "").strip()


def parse_time(text: str, time_format: str) -> datetime | None:
    """时间三级兜底：time_format → ISO → None；naive 值按 UTC 语义转 aware（对齐 RSS 口径）。"""
    text = (text or "").strip()
    if not text:
        return None
    if time_format:
        try:
            parsed = datetime.strptime(text, time_format)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_list(html: str, list_rule: ListRule, base_url: str) -> list[RawItem]:
    """列表页 HTML → RawItem 列表。0 条返回空列表不抛（抛错语义归采集器层）。

    缺 title/link 的条目跳过并计数（warning，对齐 RSS 采集器口径）；
    link 经 urljoin 归一为绝对 URL；excerpt 进 raw_content 作详情失败兜底。
    """
    items, skipped = [], 0
    for node in LexborHTMLParser(html).css(list_rule.item):
        title = _extract(node, list_rule.fields.title)
        link = _extract(node, list_rule.fields.link)
        if not title or not link:
            skipped += 1
            continue
        published = parse_time(
            _extract(node, list_rule.fields.published_at), list_rule.time_format)
        items.append(RawItem(
            url=urljoin(base_url, link),
            title=title,
            published_at=published,
            raw_content=_extract(node, list_rule.fields.excerpt)))
    if skipped:
        logger.warning("列表解析：跳过 %d 条缺 title/link 的条目", skipped)
    return items


def parse_detail(html: str, detail_rule: DetailRule) -> str:
    """详情页 HTML → 正文文本：drop 先剔再取，连续空白折叠单空格，返回全文（截断归 ingest）。"""
    tree = LexborHTMLParser(html)
    for sel in detail_rule.drop:
        for node in tree.css(sel):
            node.decompose()
    node = tree.css_first(detail_rule.content)
    if node is None:
        return ""
    return re.sub(r"\s+", " ", node.text(separator="", strip=True)).strip()
