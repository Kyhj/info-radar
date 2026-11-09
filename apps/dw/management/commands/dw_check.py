"""dw_check 管理命令（/code-review 发现 10）：独立 DQC 对账。

--stage 单层修复（M5 Ruling 不自动对账）后的复核通路，也可任意时刻全域体检。

manage.py dw_check [--date YYYY-MM-DD]
"""
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from apps.dw import dqc


class Command(BaseCommand):
    help = ("DQC 对账：校验一（ads↔冻结基四数字）+ 校验二（双链交叉）；"
            "--date 限定分区日；差异逐条打印且退出非零")

    def add_arguments(self, parser):
        parser.add_argument("--date", help="只查该分区日 YYYY-MM-DD；缺省全域已建分区")

    def handle(self, *args, **options):
        dt = None
        if options["date"]:
            try:
                dt = datetime.strptime(options["date"], "%Y-%m-%d").date()
            except ValueError as e:
                raise CommandError(
                    f"--date 须为 YYYY-MM-DD：{options['date']}") from e
        problems = dqc.check(dt=dt)
        if problems:
            for p in problems:
                self.stderr.write(p)
            raise CommandError(
                f"DQC 对账失败 {len(problems)} 项：" + "；".join(problems[:5]))
        self.stdout.write(self.style.SUCCESS(
            f"DQC 绿（dt={'全域已建分区' if dt is None else dt.isoformat()}，"
            "两道校验零差异）"))
