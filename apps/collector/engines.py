"""搜索引擎适配（M2-T2）：每引擎一组纯函数 + ENGINE_FUNCS 注册表。

契约（细化 §1.2/§1.4）：build_url(query, *, recency_days, max_results) 拼 URL；
parse_serp(html) → list[SerpResult]，captcha/坏页抛 CollectorError（编排层据此顺延）。
实测标定见细化 §5：cn.bing 直链为主（ck/a 兼容解码）、recency 走 filters=ex1 ez5
epoch-day；yandex 云上直连恒 captcha、无新鲜度 URL 参数（不传）。
# ponytail: 函数对+dict 注册表即 OCP 扩展点；某引擎需状态（API key 等）时把
EngineFuncs 升级为轻量类，调用方按鸭子类型零改动（v1.x tavily/google_cse 落位）。
"""
import base64
import logging
import urllib.parse
from dataclasses import dataclass
from datetime import date, timedelta
from typing import NamedTuple

from selectolax.lexbor import LexborHTMLParser

from .base import CollectorError

logger = logging.getLogger(__name__)

BING_SEARCH_URL = "https://cn.bing.com/search"
YANDEX_SEARCH_URL = "https://yandex.com/search/"
# yandex captcha 页特征（云上实测 SmartCaptcha/CheckboxCaptcha）
YANDEX_CAPTCHA_MARKS = ("showcaptcha", "SmartCaptcha", "CheckboxCaptcha")


@dataclass
class SerpResult:
    """一条搜索结果：url 已还原为真实目标直链。"""

    url: str
    title: str
    snippet: str = ""


class EngineFuncs(NamedTuple):
    """引擎函数对：build_url(query, *, recency_days=None, max_results=10)。"""

    build_url: object
    parse_serp: object


def _decode_ck_url(href: str) -> str | None:
    """cn.bing ck/a 跳转还原：u 参数去 a1 前缀 base64url 解码；非 ck/a 直用；坏串 None。"""
    if "/ck/a" not in href:
        return href or None
    u = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("u", [""])[0]
    if u.startswith("a1"):
        u = u[2:]
    pad = "=" * (-len(u) % 4)
    try:
        return base64.urlsafe_b64decode(u + pad).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None


def bing_build_url(query: str, *, recency_days: int | None = None,
                   max_results: int = 10) -> str:
    params: dict[str, str | int] = {"q": query, "count": max_results}
    if recency_days:
        end = date.today()
        start = end - timedelta(days=recency_days)
        epoch = date(1970, 1, 1)
        params["filters"] = (
            f'ex1:"ez5_{(start - epoch).days}_{(end - epoch).days}"')
    return f"{BING_SEARCH_URL}?{urllib.parse.urlencode(params)}"


def bing_parse_serp(html: str) -> list[SerpResult]:
    results = []
    for node in LexborHTMLParser(html).css("li.b_algo"):
        a = node.css_first("h2 a")
        if a is None:
            continue
        url = _decode_ck_url((a.attributes.get("href") or "").strip())
        if not url:
            logger.warning("bing ck/a 解码失败，跳过该条：%s", a.attributes.get("href"))
            continue
        caption = node.css_first(".b_caption p")
        results.append(SerpResult(
            url=url,
            title=a.text(separator="", strip=True),
            snippet=caption.text(separator=" ", strip=True) if caption else ""))
    return results


def yandex_build_url(query: str, *, recency_days: int | None = None,
                     max_results: int = 10) -> str:
    # max_results/recency_days 无 URL 形态可标（细化 §5 实测）：不传，签名与 bing 对齐
    return f"{YANDEX_SEARCH_URL}?{urllib.parse.urlencode({'text': query})}"


def yandex_parse_serp(html: str) -> list[SerpResult]:
    if any(mark in html for mark in YANDEX_CAPTCHA_MARKS):
        raise CollectorError("yandex captcha（数据中心 IP 高发，引擎失败顺延）")
    results = []
    for node in LexborHTMLParser(html).css("li.serp-item"):
        a = node.css_first("a.OrganicTitle-Link") or node.css_first(".organic__url")
        if a is None:
            continue
        url = (a.attributes.get("href") or "").strip()
        if not url:
            continue
        body = node.css_first(".OrganicTextContentSpan") or node.css_first(
            ".TextContainer")
        results.append(SerpResult(
            url=url,
            title=a.text(separator="", strip=True),
            snippet=body.text(separator=" ", strip=True) if body else ""))
    return results


ENGINE_FUNCS: dict[str, EngineFuncs] = {
    "bing": EngineFuncs(build_url=bing_build_url, parse_serp=bing_parse_serp),
    "yandex": EngineFuncs(build_url=yandex_build_url, parse_serp=yandex_parse_serp),
}
