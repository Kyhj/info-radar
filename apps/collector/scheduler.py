"""调度扫描（M1-T6，细化 §5.6）：扫到期源 → UPDATE 原子认领 → 提交线程池。

调度依据在 DB（next_run_at）而非 APScheduler 内存态——进程重启调度不丢。
防双抓：认领是带旧值条件的条件更新，行数 0 = 被抢先（手动 fetch 或上一轮还在跑），跳过。
"""
import logging
from datetime import timedelta

from django.db import close_old_connections
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Source

from .runner import fetch_source

logger = logging.getLogger(__name__)

_scheduler = None  # runworker 启动时注入；测试经 submit 参数注入替身


def set_scheduler(scheduler) -> None:
    global _scheduler
    _scheduler = scheduler


def claim_source(source) -> bool:
    """原子认领：条件更新 next_run_at，行数 0 说明被抢先，调用方跳过。

    竞态点（§5.6）：手动 `fetch --source` 与调度扫描同时命中同一源，无条件更新
    会双抓（FetchLog 翻倍、etag 互踩）。
    """
    updated = Source.objects.filter(
        pk=source.pk, next_run_at=source.next_run_at,
    ).update(
        next_run_at=timezone.now() + timedelta(minutes=source.interval_minutes),
        last_run_at=timezone.now(),
    )
    return updated == 1


def _default_submit(fn, source_id: int) -> None:
    """默认提交：作为独立 job 丢回调度器的线程池（与 scan job 同一 executor）。"""
    if _scheduler is None:
        logger.warning("调度器未初始化，无法提交抓取任务 source_id=%s", source_id)
        return
    _scheduler.add_job(fn, args=[source_id])


def scan_due_sources(now=None, submit=None) -> list[int]:
    """扫到期源（enabled × 版块 enabled × next_run_at 到期）逐个认领提交；返回已提交 id。

    next_run_at 为 NULL（seed 出来从未抓过）视为立即到期——否则新部署永远不进第一轮。
    """
    close_old_connections()  # 长驻线程入口；MySQL 重启后自愈（防坑 #9）
    now = now or timezone.now()
    submit = submit or _default_submit
    submitted = []
    due = Source.objects.filter(
        enabled=True, section__enabled=True,
    ).filter(Q(next_run_at__lte=now) | Q(next_run_at__isnull=True))
    for source in due.select_related("section"):
        if not claim_source(source):
            logger.info("跳过被抢先的源：%s", source.name)
            continue
        submitted.append(source.pk)
        submit(_fetch_in_thread, source.pk)
    return submitted


def _fetch_in_thread(source_id: int) -> None:
    """线程入口只传 source_id：线程内重取新鲜状态（防拿到过期 etag/退避），首尾关旧连接。"""
    close_old_connections()  # 入口（防坑 #9，架构 §6.4）
    try:
        source = Source.objects.select_related("section").get(pk=source_id)
        if not source.enabled or not source.section.enabled:
            return  # 认领与执行之间被禁用（连败 5 次 / M5 toggle）
        fetch_source(source)
    except Exception:
        logger.exception("抓取线程异常：source_id=%s", source_id)
    finally:
        close_old_connections()  # 出口
