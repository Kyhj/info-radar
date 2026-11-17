"""InfoRadar API（M3-T4，细化 §7.3）：Ninja 只读端点 + 统一信封/错误码/鉴权。

双路由组（v2.0）：外部组 /api/{section}/…（X-API-Key，契约冻结）+ 公开组 /api/ui/…
（SPA 专用，不鉴权；写端点 P2/P3 起用 owner session + CSRF）。信封 {"code":0,...}；
错误码 1001 参数/2001 鉴权/3001 版块/3002 条目/5000 服务器。视图内只 raise APIError，
handler 统一包信封；分页手写；鉴权一处生效：INFORADAR_API_KEY 为空 = 外部组整体关闭。
"""
import logging
import uuid
from datetime import datetime, time, timedelta

from django.conf import settings
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ninja import NinjaAPI, Schema
from ninja.utils import check_csrf

from apps.catalog import query_services
from apps.catalog.models import Item, Section, Source

logger = logging.getLogger(__name__)

# ninja 1.7 起 CSRF 默认对不安全方法启用（csrf_exempt 需显式豁免；细化 §1.2 的
# csrf=True 写法是该版本之前的 API）——外部组 GET-only 不受影响，写端点自动受护。
api = NinjaAPI(title="InfoRadar API")


class APIError(Exception):
    """业务错误：code=信封错误码，http_status=HTTP 状态。"""

    def __init__(self, code: int, message: str, http_status: int):
        super().__init__(message)
        self.code, self.message, self.http_status = code, message, http_status


@api.exception_handler(APIError)
def _api_error(request, exc: APIError):
    return api.create_response(request, {"code": exc.code, "message": exc.message},
                               status=exc.http_status)


@api.exception_handler(Exception)
def _unhandled(request, exc: Exception):
    trace = uuid.uuid4().hex[:8]
    logger.exception("API 未捕获异常 trace=%s", trace)
    return api.create_response(
        request, {"code": 5000, "message": f"服务器内部错误（trace:{trace}）"}, status=500)


def authenticate(request) -> None:
    """空 key = 整体关闭（一律 2001）；否则比对 X-API-Key。"""
    key = settings.INFORADAR_API_KEY
    if not key or request.headers.get("X-API-Key") != key:
        raise APIError(2001, "未授权", 401)


# ---- 输出 schema（Ninja Schema 复用层；架构 §10.3）----

class ItemOut(Schema):
    id: int
    title: str
    hook: str
    summary_zh: str
    category: str
    importance: int | None = None
    heat_score: float | None = None
    published_at: datetime
    url: str
    source: str | None = None

    @staticmethod
    def resolve_source(item):
        return item.source.name if item.source_id else None


class ItemDetailOut(ItemOut):
    content_snip: str = ""
    extra: dict = {}
    entities: dict = {}


def _dump(schema) -> dict:
    return schema.model_dump(mode="json")


def _section_or_404(slug: str) -> Section:
    section = Section.objects.filter(slug=slug).first()
    if section is None:
        raise APIError(3001, "版块不存在", 404)
    return section


def _int_param(params, name: str, default=None, *, ge=None, le=None):
    raw = params.get(name)
    if raw in (None, ""):
        return default
    try:
        val = int(raw)
    except ValueError:
        raise APIError(1001, f"{name} 须为整数", 400) from None
    if (ge is not None and val < ge) or (le is not None and val > le):
        raise APIError(1001, f"{name} 超出允许范围", 400)
    return val


# ---- 三只读端点 ----

@api.get("/{section}/items")
def list_items(request, section: str):
    authenticate(request)
    sec = _section_or_404(section)
    params = request.GET
    order = params.get("order", "heat")
    if order not in query_services.ORDERINGS:
        raise APIError(1001, "order 须为 heat/time/deadline/effective_date", 400)
    page = _int_param(params, "page", 1, ge=1)
    page_size = _int_param(params, "page_size", 20, ge=1, le=100)
    since = None
    if raw := params.get("since"):
        since = parse_datetime(raw)
        if since is None or timezone.is_naive(since):
            raise APIError(1001, "since 须为带时区的 ISO8601 时间", 400)
    out = query_services.list_items(
        sec, order=order, category=params.get("category"),
        source=_int_param(params, "source", None),
        min_importance=_int_param(params, "min_importance"), since=since,
        page=page, page_size=page_size,
        include_irrelevant=params.get("include_irrelevant") == "1")
    return {"code": 0, "message": "ok", "data": {
        "total": out["total"], "page": page, "page_size": page_size,
        "items": [_dump(ItemOut.model_validate(it)) for it in out["items"]]}}


@api.get("/{section}/items/{item_id}")
def get_item(request, section: str, item_id: str):
    authenticate(request)
    sec = _section_or_404(section)
    try:
        pk = int(item_id)
    except ValueError:
        raise APIError(1001, "item_id 须为整数", 400) from None
    item = query_services.get_item(sec, pk)
    if item is None:
        raise APIError(3002, "条目不存在", 404)
    return {"code": 0, "message": "ok", "data": _dump(ItemDetailOut.model_validate(item))}


@api.get("/{section}/search")
def search(request, section: str):
    authenticate(request)
    sec = _section_or_404(section)
    q = (request.GET.get("q") or "").strip()
    if not q:
        raise APIError(1001, "缺少必填参数 q", 400)
    out = query_services.search_items(
        q, sec, days=_int_param(request.GET, "days", 30, ge=1),
        category=request.GET.get("category"),
        page=_int_param(request.GET, "page", 1, ge=1))
    if out is query_services.SEARCH_DOWN:
        raise APIError(5000, "搜索暂不可用", 503)
    return {"code": 0, "message": "ok", "data": {
        "total": out["total"], "page": _int_param(request.GET, "page", 1),
        "items": [_dump(ItemOut.model_validate(r["item"])) | {"highlight": r["highlight"]}
                  for r in out["results"]]}}


# ---- 公开组 /api/ui/...（v2.0，SPA 专用；细化 §1.2；外部组以上一字不动）----

class UiItemOut(ItemOut):
    starred: bool
    read_at: datetime | None = None
    extra: dict = {}  # v2.3 M3：extra 校验后子集原样返回（政策六字段/AI 四字段）


class UiItemDetailOut(UiItemOut):
    content_snip: str = ""
    extra: dict = {}
    entities: dict = {}


def _parse_d(params) -> datetime | None:
    """d=YYYY-MM-DD → 本地日零点（aware）；缺失/非法 → None（镜像 views.py:43-45）。"""
    try:
        d = datetime.strptime(params.get("d") or "", "%Y-%m-%d").date()
    except ValueError:
        return None
    return timezone.make_aware(datetime.combine(d, time.min))


def _read_window(params):
    """h/d → (since, until)：d 优先互斥（views.py:46-52）；h∈{24,72,168,all} 非法回 24；
    168=近 7 天（hotfix 2026-10-30：geo 列表与辖区 chips 的 region_stats 近 7 天同窗）；
    all → (None, None)。镜像 dashboard._read_filters，保证外链 URL 参数兼容（168 纯增量）。"""
    if d0 := _parse_d(params):
        return d0, d0 + timedelta(days=1)
    h = params.get("h") if params.get("h") in ("24", "72", "168", "all") else "24"
    if h in ("24", "72", "168"):
        return timezone.now() - timedelta(hours=int(h)), None
    return None, None


# geo 布局辖区分组键 → 成员码（2026-11-13 owner 重定 11 组：欧洲收编英国、新增日韩·澳/
# 南亚/俄罗斯·中亚/拉美独立组、GLB 收编 OTHER——「其他」组从此不再出现）。
# 成员表与前端 geo/shared.ts GEO_GROUPS 手工同源，改组必须双端同步——
# 有一致性测试锚住（test_region_group_key_expands_server_side）。
REGION_GROUP_CODES = {
    "EU": ["EU", "GB"],
    "PAC": ["JP", "KR", "AU"],
    "SEA": ["VN", "TH", "ID", "MY"],
    "SAS": ["IN", "PK"],
    "ME": ["SA", "AE"],
    "EA": ["RU", "KZ"],
    "LAM": ["AR", "BR", "MX"],
    "AF": ["RW", "ET", "KE", "ZA", "NG"],
    "GLB": ["INT", "OTHER"],
}


def _ui_filters(params) -> dict:
    """ui items/counts 共用筛选 kwargs（category/时间归调用方取舍）。
    region 收辖区单码或分组键（组键展开为 region__in 列表）。"""
    region = params.get("region") or None
    if region is not None and region not in Item.REGIONS \
            and region not in REGION_GROUP_CODES:
        raise APIError(1001, "region 须为合法辖区码（CN/US/EU/GB/RW/…/OTHER）或分组键"
                             "（EU/PAC/SEA/SAS/ME/EA/LAM/AF/GLB）", 400)
    if region in REGION_GROUP_CODES:
        region = REGION_GROUP_CODES[region]
    return {
        "category": params.get("category") or None,
        "source": _int_param(params, "source", None),
        "min_importance": _int_param(params, "min_importance"),
        "region": region,
        "include_irrelevant": params.get("include_irrelevant") == "1",
        "starred": params.get("starred") == "1" or None,
        "unread": params.get("unread") == "1" or None,
    }


def _window_or_range(params) -> tuple:
    """ui 组时间口径（镜像 _read_filters「h 缺省即 24」）：显式 since/until > h/d 窗口
    > 默认 24h。返回 (since, until)。"""
    if params.get("since") or params.get("until"):
        since = until = None
        if raw := params.get("since"):
            since = parse_datetime(raw)
            if since is None or timezone.is_naive(since):
                raise APIError(1001, "since 须为带时区的 ISO8601 时间", 400)
        if raw := params.get("until"):
            until = parse_datetime(raw)
            if until is None or timezone.is_naive(until):
                raise APIError(1001, "until 须为带时区的 ISO8601 时间", 400)
        return since, until
    return _read_window(params)  # 无 h 也按默认 24 算（无参=近 24 小时）


@api.get("/ui/sections")
def ui_sections(request):
    return {"code": 0, "message": "ok", "data": [
        {"slug": s.slug, "name": s.name, "layout": s.layout}
        for s in Section.objects.filter(enabled=True).order_by("id")]}


@api.get("/ui/{section}/items")
def ui_list_items(request, section: str):
    sec = _section_or_404(section)
    params = request.GET
    order = params.get("order", "heat")
    if order not in query_services.ORDERINGS:
        raise APIError(1001, "order 须为 heat/time/deadline/effective_date", 400)
    page = _int_param(params, "page", 1, ge=1)
    page_size = _int_param(params, "page_size", 20, ge=1, le=100)
    since, until = _window_or_range(params)
    out = query_services.list_items(
        sec, order=order, since=since, until=until, page=page, page_size=page_size,
        **_ui_filters(params))
    return {"code": 0, "message": "ok", "data": {
        "total": out["total"], "page": page, "page_size": page_size,
        "items": [_dump(UiItemOut.model_validate(it)) for it in out["items"]]}}


@api.get("/ui/{section}/items/{item_id}")
def ui_get_item(request, section: str, item_id: str):
    sec = _section_or_404(section)
    try:
        pk = int(item_id)
    except ValueError:
        raise APIError(1001, "item_id 须为整数", 400) from None
    item = query_services.get_item(sec, pk)
    if item is None:
        raise APIError(3002, "条目不存在", 404)
    return {"code": 0, "message": "ok", "data": _dump(UiItemDetailOut.model_validate(item))}


@api.get("/ui/{section}/search")
def ui_search(request, section: str):
    sec = _section_or_404(section)
    params = request.GET
    q = (params.get("q") or "").strip()
    if not q:
        raise APIError(1001, "缺少必填参数 q", 400)
    days = _int_param(params, "days", None, ge=1)  # 显式 days（搜索视图 seg 7/30/9999 用）
    since = until = None
    if d0 := _parse_d(params):  # d 优先互斥（views.py:106-108 口径）
        since, until = d0, d0 + timedelta(days=1)
        days = None
    elif days is None:  # 无显式 days：镜像看板 h 缺省 24（views.py:110）
        h = params.get("h") if params.get("h") in ("24", "72", "all") else "24"
        days = {"24": 1, "72": 3}.get(h, 9999)
    out = query_services.search_items(
        q, sec, days=days, since=since, until=until,
        category=params.get("category") or None, page=_int_param(params, "page", 1, ge=1))
    if out is query_services.SEARCH_DOWN:
        raise APIError(5000, "搜索暂不可用", 503)
    return {"code": 0, "message": "ok", "data": {
        "total": out["total"], "page": _int_param(params, "page", 1),
        "items": [_dump(UiItemOut.model_validate(r["item"]))
                  | {"highlight": _first_hl(r["highlight"])}
                  for r in out["results"]]}}


@api.get("/ui/{section}/overview")
def ui_overview(request, section: str):
    sec = _section_or_404(section)
    return {"code": 0, "message": "ok", "data": query_services.today_overview(sec)}


@api.get("/ui/{section}/trend")
def ui_trend(request, section: str):
    """N 日走势（v2.5 M1）：FetchLog 本地日聚合；days∈[1,30] 缺省 7（细化定案 #8）。"""
    sec = _section_or_404(section)
    days = _int_param(request.GET, "days", 7, ge=1, le=30)
    return {"code": 0, "message": "ok", "data": query_services.daily_trend(sec, days=days)}


@api.get("/ui/{section}/counts")
def ui_counts(request, section: str):
    """分类计数：与列表同基过滤（除 category），taxonomy 序 zero-fill，total=Σ
    （views.py:155-168 口径）。"""
    sec = _section_or_404(section)
    params = request.GET
    filters = _ui_filters(params)
    filters.pop("category", None)
    filters["since"], filters["until"] = _window_or_range(params)
    counts = query_services.category_counts(sec, filters)
    try:
        from apps.collector.core import load_section

        cats = list(load_section(sec.slug).taxonomy)
    except Exception:
        logger.exception("ui counts 加载 taxonomy 失败，退化为出现过的分类：%s", sec.slug)
        cats = list(counts)
    imp = query_services.importance_counts(sec, filters)
    return {"code": 0, "message": "ok", "data": {
        "total": sum(counts.values()),
        "categories": [{"name": c, "n": counts.get(c, 0)} for c in cats],
        "importance": [{"star": s, "n": imp.get(s, 0)} for s in (5, 4, 3, 2, 1)]}}


@api.get("/ui/{section}/stats")
def ui_stats(request, section: str):
    """geo 布局数据（M3-T5）：regions 近 7 天 vs 前 7 天（北京时间自然日）+
    nearest_deadline 最近未来截止；逻辑全在 query_services.region_stats。"""
    sec = _section_or_404(section)
    return {"code": 0, "message": "ok", "data": query_services.region_stats(sec)}


@api.get("/ui/{section}/sources")
def ui_sources(request, section: str):
    """信源（P1 下拉消费方）：enabled 按 name 序，仅 id/name。

    2026-10-20 owner 裁决：公开站点不暴露配置面，启停由数据库直接控制——
    P3 管理形字段与 PATCH 启停端点一并下线。"""
    sec = _section_or_404(section)
    qs = Source.objects.filter(section=sec, enabled=True).order_by("name")
    return {"code": 0, "message": "ok",
            "data": [{"id": s.pk, "name": s.name} for s in qs]}


@api.get("/ui/{section}/sources/health")
def ui_sources_health(request, section: str):
    """信源健康（v2.5 M1，定案 #1）：全量含 disabled，运行态白名单六字段——
    id/name/status/last_run_at/note/today_count；url/config/parser 不出参。
    旧 /sources 保持 enabled-only + id/name 一字不动。"""
    sec = _section_or_404(section)
    return {"code": 0, "message": "ok", "data": query_services.source_health(sec)}


# ---- 日报读端点（P3-T1）----

@api.get("/ui/{section}/digests")
def ui_digests(request, section: str):
    sec = _section_or_404(section)
    page = _int_param(request.GET, "page", 1, ge=1)
    page_size = _int_param(request.GET, "page_size", 20, ge=1, le=100)
    return {"code": 0, "message": "ok",
            "data": query_services.list_digests(sec, page=page, page_size=page_size)
            | {"page_size": page_size}}


@api.get("/ui/{section}/digests/{digest_id}")
def ui_digest_detail(request, section: str, digest_id: str):
    sec = _section_or_404(section)
    try:
        pk = int(digest_id)
    except ValueError:
        raise APIError(1001, "digest_id 须为整数", 400) from None
    d = query_services.get_digest(sec, pk)
    if d is None:
        raise APIError(3002, "日报不存在", 404)
    return {"code": 0, "message": "ok", "data": {
        "id": d.pk, "period": d.period, "period_key": d.period_key, "title": d.title,
        "lead": d.lead, "content_md": d.content_md, "item_count": len(d.item_ids or [])}}


# ---- 写端点 + me（P2-T3；owner session + CSRF，细化 §1.2）----

class ItemPatchIn(Schema):
    """缺省字段=不动；显式 null 视同缺省。read:false 靠 bool|None 与缺省区分。"""
    starred: bool | None = None
    read: bool | None = None


def _first_hl(hl: dict) -> dict:
    """ES 高亮片段列表取首段（views.py _hl 的 frags[0] 口径）；空/缺省 → None；
    非 list 值（防御）原样放行。"""
    return {k: ((v[0] if isinstance(v, list) else v) if v else None)
            for k, v in hl.items()}


def _owner_or_401(request):
    if not request.user.is_authenticated:
        raise APIError(2001, "未登录", 401)


def _write_guard(request):
    """写端点首行护卫：先鉴权（401）再 CSRF（403）——CSRF 只对已登录会话有意义。
    ninja 1.7 的 CSRF 走 auth 层 check_csrf（NinjaAPI 已无 csrf 参数），无 auth 的
    手动端点照抄同一机制（ninja/security/apikey.py:50 同款）。"""
    _owner_or_401(request)
    forbidden = check_csrf(request)
    if forbidden is not None:
        raise APIError(2001, "CSRF 校验失败", 403)


@api.patch("/ui/{section}/items/{item_id}")
def ui_patch_item(request, section: str, item_id: str, payload: ItemPatchIn):
    """收藏/已读显式状态：缺省字段不动；read 单向幂等（read_at 保留首次）。"""
    _write_guard(request)
    sec = _section_or_404(section)
    try:
        pk = int(item_id)
    except ValueError:
        raise APIError(1001, "item_id 须为整数", 400) from None
    item = query_services.get_item(sec, pk)
    if item is None:
        raise APIError(3002, "条目不存在", 404)
    if payload.read is False:  # 先校验后写，避免组合 body 半写
        raise APIError(1001, "已读为单向状态，不支持标记未读", 400)
    out = {}
    if payload.starred is not None:
        item.starred = payload.starred
        item.save(update_fields=["starred"])
        out["starred"] = item.starred
    if payload.read:
        if item.read_at is None:
            item.read_at = timezone.now()
            item.save(update_fields=["read_at"])
        out["read_at"] = item.read_at
    return {"code": 0, "message": "ok", "data": out}


@api.get("/ui/me")
def ui_me(request):
    """登录态 + CSRF cookie 播种（SPA 启动一次；细化 §1.2）。get_token 生成并标记
    待发 cookie（ensure_csrf_cookie 装饰器在 ninja 的 dict 返回下不可用）。"""
    get_token(request)
    return {"code": 0, "message": "ok",
            "data": {"authenticated": request.user.is_authenticated}}
