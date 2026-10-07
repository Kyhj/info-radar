"""InfoRadar API（M3-T4，细化 §7.3）：Ninja 三只读端点 + 统一信封/错误码/鉴权。

信封 {"code":0,"message":"ok","data":{...}}；错误码 1001 参数/2001 鉴权/3001 版块/
3002 条目/5000 服务器。视图内只 raise APIError，handler 统一包信封；分页手写
（Ninja 内置样式不合信封）；鉴权一处生效：INFORADAR_API_KEY 为空 = API 整体关闭。
"""
import logging
import uuid
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ninja import NinjaAPI, Schema

from apps.catalog import query_services
from apps.catalog.models import Section

logger = logging.getLogger(__name__)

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
        raise APIError(1001, "order 须为 heat 或 time", 400)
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
