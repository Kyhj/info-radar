"""常驻 worker（M1-T6 重写）：APScheduler 每 60s 扫描到期源 → 线程池抓取。

job 全表（细化 §5.6）：scan(60s, M1) / consume(30s, M2) / heat(每小时, M2) /
digest(08:00, M4) / cleanup(03:30, M5)。调度依据在 DB（Source.next_run_at），
进程重启不丢——重启后第一轮扫描自动接住到期源。
"""
from threading import Event

from apscheduler.executors.pool import ThreadPoolExecutor as APExecutor
from apscheduler.schedulers.background import BackgroundScheduler
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.collector.scheduler import scan_due_sources, set_scheduler


class Command(BaseCommand):
    help = "常驻 worker：注册 scan_due_sources（interval 60s）；M2/M4/M5 续注册后续 job"

    def handle(self, *args, **options):
        scheduler = BackgroundScheduler(
            executors={"default": APExecutor(max_workers=8)},
            timezone=settings.TIME_ZONE)
        scheduler.add_job(
            scan_due_sources, "interval", seconds=60,
            max_instances=1, coalesce=True, misfire_grace_time=30)
        set_scheduler(scheduler)
        scheduler.start()
        self.stdout.write(self.style.SUCCESS(
            "worker 已启动：scan_due_sources 每 60s 扫描到期源（Ctrl-C 退出）"))
        try:
            Event().wait()  # 常驻；调度依据在 DB，被杀后重启自动恢复
        except KeyboardInterrupt:
            pass
        finally:
            scheduler.shutdown(wait=False)
