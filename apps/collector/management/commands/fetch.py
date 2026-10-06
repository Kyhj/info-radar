"""fetch 命令（M0-T5）：手动跑一轮 enabled 的 RSS 源。命令只编排，业务在模块。"""
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import Source
from apps.collector.base import CollectorError, get_collector
from apps.pipeline.ingest import ingest


class Command(BaseCommand):
    help = "手动抓取一轮（M0：仅 RSS 源；etag/限速/调度 M1 接入）"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="全部 enabled 源串行抓一轮")
        parser.add_argument("--source", default=None, help="只抓指定名称的信源")
        parser.add_argument("--section", default=None, help="只抓指定 slug 的版块")

    def handle(self, *args, **options):
        qs = Source.objects.filter(enabled=True).select_related("section")
        if options["section"]:
            qs = qs.filter(section__slug=options["section"])
        if options["source"]:
            name = options["source"]
            qs = qs.filter(name=name)
            if not qs.exists():
                raise CommandError(f"信源不存在或未启用：{name}")
        for source in qs:
            if source.type != "rss":
                # arXiv 等 api 源本程不接（M1-T3），不为图快混淆 type 分派（细化 T5 边界）
                self.stdout.write(f"- 跳过 {source.name}（type={source.type}，采集器 M1 接入）")
                continue
            try:
                raw_items = get_collector(source.type).fetch(source)
            except CollectorError as e:
                self.stderr.write(self.style.ERROR(f"! 抓取失败 {source.name}：{e}"))
                continue
            result = ingest(source.section, source, raw_items)
            self.stdout.write(self.style.SUCCESS(
                f"✓ {source.name}：新增 {result.new}，判重 {result.dup}"))
