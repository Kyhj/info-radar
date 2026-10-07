"""build_digest 命令（M4-T4）：无参=生成+推送（cron 用）；--dry-run 只生成打印不落库。"""
from django.core.management.base import BaseCommand

from apps.digests import builder


class Command(BaseCommand):
    help = "生成当期日报并推送（无参即推送，供 cron）；--dry-run 只打印；--force 覆盖未推送的当期"

    def add_arguments(self, parser):
        parser.add_argument("section", help="版块 slug（如 ai）")
        parser.add_argument("--send", action="store_true", help="生成后推送（与无参同，显式用）")
        parser.add_argument("--force", action="store_true", help="覆盖未推送的当期（已推送的拒绝）")
        parser.add_argument("--dry-run", action="store_true", help="只生成打印，不落库不推送")

    def handle(self, *args, **options):
        # 无参与 --send 都推送（规格：cron 走无参）；只有 --dry-run 不推
        digest = builder.build_digest(
            options["section"], send=not options["dry_run"], force=options["force"],
            dry_run=options["dry_run"])
        if digest is None:
            self.stdout.write(self.style.WARNING(
                "当期日报已存在且不可覆盖（已推送过，或未加 --force）"))
            return
        if options["dry_run"]:
            self.stdout.write(
                self.style.SUCCESS(f"【dry-run】{digest.title}\n\n{digest.content_md}"))
            return
        self.stdout.write(self.style.SUCCESS(f"日报已生成并推送：{digest.title}（结果见 PushLog）"))
