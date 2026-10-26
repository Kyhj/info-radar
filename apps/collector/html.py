"""html 网页采集器（v1.1 P1-T5）：httpx 拉列表/详情 + 规则解析，静态站用。

与 playwright 采集器共用 parse.py（B8：同一规则同一快照产出等价条目）。
etag/304 协商同 RSS 模式；解析 0 条或 403/429 统一 WAF 提示文案（不自动降级，
人工把 type 换 playwright 复测——版本计划共识 #8）；单条详情失败兜底列表导语。
"""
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
from .page_rules import get_rule_for
from .parse import parse_detail, parse_list
from .robots import robots_check_enabled, robots_disallows

logger = logging.getLogger(__name__)

WAF_HINT = "若浏览器打开该页正常，疑似需 playwright 类型（type 换 playwright 并复测）"


@register
class HtmlCollector(BaseCollector):
    type = "html"

    def fetch(self, source, client: httpx.Client | None = None,
              sleeper=None) -> FetchResult:
        rule = get_rule_for(source)
        name = getattr(source, "name", source.url)
        own_client = client is None
        client = client or build_client()
        try:
            if robots_check_enabled(source) and robots_disallows(
                    source.url, client=client, sleeper=sleeper):
                raise CollectorError(
                    f"robots.txt 禁止采集：{name}（确认获授权后可在 config 设 "
                    "respect_robots: false）")
            enforce_rate_limit(host_of(source.url), sleeper=sleeper)
            headers = {}
            if etag := getattr(source, "etag", ""):
                headers["If-None-Match"] = etag
            if last_modified := getattr(source, "last_modified", ""):
                headers["If-Modified-Since"] = last_modified
            try:
                resp = client.get(source.url, headers=headers)
            except httpx.HTTPError as e:
                raise CollectorError(f"网页列表拉取失败：{name}") from e
            if resp.status_code in (403, 429):
                raise CollectorError(
                    f"网页采集失败：{name}（HTTP {resp.status_code}）。{WAF_HINT}")
            if resp.status_code == 304:  # 先于 raise_for_status：httpx 对 3xx 也抛
                return FetchResult(not_modified=True)
            try:
                resp.raise_for_status()
            except httpx.HTTPError as e:
                raise CollectorError(f"网页列表拉取失败：{name}") from e

            items = parse_list(resp.text, rule.list, str(resp.url))
            if not items:  # WAF 页与选择器失效同 symptom（细化 §6 坑 7），两因并列提示
                raise CollectorError(
                    f"网页采集失败：{name}（列表解析 0 条：选择器失效或需渲染）。{WAF_HINT}")

            if rule.detail is not None:
                self._enrich_details(source, rule, client, sleeper, items)
            return FetchResult(
                items=items,
                etag=resp.headers.get("etag", "") or "",
                last_modified=resp.headers.get("last-modified", "") or "")
        except CollectorError:
            raise
        except Exception as e:
            # selectolax 对坏语法选择器抛 SelectolaxError——不转译会穿透 fetch，被
            # scheduler 兜底日志吃掉：无 FetchLog/退避/禁用，源静默重试（评审 I-1）
            raise CollectorError(f"网页采集失败：{name}（{e}）") from e
        finally:
            if own_client:
                client.close()

    def _enrich_details(self, source, rule, client, sleeper, items) -> None:
        """逐条抓详情页替换 raw_content；单条失败（网络或解析）不拖垮整轮，兜底列表导语。"""
        for item in items:
            if robots_check_enabled(source) and robots_disallows(
                    item.url, client=client, sleeper=sleeper):
                logger.warning("详情页被 robots.txt 禁止，用列表导语兜底：%s", item.url)
                continue
            enforce_rate_limit(host_of(item.url), sleeper=sleeper)
            try:
                resp = client.get(item.url)
                resp.raise_for_status()
                text = parse_detail(resp.text, rule.detail)
            except Exception as e:  # noqa: BLE001 单条任何失败都只丢这一条的正文
                logger.warning("详情页失败，用列表导语兜底：%s（%s）", item.url, e)
                continue
            if text:
                item.raw_content = text
            else:
                logger.warning("详情页正文为空（选择器漂移？），用列表导语兜底：%s", item.url)
