"""fetch 命令（M1-T2 起经 runner 落账 FetchLog）：手动跑一轮 enabled 源。命令只编排，业务在模块。"""
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import Section, Source
from apps.collector.base import REGISTRY
from apps.collector.runner import fetch_source
from apps.collector.scheduler import claim_source


class Command(BaseCommand):
    help = "手动抓取一轮（etag/限速已在采集器内；调度退避见 runworker）"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="全部 enabled 源串行抓一轮")
        parser.add_argument("--source", default=None, help="只抓指定名称的信源")
        parser.add_argument("--section", default=None, help="只抓指定 slug 的版块")

    def handle(self, *args, **options):
        if (slug := options["section"]) and not Section.objects.filter(slug=slug).exists():
            raise CommandError(f"版块不存在：{slug}")
        # 版块总开关过滤（M0 评审遗留；M1 调度扫描同口径）
        qs = Source.objects.filter(enabled=True, section__enabled=True).select_related("section")
        if options["section"]:
            qs = qs.filter(section__slug=slug)
        if options["source"]:
            name = options["source"]
            qs = qs.filter(name=name)
            if not qs.exists():
                raise CommandError(f"信源不存在或未启用：{name}")
        for source in qs:
            if source.type not in REGISTRY:
                self.stdout.write(f"- 跳过 {source.name}（type={source.type}，采集器未注册）")
                continue
            if not claim_source(source):
                self.stdout.write(f"- 跳过 {source.name}（被抢先：调度或上一轮正在抓）")
                continue
            log = fetch_source(source)
            if log.status == "error":
                self.stderr.write(self.style.ERROR(f"! 抓取失败 {source.name}：{log.error}"))
            elif log.status == "not_modified":
                self.stdout.write(f"✓ {source.name}：无更新（304）")
            else:
                self.stdout.write(self.style.SUCCESS(
                    f"✓ {source.name}：新增 {log.items_new}，判重 {log.items_dup}"))
