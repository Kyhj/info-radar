"""RSS 采集器（M0 最小版；etag 增量与限速 M1-T2 补齐）。"""
import calendar
import logging
from datetime import UTC, datetime

import feedparser
import httpx

from .base import BaseCollector, CollectorError, RawItem, build_client, register

logger = logging.getLogger(__name__)


@register
class RssCollector(BaseCollector):
    type = "rss"

    def fetch(self, source, client: httpx.Client | None = None) -> list[RawItem]:
        client = client or build_client()
        try:
            resp = client.get(source.url)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise CollectorError(f"RSS 拉取失败：{getattr(source, 'name', source.url)}") from e

        feed = feedparser.parse(resp.content)
        # 防坑 #14 扩展：HTML 垃圾（如源站反爬回退页）feedparser 给 bozo=False/entries=0/
        # version=''——version 为空且无条目说明根本不是 feed，按失败抛，不静默冒充成功
        if not feed.entries and (feed.bozo or not feed.version):
            raise CollectorError(
                f"RSS 解析失败（非 feed 或无有效条目）：{getattr(source, 'name', source.url)}，"
                f"bozo={feed.bozo} version={feed.version!r} {getattr(feed, 'bozo_exception', '')}")
        if feed.bozo:
            logger.warning("RSS 解析带告警但继续：%s，%s", source.name, feed.bozo_exception)

        items = []
        for entry in feed.entries:
            url = entry.get("link") or ""
            title = entry.get("title") or ""
            if not url or not title:
                logger.warning("RSS entry 缺 title/url，跳过：%s", source.name)
                continue
            published = None
            if tm := entry.get("published_parsed"):
                # struct_time 按 UTC 语义转 aware datetime（防坑 #2）
                published = datetime.fromtimestamp(calendar.timegm(tm), tz=UTC)
            items.append(RawItem(
                url=url, title=title, published_at=published,
                raw_content=entry.get("summary") or ""))
        return items
