"""dw_build 框架：STAGES 层序注册表 + run() 主流程（细化 §6）。

STAGES 即 OCP 落点：新层 = 注册表加一行 + 一个 build_xxx(dt) 函数。
构建函数直接 connection.cursor() 跑参数化 SQL——无 ORM/repo 层是细化 §2
刻意简化（YAGNI），勿为 SOLID 而造抽象。
"""
import logging
from datetime import UTC, date, datetime, time, timedelta

from django.db import connection, transaction
from django.utils import timezone

from .dbnames import dw_names, ensure_databases

logger = logging.getLogger(__name__)


class DwProtectError(Exception):
    """重跑保护拒绝（R5/#27，告警接线 M5-T6）：目标 dt 早于链上 OLTP 最早行且分区已有行。"""

# 上线日（S1 派生补全）：= 生产首跑日，真值部署时定（上线事项 §3 第 2 步）。
# dt >= 它 → 当日全量快照；dt < 它 → fetched_at 投影回填（M1-T6）。
DW_LIVE_DATE = date(2026, 11, 6)  # 占位：dev 值，上云前按上线事项定真值


def _day_bounds_utc(dt: date) -> tuple:
    """[dt, dt+1) 北京自然日 → naive UTC (下界, 上界)。

    坑 4：边界一律 Python 侧算好传参，SQL 零时区函数；raw SQL 参数须 naive UTC
    （pymysql 序列化丢 tzinfo，aware 北京时刻直接传会以北京墙钟入 SQL）。
    """
    tz = timezone.get_default_timezone()
    conv = lambda d: d.astimezone(UTC).replace(tzinfo=None)  # noqa: E731
    return (conv(timezone.make_aware(datetime.combine(dt, time.min), tz)),
            conv(timezone.make_aware(datetime.combine(dt + timedelta(days=1), time.min), tz)))


def _now_utc():
    return timezone.now().astimezone(UTC).replace(tzinfo=None)


def _guard_chain(tbl: str, min_sql: str, dt: date, label: str) -> None:
    """ODS 重跑保护（细化 §6）：dt 早于链上 OLTP 最早行（转北京日）且分区已有行 → 拒绝。

    空分区放行（DELETE 0 行无损失）；OLTP 无行 → 无最早行概念，放行。
    """
    with connection.cursor() as cur:
        cur.execute(min_sql)
        row = cur.fetchone()
        if row is None or row[0] is None:
            return
        earliest = (timezone.make_aware(row[0], UTC)
                    .astimezone(timezone.get_default_timezone()).date())
        if dt >= earliest:
            return
        cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE dt = %s", [dt])
        (n,) = cur.fetchone()
        if n:
            raise DwProtectError(
                f"ods.{label} 重跑保护：dt={dt} 早于 OLTP 最早行（北京日 {earliest}）"
                f"且分区已有 {n} 行——源已失，拒绝重建（R5/#27）；确认后手工清分区再跑")


def build_ods(dt: date) -> None:
    """ODS 装数：fetch 链（M1-T4）+ item 链（M1-T5~T6）。每链 DELETE+INSERT 同事务（坑 3）。"""
    _build_fetch_log_di(dt)
    _build_item_df(dt)


def _build_fetch_log_di(dt: date) -> None:
    """当日 FetchLog 增量：created_at ∈ [dt, dt+1) 北京窗；section_id 从 source 带出（#22）。"""
    tbl = f"`{dw_names()['ods']}`.`fetch_log_di`"
    _guard_chain(tbl, "SELECT MIN(created_at) FROM catalog_fetchlog", dt, "fetch_log_di")
    start, end = _day_bounds_utc(dt)
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (fetch_log_id, source_id, section_id, status, items_new,"
            " items_dup, duration_ms, error, created_at, dt, etl_time)"
            " SELECT f.id, f.source_id, s.section_id, f.status, f.items_new, f.items_dup,"
            " f.duration_ms, f.error, f.created_at, %s, %s"
            " FROM catalog_fetchlog f"
            " JOIN catalog_source s ON s.id = f.source_id"
            " WHERE f.created_at >= %s AND f.created_at < %s",
            [dt, _now_utc(), start, end])


# item_df 全列（贴源，细化 §4.1）；SELECT 与 INSERT 同列集，仅 id 名与末两参数不同
_ITEM_COLS = ("item_id, section_id, source_id, url, url_hash, title, hook, summary_zh,"
              " content_snip, category, entities, importance, heat_score, simhash,"
              " published_at, fetched_at, updated_at, llm_attempts, status, relevant,"
              " duplicate_of_id, starred, read_at, extra, deadline, region,"
              " effective_date, dt, etl_time")
_ITEM_SELECT_COLS = _ITEM_COLS.replace("item_id", "id").replace("dt, etl_time", "%s, %s")


def _build_item_df(dt: date) -> None:
    """item 链（细化 §4.1，两分支同一命令入口）：

    dt >= DW_LIVE_DATE → 当日全量快照（命令时刻全表）；
    dt <  DW_LIVE_DATE → 投影回填：仅 fetched_at ∈ [dt, dt+1) 北京窗的行（可变字段=回填时点值）。
    """
    tbl = f"`{dw_names()['ods']}`.`item_df`"
    _guard_chain(tbl, "SELECT MIN(fetched_at) FROM catalog_item", dt, "item_df")
    where, extra = "", []
    if dt < DW_LIVE_DATE:
        start, end = _day_bounds_utc(dt)
        where = " WHERE fetched_at >= %s AND fetched_at < %s"
        extra = [start, end]
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} ({_ITEM_COLS})"
            f" SELECT {_ITEM_SELECT_COLS}"
            f" FROM catalog_item{where}",
            [dt, _now_utc(), *extra])


def build_dim(dt: date) -> None:
    """DIM 四维表（M2 实装；此刻占位）。"""


def build_dwd(dt: date) -> None:
    """DWD 两事实宽表（M3 实装；此刻占位）。"""


def build_dws(dt: date) -> None:
    """DWS 两聚合表（M4 实装；此刻占位）。"""


def build_ads(dt: date) -> None:
    """ADS 三表（M5 实装；此刻占位）。"""


STAGES = [
    ("ods", build_ods),
    ("dim", build_dim),
    ("dwd", build_dwd),
    ("dws", build_dws),
    ("ads", build_ads),
]


def _resolve_date(dt: date | None) -> date:
    """缺省昨日（北京日，细化 §6）：04:00 job 构建昨日分区。"""
    if dt is None:
        return timezone.localdate() - timedelta(days=1)
    return dt


def run(dt: date | None = None, stage: str | None = None) -> None:
    """全流程：ensure_databases → 逐层执行（异常上抛=失败即停，M5 起接 DQC/告警）。"""
    ensure_databases()
    d = _resolve_date(dt)
    stages = STAGES if stage is None else [s for s in STAGES if s[0] == stage]
    if not stages:
        raise ValueError(f"未知层：{stage}（可选 {'/'.join(k for k, _ in STAGES)}）")
    for name, build in stages:
        logger.info("dw stage=%s dt=%s 开始", name, d.isoformat())
        build(d)
        logger.info("dw stage=%s dt=%s 完成", name, d.isoformat())
