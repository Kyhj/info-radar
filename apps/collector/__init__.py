"""采集器包：import 即注册各采集器到 REGISTRY（fetch/调度按 source.type 分派）。"""
from . import api, browser, html, rss, search  # noqa: F401  触发 @register；新增采集器类型在此加一行
