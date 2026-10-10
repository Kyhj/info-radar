"""瞬时推送失败延后补推（hotfix 20261010）。

口径：首发 attempt=1，抛 RetryablePushError 的失败按 DELAY_MINUTES 排 date job 补推
（attempt 2→+5min，3→+15min），上限后不再排——当日共 3 次机会，次日 cron 是最终兜底。
幂等由 BasePushChannel.push 的 exists(SENT) 保证，重复补推无害；jobstore 在内存，
worker 重启丢未触发的补推（可接受，不为此上 DB jobstore）。
"""
import logging
from datetime import timedelta

from apscheduler.triggers.date import DateTrigger
from django.utils import timezone

from apps.catalog.models import Digest
from apps.digests import scheduling
from apps.digests.channels import REGISTRY

logger = logging.getLogger(__name__)

DELAY_MINUTES = (5, 15)  # attempt 2/3 的延迟；调补推节奏改这里


def schedule(digest_id: int, channel_name: str, attempt: int) -> None:
    """安排一次补推；超上限或调度器未初始化（测试/未启动）时静默跳过。"""
    if not 2 <= attempt <= 1 + len(DELAY_MINUTES):
        return
    sched = scheduling.get_scheduler()
    if sched is None:
        logger.info("调度器未初始化，跳过补推安排 digest=%s channel=%s", digest_id, channel_name)
        return
    delay = DELAY_MINUTES[attempt - 2]
    sched.add_job(
        _make_job(digest_id, channel_name, attempt),
        DateTrigger(run_date=timezone.now() + timedelta(minutes=delay)),
        id=f"push-retry-{channel_name}-{digest_id}-{attempt}",
        misfire_grace_time=300, coalesce=True, replace_existing=True)
    logger.warning("已安排补推 digest=%s channel=%s attempt=%s（+%smin）",
                   digest_id, channel_name, attempt, delay)


def _make_job(digest_id: int, channel_name: str, attempt: int):
    def job():
        digest = Digest.objects.filter(pk=digest_id).first()
        channel = REGISTRY.get(channel_name)
        if digest is None or channel is None:
            return
        channel.push(digest, attempt=attempt)
    return job
