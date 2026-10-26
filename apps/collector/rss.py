"""RSS 采集器（M1-T2 产品级）：etag/304 增量协商、每源限速、解析健壮性。

采集器不碰 DB（铁律 #1）：304 信号与响应头经 FetchResult 带回，落账归 runner。
"""
import calendar
import logging
from datetime import UTC, datetime

import feedparser
import httpx

from .base import (
    BaseCollector,
    CollectorError,
    FetchResult,
    RawItem,
    build_client,
    enforce_rate_limit,
    host_of,
    register,
)

logger = logging.getLogger(__name__)


def parse_feed(feed, source_name: str) -> list[RawItem]:
    """feedparser 解析结果 → RawItem 列表；RSS 与 arXiv Atom 共用（M1-T3）。

    bozo 校验 + 缺 title/url 跳过计数（细化 §5.3 解析健壮性）。
    """
    # 防坑 #14 扩展：HTML 垃圾（如源站反爬回退页）feedparser 给 bozo=False/entries=0/
    # version=''——version 为空且无条目说明根本不是 feed，按失败抛，不静默冒充成功
    if not feed.entries and (feed.bozo or not feed.version):
        bozo_exc = getattr(feed, "bozo_exception", "")
        raise CollectorError(
            f"RSS 解析失败（非 feed 或无有效条目）：{source_name}，"
            f"bozo={feed.bozo} version={feed.version!r} {bozo_exc}")
    if feed.bozo:
        logger.warning("RSS 解析带告警但继续：%s，%s", source_name, feed.bozo_exception)

    items, skipped = [], 0
    for entry in feed.entries:
        url = entry.get("link") or ""
        title = entry.get("title") or ""
        if not url or not title:
            skipped += 1
            continue
        published = None
        if tm := entry.get("published_parsed"):
            # struct_time 按 UTC 语义转 aware datetime（防坑 #2）
            published = datetime.fromtimestamp(calendar.timegm(tm), tz=UTC)
        items.append(RawItem(
            url=url, title=title, published_at=published,
            raw_content=entry.get("summary") or ""))
    if skipped:
        logger.warning("RSS %s：跳过 %d 条缺 title/url 的 entry", source_name, skipped)
    return items


@register
class RssCollector(BaseCollector):
    type = "rss"

    def fetch(self, source, client: httpx.Client | None = None,
              sleeper=None) -> FetchResult:
        own_client = client is None
        client = client or build_client()
        try:
            enforce_rate_limit(host_of(source.url), sleeper=sleeper)
            headers = {}
            if etag := getattr(source, "etag", ""):
                headers["If-None-Match"] = etag
            if last_modified := getattr(source, "last_modified", ""):
                headers["If-Modified-Since"] = last_modified
            try:
                resp = client.get(source.url, headers=headers)
            except httpx.HTTPError as e:
                raise CollectorError(
                    f"RSS 拉取失败：{getattr(source, 'name', source.url)}") from e
            if resp.status_code == 304:  # 先于 raise_for_status：httpx 对 3xx 也抛
                return FetchResult(not_modified=True)
            try:
                resp.raise_for_status()
            except httpx.HTTPError as e:
                raise CollectorError(
                    f"RSS 拉取失败：{getattr(source, 'name', source.url)}") from e

            items = parse_feed(feedparser.parse(resp.content),
                               getattr(source, "name", source.url))
            return FetchResult(
                items=items,
                etag=resp.headers.get("etag", "") or "",
                last_modified=resp.headers.get("last-modified", "") or "")
        finally:
            if own_client:
                client.close()
