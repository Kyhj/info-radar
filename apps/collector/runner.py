"""单源抓取编排（M1-T2）：采集器产出 → ingest → FetchLog + Source 状态同事务落账。

三写同一事务（细化 §5.6 防坑）：FetchLog、Source 状态、ingest 落库拆开写，
崩在中间就是「有日志没数据」或「有数据没日志」。
退避排程与禁用（backoff_until/next_run_at/连败 5 禁用）M1-T6 在此扩展。
"""
import logging
import time

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.catalog.models import FetchLog, Source
from apps.pipeline.ingest import ingest

from .base import CollectorError, get_collector

logger = logging.getLogger(__name__)


def fetch_source(source, client=None, sleeper=None) -> FetchLog:
    """抓一个源并落账，返回本轮 FetchLog；采集异常不外抛（转 error 日志 + 连败计数）。"""
    started = time.monotonic()
    try:
        result = get_collector(source.type).fetch(source, client=client, sleeper=sleeper)
    except CollectorError as e:
        duration = int((time.monotonic() - started) * 1000)
        with transaction.atomic():
            log = FetchLog.objects.create(
                source=source, status=FetchLog.Status.ERROR,
                error=str(e)[:1024], duration_ms=duration)
            Source.objects.filter(pk=source.pk).update(
                last_run_at=timezone.now(),
                consecutive_failures=F("consecutive_failures") + 1)
        return log

    duration = int((time.monotonic() - started) * 1000)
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
        updates = {"last_run_at": timezone.now(), "consecutive_failures": 0}
        if result.etag:
            updates["etag"] = result.etag
        if result.last_modified:
            updates["last_modified"] = result.last_modified
        Source.objects.filter(pk=source.pk).update(**updates)
    return log
