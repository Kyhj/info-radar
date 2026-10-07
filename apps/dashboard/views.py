"""看板（M3-T5/T6/T7，细化 §7.4）：视图只编排，取数全部走 query_services，不拼 ORM。

路由：/ → 302 第一个 enabled 版块；/s/{slug}/ 完整页；/s/{slug}/partial/items 只出
卡片流片段（四数字在 partial 外）。非 HTMX 请求（直开/刷新/分享链接）落回完整页——
hx-push-url 推的是 partial URL，刷新后状态仍在且是整页。
"""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape, format_html, mark_safe

from apps.catalog import query_services
from apps.catalog.models import Item, Section, Source
from apps.collector.core import load_section

logger = logging.getLogger(__name__)

# 分类配色照效果图原型（taxonomy 七类；未收录分类退灰）
CAT_COLORS = {
    "模型发布": "#0C5B4F", "研究进展": "#34618E", "产品动态": "#8A6A1F",
    "行业融资": "#7A4E8C", "政策监管": "#A33B2E", "教程资源": "#3E7A6B",
    "观点讨论": "#5C6B75",
}
PAGE_SIZE = 20  # 首屏 20 卡（T8：首屏 <2s 验收口径）


def home(request):
    """/ → 第一个 enabled 版块。"""
    first = Section.objects.filter(enabled=True).order_by("id").first()
    if first is None:
        return render(request, "dashboard/empty.html", status=503)
    return redirect(f"/s/{first.slug}/")


def _read_filters(request):
    """GET → (order, category, source_id, min_importance, since, h)；非法值回默认。"""
    params = request.GET
    order = params.get("order") if params.get("order") in query_services.ORDERINGS else "heat"
    h = params.get("h") if params.get("h") in ("24", "72", "all") else "24"
    since = (timezone.now() - timedelta(hours=int(h))) if h in ("24", "72") else None
    return {
        "order": order,
        "category": params.get("category") or None,
        "source": _int(params.get("source")),
        "min_importance": 4 if params.get("min_importance") == "4" else None,
        "since": since, "h": h,
        "page": max(_int(params.get("page")) or 1, 1),
    }


def _int(raw):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _hl(frags):
    """高亮片段转安全 HTML：全量转义后只放行 <em></em>（标题来自外部 RSS，防注入）。"""
    if not frags:
        return None
    safe = escape(frags[0]).replace("&lt;em&gt;", "<em>").replace("&lt;/em&gt;", "</em>")
    return mark_safe(safe)


def _card(item, hl_title=None, hl_summary=None):
    """卡片渲染所需的展示态：本地时间文案、星级 HTML、分类色、高亮。"""
    local = timezone.localtime(item.published_at)
    today = timezone.localdate()
    if local.date() == today:
        when = local.strftime("%H:%M")
    elif local.date() == today - timedelta(days=1):
        when = f"昨天 {local.strftime('%H:%M')}"
    else:
        when = local.strftime("%m-%d %H:%M")
    imp = item.importance or 0
    return {
        "i": item, "time": when, "color": CAT_COLORS.get(item.category, "#93A1A6"),
        "stars": format_html('{}<span class="off">{}</span>', "★" * imp, "★" * (5 - imp)),
        "hl_title": hl_title, "hl_summary": hl_summary,
    }


def _list_cards(section, filters):
    """MySQL 列表路径（永不经 ES）：分页 + 卡片化。"""
    out = query_services.list_items(section, page_size=PAGE_SIZE, **filters)
    cards = [_card(it) for it in out["items"]]
    return out["total"], cards


def _search_cards(section, q, filters, page):
    """ES 搜索路径：异常 → SEARCH_DOWN 哨兵（模板渲染提示条 + 空态，不回落列表）。"""
    days = {"24": 1, "72": 3}.get(filters["h"], 9999)
    out = query_services.search_items(q, section, days=days,
                                      category=filters["category"], page=page)
    if out is query_services.SEARCH_DOWN:
        return None, []
    return out["total"], [_card(r["item"], _hl(r["highlight"].get("title")),
                                _hl(r["highlight"].get("summary_zh")))
                          for r in out["results"]]


def section_view(request, slug):
    """信息流主页面（完整 HTML）。"""
    section = get_object_or_404(Section, slug=slug, enabled=True)
    ctx = _page_context(request, section)
    return render(request, "dashboard/section.html", ctx)


def items_partial(request, slug):
    """卡片流片段（HTMX hx-target 目标）；直接打开/刷新时回完整页保状态。"""
    section = get_object_or_404(Section, slug=slug, enabled=True)
    ctx = _page_context(request, section)
    if not request.headers.get("HX-Request"):
        return render(request, "dashboard/section.html", ctx)
    ctx["htmx_partial"] = True  # partial 响应附带 oob 筛选栏（高亮/计数同步）
    return render(request, "dashboard/_item_list.html", ctx)


def _page_context(request, section):
    params = request.GET
    q = (params.get("q") or "").strip()
    read = _read_filters(request)
    page = read.pop("page")
    filters = read
    if q:
        total, cards = _search_cards(section, q, filters, page)
        search_down = total is None
        total = total or 0  # 降级时按 0 参与分页，模板走 search_down 提示条
    else:
        search_down = False
        qs_filters = {k: v for k, v in filters.items() if k != "h"}
        total, cards = _list_cards(section, {**qs_filters, "page": page})
    pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)

    try:
        cats = list(load_section(section.slug).taxonomy)
    except Exception:
        logger.exception("看板加载版块分类左栏上下文重构失败：%s", section.slug)
        cats = []
    sources = list(Source.objects.filter(section=section, enabled=True).order_by("name"))
    counts = _category_counts(section, filters)
    params_wo_page = {k: v for k, v in params.items() if k != "page"}
    return {
        "section": section, "q": q, "search_down": search_down,
        "cards": cards, "total": total, "page": page, "pages": pages,
        "prev_url": _page_url(params, page - 1, section.slug) if page > 1 else None,
        "next_url": _page_url(params, page + 1, section.slug) if page < pages else None,
        "cats": cats, "cat_counts": counts,
        "cat_total": sum(counts.values()),
        "colors": CAT_COLORS,
        "urls": _control_urls(params_wo_page, cats, sources, section.slug),
        "sources": sources,
        "f": {**filters, "page": page, "q": q},
        "overview": query_services.today_overview(section),
        "today": timezone.localdate(),
    }


def _category_counts(section, filters):
    """左栏每类计数（当前筛选下）。查询服务无此口径，这里按同一基过滤一次聚合。"""
    from django.db.models import Count

    qs = (Item.objects.filter(section=section, status=Item.Status.PROCESSED,
                              duplicate_of__isnull=True)
          .exclude(relevant=False))
    if filters["source"]:
        qs = qs.filter(source_id=filters["source"])
    if filters["min_importance"]:
        qs = qs.filter(importance__gte=filters["min_importance"])
    if filters["since"]:
        qs = qs.filter(published_at__gte=filters["since"])
    return {row["category"]: row["n"]
            for row in qs.values("category").annotate(n=Count("id"))}


def _control_urls(params, cats, sources, slug):
    """每个筛选控件的跳转 URL（partial 端点 + 当前 query 换该控件新值，page 归 1）。

    统一指向 /s/{slug}/partial/items：htmx 带 HX-Request 头 → 只出卡片流片段；
    data-go 兜底/直接打开 → 同一视图回完整页（状态不丢）。
    """
    from django.urls import reverse

    endpoint = reverse("dashboard:items", args=[slug])
    base = {k: v for k, v in params.items() if v and k != "page"}

    def u(**kw):
        qs = dict(base)
        for k, v in kw.items():
            if v in (None, ""):
                qs.pop(k, None)
            else:
                qs[k] = v
        return f"{endpoint}?{urlencode(qs)}" if qs else endpoint

    return {
        "cat_all": u(category=""), "src_all": u(source=""),
        "h24": u(h="24"), "h72": u(h="72"), "hall": u(h="all"),
        "order_heat": u(order="heat"), "order_time": u(order="time"),
        "imp_toggle": u(min_importance="" if params.get("min_importance") == "4" else "4"),
        "cats": {c: u(category=c) for c in cats},
        "srcs": {s.pk: u(source=s.pk) for s in sources},
    }


def _page_url(params, page, slug):
    from django.urls import reverse

    qs = {k: v for k, v in params.items() if k != "page" and v}
    qs["page"] = page
    return f'{reverse("dashboard:items", args=[slug])}?{urlencode(qs)}'
