"""渠道插件注册表（细化 §8.2）：MVP 只实现 feishu；email/telegram 空壳见 T5。"""
from apps.digests.channels.base import BasePushChannel as BasePushChannel
from apps.digests.channels.feishu import FeishuChannel

REGISTRY: dict = {c.name: c() for c in [FeishuChannel]}
