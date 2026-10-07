"""rebuild_es（M3-T2，细化 §7.2）：删索引 → 从 MySQL 全量重建。补账与自愈唯一手段。"""
from django.core.management.base import BaseCommand

from apps.pipeline import es_sync


class Command(BaseCommand):
    help = "删 ES 索引并从 MySQL processed 全量重建（分批 bulk）；幂等，重复跑不翻倍"

    def handle(self, *args, **options):
        count = es_sync.rebuild()
        self.stdout.write(self.style.SUCCESS(f"ES 索引已重建：{count} 条 processed 入索引"))
