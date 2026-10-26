"""采集器基座（M0-T5）：RawItem / CollectorError / BaseCollector + REGISTRY / build_client。

铁律 #1：采集器不落库——fetch 只产 RawItem，落库唯一入口是 pipeline.ingest。
新增一类采集器 = 新增一个类 + register 一行，调用方零改动（开闭原则落点，架构 §7）。
"""
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import httpx
from django.conf import settings

USER_AGENT = "InfoRadar/0.1 (+personal)"
FETCH_TIMEOUT_SECONDS = 15  # 防坑 #13：httpx 默认无超时，必须显式传


class CollectorError(Exception):
    """采集失败（网络/解析），带原因链；上层据此写 FetchLog 与退避。"""


@dataclass
class RawItem:
    """采集器同构产出；不含 section/source（外层注入——版块无感知，架构 §7）。"""

    url: str
    title: str
    published_at: datetime | None = None
    raw_content: str = ""

    def __post_init__(self):
        if not self.url:
            raise ValueError("RawItem.url 不能为空")


@dataclass
class FetchResult:
    """采集器统一产出（M1-T2）：条目流 + 增量协商信息。

    not_modified=True 表示 304 短路（items 恒空）；etag/last_modified 是响应头
    原值，由编排层（runner）在同一事务写回 Source——采集器不碰 DB。
    """

    items: list[RawItem] = field(default_factory=list)
    not_modified: bool = False
    etag: str = ""
    last_modified: str = ""


def build_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """生产与测试共用工厂：测试经 transport=MockTransport 注入，不改生产代码（细化 §2.7）。

    follow_redirects：http→https、feedburner 等重定向是常态（arXiv 实测 301），不跟即失败。
    """
    return httpx.Client(
        timeout=FETCH_TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
        follow_redirects=True,
    )


# 每域限速（v2.2）：key 用 host_of(url)——旧口径按源 URL 整串，同域多源互不约束。
# ponytail: 内存 dict + sleep 补差够用；跨进程/令牌桶等真需要时再上。
_last_request_at: dict[str, float] = {}
_rate_lock = threading.Lock()  # 调度线程池并发抓多源，check-sleep-set 必须互斥


def host_of(url: str) -> str:
    """限速记账键：URL 的域（netloc 小写）；取不到域退回整串（仍串行不失控）。"""
    return urllib.parse.urlsplit(url).netloc.lower() or url


def enforce_rate_limit(
    key: str,
    sleeper: Callable[[float], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """同 key 两次请求间隔 < INFORADAR_MIN_REQUEST_INTERVAL 秒则补差等待；sleeper 可注入。"""
    sleeper = sleeper or time.sleep
    interval = getattr(settings, "INFORADAR_MIN_REQUEST_INTERVAL", 3)
    # ponytail: 全局锁，sleep 持锁期间跨域请求也排队；源规模大到可感知时改 per-key 锁
    with _rate_lock:
        if (last := _last_request_at.get(key)) is not None \
                and (wait := interval - (clock() - last)) > 0:
            sleeper(wait)
        _last_request_at[key] = clock()


class BaseCollector:
    """采集器统一接口；子类以 type 类属性注册进 REGISTRY。

    fetch 返回 FetchResult；client/sleeper 是注入钩子（生产 build_client()/time.sleep，
    测试 MockTransport/记录型替身），不改生产代码（细化 §5.2 契约）。
    """

    type: str = ""

    def fetch(self, source, client: httpx.Client | None = None,
              sleeper: Callable[[float], None] | None = None) -> FetchResult:
        raise NotImplementedError


REGISTRY: dict[str, type[BaseCollector]] = {}


def register(cls: type[BaseCollector]) -> type[BaseCollector]:
    REGISTRY[cls.type] = cls
    return cls


def get_collector(source_type: str) -> BaseCollector:
    try:
        return REGISTRY[source_type]()
    except KeyError:
        raise CollectorError(f"未知采集器类型：{source_type}") from None
