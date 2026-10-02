"""常驻 worker 占位：保持 worker 容器存活，等 M0 接入 APScheduler 后替换。"""
import time

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "常驻 worker（骨架占位；调度逻辑 M0 接入 APScheduler 后替换本命令实现）"

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("worker 已启动（骨架占位，暂无调度任务）"))
        # ponytail: 空转占位防 compose restart 循环；APScheduler 接入后整个 handle 重写
        while True:
            time.sleep(60)
