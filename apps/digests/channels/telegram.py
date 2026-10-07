"""Telegram 渠道空壳（接口已留，MVP 不实现——版本计划口径）。"""
from apps.digests.channels.base import BasePushChannel


class TelegramChannel(BasePushChannel):
    name = "telegram"

    def send(self, digest):
        raise NotImplementedError("telegram 渠道 MVP 未实现（配置默认仅 feishu）")
