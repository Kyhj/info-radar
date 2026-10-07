"""渠道插件注册表（细化 §8.2）：MVP 实现 feishu；email/telegram 空壳抛 NotImplementedError。"""
from apps.digests.channels.base import BasePushChannel as BasePushChannel
from apps.digests.channels.email import EmailChannel
from apps.digests.channels.feishu import FeishuChannel
from apps.digests.channels.telegram import TelegramChannel

REGISTRY: dict = {c.name: c() for c in [FeishuChannel, EmailChannel, TelegramChannel]}
