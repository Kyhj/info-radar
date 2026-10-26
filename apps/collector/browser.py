"""playwright 网页采集器（v1.1 P2-T2）：headless 渲染列表/详情，复用 parse.py。

命名不叫 playwright.py——遮蔽第三方包（细化 §6 坑 1）。无 etag/304 协商（设计
口径：重复条目靠判重消化，看板「去重合并」上涨属正常——细化 §1.5/坑 9）。
"""
import logging

from .base import (
    BaseCollector,
    CollectorError,
    FetchResult,
    enforce_rate_limit,
    host_of,
    register,
)
from .drivers import PlaywrightFetcher
from .page_rules import get_rule_for
from .parse import parse_detail, parse_list
from .robots import robots_check_enabled, robots_disallows

logger = logging.getLogger(__name__)


@register
class PlaywrightCollector(BaseCollector):
    type = "playwright"

    def fetch(self, source, client=None, sleeper=None) -> FetchResult:
        rule = get_rule_for(source)
        name = getattr(source, "name", source.url)
        fetcher = None
        try:
            # 构造也在 try 内：config.headers 手误成非 dict 时同样进转译/退避体系
            headers = (getattr(source, "config", None) or {}).get("headers")
            fetcher = PlaywrightFetcher(headers=headers)
            fetcher.open()
            if robots_check_enabled(source) and robots_disallows(
                    source.url, sleeper=sleeper):
                raise CollectorError(
                    f"robots.txt 禁止采集：{name}（确认获授权后可在 config 设 "
                    "respect_robots: false）")
            enforce_rate_limit(host_of(source.url), sleeper=sleeper)
            items = parse_list(
                fetcher.html(source.url, wait_selector=rule.list.item),
                rule.list, source.url)
            if not items:
                raise CollectorError(
                    f"网页采集失败：{name}（列表解析 0 条：渲染失败或选择器失效）")
            if rule.detail is not None:
                self._enrich_details(source, rule, fetcher, sleeper, items)
            return FetchResult(items=items)
        except CollectorError:
            raise
        except Exception as e:  # playwright 内部异常统一转译，runner 才能记账退避
            # FetchLog 只落 str(e)——原因必须进消息，否则生产排查只能靠猜
            raise CollectorError(f"playwright 采集失败：{name}（{e}）") from e
        finally:
            if fetcher is not None:
                fetcher.close()

    def _enrich_details(self, source, rule, fetcher, sleeper, items) -> None:
        """逐条渲染详情页替换 raw_content；单条失败不拖垮整轮（细化坑 8），兜底导语。"""
        for item in items:
            if robots_check_enabled(source) and robots_disallows(
                    item.url, sleeper=sleeper):
                logger.warning("详情页被 robots.txt 禁止，用列表导语兜底：%s", item.url)
                continue
            enforce_rate_limit(host_of(item.url), sleeper=sleeper)
            try:
                text = parse_detail(
                    fetcher.html(item.url, wait_selector=rule.detail.content),
                    rule.detail)
            except Exception as e:  # noqa: BLE001 单条渲染/解析失败都只丢这一条的正文
                logger.warning("详情页抓取失败，用列表导语兜底：%s（%s）", item.url, e)
                continue
            if text:
                item.raw_content = text
            else:
                logger.warning("详情页正文为空（选择器漂移？），用列表导语兜底：%s", item.url)
