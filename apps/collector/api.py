"""API 采集器（M1-T3）：按 source.parser 分派解析函数，FetchResult 契约同 RSS（无增量协商）。"""
import logging

import httpx

from .base import (
    BaseCollector,
    CollectorError,
    FetchResult,
    build_client,
    enforce_rate_limit,
    host_of,
    register,
)
from .parsers import get_parser

logger = logging.getLogger(__name__)


@register
class ApiCollector(BaseCollector):
    type = "api"

    def fetch(self, source, client: httpx.Client | None = None,
              sleeper=None) -> FetchResult:
        own_client = client is None
        client = client or build_client()
        try:
            # arXiv 等 API 同样限速（§5.9）
            enforce_rate_limit(host_of(source.url), sleeper=sleeper)
            try:
                resp = client.get(source.url)
                resp.raise_for_status()
            except httpx.HTTPError as e:
                raise CollectorError(f"API 拉取失败：{source.name}") from e
            try:
                items = get_parser(source.parser)(resp.content, source.name)
            except CollectorError:
                raise
            except Exception as e:
                raise CollectorError(f"API 解析失败：{source.name}") from e
            return FetchResult(items=items)
        finally:
            if own_client:
                client.close()
