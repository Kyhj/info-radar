"""推送渠道基类：幂等发送 + PushLog 记账（细化 §8.2，M4-T3/T5）。

幂等：发送前 exists() 判 (digest, channel)，sent 命中=已发过直接跳过不再发请求；
放行后撞唯一约束（并发竞态）按已处理静默跳过。failed 行同日重试会更新为最新结果——
一对 (digest, channel) 只有一行，若 failed 永久挡更新则重试成功也永远卡 failed。
任何失败不上抛（口径：不影响次日 cron）。
"""
import logging

from django.db import IntegrityError

from apps.catalog.models import PushLog

logger = logging.getLogger(__name__)


class BasePushChannel:
    name = ""  # PushLog.Channel 值，子类必须覆盖

    def push(self, digest) -> PushLog | None:
        """发送并记账：成功→sent，失败→failed（不上抛）；已 sent 过返回 None 不再发。"""
        if PushLog.objects.filter(
                digest=digest, channel=self.name,
                status=PushLog.Status.SENT).exists():
            return None
        try:
            self.send(digest)
            status, error = PushLog.Status.SENT, ""
        except Exception as e:
            status, error = PushLog.Status.FAILED, str(e)[:512]
            logger.warning("日报推送失败（digest=%s channel=%s）：%s", digest.pk, self.name, error)
        row = PushLog.objects.filter(digest=digest, channel=self.name).first()
        if row is not None:  # 同日重试：更新上次的结果
            row.status, row.error = status, error
            row.save(update_fields=["status", "error"])
            return row
        try:
            return PushLog.objects.create(
                digest=digest, channel=self.name, status=status, error=error)
        except IntegrityError:
            return None

    def send(self, digest):
        """实际发送，子类实现；抛异常即记 failed。"""
        raise NotImplementedError
