"""digest cron 注册（M4-T4）：cron/enabled 都读各版块 digest.yaml，不硬编码（铁律 #4）。"""
import logging

from apscheduler.triggers.cron import CronTrigger
from django.conf import settings
from django.core.management import call_command

from apps.collector.core.loader import load_all_sections

logger = logging.getLogger(__name__)

MISFIRE_GRACE_SECONDS = 300  # 错过触发点 5min 内仍补跑（与 heat 同级宽容度）

_scheduler = None  # register_digest_jobs 注入；push_retry 借此排补推 job（测试可注入替身）


def set_scheduler(scheduler) -> None:
    global _scheduler
    _scheduler = scheduler


def get_scheduler():
    return _scheduler


def register_digest_jobs(scheduler, base_dir=None):
    """每版块一个 digest job；daily.enabled=false 不注册。"""
    set_scheduler(scheduler)
    for cfg in load_all_sections(base_dir):
        daily = cfg.digest.get("daily") or {}
        if not daily.get("enabled"):
            continue
        slug = cfg.slug
        scheduler.add_job(
            _make_job(slug),
            CronTrigger.from_crontab(daily["cron"], timezone=settings.TIME_ZONE),
            id=f"digest-{slug}", max_instances=1, coalesce=True,
            misfire_grace_time=MISFIRE_GRACE_SECONDS)
        logger.info("已注册日报 job：%s cron=%s", slug, daily["cron"])


def _make_job(slug):
    def job():
        call_command("build_digest", slug)
    return job
