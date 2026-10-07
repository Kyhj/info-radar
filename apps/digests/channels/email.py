"""Email 渠道空壳（接口已留，MVP 不实现——版本计划口径）。"""
from apps.digests.channels.base import BasePushChannel


class EmailChannel(BasePushChannel):
    name = "email"

    def send(self, digest):
        raise NotImplementedError("email 渠道 MVP 未实现（配置默认仅 feishu）")
