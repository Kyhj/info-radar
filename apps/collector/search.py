"""search 搜索采集器（M2-T3）：SERP → 过滤 → in-run 去重 → 逐条详情抽取 → RawItem。

编排口径（细化 §1.4，逐条定案）：引擎顺延只在请求失败/解析 0 条/captcha 触发、
过滤后 0 条不换引擎；query 级失败 warning 继续；全部 query 全引擎失败才
CollectorError（防引擎抖动放大成整源退避）。限速复用 enforce_rate_limit 两类 key
（SERP 用 engine:<name>、详情用结果 hostname）。GBK 检测在编排层（坑 5），
meta 发布时间三级在 text_extract（通用层）。
"""
import logging
import urllib.parse

import httpx

from .base import (
    BaseCollector,
    CollectorError,
    FetchResult,
    RawItem,
    build_client,
    enforce_rate_limit,
    register,
)
from .engines import ENGINE_FUNCS
from .text_extract import extract_text

logger = logging.getLogger(__name__)

# 指向引擎自身域名的结果（更多结果/垂直页）直接跳过（细化 §1.4 口径 5）
ENGINE_DOMAIN_MARKS = ("bing.com", "yandex.")


def _keep_by_title(result, terms: list[str], min_relevance: float) -> bool:
    """标题相关过滤：命中查询词数/词数 ≥ 阈值（逐词 casefold contains，不分词）。"""
    if not terms:
        return True
    title = result.title.casefold()
    hits = sum(1 for t in terms if t.casefold() in title)
    return hits / len(terms) >= min_relevance


def _decode_body(resp: httpx.Response) -> str:
    """GBK 兜底（坑 5）：utf-8 缺省解出 U+FFFD 时用 gbk 重解一次。"""
    text = resp.text
    if "�" in text:
        text = resp.content.decode("gbk", "ignore")
    return text


@register
class SearchCollector(BaseCollector):
    type = "search"

    def fetch(self, source, client: httpx.Client | None = None,
              sleeper=None) -> FetchResult:
        cfg = source.config
        engines = cfg.get("engines", [])
        queries = cfg.get("queries", [])
        site = " OR ".join(cfg.get("site_limits", []))
        recency_days = cfg.get("recency_days")
        max_results = cfg.get("max_results_per_query", 10)
        min_rel = cfg.get("filter", {}).get("min_title_relevance", 0.5)

        own_client = client is None
        client = client or build_client()
        items: list[RawItem] = []
        seen: set[str] = set()
        any_ok = False
        try:
            for terms in queries:
                query = " ".join(terms) + (f" {site}" if site else "")
                for name in engines:
                    funcs = ENGINE_FUNCS.get(name)
                    if funcs is None:
                        logger.warning("engine 未实现，顺延：%s", name)
                        continue
                    try:
                        enforce_rate_limit(f"engine:{name}", sleeper=sleeper)
                        resp = client.get(funcs.build_url(
                            query, recency_days=recency_days, max_results=max_results))
                        resp.raise_for_status()
                        results = funcs.parse_serp(resp.text)
                    except (httpx.HTTPError, CollectorError) as e:
                        logger.warning("引擎失败换下一个：%s（%s）", name, e)
                        continue
                    if not results:
                        # 200 但非 SERP 形态（挑战/consent/改版）与真无结果不可分，按
                        # 契约当坏页顺延；bing 多词查询实际不会真空，代价可忽略
                        logger.warning("SERP 解析 0 条（疑似坏页），顺延下一引擎：%s", name)
                        continue
                    any_ok = True
                    results = [r for r in results
                               if r.url not in seen and self._is_target(r.url)]
                    results = [r for r in results
                               if _keep_by_title(r, terms, min_rel)]
                    for r in results[:max_results]:
                        seen.add(r.url)
                        items.append(self._fetch_detail(r, client, sleeper))
                    break  # 本 query 引擎已成功，不再试下一引擎
                else:
                    logger.warning("query 全引擎失败，跳过：%s", query)
            if queries and not any_ok:
                raise CollectorError("全部查询所有引擎失败（源级失败进退避）")
            return FetchResult(items=items, not_modified=False, etag="", last_modified="")
        finally:
            if own_client:
                client.close()

    @staticmethod
    def _is_target(url: str) -> bool:
        """非引擎自身域的 http(s) 直链才是有效目标。"""
        if not url.startswith(("http://", "https://")):
            return False
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        return bool(host) and not any(m in host for m in ENGINE_DOMAIN_MARKS)

    @staticmethod
    def _fetch_detail(r, client: httpx.Client, sleeper) -> RawItem:
        """抓详情 + 通用抽取；单条失败兜底 SERP snippet（B9）。"""
        try:
            host = urllib.parse.urlparse(r.url).hostname or ""
            enforce_rate_limit(host, sleeper=sleeper)
            resp = client.get(r.url)
            resp.raise_for_status()
            extracted = extract_text(_decode_body(resp))
            return RawItem(
                url=r.url, title=r.title,
                published_at=extracted.published_at,
                raw_content=extracted.text or r.snippet)
        except Exception as e:  # noqa: BLE001 单条任何失败只丢这一条的正文
            logger.warning("详情页失败，用 snippet 兜底：%s（%s）", r.url, e)
            return RawItem(url=r.url, title=r.title, published_at=None,
                           raw_content=r.snippet)
