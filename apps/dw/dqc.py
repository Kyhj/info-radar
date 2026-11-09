"""DQC 对账校验（细化 §7）：只报差异不直接告警（接线在 builder.run，M5-T6）。

校验一域=ads.overview_1d 已建分区（未建分区不进对账域——当日 OLTP 未建数据不误报；
定案 #25 空分区由行集不等天然覆盖）。现算基=冻结侧 ods.fetch_log_di ⋈ dim.section(dt)
（code review 发现 1）：catalog 的删源（CASCADE 日志）/挪版块/slug 改名不再误伤历史
分区；原 OLTP 现算基与 90 天 floor 跳过机制（OCR #1）随之拆除——ods/dim 永久存史，
老分区恒可重算（发现 7 的边界 off-by-one 一并不复存在）。
"""
import logging
from datetime import date

from django.db import connection

from apps.dw.dbnames import dw_names

logger = logging.getLogger(__name__)

_OVERVIEW_FIELDS = ("captured", "merged", "kept", "sources")


class DwDqcError(Exception):
    """DQC 对账失败（M5-T6 在 builder.run 接线：告警 + 非零退出）。"""


def check(parts: tuple[str, ...] = ("overview", "cross"),
          dt: date | None = None) -> list[str]:
    """两道校验，返回差异清单（空=绿）；parts/dt 供 dw_check 按需选用（发现 10）。"""
    problems: list[str] = []
    if "overview" in parts:
        problems += _check_overview(dt)
    if "cross" in parts:
        problems += _check_cross_chain(dt)
    return problems


def _check_cross_chain(dt: date | None = None) -> list[str]:
    """校验二：双链交叉 per (dt, section_id)——COUNT(item_event_di 剔除标题判重行)
    == SUM(fetch_event_di.items_new)。原式 COUNT(全行) 因 ingest 标题判重
    「先落库再挂 dup」（定案 #6）不恒等，见台账 M5-T5 查因 Ruling；缺侧按 0 计。"""
    names = dw_names()
    with connection.cursor() as cur:
        if dt is None:
            cur.execute(f"SELECT dt, section_id, COUNT(*) FROM"
                        f" `{names['dwd']}`.`item_event_di`"
                        " WHERE duplicate_of_id IS NULL GROUP BY dt, section_id")
            items = {(r[0], r[1]): r[2] for r in cur.fetchall()}
            cur.execute(f"SELECT dt, section_id, SUM(items_new) FROM"
                        f" `{names['dwd']}`.`fetch_event_di`"
                        " GROUP BY dt, section_id")
            fetches = {(r[0], r[1]): r[2] for r in cur.fetchall()}
        else:
            cur.execute(f"SELECT dt, section_id, COUNT(*) FROM"
                        f" `{names['dwd']}`.`item_event_di`"
                        " WHERE duplicate_of_id IS NULL AND dt = %s"
                        " GROUP BY dt, section_id", [dt])
            items = {(r[0], r[1]): r[2] for r in cur.fetchall()}
            cur.execute(f"SELECT dt, section_id, SUM(items_new) FROM"
                        f" `{names['dwd']}`.`fetch_event_di`"
                        " WHERE dt = %s GROUP BY dt, section_id", [dt])
            fetches = {(r[0], r[1]): r[2] for r in cur.fetchall()}
    problems = []
    for dt_, section_id in sorted(items.keys() | fetches.keys()):
        i = items.get((dt_, section_id), 0)
        f = fetches.get((dt_, section_id), 0)
        if i != f:
            problems.append(
                f"双链交叉 dt={dt_} section_id={section_id}:"
                f" 条目数(剔除判重)={i} != Σitems_new={f}")
    return problems


def _check_overview(dt: date | None = None) -> list[str]:
    """校验一：四数字对账，逐已建 dt 逐 slug 逐字段 + 行集一致。"""
    names = dw_names()
    problems: list[str] = []
    with connection.cursor() as cur:
        if dt is None:
            cur.execute(f"SELECT DISTINCT dt FROM `{names['ads']}`.`overview_1d`"
                        " ORDER BY dt")
            dts = [r[0] for r in cur.fetchall()]
        else:
            dts = [dt]
        for d in dts:
            problems += _check_overview_dt(cur, names, d)
    return problems


def _check_overview_dt(cur, names: dict, dt: date) -> list[str]:
    """现算 SQL（冻结基）vs ads.overview_1d(dt)。"""
    cur.execute(
        "SELECT c.slug,"
        " COALESCE(SUM(f.items_new + f.items_dup), 0),"
        " COALESCE(SUM(f.items_dup), 0), COALESCE(SUM(f.items_new), 0),"
        " COUNT(DISTINCT CASE WHEN f.status IN ('ok','not_modified')"
        " THEN f.source_id END)"
        f" FROM `{names['ods']}`.`fetch_log_di` f"
        f" JOIN `{names['dim']}`.`section` c"
        " ON c.section_id = f.section_id AND c.dt = f.dt"
        " WHERE f.dt = %s GROUP BY c.slug",
        [dt])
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
