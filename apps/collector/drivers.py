"""Playwright 页面驱动（v1.1 P2-T1）：按需起停的渲染抓取器（DIP：测试注 fake）。

细化 §1.5：sync_playwright 必须在调用线程内起停（APScheduler 每任务独占线程，
天然满足），禁止 import 期创建、禁止跨线程共享实例；抓完 close，空闲内存零留驻。
"""
import logging
from typing import Protocol

from playwright.sync_api import sync_playwright

from .base import USER_AGENT, CollectorError

logger = logging.getLogger(__name__)

BROWSER_TIMEOUT_SECONDS = 20


class PageFetcher(Protocol):
    """页面抓取驱动最小协议：open 起浏览器，html 渲染取内容，close 全部释放。

    wait_selector：渲染等待目标（JS 挑战页/SPA 在 domcontentloaded 时还是空壳，
    必须等规则选择器出现再取内容——SMOKE-01 实测教训）；空串 = 不等待。
    """

    def open(self) -> None: ...
    def html(self, url: str, wait_selector: str = "") -> str: ...
    def close(self) -> None: ...


class PlaywrightFetcher:
    """headless chromium；单 context 多 page，每次 html() 开新 page 用完即关。"""

    def __init__(self, headers: dict | None = None):
        headers = dict(headers or {})
        ua = (headers.pop("user-agent", None) or headers.pop("User-Agent", None)
              or USER_AGENT)
        self._ua = ua
        self._extra_headers = headers
        self._pw = self._browser = self._context = None

    def open(self) -> None:
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._context = self._browser.new_context(
            user_agent=self._ua,
            extra_http_headers=self._extra_headers or None)

    def html(self, url: str, wait_selector: str = "") -> str:
        if self._context is None:
            raise CollectorError("PlaywrightFetcher 未 open 即取页")
        page = self._context.new_page()
        try:
            resp = page.goto(url, timeout=BROWSER_TIMEOUT_SECONDS * 1000,
                             wait_until="domcontentloaded")
            if resp is not None and resp.status in (403, 429):
                raise CollectorError(f"页面返回 HTTP {resp.status}（疑似被 WAF 拦截）")
            if resp is not None and resp.status >= 400:
                # goto 不因 HTTP 错误态抛错；不拦则白等选择器 20s，真因还进不了 FetchLog
                raise CollectorError(f"页面返回 HTTP {resp.status}")
            if wait_selector:
                # 挑战通过 + SPA 渲染完成前选择器不出现；超时抛 TimeoutError 由采集器转译
                page.wait_for_selector(wait_selector,
                                       timeout=BROWSER_TIMEOUT_SECONDS * 1000)
            return page.content()
        finally:
            page.close()

    def close(self) -> None:
        for obj in (self._context, self._browser):
            if obj is not None:
                try:
                    obj.close()
                except Exception:  # noqa: BLE001 释放失败不掩盖主流程异常
                    logger.debug("playwright context/browser 关闭失败", exc_info=True)
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:  # noqa: BLE001
                logger.debug("playwright stop 失败", exc_info=True)
        self._context = self._browser = self._pw = None
