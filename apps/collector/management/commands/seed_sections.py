"""seed_sections 命令（M0-T4）：遍历版块目录 → 加载器 → sync_section，只做编排。"""
from django.core.management.base import BaseCommand

from apps.collector.core import load_all_sections
from apps.collector.core.seed import sync_section


class Command(BaseCommand):
    help = "把 config/sections/*/ 七件套定义同步入库（只更新结构性字段，运行状态不覆盖）"

    def handle(self, *args, **options):
        any_change = False
        for cfg in load_all_sections():
            report = sync_section(cfg)
            any_change = any_change or report.changed
            self.stdout.write(f"== 版块 {cfg.slug} ==")
            for name in report.sources_added:
                self.stdout.write(self.style.SUCCESS(f"  + 新增源：{name}"))
            for name, diffs in report.sources_updated:
                self.stdout.write(self.style.WARNING(f"  ~ 更新源：{name}（{'；'.join(diffs)}）"))
            for name in report.sources_removed:
                self.stdout.write(self.style.WARNING(
                    f"  ! YAML 已移除：{name}（DB 保留，请人工处置）"))
            if report.section_updated:
                self.stdout.write(self.style.WARNING(
                    f"  ~ 版块定义更新：{'；'.join(report.section_updated)}"))
            if not report.changed:
                self.stdout.write("  无变更")
        if not any_change:
            self.stdout.write(self.style.SUCCESS("全部版块无变更"))
