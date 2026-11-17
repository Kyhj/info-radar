"""catalog 查询服务（M3-T3，细化 §7.4）：看板视图与 API 唯一取数口，视图不拼 ORM。

列表/详情/四数字走 MySQL；只有 search_items 先试 ES（es_sync），异常返回
SEARCH_DOWN 哨兵由调用方降级——列表与搜索是两条路径，前者永不经 ES。
"""
import logging
from datetime import UTC, date, datetime, time, timedelta

from django.db.models import Count, DateField, DateTimeField, Sum, Value
from django.db.models.functions import Cast, Coalesce, TruncDate
from django.utils import timezone

from apps.catalog.models import Digest, FetchLog, Item, PushLog, Source
from apps.pipeline import es_sync

logger = logging.getLogger(__name__)

ORDERINGS = {"heat": "-heat_score", "time": "-published_at",
             "deadline": "deadline", "effective_date": "effective_date"}

# MySQL ASC NULL 在前且无 NULLS LAST（易踩坑 5）：9999-12-31 哨兵注入排序键令无值沉底。
# 哨兵必须 Cast 定型——裸 Value 经 MySQL 参数化成字符串，COALESCE(生成列, '字符串')
# 整式退化为 VARCHAR，行转换器按 DateTimeField 收 str 即炸（'str' has no utcoffset）。
DL_SENTINEL = Cast(Value(datetime(9999, 12, 31, 23, 59, tzinfo=UTC)), DateTimeField())
DE_SENTINEL = Cast(Value(date(9999, 12, 31)), DateField())


def _order_qs(qs, order):
    """order 键 → 排序 queryset：deadline/effective_date 注入哨兵，其余直排。"""
    if order == "deadline":
        return qs.annotate(_o=Coalesce("deadline", DL_SENTINEL)).order_by("_o")
    if order == "effective_date":
        return qs.annotate(_o=Coalesce("effective_date", DE_SENTINEL)).order_by("_o")
    return qs.order_by(ORDERINGS.get(order, ORDERINGS["heat"]))


class _SearchDown:
    """ES 不可用哨兵：搜索路径降级的唯一标记（is 判断）。"""

    def __repr__(self):
        return "SEARCH_DOWN"


SEARCH_DOWN = _SearchDown()


def list_items(section, *, order="heat", category=None, source=None, min_importance=None,
               since=None, until=None, page=1, page_size=20, include_irrelevant=False,
               starred=None, unread=None, region=None):
    """信息流列表：processed + 默认滤 relevant=False 与 duplicate（include_irrelevant
    只放行 relevant=False，duplicate 始终滤）。返回 {total, items}。

    starred/unread（v2.0 ui 公开组）：True→filter(starred=True)/未读；None 不过滤。
    region（v2.3 M3）：辖区码或码列表（v2.4 hotfix：geo 分组键在 api 层展开成列表），
    走 region 生成列过滤（未打标 NULL 天然排除）。
    卡片流 defer 大字段（content_snip/entities 等，M3-T8）；extra 自 M3 起 UiItemOut
    原样返回故不再 defer；deadline 只作排序键不读值，仍 defer。
    ponytail: 深翻 page×size >1000 时 OFFSET 变慢——MVP 量级不优化（定案），量级上来再Keyset。
    """
    qs = Item.objects.filter(
        section=section, status=Item.Status.PROCESSED, duplicate_of__isnull=True)
    if not include_irrelevant:
        qs = qs.exclude(relevant=False)
    if starred:
        qs = qs.filter(starred=True)
    if unread:
        qs = qs.filter(read_at__isnull=True)
    if category:
        qs = qs.filter(category=category)
    if source:
        qs = qs.filter(source_id=source)
    if min_importance:
        qs = qs.filter(importance__gte=min_importance)
    if region:
        qs = qs.filter(region__in=region if isinstance(region, list) else [region])
    if since:
        qs = qs.filter(published_at__gte=since)
    if until:
        qs = qs.filter(published_at__lt=until)
    page_size = min(max(int(page_size or 20), 1), 100)
    page = max(int(page or 1), 1)
    total = qs.count()
    items = list(
        _order_qs(qs.select_related("source")
                  .defer("content_snip", "entities", "simhash", "deadline"), order)
        [(page - 1) * page_size:page * page_size])
    return {"total": total, "items": items}


def get_item(section, pk):
    """详情（含 content_snip/extra/entities）；不存在或非本版块 → None（上层转 3002）。"""
    return Item.objects.filter(section=section, pk=pk).select_related("source").first()


def search_items(q, section, days=30, category=None, page=1, since=None, until=None):
    """搜索分发：先 ES 拿 item_id+高亮，再回 MySQL 补详情（保 ES 序）。

    ES 异常 → SEARCH_DOWN 哨兵（看板渲染提示条，API 返 5000 信封），不抛 500。
    """
    try:
        res = es_sync.search(q, section.slug, days=days, category=category, page=page,
                             since=since, until=until)
    except Exception:
        logger.warning("ES 搜索不可用，走降级分支（q=%r section=%s）", q, section.slug)
        return SEARCH_DOWN
    found = {it.pk: it for it in Item.objects.filter(
        pk__in=[h["item_id"] for h in res["hits"]]).select_related("source")}
    return {"total": res["total"],
            "results": [{"item": found[h["item_id"]], "highlight": h["highlight"]}
                        for h in res["hits"] if h["item_id"] in found]}


def region_stats(section) -> dict:
    """geo 布局简报头/升温条数据（M3-T5）：近 7 天 vs 前 7 天按 region 分组 + 最近未来截止。

    北京时间自然日边界（TIME_ZONE=Asia/Shanghai）：本周 = [今-6 日 00:00, 明 00:00)，
    上周 = 前推 7 天；空上周 prev_n=0 不硬造（版本计划风险表），未打标（region NULL）
    不进分组——chips 消费不了 NULL。升温 = n - prev_n 由前端算（delta>0 取前 3）。
    """
    now = timezone.now()
    today = timezone.localdate()
    cur_start = timezone.make_aware(datetime.combine(today - timedelta(days=6), time.min))
    cur_end = timezone.make_aware(datetime.combine(today + timedelta(days=1), time.min))
    prev_start = timezone.make_aware(datetime.combine(today - timedelta(days=13), time.min))
    base = Item.objects.filter(
        section=section, status=Item.Status.PROCESSED,
        duplicate_of__isnull=True).exclude(relevant=False)
    cur = dict(base.filter(published_at__gte=cur_start, published_at__lt=cur_end,
                           region__isnull=False)
               .values("region").annotate(n=Count("id")).values_list("region", "n"))
    prev = dict(base.filter(published_at__gte=prev_start, published_at__lt=cur_start,
                            region__isnull=False)
                .values("region").annotate(n=Count("id")).values_list("region", "n"))
    nd = (base.filter(deadline__gte=now).order_by("deadline")
          .values("deadline", "title").first())
    return {
        "regions": [{"region": r, "n": n, "prev_n": prev.get(r, 0)}
                    for r, n in sorted(cur.items(), key=lambda kv: -kv[1])],
        "nearest_deadline": (
            {"date": timezone.localtime(nd["deadline"]).date().isoformat(),
             "title": nd["title"]} if nd else None),
    }


def today_overview(section) -> dict:
    """今日概览四数字（口径定案 §7.4，与 stats 命令同源）：按 localdate 切日。

    捕获=Σ(new+dup)；去重合并=Σdup；筛出=Σnew；源数=distinct status∈{ok,not_modified}。
    """
    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    logs = FetchLog.objects.filter(source__section=section, created_at__gte=start)
    agg = logs.aggregate(new=Sum("items_new"), dup=Sum("items_dup"))
    new, dup = agg["new"] or 0, agg["dup"] or 0
    sources = (logs.filter(
        status__in=[FetchLog.Status.OK, FetchLog.Status.NOT_MODIFIED])
        .values("source").distinct().count())
    return {"captured": new + dup, "merged": dup, "kept": new, "sources": sources}


def daily_trend(section, days: int = 7) -> list[dict]:
    """N 日走势（v2.5 M1-T1）：FetchLog 按本地日聚合 [{date, captured, merged, kept}]。

    口径与 today_overview 同源：captured=Σ(new+dup)、merged=Σdup、kept=Σnew。
    TruncDate 显式 tzinfo=本地时区（坑 10：UTC 切日柱图错位）；空日零填充、日期升序。
    """
    days = max(int(days), 1)
    today = timezone.localdate()
    start = timezone.make_aware(datetime.combine(today - timedelta(days=days - 1), time.min))
    rows = (FetchLog.objects.filter(source__section=section, created_at__gte=start)
            .annotate(day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
            .values("day")
            .annotate(new=Sum("items_new"), dup=Sum("items_dup")))
    by_day = {r["day"]: ((r["new"] or 0), (r["dup"] or 0)) for r in rows}
    out = []
    for d in (today - timedelta(days=days - 1 - i) for i in range(days)):
        new, dup = by_day.get(d, (0, 0))
        out.append({"date": d.isoformat(), "captured": new + dup,
                    "merged": dup, "kept": new})
    return out


def source_health(section) -> list[dict]:
    """信源健康（v2.5 M1-T1）：全量含 disabled，运行态白名单六字段。

    status 推导：not enabled→disabled / consecutive_failures>0→failing / else ok
    （disabled 优先于 failing）；today_count=今日（本地日）Σ(new+dup)。
    url/config/parser 等配置面字段不出参（定案 #1 运行态边界）。
    """
    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    rows = (FetchLog.objects.filter(source__section=section, created_at__gte=start)
            .values("source")
            .annotate(new=Sum("items_new"), dup=Sum("items_dup")))
    today_count = {r["source"]: (r["new"] or 0) + (r["dup"] or 0) for r in rows}
    out = []
    for s in Source.objects.filter(section=section).order_by("name"):
        status = ("disabled" if not s.enabled
                  else "failing" if s.consecutive_failures > 0 else "ok")
        out.append({"id": s.pk, "name": s.name, "status": status,
                    "last_run_at": s.last_run_at, "note": s.note,
                    "today_count": today_count.get(s.pk, 0)})
    return out


def _filtered_items(section, filters):
    """列表/计数的公共基过滤（除 category 自身与分页）——口径唯一，勿在调用方重复。"""
    qs = Item.objects.filter(
        section=section, status=Item.Status.PROCESSED, duplicate_of__isnull=True)
    if not filters.get("include_irrelevant"):
        qs = qs.exclude(relevant=False)
    if filters.get("source"):
        qs = qs.filter(source_id=filters["source"])
    if filters.get("min_importance"):
        qs = qs.filter(importance__gte=filters["min_importance"])
    if filters.get("region"):  # v2.3 M3：辖区 chips 联动（category_counts 同基）；码或码列表
        qs = qs.filter(region__in=filters["region"]
                       if isinstance(filters["region"], list) else [filters["region"]])
    if filters.get("starred"):
        qs = qs.filter(starred=True)
    if filters.get("unread"):
        qs = qs.filter(read_at__isnull=True)
    if filters.get("since"):
        qs = qs.filter(published_at__gte=filters["since"])
    if filters.get("until"):
        qs = qs.filter(published_at__lt=filters["until"])
    return qs


def category_counts(section, filters) -> dict:
    """左栏分类计数：与 list_items 同一基过滤——口径唯一。"""
    return {row["category"]: row["n"]
            for row in _filtered_items(section, filters)
            .values("category").annotate(n=Count("id"))}


def importance_counts(section, filters) -> dict:
    """重要度直方图（右栏分布条）：与 category_counts 同基，{star: n}。"""
    return {row["importance"]: row["n"]
            for row in _filtered_items(section, filters)
            .values("importance").annotate(n=Count("id"))}


DIGEST_PAGE_SIZE = 20


def list_digests(section, page=1, page_size=DIGEST_PAGE_SIZE):
    """日报列表（P3-T1）：period_key 倒序 + (digest, channel) 已推送渠道聚合（仅 sent）。"""
    qs = Digest.objects.filter(section=section).order_by("-period_key")
    start = (page - 1) * page_size
    rows = list(qs[start:start + page_size])
    sent = PushLog.objects.filter(
        digest__in=rows, status=PushLog.Status.SENT).values_list("digest_id", "channel")
    channels: dict[int, list[str]] = {}
    for digest_id, channel in sent:
        channels.setdefault(digest_id, []).append(channel)
    return {"total": qs.count(), "page": page, "items": [
        {"id": d.pk, "period": d.period, "period_key": d.period_key, "title": d.title,
         "lead": d.lead, "item_count": len(d.item_ids or []),
         "pushed_channels": channels.get(d.pk, [])} for d in rows]}


def get_digest(section, pk):
    """单期日报（他版块取不到 → 上层 3002）。"""
    return Digest.objects.filter(section=section, pk=pk).first()
