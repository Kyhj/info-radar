"""catalog 查询服务（M3-T3，细化 §7.4）：看板视图与 API 唯一取数口，视图不拼 ORM。

列表/详情/四数字走 MySQL；只有 search_items 先试 ES（es_sync），异常返回
SEARCH_DOWN 哨兵由调用方降级——列表与搜索是两条路径，前者永不经 ES。
"""
import logging
from datetime import datetime, time

from django.db.models import Count, Sum
from django.utils import timezone

from apps.catalog.models import Digest, FetchLog, Item, PushLog
from apps.pipeline import es_sync

logger = logging.getLogger(__name__)

ORDERINGS = {"heat": "-heat_score", "time": "-published_at"}


class _SearchDown:
    """ES 不可用哨兵：搜索路径降级的唯一标记（is 判断）。"""

    def __repr__(self):
        return "SEARCH_DOWN"


SEARCH_DOWN = _SearchDown()


def list_items(section, *, order="heat", category=None, source=None, min_importance=None,
               since=None, until=None, page=1, page_size=20, include_irrelevant=False,
               starred=None, unread=None):
    """信息流列表：processed + 默认滤 relevant=False 与 duplicate（include_irrelevant
    只放行 relevant=False，duplicate 始终滤）。返回 {total, items}。

    starred/unread（v2.0 ui 公开组）：True→filter(starred=True)/未读；None 不过滤。
    卡片流 defer 大字段（content_snip/extra/entities 等，M3-T8）；详情走 get_item 取整行。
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
    if since:
        qs = qs.filter(published_at__gte=since)
    if until:
        qs = qs.filter(published_at__lt=until)
    page_size = min(max(int(page_size or 20), 1), 100)
    page = max(int(page or 1), 1)
    total = qs.count()
    items = list(
        qs.select_related("source")
        .defer("content_snip", "extra", "entities", "simhash", "deadline")
        .order_by(ORDERINGS.get(order, ORDERINGS["heat"]))[(page - 1) * page_size:page * page_size])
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
