"""常驻 worker（M1-T6 重写）：APScheduler 每 60s 扫描到期源 → 线程池抓取。

job 全表（细化 §5.6）：scan(60s, M1) / consume(30s, M2) / heat(每小时, M2) /
es 重投(60s, M3) / digest(08:00, M4) / cleanup(03:30, M5) / dw(04:00, v2.4)。调度依据在 DB
（Source.next_run_at），进程重启不丢——重启后第一轮扫描自动接住到期源。
"""
from threading import Event

from apscheduler.executors.pool import ThreadPoolExecutor as APExecutor
from apscheduler.schedulers.background import BackgroundScheduler
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.collector.scheduler import scan_due_sources, set_scheduler
from apps.digests.scheduling import register_digest_jobs
from apps.dw.scheduling import register_dw_job
from apps.pipeline.es_sync import flush_retry_set
from apps.pipeline.heat import recompute_heat
from apps.pipeline.processor import consume_once


class Command(BaseCommand):
    help = ("常驻 worker：scan(60s) + LLM 消费(30s) + 热度重算(每小时) + ES 重投(60s)"
            " + 日报(cron 读各版块 digest.yaml) + 数仓(cron 读 dw.yaml)；M5 续注册 cleanup")

    def handle(self, *args, **options):
        scheduler = BackgroundScheduler(
            executors={"default": APExecutor(max_workers=8)},
            timezone=settings.TIME_ZONE)
        scheduler.add_job(
            scan_due_sources, "interval", seconds=60,
            max_instances=1, coalesce=True, misfire_grace_time=30)
        scheduler.add_job(
            consume_once, "interval", seconds=30,
            max_instances=1, coalesce=True, misfire_grace_time=30)
        # 每小时整点重算；错过半分钟内仍补跑（比 interval 更贴「每小时」口径）
        scheduler.add_job(
            recompute_heat, "cron", minute=0,
            max_instances=1, coalesce=True, misfire_grace_time=300)
        # ES 写入失败重投（M3-T2）；重启丢失没关系，rebuild_es 兜底
        scheduler.add_job(
            flush_retry_set, "interval", seconds=60,
            max_instances=1, coalesce=True, misfire_grace_time=30)
        # 日报推送（M4-T4）：cron/enabled 读各版块 digest.yaml
        register_digest_jobs(scheduler)
        register_dw_job(scheduler)
        set_scheduler(scheduler)
        scheduler.start()
        self.stdout.write(self.style.SUCCESS(
            "worker 已启动：scan 60s / consume 30s / heat 每小时 / ES 重投 60s"
            " / 日报按 digest.yaml / 数仓按 dw.yaml（Ctrl-C 退出）"))
        try:
            Event().wait()  # 常驻；调度依据在 DB，被杀后重启自动恢复
        except KeyboardInterrupt:
            pass
        finally:
            scheduler.shutdown(wait=False)
