"""robots.txt 遵守（v2.2 小补丁）：html/playwright 页面采集前按域检查。

rss=发布协议、search=引擎顺延体系（yandex SERP 必 Disallow，套了版块即死），
均不套（走读定稿口径）。RFC 9309 简化实现：404/4xx=无规则全允许；5xx/网络
失败=fail-open 允许 + 短缓存重试——robots 是礼貌机制不是访问控制，fail-closed
会因对方临时故障杀死采集。列表被禁抛 CollectorError 走正常退避（连败禁用是
合理终态：该源对本项目已不可采）；详情被禁由采集器兜底导语。
开关优先级：config.respect_robots > INFORADAR_RESPECT_ROBOTS（prod 默认开，
dev 默认关——测试不打外网，按源可单开）。
ponytail: 进程内 dict 缓存；多进程部署时各进程各查一遍，可接受。
"""
import logging
import time
import urllib.parse
import urllib.robotparser

import httpx
from django.conf import settings

from .base import USER_AGENT, build_client, enforce_rate_limit

logger = logging.getLogger(__name__)

ROBOTS_TTL_SECONDS = 3600  # 有规则/无规则缓存 1h
ROBOTS_FAIL_TTL_SECONDS = 600  # 拉取失败 fail-open 只缓存 10min，尽快重试

# origin -> (过期时刻 monotonic, 规则对象)；规则 None = 无可用规则（404/失败）→ 全允许
_cache: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}


def robots_check_enabled(source) -> bool:
    """config.respect_robots 显式值优先，缺省随全局 INFORADAR_RESPECT_ROBOTS。"""
    cfg = getattr(source, "config", None) or {}
    if "respect_robots" in cfg:
        return bool(cfg["respect_robots"])
    return bool(getattr(settings, "INFORADAR_RESPECT_ROBOTS", True))


def robots_disallows(url: str, client: httpx.Client | None = None,
                     sleeper=None, clock=time.monotonic) -> bool:
    """url 被 robots.txt 禁止抓取 → True；无规则/探测失败 → False（fail-open）。"""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    origin = f"{parts.scheme}://{parts.netloc}"
    now = clock()
    hit = _cache.get(origin)
    if hit is not None and hit[0] > now:
        return hit[1] is not None and not hit[1].can_fetch(USER_AGENT, url)

    # robots 自身请求同样礼貌；key 与 host_of 同口径（小写 netloc）
    enforce_rate_limit(parts.netloc.lower(), sleeper=sleeper)
    own_client = client is None
    client = client or build_client()
    try:
        try:
            resp = client.get(f"{origin}/robots.txt")
        except httpx.HTTPError as e:
            logger.warning("robots.txt 拉取失败，按允许处理：%s（%s）", origin, e)
            _cache[origin] = (now + ROBOTS_FAIL_TTL_SECONDS, None)
            return False
        if resp.status_code >= 500:
            logger.warning("robots.txt HTTP %d，按允许处理：%s",
                           resp.status_code, origin)
            _cache[origin] = (now + ROBOTS_FAIL_TTL_SECONDS, None)
            return False
        if resp.status_code >= 400:  # 404/410 等：无规则
            _cache[origin] = (now + ROBOTS_TTL_SECONDS, None)
            return False
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(resp.text.splitlines())
        _cache[origin] = (now + ROBOTS_TTL_SECONDS, rp)
        return not rp.can_fetch(USER_AGENT, url)
    finally:
        if own_client:
            client.close()
