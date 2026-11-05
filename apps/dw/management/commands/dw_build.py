"""dw_build 管理命令（细化 §6）。

manage.py dw_build [--date YYYY-MM-DD] [--stage ods|dim|dwd|dws|ads]
"""
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from apps.dw.builder import run


class Command(BaseCommand):
    help = "数仓分层构建：--date 缺省昨日（北京日）；--stage 单层；逐层失败即停"

    def add_arguments(self, parser):
        parser.add_argument("--date", help="目标分区日 YYYY-MM-DD；缺省昨日（北京日）")
        parser.add_argument("--stage", help="只跑单层：ods/dim/dwd/dws/ads；缺省全序")

    def handle(self, *args, **options):
        dt = None
        if options["date"]:
            try:
                dt = datetime.strptime(options["date"], "%Y-%m-%d").date()
            except ValueError as e:
                raise CommandError(f"--date 须为 YYYY-MM-DD：{options['date']}") from e
        try:
            run(dt=dt, stage=options["stage"])
        except ValueError as e:  # run 的层名校验转干净报错；其余异常原样上抛
            raise CommandError(str(e)) from e
