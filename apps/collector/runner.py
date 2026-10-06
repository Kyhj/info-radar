"""单源抓取编排（M1-T2/M1-T6）：采集器产出 → ingest → FetchLog + Source 状态同事务落账。

三写同一事务（细化 §5.6 防坑）：FetchLog、Source 状态（etag/排程/退避）、ingest 落库
拆开写，崩在中间就是「有日志没数据」或「有数据没日志」。
退避状态机：失败 n=连败+1 → next_run_at=backoff_until=now+2^n×interval（封顶 24h）；
连败 ≥5 置 disabled；成功/304 清零并排下轮（TC-M1-18~21）。
"""
import logging
import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.catalog.models import FetchLog, Source
from apps.pipeline.ingest import ingest

from .base import CollectorError, get_collector

logger = logging.getLogger(__name__)

MAX_CONSECUTIVE_FAILURES = 5  # 连败 5 次自动禁用（Admin/M5 源管理页人工恢复）
BACKOFF_CAP = timedelta(hours=24)


def backoff_delay(failures: int, interval_minutes: int) -> timedelta:
    """指数退避 2^n×interval 封顶 24h（n=本次连败数）；内层 min 先收敛防 timedelta 溢出。"""
    minutes = min(2 ** failures * interval_minutes, BACKOFF_CAP // timedelta(minutes=1))
    return timedelta(minutes=minutes)


def fetch_source(source, client=None, sleeper=None) -> FetchLog:
    """抓一个源并落账，返回本轮 FetchLog；采集异常不外抛（转 error 日志 + 退避/禁用）。"""
    started = time.monotonic()
    try:
        result = get_collector(source.type).fetch(source, client=client, sleeper=sleeper)
    except CollectorError as e:
        duration = int((time.monotonic() - started) * 1000)
        with transaction.atomic():
            log = FetchLog.objects.create(
                source=source, status=FetchLog.Status.ERROR,
                error=str(e)[:1024], duration_ms=duration)
            fresh = Source.objects.select_for_update().get(pk=source.pk)
            failures = fresh.consecutive_failures + 1
            until = timezone.now() + backoff_delay(failures, fresh.interval_minutes)
            updates = {
                "last_run_at": timezone.now(),
                "consecutive_failures": failures,
                "backoff_until": until,
                "next_run_at": until,
            }
            if failures >= MAX_CONSECUTIVE_FAILURES:
                updates["enabled"] = False
                logger.error("信源连败 %d 次自动禁用：%s", failures, fresh.name)
            Source.objects.filter(pk=source.pk).update(**updates)
        return log

    duration = int((time.monotonic() - started) * 1000)
    now = timezone.now()
    with transaction.atomic():
        if result.not_modified:
            log = FetchLog.objects.create(
                source=source, status=FetchLog.Status.NOT_MODIFIED,
                duration_ms=duration)
        else:
            ingested = ingest(source.section, source, result.items)
            log = FetchLog.objects.create(
                source=source, status=FetchLog.Status.OK,
                items_new=ingested.new, items_dup=ingested.dup,
                duration_ms=duration)
        # 成功/304：清零、清退避、排下轮；协商头有新值才回写（304 无新响应头）
        updates = {
            "last_run_at": now,
            "consecutive_failures": 0,
            "backoff_until": None,
            "next_run_at": now + timedelta(minutes=source.interval_minutes),
        }
        if result.etag:
            updates["etag"] = result.etag
        if result.last_modified:
            updates["last_modified"] = result.last_modified
        Source.objects.filter(pk=source.pk).update(**updates)
    return log
