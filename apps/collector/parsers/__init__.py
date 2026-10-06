"""API 解析器（M1-T3，细化 §5.4）：parser 名 → 解析函数（bytes → list[RawItem]）。

新增 parser = 加一个函数 + @register 一行 + sources.yaml 标 parser 名，采集器零改动。
"""
import json
import logging
from datetime import datetime

import feedparser

from apps.collector.base import CollectorError, RawItem
from apps.collector.rss import parse_feed

logger = logging.getLogger(__name__)

PARSERS = {}

HN_ITEM_URL = "https://news.ycombinator.com/item?id={}"
HF_PAPER_URL = "https://huggingface.co/papers/{}"


def register(fn):
    PARSERS[fn.__name__] = fn
    return fn


def get_parser(name: str):
    try:
        return PARSERS[name]
    except KeyError:
        raise CollectorError(f"未知 API 解析器：{name}") from None


def _parse_iso(value) -> datetime | None:
    """ISO8601（Z 结尾）→ aware datetime；缺失/坏值回退 None。"""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("API 时间解析失败：%r", value)
        return None


@register
def hn_algolia(content: bytes, source_name: str = "") -> list[RawItem]:
    """HN Algolia search_by_date：空 title 过滤；无 url 用 HN 讨论页（细化 §5.4）。"""
    try:
        hits = json.loads(content).get("hits", [])
    except (json.JSONDecodeError, AttributeError) as e:
        raise CollectorError(f"HN 响应解析失败：{source_name}") from e
    items = []
    for hit in hits:
        title = (hit.get("title") or "").strip()
        if not title:
            continue
        url = hit.get("url") or HN_ITEM_URL.format(hit.get("objectID", ""))
        items.append(RawItem(
            url=url, title=title, published_at=_parse_iso(hit.get("created_at")),
            raw_content=hit.get("story_text") or ""))
    return items


@register
def arxiv_atom(content: bytes, source_name: str = "") -> list[RawItem]:
    """arXiv API 返回 Atom XML——feedparser 直接可解，走 RSS 解析路径（细化 §5.4）。"""
    return parse_feed(feedparser.parse(content), source_name or "arXiv")


@register
def hf_papers(content: bytes, source_name: str = "") -> list[RawItem]:
    """HF Daily Papers：[{paper:{id,title,publishedAt,summary}}]，url 拼站内页。"""
    try:
        rows = json.loads(content)
    except json.JSONDecodeError as e:
        raise CollectorError(f"HF Daily Papers 响应解析失败：{source_name}") from e
    items = []
    for row in rows:
        paper = row.get("paper", {})
        title = (paper.get("title") or "").strip()
        pid = paper.get("id") or ""
        if not title or not pid:
            continue
        items.append(RawItem(
            url=HF_PAPER_URL.format(pid), title=title,
            published_at=_parse_iso(paper.get("publishedAt")),
            raw_content=paper.get("summary") or ""))
    return items
