"""推送渠道基类：幂等发送 + PushLog 记账（细化 §8.2，M4-T3/T5）。

幂等：发送前 exists() 判 (digest, channel)，sent 命中=已发过直接跳过不再发请求；
放行后撞唯一约束（并发竞态）按已处理静默跳过。failed 行同日重试会更新为最新结果——
一对 (digest, channel) 只有一行，若 failed 永久挡更新则重试成功也永远卡 failed。
任何失败不上抛（口径：不影响次日 cron）。

hotfix 20261010：瞬时失败（RetryablePushError）交 push_retry 延后补推，
永久失败（配置/内容类）只记账不排 job——重试无意义。
"""
import logging

from django.db import IntegrityError

from apps.catalog.models import PushLog

logger = logging.getLogger(__name__)


class RetryablePushError(RuntimeError):
    """瞬时失败：网络异常 / HTTP 429·5xx / 飞书频控 11232 等，值得延后补推。"""


class BasePushChannel:
    name = ""  # PushLog.Channel 值，子类必须覆盖

    def push(self, digest, attempt: int = 1) -> PushLog | None:
        """发送并记账：成功→sent，失败→failed（不上抛）；已 sent 过返回 None 不再发。

        attempt=首发 1，补推 2/3（push_retry 传入）；瞬时失败且未到上限时安排下一次补推。
        """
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
            if isinstance(e, RetryablePushError):
                from apps.digests import push_retry  # 函数内导入：避免 push_retry→REGISTRY→base 环
                push_retry.schedule(digest.pk, self.name, attempt + 1)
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
