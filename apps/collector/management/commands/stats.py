"""stats 查询命令（M1-T7）：当日入库量与源健康速览。

「今日」按 timezone.localdate() 切（容器 TZ=Asia/Shanghai 自然日，防坑 #3）；
口径与看板四数字一致（细化 §7.4）：净入库=Σnew、判重=Σdup、捕获=new+dup、
成功源=distinct(status∈{ok,not_modified})。
"""
from datetime import datetime, time

from django.core.management.base import BaseCommand
from django.db.models import Sum
from django.utils import timezone

from apps.catalog.models import FetchLog, Section


class Command(BaseCommand):
    help = "查当日入库量与源健康速览（按容器本地自然日切）"

    def add_arguments(self, parser):
        parser.add_argument("--section", default=None, help="只看指定 slug 的版块")

    def handle(self, *args, **options):
        sections = Section.objects.all()
        if options["section"]:
            sections = sections.filter(slug=options["section"])
        start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        for section in sections:
            logs = FetchLog.objects.filter(
                source__section=section, created_at__gte=start).select_related("source")
            agg = logs.aggregate(new=Sum("items_new"), dup=Sum("items_dup"))
            new, dup = agg["new"] or 0, agg["dup"] or 0
            ok_sources = (logs.filter(
                status__in=[FetchLog.Status.OK, FetchLog.Status.NOT_MODIFIED])
                .values("source").distinct().count())
            self.stdout.write(self.style.MIGRATE_HEADING(
                f"== {section.name} 今日（{timezone.localdate()}）=="))
            self.stdout.write(
                f"净入库 {new} 条，判重 {dup} 条，捕获 {new + dup} 条，成功源 {ok_sources} 个")
            per_source: dict = {}
            for log in logs.order_by("created_at"):
                row = per_source.setdefault(
                    log.source.name, {"new": 0, "dup": 0, "last": log})
                row["new"] += log.items_new
                row["dup"] += log.items_dup
                row["last"] = log
            for name, row in per_source.items():
                local_time = timezone.localtime(row["last"].created_at).strftime("%H:%M")
                self.stdout.write(
                    f"  {name}：今日 +{row['new']}/={row['dup']}，"
                    f"最近 {row['last'].status} @ {local_time}")
