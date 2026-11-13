"""dw_build 框架：STAGES 层序注册表 + run() 主流程（细化 §6）。

STAGES 即 OCP 落点：新层 = 注册表加一行 + 一个 build_xxx(dt) 函数。
构建函数直接 connection.cursor() 跑参数化 SQL——无 ORM/repo 层是细化 §2
刻意简化（YAGNI），勿为 SOLID 而造抽象。
"""
import json
import logging
from datetime import UTC, date, datetime, time, timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.api.api import REGION_GROUP_CODES
from apps.catalog.models import Item, Source

from . import alerts
from .dbnames import dw_names, ensure_databases
from .ddl import ensure_ddl

logger = logging.getLogger(__name__)


class DwProtectError(Exception):
    """重跑保护拒绝（R5/#27，告警接线 M5-T6）：目标 dt 早于链上 OLTP 最早行且分区已有行。"""

# 上线日（S1 派生补全）：= 生产首跑日，真值部署时定（上线事项 §3 第 2 步）。
# dt >= 它 → 当日全量快照；dt < 它 → fetched_at 投影回填（M1-T6）。
DW_LIVE_DATE = date(2026, 11, 9)  # 缺省兜底：随版定值=上线日（与 dw.yaml live_date 同步改）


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


def _live_date() -> date:
    """快照/投影分界（S1）：dw.yaml live_date 优先，缺省/非法回落模块常量
    （code review 发现 8——上云定值=改服务器 dw.yaml 运行期生效，不改代码不重打包）。"""
    from apps.dw.scheduling import load_dw_config  # 惰性导入，测试可整替换
    v = load_dw_config().get("live_date")
    if v:
        try:
            return date.fromisoformat(str(v))
        except ValueError:
            logger.warning("dw.yaml live_date 非法：%r，回落 %s", v, DW_LIVE_DATE)
    return DW_LIVE_DATE


def _build_item_df(dt: date) -> None:
    """item 链（细化 §4.1，两分支同一命令入口）：

    dt >= live_date（dw.yaml live_date，缺省 DW_LIVE_DATE）→ 当日全量快照（命令时刻全表）；
    dt <  live_date → 投影回填：仅 fetched_at ∈ [dt, dt+1) 北京窗的行（可变字段=回填时点值）。
    """
    tbl = f"`{dw_names()['ods']}`.`item_df`"
    _guard_chain(tbl, "SELECT MIN(fetched_at) FROM catalog_item", dt, "item_df")
    where, extra = "", []
    if dt < _live_date():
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


def _build_dim_section(dt: date) -> None:
    """dim.section 每日全量（细化 §4.2）：DELETE WHERE dt + INSERT FROM catalog_section。"""
    tbl = f"`{dw_names()['dim']}`.`section`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (section_id, dt, slug, name, layout, enabled,"
            " heat_half_life_hours, default_source_weight, weight_min, weight_max, etl_time)"
            " SELECT id, %s, slug, name, layout, enabled, heat_half_life_hours,"
            " default_source_weight, weight_min, weight_max, %s FROM catalog_section",
            [dt, _now_utc()])


def _probe_earliest(cur) -> date | None:
    """dim.date 生成下界探测（定案 #21）：MIN(ods 两表 dt, catalog_item.fetched_at,
    catalog_fetchlog.created_at)。datetime 一律转北京日（与 ODS 分区口径一致，坑 4）；
    全空 → None（空库不生成）。"""
    ods = dw_names()["ods"]
    cur.execute(
        "SELECT MIN(d) FROM ("
        f"SELECT MIN(dt) AS d FROM `{ods}`.`fetch_log_di` UNION ALL "
        f"SELECT MIN(dt) AS d FROM `{ods}`.`item_df` UNION ALL "
        "SELECT MIN(fetched_at) AS d FROM catalog_item UNION ALL "
        "SELECT MIN(created_at) AS d FROM catalog_fetchlog) t")
    (lo,) = cur.fetchone()
    if lo is None:
        return None
    if isinstance(lo, datetime):
        lo = (timezone.make_aware(lo, UTC)
              .astimezone(timezone.get_default_timezone()).date())
    return lo


def _build_dim_date() -> None:
    """dim.date 程序生成（细化 §4.2）：最早年 → max(最早年,当前年) 次年 12-31，
    逐日 INSERT … WHERE NOT EXISTS 幂等补齐（依赖 UNIQUE(date_value) 兜底并发）。"""
    tbl = f"`{dw_names()['dim']}`.`date`"
    now = _now_utc()
    with connection.cursor() as cur:
        lo = _probe_earliest(cur)
        if lo is None:
            return
        # 上界不得只锚最早年：历史只增、最早年永不前移，跨年即缺当前日期（OCR #2）
        end = date(max(lo.year, timezone.localdate().year) + 1, 12, 31)
        d = date(lo.year, 1, 1)
        with transaction.atomic():
            while d <= end:
                iso = d.isocalendar()
                cur.execute(
                    f"INSERT INTO {tbl} (date_sk, date_value, year, quarter, month, day,"
                    " week_of_year, weekday, is_weekend, `year_month`, etl_time)"
                    " SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s FROM DUAL"
                    f" WHERE NOT EXISTS (SELECT 1 FROM {tbl} WHERE date_value = %s)",
                    [d.year * 10000 + d.month * 100 + d.day, d, d.year,
                     (d.month - 1) // 3 + 1, d.month, d.day, iso[1], d.isoweekday(),
                     int(d.isoweekday() >= 6), f"{d.year:04d}-{d.month:02d}", now, d])
                d += timedelta(days=1)


# 手工同源：frontend/src/features/feed/layouts/geo/shared.ts REGION_CN（定案 #20）——
# 改任一处必同步另一处；REGIONS 加码时此处缺键会 KeyError（响亮失败，不留静默 NULL）。
REGION_NAME_CN = {
    "CN": "国内", "US": "美国", "EU": "欧盟", "GB": "英国", "RW": "卢旺达", "ET": "埃塞俄比亚",
    "KE": "肯尼亚", "ZA": "南非", "NG": "尼日利亚", "VN": "越南", "TH": "泰国",
    "ID": "印尼", "MY": "马来西亚", "SA": "沙特", "AE": "阿联酋", "AR": "阿根廷",
    "BR": "巴西", "MX": "墨西哥", "KZ": "哈萨克斯坦", "PK": "巴基斯坦", "RU": "俄罗斯",
    "IN": "印度", "INT": "国际组织", "JP": "日本", "KR": "韩国", "AU": "澳大利亚",
    "OTHER": "其他",
}


def _build_dim_region() -> None:
    """dim.region 码表（细化 §4.2/定案 #20）：region=Item.REGIONS（import 不复制）；
    geo_group=REGION_GROUP_CODES 反查（单码组 CN/US 不在码表 → 自身；EU 为组键收编 GB）；
    全量重建（行数=REGIONS 长度）。"""
    rev = {code: group for group, codes in REGION_GROUP_CODES.items() for code in codes}
    tbl = f"`{dw_names()['dim']}`.`region`"
    now = _now_utc()
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl}")
        for code in Item.REGIONS:
            cur.execute(
                f"INSERT INTO {tbl} (region_code, name_cn, geo_group, etl_time)"
                " VALUES (%s, %s, %s, %s)",
                [code, REGION_NAME_CN[code], rev.get(code, code), now])


# SCD2 比对集=九业务字段（细化 §4.2；运行态七字段不进维表——定案 #24）
_SRC_CMP = ("section_id", "name", "type", "url", "parser", "config", "weight",
            "enabled", "note")


def _build_dim_source(dt: date) -> None:
    """dim.source SCD2 拉链（细化 §4.2 算法①②③）：当前版本（to IS NULL）按 source_id
    索引 → OLTP 逐行比对 → 关旧开新 / 不动 / 补新；OLTP 缺席 → 关闭留史。
    整表一次事务（半途死=链断，比半新半旧更糟）；config 出入均 JSON 序列化（坑 8）。"""
    tbl = f"`{dw_names()['dim']}`.`source`"
    now = _now_utc()
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(
            f"SELECT source_id, source_sk, effective_from, {', '.join(_SRC_CMP)}"
            f" FROM {tbl} WHERE effective_to IS NULL")
        cols = [c[0] for c in cur.description]
        current = {}
        for r in cur.fetchall():
            row = dict(zip(cols, r, strict=True))
            current[row["source_id"]] = row

        # 乱序回填守卫（坑 10 强制化，code review 发现 5）：拉链只进不退，dt 早于
        # 任一开放版本起点 = 倒挂区间 + 静默改写 as-of 历史 → 拒绝（回填须升序，细化 §6）
        if current:
            earliest_from = min(r["effective_from"] for r in current.values())
            if dt < earliest_from:
                raise DwProtectError(
                    f"dim.source 乱序回填拒绝：dt={dt} 早于开放版本起点 {earliest_from}"
                    "（回填须日期升序，坑 10）")

        def _insert(sid: int, new: dict) -> None:
            cur.execute(
                f"INSERT INTO {tbl} (source_id, {', '.join(_SRC_CMP)},"
                " effective_from, effective_to, etl_time)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s)",
                [sid, new["section_id"], new["name"], new["type"], new["url"],
                 new["parser"], json.dumps(new["config"]), new["weight"],
                 new["enabled"], new["note"], dt, now])

        def _same(old: dict, new: dict) -> bool:
            for f in _SRC_CMP:
                a = json.loads(old[f]) if f == "config" else old[f]
                if a != new[f]:
                    return False
            return True

        for s in Source.objects.all():
            new = {"section_id": s.section_id, "name": s.name, "type": s.type,
                   "url": s.url, "parser": s.parser, "config": s.config,
                   "weight": s.weight, "enabled": int(s.enabled), "note": s.note}
            old = current.pop(s.id, None)
            if old is None:                      # ① 无当前版本 → 插新 from=D
                _insert(s.id, new)
            elif not _same(old, new):            # ② 有且比对集变化
                if old["effective_from"] == dt:
                    # 同日变更：就地更新。close+insert 会撞 UNIQUE(source_id,
                    # effective_from) 且产生空区间 [D,D)（见 M2 台账 Ruling）。
                    cur.execute(
                        f"UPDATE {tbl} SET {', '.join(f'{f} = %s' for f in _SRC_CMP)},"
                        " etl_time = %s WHERE source_sk = %s",
                        [*(json.dumps(new[f]) if f == "config" else new[f]
                          for f in _SRC_CMP), now, old["source_sk"]])
                else:
                    cur.execute(
                        f"UPDATE {tbl} SET effective_to = %s WHERE source_sk = %s",
                        [dt, old["source_sk"]])
                    _insert(s.id, new)
            # ③ 无变化 → 不动
        for old in current.values():             # OLTP 缺席 → 当前版本关闭留史
            if old["effective_from"] == dt:
                # 同日开同日失（code review 发现 2）：关闭会产 [D,D) 退化区间
                # （分支②军规同禁）——该版本整段无效，撤销行
                cur.execute(f"DELETE FROM {tbl} WHERE source_sk = %s",
                            [old["source_sk"]])
            else:
                cur.execute(
                    f"UPDATE {tbl} SET effective_to = %s WHERE source_sk = %s",
                    [dt, old["source_sk"]])


def build_dim(dt: date) -> None:
    """DIM 四维表（细化 §4.2）：section 每日全量 / date 程序生成 / region 码表 / source SCD2。"""
    _build_dim_section(dt)
    _build_dim_date()
    _build_dim_region()
    _build_dim_source(dt)


def _source_asof_join(dim: str, alias: str) -> str:
    """dim.source as-of 解析 LEFT JOIN 片段（细化 §4.3）：当前版本 D ∈ [from,to) 或
    to IS NULL（s）；不中（首版本 from > D，理论不发生）回退该源最早版本（e），
    取值处 COALESCE(s.x, e.x)。"""
    return (f" LEFT JOIN `{dim}`.`source` s"
            f" ON s.source_id = {alias}.source_id AND s.effective_from <= {alias}.dt"
            f" AND (s.effective_to > {alias}.dt OR s.effective_to IS NULL)"
            f" LEFT JOIN `{dim}`.`source` e"
            f" ON e.source_id = {alias}.source_id AND e.effective_from ="
            f" (SELECT MIN(s2.effective_from) FROM `{dim}`.`source` s2"
            f" WHERE s2.source_id = {alias}.source_id)")


def _build_fetch_event_di(dt: date) -> None:
    """fetch_event_di（细化 §4.3）：FROM ods.fetch_log_di(dt=D) as-of 解析 dim.source
    取 source_sk/name/type，JOIN dim.section(dt=D) 取 slug；section_id 用 ods 冗余列
    （定案 #22，不猜归属）。date_sk 与 dim.date 同式（Python 侧算，T2 锚锁等值）。"""
    names = dw_names()
    tbl = f"`{names['dwd']}`.`fetch_event_di`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (fetch_log_id, dt, source_sk, source_id, section_id,"
            " section_slug, source_name, source_type, date_sk, status, items_new,"
            " items_dup, duration_ms, error, created_at, etl_time)"
            " SELECT f.fetch_log_id, f.dt, COALESCE(s.source_sk, e.source_sk),"
            " f.source_id, f.section_id, c.slug, COALESCE(s.name, e.name),"
            f" COALESCE(s.type, e.type), %s, f.status, f.items_new, f.items_dup,"
            " f.duration_ms, f.error, f.created_at, %s"
            f" FROM `{names['ods']}`.`fetch_log_di` f"
            + _source_asof_join(names["dim"], "f") +
            f" JOIN `{names['dim']}`.`section` c"
            " ON c.section_id = f.section_id AND c.dt = f.dt"
            " WHERE f.dt = %s",
            [dt.year * 10000 + dt.month * 100 + dt.day, _now_utc(), dt])


def _build_item_event_di(dt: date) -> None:
    """item_event_di（细化 §4.3）：FROM ods.item_df WHERE dt=D AND fetched_at ∈ [D,D+1)
    北京窗（E1 v1.1 勘误落地处，稳态快照/回填投影同一句收敛为当日入库）；
    source 维 as-of D 解析；降维属性原样透传。"""
    names = dw_names()
    tbl = f"`{names['dwd']}`.`item_event_di`"
    start, end = _day_bounds_utc(dt)
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (item_id, dt, section_id, section_slug, source_id,"
            " source_sk, source_name, date_sk, category, region, importance, status,"
            " relevant, duplicate_of_id, published_at, fetched_at, etl_time)"
            " SELECT i.item_id, i.dt, i.section_id, c.slug, i.source_id,"
            f" COALESCE(s.source_sk, e.source_sk), COALESCE(s.name, e.name), %s,"
            " i.category, i.region, i.importance,"
            " i.status, i.relevant, i.duplicate_of_id, i.published_at, i.fetched_at, %s"
            f" FROM `{names['ods']}`.`item_df` i"
            + _source_asof_join(names["dim"], "i") +
            f" JOIN `{names['dim']}`.`section` c"
            " ON c.section_id = i.section_id AND c.dt = i.dt"
            " WHERE i.dt = %s AND i.fetched_at >= %s AND i.fetched_at < %s",
            [dt.year * 10000 + dt.month * 100 + dt.day, _now_utc(), dt, start, end])


def build_dwd(dt: date) -> None:
    """DWD 两事实宽表（细化 §4.3）：fetch_event_di + item_event_di（各 DELETE+INSERT 同事务）。"""
    _build_fetch_event_di(dt)
    _build_item_event_di(dt)


def _build_section_stat_1d(dt: date) -> None:
    """section_stat_1d（细化 §4.4）：FROM dwd.fetch_event_di(dt=D) GROUP BY
    (dt, section_id)；item_cnt 左接 item_event_di(dt=D) 计数（缺侧 0——「有
    item 无 fetch」理论不发生，M5-T5 恒等锚同基）；纯计数/和，零比率列。"""
    names = dw_names()
    tbl = f"`{names['dws']}`.`section_stat_1d`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (dt, section_id, section_slug, fetch_cnt,"
            " fetch_ok_cnt, fetch_notmod_cnt, fetch_err_cnt, items_new_sum,"
            " items_dup_sum, item_cnt, ok_src_cnt, duration_sum_ms, etl_time)"
            " SELECT f.dt, f.section_id, MAX(f.section_slug), COUNT(*),"
            " SUM(f.status = 'ok'), SUM(f.status = 'not_modified'),"
            " SUM(f.status = 'error'), SUM(f.items_new), SUM(f.items_dup),"
            " COALESCE(i.cnt, 0),"
            " COUNT(DISTINCT CASE WHEN f.status IN ('ok','not_modified')"
            " THEN f.source_id END), SUM(f.duration_ms), %s"
            f" FROM `{names['dwd']}`.`fetch_event_di` f"
            f" LEFT JOIN (SELECT section_id, COUNT(*) cnt"
            f" FROM `{names['dwd']}`.`item_event_di` WHERE dt = %s"
            " GROUP BY section_id) i ON i.section_id = f.section_id"
            " WHERE f.dt = %s GROUP BY f.dt, f.section_id",
            [_now_utc(), dt, dt])


def _build_source_stat_1d(dt: date) -> None:
    """source_stat_1d（细化 §4.4）：GROUP BY (dt, source_id)；source_name 与
    section 冗余取 dwd 已解析值（as-of D，交接 §七：DWS 勿再 join dim）。"""
    names = dw_names()
    tbl = f"`{names['dws']}`.`source_stat_1d`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (dt, source_id, source_name, section_id,"
            " section_slug, fetch_cnt, fetch_ok_cnt, fetch_notmod_cnt,"
            " fetch_err_cnt, items_new_sum, items_dup_sum, duration_sum_ms,"
            " etl_time)"
            " SELECT dt, source_id, MAX(source_name), MAX(section_id),"
            " MAX(section_slug), COUNT(*), SUM(status = 'ok'),"
            " SUM(status = 'not_modified'), SUM(status = 'error'),"
            " SUM(items_new), SUM(items_dup), SUM(duration_ms), %s"
            f" FROM `{names['dwd']}`.`fetch_event_di`"
            " WHERE dt = %s GROUP BY dt, source_id",
            [_now_utc(), dt])


def build_dws(dt: date) -> None:
    """DWS 聚合表（细化 §4.4）：section_stat_1d（M4-T0）+ source_stat_1d（M4-T1）。"""
    _build_section_stat_1d(dt)
    _build_source_stat_1d(dt)


def _build_overview_1d(dt: date) -> None:
    """overview_1d（细化 §4.5）：四数字自 section_stat_1d(D) 派生，PK=(dt, section_slug)。"""
    names = dw_names()
    tbl = f"`{names['ads']}`.`overview_1d`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (dt, section_slug, captured, merged, kept,"
            " sources, etl_time)"
            " SELECT dt, section_slug, items_new_sum + items_dup_sum,"
            " items_dup_sum, items_new_sum, ok_src_cnt, %s"
            f" FROM `{names['dws']}`.`section_stat_1d` WHERE dt = %s",
            [_now_utc(), dt])


def _build_section_trend_7d(dt: date) -> None:
    """section_trend_7d（细化 §4.5）：窗 (D-7, D] SUM；ok_rate_7d=全版唯一落表
    比率，除零→NULL（S2，NULLIF）。"""
    names = dw_names()
    tbl = f"`{names['ads']}`.`section_trend_7d`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (dt, section_slug, captured_7d, merged_7d,"
            " kept_7d, item_cnt_7d, fetch_cnt_7d, ok_rate_7d, etl_time)"
            " SELECT %s, section_slug, SUM(items_new_sum + items_dup_sum),"
            " SUM(items_dup_sum), SUM(items_new_sum), SUM(item_cnt),"
            " SUM(fetch_cnt),"
            " (SUM(fetch_ok_cnt) + SUM(fetch_notmod_cnt))"
            " / NULLIF(SUM(fetch_cnt), 0), %s"
            f" FROM `{names['dws']}`.`section_stat_1d`"
            " WHERE dt > %s AND dt <= %s GROUP BY section_id, section_slug",
            [dt, _now_utc(), dt - timedelta(days=7), dt])


def _build_source_health_7d(dt: date) -> None:
    """source_health_7d（细化 §4.5）：窗 (D-7, D] per source；success=ok+notmod
    （§5 口径含 304）；冗余取 MAX(dws 已解析值)。"""
    names = dw_names()
    tbl = f"`{names['ads']}`.`source_health_7d`"
    with connection.cursor() as cur, transaction.atomic():
        cur.execute(f"DELETE FROM {tbl} WHERE dt = %s", [dt])
        cur.execute(
            f"INSERT INTO {tbl} (dt, source_id, source_name, section_slug,"
            " fetch_cnt_7d, success_cnt_7d, err_cnt_7d, ok_rate_7d,"
            " items_new_7d, etl_time)"
            " SELECT %s, source_id, MAX(source_name), MAX(section_slug),"
            " SUM(fetch_cnt), SUM(fetch_ok_cnt) + SUM(fetch_notmod_cnt),"
            " SUM(fetch_err_cnt),"
            " (SUM(fetch_ok_cnt) + SUM(fetch_notmod_cnt))"
            " / NULLIF(SUM(fetch_cnt), 0), SUM(items_new_sum), %s"
            f" FROM `{names['dws']}`.`source_stat_1d`"
            " WHERE dt > %s AND dt <= %s GROUP BY source_id",
            [dt, _now_utc(), dt - timedelta(days=7), dt])


def build_ads(dt: date) -> None:
    """ADS 三表（细化 §4.5）：overview_1d（M5-T0）+ section_trend_7d（M5-T1）
    + source_health_7d（M5-T2）。"""
    _build_overview_1d(dt)
    _build_section_trend_7d(dt)
    _build_source_health_7d(dt)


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
    """全流程（M5-T6 闭环）：ensure → 逐层 → dqc.check() → 任一步异常/DQC 失败
    → log + alerts.send(kind) + 上抛（命令层沿 M1 传导=退出码非零）；
    --stage 单层=调试路径不做对账（M5 Ruling 维持：单层常作分步构建原语，种子/
    局部态不满足恒等——复核走 manage.py dw_check，code review 发现 10）。"""
    from apps.dw.dqc import DwDqcError, check  # 顶引避环
    d = _resolve_date(dt)
    stages = STAGES if stage is None else [s for s in STAGES if s[0] == stage]
    if not stages:
        raise ValueError(f"未知层：{stage}（可选 {'/'.join(k for k, _ in STAGES)}）")
    cur_stage = "ensure"
    try:
        ensure_databases()   # 在告警 try 内（发现 3）：R1 无建库权等环境失败也发 build_failed
        ensure_ddl()
        for name, build in stages:
            cur_stage = name
            logger.info("dw stage=%s dt=%s 开始", name, d.isoformat())
            build(d)
            logger.info("dw stage=%s dt=%s 完成", name, d.isoformat())
        if stage is None:
            problems = check()
            if problems:
                raise DwDqcError(
                    f"DQC 对账失败 {len(problems)} 项：" + "；".join(problems[:5]))
    except DwProtectError as e:
        _alert("protect_refused", f"dt={d} {e}")
        raise
    except DwDqcError as e:
        _alert("dqc_mismatch", f"dt={d} {e}")
        raise
    except Exception as e:
        _alert("build_failed",
               f"dt={d} stage={cur_stage} {type(e).__name__}: {e}")
        raise


def _alert(kind: str, detail: str) -> None:
    """经模块属性调 alerts.send（测试 monkeypatch 缝）。"""
    logger.error("dw %s：%s", kind, detail)
    alerts.send(kind, detail[:800])
