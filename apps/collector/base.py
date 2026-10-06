"""采集器基座（M0-T5）：RawItem / CollectorError / BaseCollector + REGISTRY / build_client。

铁律 #1：采集器不落库——fetch 只产 RawItem，落库唯一入口是 pipeline.ingest。
新增一类采集器 = 新增一个类 + register 一行，调用方零改动（开闭原则落点，架构 §7）。
"""
from dataclasses import dataclass
from datetime import datetime

import httpx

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


def build_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """生产与测试共用工厂：测试经 transport=MockTransport 注入，不改生产代码（细化 §2.7）。"""
    return httpx.Client(
        timeout=FETCH_TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
    )


class BaseCollector:
    """采集器统一接口；子类以 type 类属性注册进 REGISTRY。"""

    type: str = ""

    def fetch(self, source, client: httpx.Client | None = None) -> list[RawItem]:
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
