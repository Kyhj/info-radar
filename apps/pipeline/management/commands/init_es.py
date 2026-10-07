"""建 ES 索引（M3-T1，细化 §7.2）：幂等——已存在则校验 mapping 只提示不重建。"""
from django.core.management.base import BaseCommand

from apps.pipeline import es_sync


class Command(BaseCommand):
    help = "建 ES 索引（IK mapping 七字段）；已存在则校验并提示，不重建（重建用 rebuild_es）"

    def handle(self, *args, **options):
        if es_sync.init_index():
            self.stdout.write(self.style.SUCCESS(f"ES 索引 {es_sync.INDEX} 已建立"))
        else:
            self.stdout.write(self.style.WARNING(
                f"ES 索引 {es_sync.INDEX} 已存在：mapping 已校验（详见日志），未重建"))
