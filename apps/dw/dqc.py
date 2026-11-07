"""DQC 对账校验（细化 §7）：只报差异不直接告警（接线在 builder.run，M5-T6）。

校验一域=ads.overview_1d 已建分区（未建分区不进对账域——当日 OLTP 未建数据不误报；
定案 #25 空分区由行集不等天然覆盖）；已过 FetchLog 保留期的老分区跳过（见
_fetchlog_floor，OCR 审查 #1）；窗口参数化（坑 4，复用 builder._day_bounds_utc）。
"""
import logging
from datetime import UTC, date

from django.db import connection
from django.utils import timezone

from apps.dw.builder import _day_bounds_utc
from apps.dw.dbnames import dw_names

logger = logging.getLogger(__name__)

_OVERVIEW_FIELDS = ("captured", "merged", "kept", "sources")


class DwDqcError(Exception):
    """DQC 对账失败（M5-T6 在 builder.run 接线：告警 + 非零退出）。"""


def check() -> list[str]:
    """两道校验，返回差异清单（空=绿）。"""
    return _check_overview() + _check_cross_chain()


def _check_cross_chain() -> list[str]:
    """校验二：双链交叉 per (dt, section_id)——COUNT(item_event_di 剔除标题判重行)
    == SUM(fetch_event_di.items_new)。原式 COUNT(全行) 因 ingest 标题判重
    「先落库再挂 dup」（定案 #6）不恒等，见台账 M5-T5 查因 Ruling；缺侧按 0 计。"""
    names = dw_names()
    with connection.cursor() as cur:
        cur.execute(f"SELECT dt, section_id, COUNT(*) FROM"
                    f" `{names['dwd']}`.`item_event_di`"
                    " WHERE duplicate_of_id IS NULL GROUP BY dt, section_id")
        items = {(r[0], r[1]): r[2] for r in cur.fetchall()}
        cur.execute(f"SELECT dt, section_id, SUM(items_new) FROM"
                    f" `{names['dwd']}`.`fetch_event_di`"
                    " GROUP BY dt, section_id")
        fetches = {(r[0], r[1]): r[2] for r in cur.fetchall()}
    problems = []
    for dt, section_id in sorted(items.keys() | fetches.keys()):
        i = items.get((dt, section_id), 0)
        f = fetches.get((dt, section_id), 0)
        if i != f:
            problems.append(
                f"双链交叉 dt={dt} section_id={section_id}:"
                f" 条目数(剔除判重)={i} != Σitems_new={f}")
    return problems


def _fetchlog_floor(cur) -> date | None:
    """校验一下界探测：MIN(catalog_fetchlog.created_at) 转北京日；空表 → None。

    FetchLog 承诺 90 天保留（models 帮助文本 + runworker job 全表预告 cleanup 03:30）：
    清理落地后老分区现算恒空，若不跳过将夜夜「ADS 有而现算无」误报（OCR 审查 #1）。
    取 MIN 自适配保留期：分区 dt 早于它 = 现算已无源，对账无意义。"""
    cur.execute("SELECT MIN(created_at) FROM catalog_fetchlog")
    (lo,) = cur.fetchone()
    if lo is None:
        return None
    return (timezone.make_aware(lo, UTC)
            .astimezone(timezone.get_default_timezone()).date())


def _check_overview() -> list[str]:
    """校验一：四数字对账，逐已建 dt 逐 slug 逐字段 + 行集一致。"""
    names = dw_names()
    problems: list[str] = []
    with connection.cursor() as cur:
        floor = _fetchlog_floor(cur)
        cur.execute(f"SELECT DISTINCT dt FROM `{names['ads']}`.`overview_1d`"
                    " ORDER BY dt")
        for (dt,) in cur.fetchall():
            if floor is not None and dt < floor:
                continue  # FetchLog 已过保留期：现算无源，跳过（非遗漏）
            problems += _check_overview_dt(cur, names, dt)
    return problems


def _check_overview_dt(cur, names: dict, dt: date) -> list[str]:
    """现算 SQL（细化 §7 模板）vs ads.overview_1d(dt)。"""
    start, end = _day_bounds_utc(dt)
    cur.execute(
        "SELECT sec.slug,"
        " COALESCE(SUM(f.items_new + f.items_dup), 0),"
        " COALESCE(SUM(f.items_dup), 0), COALESCE(SUM(f.items_new), 0),"
        " COUNT(DISTINCT CASE WHEN f.status IN ('ok','not_modified')"
        " THEN f.source_id END)"
        " FROM catalog_fetchlog f"
        " JOIN catalog_source s ON s.id = f.source_id"
        " JOIN catalog_section sec ON sec.id = s.section_id"
        " WHERE f.created_at >= %s AND f.created_at < %s GROUP BY sec.slug",
        [start, end])
    want = {r[0]: tuple(r[1:]) for r in cur.fetchall()}
    cur.execute(f"SELECT section_slug, captured, merged, kept, sources"
                f" FROM `{names['ads']}`.`overview_1d` WHERE dt = %s", [dt])
    got = {r[0]: tuple(r[1:]) for r in cur.fetchall()}
    problems = []
    for slug in sorted(want.keys() | got.keys()):
        w, g = want.get(slug), got.get(slug)
        if g is None:
            problems.append(f"overview_1d dt={dt} slug={slug} 现算有而 ADS 无（缺行）")
        elif w is None:
            problems.append(f"overview_1d dt={dt} slug={slug} ADS 有而现算无")
        else:
            for name, wv, gv in zip(_OVERVIEW_FIELDS, w, g, strict=True):
                if wv != gv:
                    problems.append(
                        f"overview_1d dt={dt} slug={slug} {name}: 现算={wv} ADS={gv}")
    return problems
