"""dw 数仓分层测试（v2.4；测试组织=细化 §9：单文件分节，四类锚）。

M1-T4：dw_dbs 五库 fixture（自建自删，坑 7）+ seed helpers（时间注入）+ fetch 链幂等锚。
用例间清理=五库逐表 TRUNCATE；OLTP 侧由 transactional_db 的 flush 负责——
dw 测试一律走 transactional（TRUNCATE 隐式提交与 atomic 回滚互斥，坑 3）。
"""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from json import loads as json_loads

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone

from apps.api.api import REGION_GROUP_CODES
from apps.catalog.models import FetchLog, Item, Section, Source
from apps.catalog.query_services import today_overview
from apps.dw import alerts, dqc
from apps.dw.builder import DW_LIVE_DATE, DwProtectError, run
from apps.dw.dbnames import dw_names, ensure_databases
from apps.dw.ddl import ensure_ddl
from apps.dw.dqc import DwDqcError
from apps.dw.scheduling import register_dw_job

# ---- 时间注入：seed 一律给北京 aware 时刻，ORM 落 UTC（与生产同构） ----


def bj(y, mo, d, h=0, mi=0, s=0):
    return timezone.make_aware(
        datetime(y, mo, d, h, mi, s), timezone.get_default_timezone())


def bjd(d, h=0, mi=0):
    """date → 北京 aware 时刻（seed 注入用）。"""
    return bj(d.year, d.month, d.day, h, mi)


def naive_utc(dt):
    """raw SQL 参数与断言用的 naive UTC（pymysql 序列化丢 tzinfo，须先换算）。"""
    return dt.astimezone(UTC).replace(tzinfo=None)


# ---- seed helpers（细化 §9；fetched_at/created_at 是 auto_now_add，create 后 update 注入） ----


def mk_section(slug="ai", **kw):
    kw.setdefault("name", "AI 情报")
    return Section.objects.create(slug=slug, **kw)


def mk_source(section, name="源A", **kw):
    kw.setdefault("type", "rss")
    kw.setdefault("url", f"https://e.com/{name}")
    return Source.objects.create(section=section, name=name, **kw)


def mk_item(section, source=None, title="t", fetched_at=None, **kw):
    n = Item.objects.count()
    kw.setdefault("url", f"https://e.com/i/{n}")
    kw.setdefault("url_hash", f"h-{section.slug}-{n}")
    kw.setdefault("published_at", timezone.now())
    it = Item.objects.create(section=section, source=source, title=title, **kw)
    if fetched_at is not None:
        Item.objects.filter(pk=it.pk).update(fetched_at=fetched_at)
    return it


def mk_fetch_log(source, status="ok", items_new=0, items_dup=0, created_at=None,
                 error="", duration_ms=10):
    log = FetchLog.objects.create(
        source=source, status=status, items_new=items_new, items_dup=items_dup,
        error=error, duration_ms=duration_ms)
    if created_at is not None:
        FetchLog.objects.filter(pk=log.pk).update(created_at=created_at)
    return log


# ---- dw 侧查询 helper：库名 {ods}/{dim}/… 占位符运行期填 ----


def q(sql, params=None):
    with connection.cursor() as cur:
        cur.execute(sql.format(**dw_names()), params or ())
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def x(sql, params=None):
    """dw 侧手工写（测试造分区行等）。"""
    with connection.cursor() as cur:
        cur.execute(sql.format(**dw_names()), params or ())


# ---- 五库 fixture（细化 §9 / 坑 7：pytest-django 只建 default，dw 库自管） ----


@pytest.fixture(scope="module")
def dw_dbs(request, django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        request.addfinalizer(lambda: _drop_dbs(django_db_blocker))
        ensure_databases()
        ensure_ddl()
        yield


def _drop_dbs(blocker):
    with blocker.unblock():
        with connection.cursor() as cur:
            for db in dw_names().values():
                cur.execute(f"DROP DATABASE IF EXISTS `{db}`")


@pytest.fixture(autouse=True)
def dw_clean(dw_dbs, django_db_blocker):
    """用例间清理：五库逐表 TRUNCATE（结构不动）；设在 setup 期，免与 teardown 顺序耦合。"""
    with django_db_blocker.unblock():
        with connection.cursor() as cur:
            for db in dw_names().values():
                cur.execute(
                    "SELECT table_name FROM information_schema.tables"
                    " WHERE table_schema = %s", [db])
                for (tbl,) in cur.fetchall():
                    cur.execute(f"TRUNCATE TABLE `{db}`.`{tbl}`")
    yield


@pytest.fixture
def env(transactional_db):
    sec = mk_section()
    src = mk_source(sec)
    return sec, src


@pytest.fixture(autouse=True)
def _no_feishu(monkeypatch):
    """run() 失败路径（M5-T6 起）会真发飞书——默认拦传输；T3/T6 锚自装
    recorder 的 setattr 后装者胜（台账 Pre-flight Ruling）。"""
    monkeypatch.setattr(alerts, "_post", lambda url, payload: None)


_REAL_POST = alerts._post  # 导入期捕获真 _post：重试锚需回装真身（autouse 已替换）


# ---- M1-T4：fetch 链幂等锚（细化 §9-1） ----


class TestFetchLogDi:
    def test_fetch_chain_idempotent_two_runs(self, env):
        """北京窗 [D, D+1) 装数 + 两跑行数与抽样值不变；section_id 技术冗余（定案 #22）。"""
        sec, src = env
        D = DW_LIVE_DATE  # 稳态日跑 fetch 链（item 链此刻全量，不影响本表断言）
        mk_fetch_log(src, items_new=3, items_dup=1, created_at=bjd(D, 0, 0))
        mk_fetch_log(src, status="not_modified", created_at=bjd(D, 23, 59))
        mk_fetch_log(src, status="error", error="boom",
                     created_at=bjd(D - timedelta(days=1), 23, 59))
        mk_fetch_log(src, items_new=9, created_at=bjd(D + timedelta(days=1), 0, 0))
        run(dt=D, stage="ods")
        run(dt=D, stage="ods")
        rows = q("SELECT * FROM {ods}.fetch_log_di ORDER BY fetch_log_id")
        assert len(rows) == 2
        first, second = rows
        assert (first["items_new"], first["items_dup"]) == (3, 1)
        assert first["section_id"] == sec.id
        assert first["dt"] == D
        assert second["status"] == "not_modified"
        assert second["created_at"] == naive_utc(bjd(D, 23, 59))


# ---- M1-T5：item_df 稳态全量快照锚（细化 §9-1 + S1 开关） ----


class TestItemDfSteady:
    def test_steady_state_full_snapshot_idempotent(self, env):
        """dt >= DW_LIVE_DATE：命令时刻全量快照，不挑 fetched_at；生成列 SELECT 即读。"""
        sec, src = env
        D = DW_LIVE_DATE
        a = mk_item(sec, src, title="旧fetch也进全量",
                    fetched_at=bjd(D - timedelta(days=5), 10))
        b = mk_item(sec, src, title="当日fetch", fetched_at=bjd(D, 12),
                    extra={"region": "US"})
        run(dt=D, stage="ods")
        run(dt=D, stage="ods")
        rows = q("SELECT item_id, title, region, dt FROM {ods}.item_df ORDER BY item_id")
        assert [r["item_id"] for r in rows] == [a.id, b.id]
        assert {r["dt"] for r in rows} == {D}
        assert rows[1]["region"] == "US"


# ---- M1-T6：item_df 投影回填锚（细化 §4.1/§9-1；坑 4 边界） ----


class TestItemDfBackfill:
    def test_backfill_multi_day_ascending_projection(self, env):
        """dt < DW_LIVE_DATE：升序逐日回填，每日分区=当日入库行集；跨北京 0 点边界归位。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=2)
        d2 = DW_LIVE_DATE - timedelta(days=1)
        a = mk_item(sec, src, fetched_at=bjd(d1, 0, 0))                      # d1 左端（含）
        mk_item(sec, src, fetched_at=bjd(d1 - timedelta(days=1), 23, 59))    # 前一日 → 不进 d1
        c = mk_item(sec, src, fetched_at=bjd(d1, 12))
        e = mk_item(sec, src, fetched_at=bjd(d2, 8))
        for d in (d1, d2):  # 回填 = 逐日升序调 run（细化 §6）
            run(dt=d, stage="ods")
        run(dt=d1, stage="ods")  # 复跑 d1：分区替换不影响他日分区
        part1 = {r["item_id"] for r in q(
            "SELECT item_id FROM {ods}.item_df WHERE dt = %s", [d1])}
        part2 = {r["item_id"] for r in q(
            "SELECT item_id FROM {ods}.item_df WHERE dt = %s", [d2])}
        assert part1 == {a.id, c.id}
        assert part2 == {e.id}


class TestLiveDateConfig:
    def test_live_date_from_config_overrides_constant(self, env, monkeypatch):
        """live_date 配置化（code review 发现 8）：dw.yaml live_date 优先于代码常量
        ——配置晚于常量时，常量之后的日子仍走投影（旧行为=全表快照）。"""
        import apps.dw.scheduling as sched
        monkeypatch.setattr(sched, "load_dw_config",
                            lambda base_dir=None: {"live_date": "2099-01-01"})
        sec, src = env
        D = DW_LIVE_DATE
        inside = mk_item(sec, src, fetched_at=bjd(D, 1))
        mk_item(sec, src, fetched_at=bjd(D + timedelta(days=1), 1))  # 窗外
        run(dt=D, stage="ods")
        part = {r["item_id"] for r in q(
            "SELECT item_id FROM {ods}.item_df WHERE dt = %s", [D])}
        assert part == {inside.id}          # 投影：仅窗内（旧=常量快照含 2 行）

    def test_live_date_invalid_falls_back_to_constant(self, env, monkeypatch):
        """live_date 非法值 → warning 回落模块常量（快照分支照旧）。"""
        import apps.dw.scheduling as sched
        monkeypatch.setattr(sched, "load_dw_config",
                            lambda base_dir=None: {"live_date": "not-a-date"})
        sec, src = env
        D = DW_LIVE_DATE
        mk_item(sec, src, fetched_at=bjd(D, 1))
        mk_item(sec, src, fetched_at=bjd(D + timedelta(days=1), 1))  # 常量快照=全表
        run(dt=D, stage="ods")
        n = len(q("SELECT item_id FROM {ods}.item_df WHERE dt = %s", [D]))
        assert n == 2                       # 回落常量 → D>=常量 → 快照全表


# ---- M1-T7：双链重跑保护锚（细化 §9-3 / R5 / #27） ----


def _mk_old_fetch_partition(src, sec, D, fid=99901):
    x("INSERT INTO {ods}.fetch_log_di (fetch_log_id, source_id, section_id, status,"
      " items_new, items_dup, duration_ms, error, created_at, dt, etl_time)"
      " VALUES (%s, %s, %s, 'ok', 0, 0, 0, '', '2026-01-01 00:00:00', %s,"
      " '2026-01-01 00:00:00')", [fid, src.id, sec.id, D])


def _mk_old_item_partition(sec, D, iid=99901):
    # entities 的 '{}' 经参数传——字面量花括号会撞 q/x 的 .format 库名占位符
    x("INSERT INTO {ods}.item_df (item_id, section_id, url, url_hash, title, entities,"
      " summary_zh, content_snip, extra, published_at, fetched_at, updated_at, status,"
      " dt, etl_time) VALUES (%s, %s, 'https://e.com/old', 'h-old', '旧行', %s, '', '',"
      " %s, '2026-01-01 00:00:00', '2026-01-01 00:00:00', '2026-01-01 00:00:00',"
      " 'processed', %s, '2026-01-01 00:00:00')", [iid, sec.id, "{}", "{}", D])


class TestRerunProtection:
    DT_OLD = DW_LIVE_DATE - timedelta(days=10)       # 早于一切 OLTP 行
    DT_EARLIEST = DW_LIVE_DATE - timedelta(days=3)   # OLTP 最早行（北京日）

    def _seed_earliest(self, sec, src):
        mk_fetch_log(src, created_at=bjd(self.DT_EARLIEST, 10))
        mk_item(sec, src, fetched_at=bjd(self.DT_EARLIEST, 10))

    def test_reject_fetch_chain_when_partition_has_rows(self, env):
        """dt 早于 fetch 链最早行 + 分区已有行 → 抛 DwProtectError 且分区原样。"""
        sec, src = env
        self._seed_earliest(sec, src)
        _mk_old_fetch_partition(src, sec, self.DT_OLD)
        with pytest.raises(DwProtectError):
            run(dt=self.DT_OLD, stage="ods")
        assert len(q("SELECT fetch_log_id FROM {ods}.fetch_log_di WHERE dt = %s",
                     [self.DT_OLD])) == 1

    def test_reject_item_chain_when_partition_has_rows(self, env):
        """fetch 分区空放行后，item 分区有行 → item 链抛错且分区原样。"""
        sec, src = env
        self._seed_earliest(sec, src)
        _mk_old_item_partition(sec, self.DT_OLD)
        with pytest.raises(DwProtectError):
            run(dt=self.DT_OLD, stage="ods")
        assert len(q("SELECT item_id FROM {ods}.item_df WHERE dt = %s",
                     [self.DT_OLD])) == 1

    def test_allow_when_partition_empty(self, env):
        """同 dt 早于最早行但分区空 → 放行（DELETE 0 行无损失）。"""
        sec, src = env
        self._seed_earliest(sec, src)
        run(dt=self.DT_OLD, stage="ods")  # 不抛
        assert q("SELECT * FROM {ods}.fetch_log_di WHERE dt = %s", [self.DT_OLD]) == []
        assert q("SELECT * FROM {ods}.item_df WHERE dt = %s", [self.DT_OLD]) == []


# ---- M2-T0：dim.section 每日全量小维表锚（细化 §9-1 幂等） ----


class TestDimSection:
    def test_daily_full_snapshot_idempotent(self, env):
        """seed 3 版块 → --stage dim 后 3 行；两跑行数与抽样值不变（每日全量，无拉链）。"""
        sec, src = env
        pol = mk_section("policy", name="出海政策", layout="geo",
                         heat_half_life_hours=720,
                         default_source_weight=Decimal("1.20"),
                         weight_min=Decimal("0.30"), weight_max=Decimal("2.50"))
        mk_section("payment", name="支付动态")
        D = DW_LIVE_DATE
        run(dt=D, stage="dim")
        run(dt=D, stage="dim")
        rows = q("SELECT * FROM {dim}.section WHERE dt = %s ORDER BY section_id", [D])
        assert len(rows) == 3
        pol_row = next(r for r in rows if r["section_id"] == pol.id)
        assert (pol_row["slug"], pol_row["name"], pol_row["layout"]) == (
            "policy", "出海政策", "geo")
        assert (pol_row["heat_half_life_hours"], pol_row["default_source_weight"],
                pol_row["weight_min"], pol_row["weight_max"]) == (
            720, Decimal("1.20"), Decimal("0.30"), Decimal("2.50"))
        assert pol_row["enabled"] == 1
        assert {r["dt"] for r in rows} == {D}


# ---- M2-T1：dim.date 程序生成锚（细化 §9-1 三态：首生成边界 / 复跑零新增 / 空库不生成） ----


def dim_date_hi(earliest_year: int) -> date:
    """dim.date 上界期望：max(最早年, 当前年) 的次年 12-31（OCR #2 修正后口径）。"""
    return date(max(earliest_year, timezone.localdate().year) + 1, 12, 31)


class TestDimDate:
    def test_first_generation_boundaries(self, env):
        """最早行（ods 分区 2026-09-15 比 OLTP 2026-10-08 更早，取全局 MIN）
        → 生成 2026-01-01..上界（max(最早年,当前年) 次年末；2026 年内跑=2027-12-31）；
        date_sk=YYYYMMDD、weekday 1=周一（isoweekday）、year_month/week/quarter 全列正确。"""
        sec, src = env
        _mk_old_fetch_partition(src, sec, date(2026, 9, 15))   # ods 侧探测源（dt）
        mk_item(sec, src, fetched_at=bj(2026, 10, 8, 10))      # OLTP 侧探测源（fetched_at）
        run(dt=DW_LIVE_DATE, stage="dim")
        hi = dim_date_hi(2026)
        agg = q("SELECT MIN(date_value) lo, MAX(date_value) hi,"
                " COUNT(*) n FROM {dim}.date")[0]
        assert (agg["lo"], agg["hi"], agg["n"]) == (
            date(2026, 1, 1), hi, (hi - date(2026, 1, 1)).days + 1)
        for d in (date(2026, 1, 1), date(2026, 11, 6), hi):
            r = q("SELECT * FROM {dim}.date WHERE date_value = %s", [d])[0]
            iso = d.isocalendar()
            assert (r["date_sk"], r["year"], r["quarter"], r["month"], r["day"],
                    r["week_of_year"], r["weekday"], r["is_weekend"], r["year_month"]) == (
                d.year * 10000 + d.month * 100 + d.day, d.year, (d.month - 1) // 3 + 1,
                d.month, d.day, iso[1], d.isoweekday(),
                int(d.isoweekday() >= 6), f"{d.year:04d}-{d.month:02d}")

    def test_upper_bound_tracks_current_year(self, env):
        """上界随当前年前移（OCR #2）：最早行 2024 → 旧实现止于 2025-12-31 缺当前日期；
        修正后覆盖到 max(2024,当前年) 次年末，且含今天。"""
        sec, src = env
        _mk_old_fetch_partition(src, sec, date(2024, 9, 15))
        mk_item(sec, src, fetched_at=bj(2024, 10, 8, 10))
        run(dt=DW_LIVE_DATE, stage="dim")
        assert q("SELECT MAX(date_value) hi FROM {dim}.date")[0]["hi"] == dim_date_hi(2024)
        assert q("SELECT 1 t FROM {dim}.date WHERE date_value = %s",
                 [timezone.localdate()]) != []

    def test_rerun_zero_new_rows(self, env):
        """复跑幂等补齐：行数与 MAX(date_sk) 不变（WHERE NOT EXISTS 零新增）。"""
        sec, src = env
        mk_item(sec, src, fetched_at=bj(2026, 10, 8, 10))
        run(dt=DW_LIVE_DATE, stage="dim")
        before = q("SELECT COUNT(*) n, MAX(date_sk) mx FROM {dim}.date")[0]
        run(dt=DW_LIVE_DATE, stage="dim")
        after = q("SELECT COUNT(*) n, MAX(date_sk) mx FROM {dim}.date")[0]
        assert after == before
        assert before["n"] == (dim_date_hi(2026) - date(2026, 1, 1)).days + 1

    def test_empty_db_no_generation(self, env):
        """探测不到任何行（空库）→ 不生成（定案 #21）。"""
        run(dt=DW_LIVE_DATE, stage="dim")
        assert q("SELECT * FROM {dim}.date") == []


# ---- M2-T2：dim.region 码表锚（行集 24 + geo_group 值域 + 单码组=自身；定案 #20） ----


class TestDimRegion:
    def test_rowset_full_and_geo_groups(self, env):
        """行数=Item.REGIONS（2026-11-13 加 GB/MX/AU 后 27）；geo_group=REGION_GROUP_CODES
        反查（CN/US 不在码表=自身，EU 为组键收编 GB；值域恰=码表键集∪单码组）；
        name_cn 手工同源前端 REGION_CN（抽样锚）。"""
        run(dt=DW_LIVE_DATE, stage="dim")
        rows = q("SELECT * FROM {dim}.region ORDER BY region_code")
        assert len(rows) == len(Item.REGIONS)
        assert {r["region_code"] for r in rows} == set(Item.REGIONS)
        rev = {c: g for g, codes in REGION_GROUP_CODES.items() for c in codes}
        by = {r["region_code"]: r for r in rows}
        for code, r in by.items():
            assert r["geo_group"] == rev.get(code, code)
        assert {r["geo_group"] for r in rows} == set(REGION_GROUP_CODES) | {"CN", "US"}
        assert (by["CN"]["geo_group"], by["US"]["geo_group"], by["EU"]["geo_group"]) == (
            "CN", "US", "EU")
        assert by["CN"]["name_cn"] == "国内"
        assert by["RW"]["name_cn"] == "卢旺达"
        assert by["INT"]["name_cn"] == "国际组织"
        assert by["OTHER"]["name_cn"] == "其他"


# ---- M2-T3：dim.source SCD2 拉链锚（细化 §9-2 三态 + 幂等；坑 5/10） ----


class TestDimSourceScd2:
    def test_weight_change_closes_old_opens_new(self, env):
        """改 weight：旧版本 to=D2 关闭留史、新版本 from=D2 开启（[from,to) 左闭右开）；
        九字段随版本快照（config JSON 参数化传参，坑 8）。"""
        sec, src = env
        src.config = {"k": 1}
        src.note = "备注X"
        src.save()
        d1 = DW_LIVE_DATE - timedelta(days=1)
        d2 = DW_LIVE_DATE
        run(dt=d1, stage="dim")
        src.weight = Decimal("1.50")
        src.save()
        run(dt=d2, stage="dim")
        rows = q("SELECT * FROM {dim}.source WHERE source_id = %s"
                 " ORDER BY effective_from", [src.id])
        assert len(rows) == 2
        v1, v2 = rows
        assert (v1["effective_from"], v1["effective_to"]) == (d1, d2)
        assert v1["weight"] == Decimal("1.00")
        assert (v1["name"], v1["type"], v1["parser"], v1["note"],
                v1["section_id"]) == ("源A", "rss", "", "备注X", sec.id)
        assert json_loads(v1["config"]) == {"k": 1}
        assert (v2["effective_from"], v2["effective_to"]) == (d2, None)
        assert v2["weight"] == Decimal("1.50")
        assert v2["source_sk"] != v1["source_sk"]

    def test_no_change_zero_new_versions(self, env):
        """无变化跨日重跑 + 同日复跑：零新版本；首版本 from=最早回填日（升序首跑日）。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=2)
        d2 = DW_LIVE_DATE - timedelta(days=1)
        run(dt=d1, stage="dim")
        run(dt=d2, stage="dim")
        run(dt=d2, stage="dim")
        rows = q("SELECT * FROM {dim}.source WHERE source_id = %s", [src.id])
        assert len(rows) == 1
        assert (rows[0]["effective_from"], rows[0]["effective_to"]) == (d1, None)

    def test_deleted_source_closed_history_kept(self, env):
        """删源：当前版本 to=D2 关闭留史，不插新版本（OLTP 缺席→关闭）。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=1)
        d2 = DW_LIVE_DATE
        run(dt=d1, stage="dim")
        sid = src.id          # delete() 后 Django 置 pk=None，先留痕
        src.delete()
        run(dt=d2, stage="dim")
        rows = q("SELECT * FROM {dim}.source WHERE source_id = %s", [sid])
        assert len(rows) == 1
        assert (rows[0]["effective_from"], rows[0]["effective_to"]) == (d1, d2)

    def test_same_day_change_updates_in_place(self, env):
        """同日（当前版本 from=D）再变更：就地更新——close+insert 会撞
        UNIQUE(source_id, effective_from) 且产生空区间 [D,D)（Ruling 见台账）。"""
        sec, src = env
        D = DW_LIVE_DATE
        run(dt=D, stage="dim")
        src.weight = Decimal("1.80")
        src.save()
        run(dt=D, stage="dim")
        rows = q("SELECT * FROM {dim}.source WHERE source_id = %s", [src.id])
        assert len(rows) == 1
        assert (rows[0]["effective_from"], rows[0]["effective_to"]) == (D, None)
        assert rows[0]["weight"] == Decimal("1.80")

    def test_same_day_absent_retracts_version(self, env):
        """同日删除（code review 发现 2）：当日开的版本当日源消失 → 撤销该行
        ——旧行为产出 [D,D) 退化区间（分支②明令禁止的形态）。"""
        sec, src = env
        D = DW_LIVE_DATE
        run(dt=D, stage="dim")
        sid = src.id
        src.delete()
        run(dt=D, stage="dim")
        assert q("SELECT * FROM {dim}.source WHERE source_id = %s", [sid]) == []

    def test_out_of_order_backfill_refused(self, env):
        """乱序回填守卫（code review 发现 5；坑 10 强制化）：dt 早于开放版本
        effective_from 的 dim 构建 → DwProtectError（旧行为静默产出倒挂区间）。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=1)
        d2 = DW_LIVE_DATE
        run(dt=d2, stage="dim")
        src.weight = Decimal("1.50")
        src.save()
        with pytest.raises(DwProtectError):
            run(dt=d1, stage="dim")


# ---- M2 程末：run() 自带 DDL 保险（新环境首跑零手工步骤） ----


class TestRunEnsuresDdl:
    def test_run_recreates_missing_dim_db(self, env):
        """run() = ensure_databases + ensure_ddl：全新库（表未建）首跑即建表装数
        ——生产首跑/回填循环不依赖任何手工 DDL 步骤（台账 Ruling）。"""
        sec, src = env
        x("DROP DATABASE IF EXISTS `{dim}`")   # 库名走 dw_names 派生（模块自规）
        run(dt=DW_LIVE_DATE, stage="dim")
        assert len(q("SELECT * FROM {dim}.section WHERE dt = %s",
                     [DW_LIVE_DATE])) == 1


# ---- M3-T0：dwd.fetch_event_di 粒度/幂等锚（细化 §4.3） ----


class TestDwdFetchEventDi:
    def test_granularity_and_idempotent(self, env):
        """行数=当日 fetch_log_di 行数（跨日行不进）、PK=fetch_log_id；as-of 命中
        取 source_sk/name/type，section_slug 取 dim.section(dt=D)；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        a = mk_fetch_log(src, items_new=3, items_dup=1, created_at=bjd(D, 0, 0))
        b = mk_fetch_log(src, status="not_modified", created_at=bjd(D, 23, 59))
        mk_fetch_log(src, created_at=bjd(D - timedelta(days=1), 23, 59))       # 前日行
        mk_fetch_log(src, items_new=9, created_at=bjd(D + timedelta(days=1), 0, 0))  # 次日行
        run(dt=D, stage="ods")
        run(dt=D, stage="dim")
        run(dt=D, stage="dwd")
        run(dt=D, stage="dwd")
        rows = q("SELECT * FROM {dwd}.fetch_event_di ORDER BY fetch_log_id")
        assert [r["fetch_log_id"] for r in rows] == [a.id, b.id]
        first, second = rows
        sk = q("SELECT source_sk FROM {dim}.source WHERE source_id = %s"
               " AND effective_to IS NULL", [src.id])[0]["source_sk"]
        assert first["source_sk"] == sk
        assert (first["source_name"], first["source_type"]) == ("源A", "rss")
        assert (first["section_id"], first["section_slug"]) == (sec.id, "ai")
        assert first["date_sk"] == D.year * 10000 + D.month * 100 + D.day
        assert (first["items_new"], first["items_dup"], first["status"]) == (3, 1, "ok")
        assert second["status"] == "not_modified"
        assert {r["dt"] for r in rows} == {D}


# ---- M3-T1：dwd.item_event_di 当日入库收敛锚（E1 北京窗，细化 §4.3） ----


class TestDwdItemEventDi:
    def test_steady_snapshot_converges_to_window(self, env):
        """快照分区含全量行（102=90 陈旧+10 当日+2 窗外），靠 fetched_at ∈ [D,D+1)
        北京窗收敛为恰 10 行——含北京 0:00 左界与凌晨 7:30 归位（E1 勘误落地处，
        稳态/回填同一句）；两跑幂等；region/importance 透传。"""
        sec, src = env
        D = DW_LIVE_DATE
        # bulk_create 在 MySQL 不回填 pk（仅 PG/MariaDB 10.5+）——按 URL 前缀定位
        Item.objects.bulk_create([
            Item(section=sec, source=src, title=f"陈旧-{i}",
                 url=f"https://e.com/b/{D.isoformat()}/{i}",
                 url_hash=f"h-b-{D.isoformat()}-{i}",
                 published_at=timezone.now())
            for i in range(90)])
        Item.objects.filter(url__startswith=f"https://e.com/b/{D.isoformat()}/"
                            ).update(fetched_at=bjd(D - timedelta(days=5), 10))
        win_times = [bjd(D, 0, 0), bjd(D, 7, 30), bjd(D, 15, 59)] + [
            bjd(D, 3 + i) for i in range(7)]
        keep = []
        for i, t in enumerate(win_times):
            kw = {"extra": {"region": "US"}, "importance": 5} if i == 1 else {}
            keep.append(mk_item(sec, src, fetched_at=t, **kw))
        mk_item(sec, src, fetched_at=bjd(D + timedelta(days=1), 0, 0))  # 右界外
        mk_item(sec, src, fetched_at=bjd(D - timedelta(days=3), 10))    # 深窗久
        run(dt=D, stage="ods")
        assert q("SELECT COUNT(*) n FROM {ods}.item_df WHERE dt = %s",
                 [D])[0]["n"] == 102
        run(dt=D, stage="dim")
        run(dt=D, stage="dwd")
        run(dt=D, stage="dwd")
        rows = q("SELECT item_id, fetched_at, region, importance, section_slug"
                 " FROM {dwd}.item_event_di ORDER BY item_id")
        assert {r["item_id"] for r in rows} == {o.id for o in keep}
        assert len(rows) == 10
        left = next(r for r in rows if r["item_id"] == keep[0].id)
        assert left["fetched_at"] == naive_utc(bjd(D, 0, 0))
        reg = next(r for r in rows if r["item_id"] == keep[1].id)
        assert (reg["region"], reg["importance"]) == ("US", 5)
        assert {r["section_slug"] for r in rows} == {"ai"}

    def test_backfill_partition_same_statement(self, env):
        """回填分区（dt < 上线日，投影行集=当日入库）同句装数：行集恰等、跨日行不混入。"""
        sec, src = env
        d = DW_LIVE_DATE - timedelta(days=2)
        a = mk_item(sec, src, fetched_at=bjd(d, 0, 0))
        b = mk_item(sec, src, fetched_at=bjd(d, 20, 0))
        mk_item(sec, src, fetched_at=bjd(d - timedelta(days=1), 23, 59))  # 前日 → 不进 d
        run(dt=d, stage="ods")
        run(dt=d, stage="dim")
        run(dt=d, stage="dwd")
        run(dt=d, stage="dwd")
        rows = q("SELECT item_id FROM {dwd}.item_event_di")
        assert {r["item_id"] for r in rows} == {a.id, b.id}


# ---- M3-T2：冗余/时点一致锚（两表收口卡，细化 §4.3 冗余清单） ----


class TestDwdConsistency:
    def test_source_attrs_asof_both_sides(self, env):
        """source_name/type 与 dim.source as-of D 版本严格一致：改名跨日，D 落新旧版本两侧。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=1)
        d2 = DW_LIVE_DATE
        src.name = "旧名"
        src.save()
        mk_fetch_log(src, created_at=bjd(d1, 10))
        run(dt=d1, stage="ods")
        run(dt=d1, stage="dim")
        run(dt=d1, stage="dwd")
        src.name = "新名"
        src.save()
        mk_fetch_log(src, created_at=bjd(d2, 10))
        run(dt=d2, stage="ods")
        run(dt=d2, stage="dim")
        run(dt=d2, stage="dwd")
        for d, want in ((d1, "旧名"), (d2, "新名")):
            row = q("SELECT source_name, source_type FROM {dwd}.fetch_event_di"
                    " WHERE dt = %s", [d])[0]
            ver = q("SELECT name, type FROM {dim}.source WHERE source_id = %s"
                    " AND effective_from <= %s AND (effective_to > %s"
                    " OR effective_to IS NULL)", [src.id, d, d])[0]
            assert (row["source_name"], row["source_type"]) == (
                ver["name"], ver["type"])
            assert row["source_name"] == want

    def test_section_slug_and_date_sk_consistency(self, env):
        """section_slug ↔ dim.section(dt=D)（跨日改名两侧行各对）；date_sk ↔
        dim.date.date_value=D（两表）。"""
        sec, src = env
        d1 = DW_LIVE_DATE - timedelta(days=1)
        d2 = DW_LIVE_DATE
        mk_fetch_log(src, created_at=bjd(d1, 10))
        mk_item(sec, src, fetched_at=bjd(d1, 12))
        run(dt=d1, stage="ods")
        run(dt=d1, stage="dim")
        run(dt=d1, stage="dwd")
        sec.slug = "ai2"
        sec.save()
        mk_fetch_log(src, created_at=bjd(d2, 10))
        mk_item(sec, src, fetched_at=bjd(d2, 12))
        run(dt=d2, stage="ods")
        run(dt=d2, stage="dim")
        run(dt=d2, stage="dwd")
        for d, want in ((d1, "ai"), (d2, "ai2")):
            fed = q("SELECT section_slug, date_sk FROM {dwd}.fetch_event_di"
                    " WHERE dt = %s", [d])[0]
            ied = q("SELECT section_slug, date_sk FROM {dwd}.item_event_di"
                    " WHERE dt = %s", [d])[0]
            dsl = q("SELECT slug FROM {dim}.section WHERE dt = %s"
                    " AND section_id = %s", [d, sec.id])[0]["slug"]
            dsk = q("SELECT date_sk FROM {dim}.date WHERE date_value = %s",
                    [d])[0]["date_sk"]
            assert fed["section_slug"] == ied["section_slug"] == dsl == want
            assert fed["date_sk"] == ied["date_sk"] == dsk

    def test_scd2_miss_falls_back_to_earliest_version(self, env):
        """拉链不中（手造首版本 from > D——细化 §4.3「理论不发生」分支）→
        source_sk/name/type 回退该源最早版本（两表同路径）。"""
        sec, src = env
        D = DW_LIVE_DATE
        run(dt=D, stage="dim")  # 先建 dim@D（「未来源」此刻不存在，手造链不被重建）
        fut = mk_source(sec, name="未来源")
        x("INSERT INTO {dim}.source (source_id, section_id, name, type, url, parser,"
          " config, weight, enabled, note, effective_from, effective_to, etl_time)"
          " VALUES (%s, %s, '手造首版本', 'search', 'https://e.com/fut', '', %s, 1.00, 1,"
          " '', %s, NULL, '2026-01-01 00:00:00')",
          [fut.id, sec.id, "{}", D + timedelta(days=3)])
        sk = q("SELECT source_sk FROM {dim}.source WHERE source_id = %s",
               [fut.id])[0]["source_sk"]
        mk_fetch_log(fut, created_at=bjd(D, 10))
        mk_item(sec, fut, fetched_at=bjd(D, 12))
        run(dt=D, stage="ods")
        run(dt=D, stage="dwd")  # 不再跑 dim：手造链（from>D）不得被 OLTP 重建覆盖
        fed = q("SELECT source_sk, source_name, source_type FROM {dwd}.fetch_event_di"
                " WHERE source_id = %s", [fut.id])[0]
        ied = q("SELECT source_sk, source_name FROM {dwd}.item_event_di"
                " WHERE source_id = %s", [fut.id])[0]
        assert (fed["source_sk"], fed["source_name"], fed["source_type"]) == (
            sk, "手造首版本", "search")
        assert (ied["source_sk"], ied["source_name"]) == (sk, "手造首版本")


# ---- M4-T0：dws.section_stat_1d 版块日聚合锚（细化 §4.4，分子分母军规） ----


class TestDwsSectionStat:
    def test_agg_and_idempotent(self, env):
        """版块×天聚合：fetch_cnt/三值拆分计数/items 两和/ok_src_cnt 去重计数/
        duration 累计；item_cnt 来自 item_event_di 计数（有 fetch 无 item 的
        版块=0，COALESCE 缺侧）；跨日行不进；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        sec2 = mk_section(slug="policy", name="政策")
        src2 = mk_source(sec, name="源B")
        src3 = mk_source(sec2, name="源C")
        mk_fetch_log(src, items_new=3, items_dup=1, duration_ms=100,
                     created_at=bjd(D, 1))
        mk_fetch_log(src, status="error", duration_ms=50, created_at=bjd(D, 2))
        mk_fetch_log(src2, status="not_modified", duration_ms=30,
                     created_at=bjd(D, 3))
        mk_fetch_log(src3, items_new=2, duration_ms=10, created_at=bjd(D, 4))
        mk_fetch_log(src, created_at=bjd(D - timedelta(days=1), 23))  # 前日行
        for h in (0, 7, 12, 23):
            mk_item(sec, src, fetched_at=bjd(D, h, 30))
        mk_item(sec, src, fetched_at=bjd(D - timedelta(days=1), 10))  # 前日条目
        run(dt=D, stage="ods")
        run(dt=D, stage="dim")
        run(dt=D, stage="dwd")
        run(dt=D, stage="dws")
        run(dt=D, stage="dws")
        rows = {r["section_id"]: r for r in q(
            "SELECT * FROM {dws}.section_stat_1d")}
        assert set(rows) == {sec.id, sec2.id}
        assert all(r["dt"] == D for r in rows.values())
        a = rows[sec.id]
        assert (a["section_slug"], a["fetch_cnt"], a["fetch_ok_cnt"],
                a["fetch_notmod_cnt"], a["fetch_err_cnt"]) == ("ai", 3, 1, 1, 1)
        assert (a["items_new_sum"], a["items_dup_sum"], a["item_cnt"],
                a["ok_src_cnt"], a["duration_sum_ms"]) == (3, 1, 4, 2, 180)
        b = rows[sec2.id]
        assert (b["section_slug"], b["fetch_cnt"], b["fetch_ok_cnt"],
                b["fetch_notmod_cnt"], b["fetch_err_cnt"], b["items_new_sum"],
                b["items_dup_sum"], b["item_cnt"], b["ok_src_cnt"],
                b["duration_sum_ms"]) == ("policy", 1, 1, 0, 0, 2, 0, 0, 1, 10)


# ---- M4-T1：dws.source_stat_1d 源日聚合锚（细化 §4.4；成功口径含 304） ----


class TestDwsSourceStat:
    def test_agg_and_idempotent(self, env):
        """源×天聚合：三值拆分计数（not_modified 独立列——成功口径含 304，
        细化 §5）/items 两和/duration 累计；source_name 与 section 冗余取
        dwd 已解析值（as-of，交接 §七：勿再 join dim）；跨日行不进；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        src2 = mk_source(sec, name="源B")
        mk_fetch_log(src, items_new=3, items_dup=1, duration_ms=100,
                     created_at=bjd(D, 1))
        mk_fetch_log(src, status="not_modified", duration_ms=20,
                     created_at=bjd(D, 2))
        mk_fetch_log(src, status="error", duration_ms=50, created_at=bjd(D, 3))
        mk_fetch_log(src2, items_new=2, duration_ms=10, created_at=bjd(D, 4))
        mk_fetch_log(src2, status="not_modified",
                     created_at=bjd(D - timedelta(days=1), 23))  # 前日行
        mk_item(sec, src, fetched_at=bjd(D, 5))
        run(dt=D, stage="ods")
        run(dt=D, stage="dim")
        run(dt=D, stage="dwd")
        run(dt=D, stage="dws")
        run(dt=D, stage="dws")
        rows = {r["source_id"]: r for r in q("SELECT * FROM {dws}.source_stat_1d")}
        assert set(rows) == {src.id, src2.id}
        assert all(r["dt"] == D for r in rows.values())
        a = rows[src.id]
        assert (a["source_name"], a["section_id"], a["section_slug"]) == (
            "源A", sec.id, "ai")
        assert (a["fetch_cnt"], a["fetch_ok_cnt"], a["fetch_notmod_cnt"],
                a["fetch_err_cnt"], a["items_new_sum"], a["items_dup_sum"],
                a["duration_sum_ms"]) == (3, 1, 1, 1, 3, 1, 170)
        b = rows[src2.id]
        assert (b["source_name"], b["fetch_cnt"], b["fetch_ok_cnt"],
                b["fetch_notmod_cnt"], b["fetch_err_cnt"], b["items_new_sum"],
                b["items_dup_sum"], b["duration_sum_ms"]) == (
            "源B", 1, 1, 0, 0, 2, 0, 10)


# ---- M4-T2：聚合对账锚 + 分子分母军规断言（收口卡，任务清单 §M4） ----


class TestDwsConsistency:
    def test_recompute_matches_both_tables(self, env):
        """聚合对账锚：测试内对 dwd 两明细独立现算 GROUP BY，与两 DWS 表
        逐字段相等（etl_time 除外）+ 行集一致——多版块/多源/多状态/跨两日。"""
        sec, src = env
        D1 = DW_LIVE_DATE - timedelta(days=1)
        D2 = DW_LIVE_DATE
        sec2 = mk_section(slug="policy", name="政策")
        src2 = mk_source(sec, name="源B")
        src3 = mk_source(sec2, name="源C")
        for D in (D1, D2):
            mk_fetch_log(src, items_new=2, items_dup=1, duration_ms=100,
                         created_at=bjd(D, 1))
            mk_fetch_log(src, status="not_modified", duration_ms=20,
                         created_at=bjd(D, 2))
            mk_fetch_log(src2, status="error", items_new=1, duration_ms=40,
                         created_at=bjd(D, 3))
            mk_fetch_log(src3, items_new=5, items_dup=2, duration_ms=70,
                         created_at=bjd(D, 4))
            mk_item(sec, src, fetched_at=bjd(D, 5))
            mk_item(sec, src, fetched_at=bjd(D, 6))
            mk_item(sec2, src3, fetched_at=bjd(D, 7))
            run(dt=D, stage="ods")
            run(dt=D, stage="dim")
            run(dt=D, stage="dwd")
            run(dt=D, stage="dws")

        def by_key(sql, key, params=None):
            rows = q(sql, params)
            return {tuple(r[k] for k in key): r for r in rows}

        item_cnt = {tuple(r[k] for k in ("dt", "section_id")): r["c"] for r in q(
            "SELECT dt, section_id, COUNT(*) c FROM {dwd}.item_event_di"
            " GROUP BY dt, section_id")}
        want_sec = by_key(
            "SELECT f.dt, f.section_id, MAX(f.section_slug) section_slug,"
            " COUNT(*) fetch_cnt, SUM(f.status = 'ok') fetch_ok_cnt,"
            " SUM(f.status = 'not_modified') fetch_notmod_cnt,"
            " SUM(f.status = 'error') fetch_err_cnt,"
            " SUM(f.items_new) items_new_sum, SUM(f.items_dup) items_dup_sum,"
            " COUNT(DISTINCT CASE WHEN f.status IN ('ok','not_modified')"
            " THEN f.source_id END) ok_src_cnt,"
            " SUM(f.duration_ms) duration_sum_ms"
            " FROM {dwd}.fetch_event_di f GROUP BY f.dt, f.section_id",
            ("dt", "section_id"))
        got_sec = by_key("SELECT * FROM {dws}.section_stat_1d",
                         ("dt", "section_id"))
        assert set(got_sec) == set(want_sec)
        for k, w in want_sec.items():
            g = got_sec[k]
            for col, v in w.items():
                if col not in ("dt", "section_id"):
                    assert g[col] == v, (k, col, g[col], v)
            assert g["item_cnt"] == item_cnt.get(k, 0), k

        want_src = by_key(
            "SELECT dt, source_id, MAX(source_name) source_name,"
            " MAX(section_id) section_id, MAX(section_slug) section_slug,"
            " COUNT(*) fetch_cnt, SUM(status = 'ok') fetch_ok_cnt,"
            " SUM(status = 'not_modified') fetch_notmod_cnt,"
            " SUM(status = 'error') fetch_err_cnt,"
            " SUM(items_new) items_new_sum, SUM(items_dup) items_dup_sum,"
            " SUM(duration_ms) duration_sum_ms"
            " FROM {dwd}.fetch_event_di GROUP BY dt, source_id",
            ("dt", "source_id"))
        got_src = by_key("SELECT * FROM {dws}.source_stat_1d",
                         ("dt", "source_id"))
        assert set(got_src) == set(want_src)
        assert len(got_src) == 6  # 3 源 × 2 日
        for k, w in want_src.items():
            g = got_src[k]
            for col, v in w.items():
                if col not in ("dt", "source_id"):
                    assert g[col] == v, (k, col, g[col], v)

    def test_no_ratio_columns(self, env):
        """军规锚（细化 §4.4）：两表列名清单硬编码比对——任何比率列
        （ok_rate 之类）一出现即红；列序一变即红。"""
        want = {
            "section_stat_1d": [
                "dt", "section_id", "section_slug", "fetch_cnt",
                "fetch_ok_cnt", "fetch_notmod_cnt", "fetch_err_cnt",
                "items_new_sum", "items_dup_sum", "item_cnt", "ok_src_cnt",
                "duration_sum_ms", "etl_time"],
            "source_stat_1d": [
                "dt", "source_id", "source_name", "section_id",
                "section_slug", "fetch_cnt", "fetch_ok_cnt",
                "fetch_notmod_cnt", "fetch_err_cnt", "items_new_sum",
                "items_dup_sum", "duration_sum_ms", "etl_time"],
        }
        for tbl, cols in want.items():
            got = [r["COLUMN_NAME"] for r in q(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = '{dws}' AND table_name = %s"
                " ORDER BY ordinal_position", [tbl])]
            assert got == cols, tbl


# ---- M5-T0：ads.overview_1d 四数字锚（细化 §4.5，自 dws.section_stat_1d 派生） ----


class TestAdsOverview1d:
    def test_derive_and_idempotent(self, env):
        """四数字派生：captured=new+dup / merged=dup / kept=new / sources=ok_src_cnt
        （同源 ok+not_modified 去重计 1）；PK=(dt, section_slug)；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        sec2 = mk_section(slug="policy", name="政策")
        src3 = mk_source(sec2, name="源C")
        mk_fetch_log(src, items_new=3, items_dup=1, created_at=bjd(D, 1))
        mk_fetch_log(src, status="not_modified", created_at=bjd(D, 2))
        mk_fetch_log(src, status="error", created_at=bjd(D, 3))
        mk_fetch_log(src3, items_new=2, items_dup=2, created_at=bjd(D, 4))
        for stage in ("ods", "dim", "dwd", "dws", "ads", "ads"):
            run(dt=D, stage=stage)
        rows = {r["section_slug"]: r for r in q("SELECT * FROM {ads}.overview_1d")}
        assert set(rows) == {"ai", "policy"}
        assert all(r["dt"] == D for r in rows.values())
        assert (rows["ai"]["captured"], rows["ai"]["merged"],
                rows["ai"]["kept"], rows["ai"]["sources"]) == (4, 1, 3, 1)
        assert (rows["policy"]["captured"], rows["policy"]["merged"],
                rows["policy"]["kept"], rows["policy"]["sources"]) == (4, 2, 2, 1)


# ---- M5-T1：ads.section_trend_7d 七日窗锚（细化 §4.5；ok_rate=全版唯一落表比率） ----


class TestAdsSectionTrend7d:
    def _seed_day(self, src, d):
        mk_fetch_log(src, items_new=2, items_dup=1, created_at=bjd(d, 1))
        mk_fetch_log(src, status="not_modified", created_at=bjd(d, 2))
        mk_fetch_log(src, status="error", created_at=bjd(d, 3))
        for stage in ("ods", "dim", "dwd", "dws"):
            run(dt=d, stage=stage)

    def test_window_sums_and_idempotent(self, env):
        """7 日窗 (D-7, D]：D-7 左开不进、D-6 与 D 进；ok_rate_7d=(ok+notmod)/fetch
        （唯一落表比率）；item_cnt_7d 来自 item_cnt 列；除零→NULL（S2）；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        self._seed_day(src, D - timedelta(days=7))   # 界外日
        mk_item(sec, src, fetched_at=bjd(D - timedelta(days=6), 5))
        self._seed_day(src, D - timedelta(days=6))   # 窗内最早日
        self._seed_day(src, D)
        # S2 除零路径：手造零计数分区行（GROUP BY 存在但 fetch_cnt=0）
        x("INSERT INTO {dws}.section_stat_1d (dt, section_id, section_slug, fetch_cnt,"
          " fetch_ok_cnt, fetch_notmod_cnt, fetch_err_cnt, items_new_sum, items_dup_sum,"
          " item_cnt, ok_src_cnt, duration_sum_ms, etl_time) VALUES"
          " (%s, 424242, 'ghost', 0, 0, 0, 0, 0, 0, 0, 0, 0, '2026-01-01 00:00:00')",
          [D - timedelta(days=1)])
        run(dt=D, stage="ads")
        run(dt=D, stage="ads")
        rows = {r["section_slug"]: r for r in q(
            "SELECT * FROM {ads}.section_trend_7d WHERE dt = %s", [D])}
        assert set(rows) == {"ai", "ghost"}
        r = rows["ai"]
        assert (r["captured_7d"], r["merged_7d"], r["kept_7d"], r["item_cnt_7d"],
                r["fetch_cnt_7d"], r["ok_rate_7d"]) == (
            6, 2, 4, 1, 6, Decimal("0.6667"))
        assert rows["ghost"]["ok_rate_7d"] is None      # S2：除零→NULL

    def test_empty_window_no_rows(self, env):
        """空窗（dws 无任何行）→ 该 dt 零行，不造空分区。"""
        run(dt=DW_LIVE_DATE, stage="ads")
        assert q("SELECT * FROM {ads}.section_trend_7d") == []


# ---- M5-T2：ads.source_health_7d 源健康七日窗锚（细化 §4.5；success=ok+notmod） ----


class TestAdsSourceHealth7d:
    def test_window_sums_and_null_rate(self, env):
        """源×7 日窗：fetch/success（ok+notmod，口径含 304）/err/items_new 累计；
        界外日源不出现；ok_rate 除零→NULL（手造零计数分区行）；两跑幂等。"""
        sec, src = env
        D = DW_LIVE_DATE
        src2 = mk_source(sec, name="源B")   # 只在界外日 D-7 活动 → 不进窗
        for d in (D - timedelta(days=7), D - timedelta(days=6), D):
            mk_fetch_log(src, items_new=2, items_dup=1, created_at=bjd(d, 1))
            mk_fetch_log(src, status="not_modified", created_at=bjd(d, 2))
            mk_fetch_log(src, status="error", created_at=bjd(d, 3))
            if d == D - timedelta(days=7):
                mk_fetch_log(src2, items_new=5, created_at=bjd(d, 4))
            for stage in ("ods", "dim", "dwd", "dws"):
                run(dt=d, stage=stage)
        x("INSERT INTO {dws}.source_stat_1d (dt, source_id, source_name, section_id,"
          " section_slug, fetch_cnt, fetch_ok_cnt, fetch_notmod_cnt, fetch_err_cnt,"
          " items_new_sum, items_dup_sum, duration_sum_ms, etl_time) VALUES"
          " (%s, 424243, 'ghost源', 1, 'ai', 0, 0, 0, 0, 0, 0, 0, '2026-01-01 00:00:00')",
          [D - timedelta(days=1)])
        run(dt=D, stage="ads")
        run(dt=D, stage="ads")
        rows = {r["source_id"]: r for r in q(
            "SELECT * FROM {ads}.source_health_7d WHERE dt = %s", [D])}
        assert set(rows) == {src.id, 424243}
        a = rows[src.id]
        assert (a["source_name"], a["section_slug"], a["fetch_cnt_7d"],
                a["success_cnt_7d"], a["err_cnt_7d"], a["items_new_7d"],
                a["ok_rate_7d"]) == ("源A", "ai", 6, 4, 2, 4, Decimal("0.6667"))
        assert rows[424243]["ok_rate_7d"] is None   # S2：除零→NULL

    def test_empty_window_no_rows(self, env):
        run(dt=DW_LIVE_DATE, stage="ads")
        assert q("SELECT * FROM {ads}.source_health_7d") == []


# ---- M5-T3：alerts 飞书 webhook 锚（细化 §7；锚一律 monkeypatch 传输，勿真发） ----


class TestAlerts:
    def test_send_posts_radar_text(self, monkeypatch):
        """POST settings.FEISHU_WEBHOOK_URL；text 消息首冠【雷达】（坑 1 关键词
        过滤）且 kind 入文案——传输 monkeypatch，零真发。"""
        calls = []
        monkeypatch.setattr(alerts, "_post",
                            lambda url, payload: calls.append((url, payload)))
        monkeypatch.setattr(alerts.settings, "FEISHU_WEBHOOK_URL",
                            "https://hook.test/x", raising=False)
        alerts.send("dqc_mismatch", "stage=dqc dt=2026-11-05 ai captured 4!=5")
        [(url, payload)] = calls
        assert url == "https://hook.test/x"
        assert payload["msg_type"] == "text"
        text = payload["content"]["text"]
        assert text.startswith("【雷达】")
        assert "dqc_mismatch" in text and "captured 4!=5" in text

    def test_send_retries_once_on_rate_limit(self, monkeypatch):
        """限频可重试（code review 发现 9）：429/11232 类瞬时失败（post_feishu
        抛 RetryablePushError）→ 2s 后补发一次，成功即送达。"""
        from apps.digests.channels.base import RetryablePushError
        calls = []

        def flaky(url, payload, timeout=10):
            calls.append(1)
            if len(calls) == 1:
                raise RetryablePushError("飞书 HTTP 429")
        monkeypatch.setattr(alerts, "post_feishu", flaky)
        monkeypatch.setattr(alerts.time, "sleep", lambda s: calls.append(f"slept{s}"))
        monkeypatch.setattr(alerts, "_post", _REAL_POST)   # 回装真身再测重试
        monkeypatch.setattr(alerts.settings, "FEISHU_WEBHOOK_URL",
                            "https://hook.test/x", raising=False)
        alerts.send("build_failed", "x")   # 不抛（重试后成功）
        assert calls == [1, "slept2", 1]

    def test_send_failure_logs_warning_not_raises(self, monkeypatch, caplog):
        """传输炸/飞书拒（含 code≠0、未配置）只 log warning，不抛不影响主流程。"""
        def boom(url, payload):
            raise RuntimeError("net down")
        monkeypatch.setattr(alerts, "_post", boom)
        monkeypatch.setattr(alerts.settings, "FEISHU_WEBHOOK_URL",
                            "https://hook.test/x", raising=False)
        with caplog.at_level("WARNING", logger="apps.dw.alerts"):
            alerts.send("build_failed", "stage=dwd 异常")  # 不抛
        assert any("发送失败" in r.message for r in caplog.records)

    def test_send_without_url_only_logs(self, monkeypatch, caplog):
        monkeypatch.setattr(alerts.settings, "FEISHU_WEBHOOK_URL",
                            "", raising=False)
        with caplog.at_level("WARNING", logger="apps.dw.alerts"):
            alerts.send("protect_refused", "dt=2026-10-01 拒重建")  # 不抛不 POST
        assert any("未配置" in r.message for r in caplog.records)


# ---- M5-T4：DQC 校验一（四数字对账；空分区=行集不等特例，定案 #25） ----


class TestDqcCheckOne:
    def test_three_sources_agree(self, env):
        """三源一致锚：today_overview(函数)=现算 SQL(dqc 内)=ADS 三方相等；
        D=localdate（today_overview 切日口径，台账 Ruling；≥DW_LIVE_DATE 走稳态分支）。"""
        sec, src = env
        sec2 = mk_section(slug="policy", name="政策")
        src3 = mk_source(sec2, name="源C")
        D = timezone.localdate()
        assert D >= DW_LIVE_DATE
        mk_fetch_log(src, items_new=3, items_dup=1, created_at=bjd(D, 1))
        mk_fetch_log(src, status="not_modified", created_at=bjd(D, 2))
        mk_fetch_log(src3, items_new=2, created_at=bjd(D, 3))
        for _ in range(3):                       # 校验二接入：种子须满足双链恒等
            mk_item(sec, src, fetched_at=bjd(D, 10))
        for _ in range(2):
            mk_item(sec2, src3, fetched_at=bjd(D, 10))
        for stage in ("ods", "dim", "dwd", "dws", "ads"):
            run(dt=D, stage=stage)
        assert dqc.check() == []
        rows = {r["section_slug"]: r for r in q(
            "SELECT * FROM {ads}.overview_1d WHERE dt = %s", [D])}
        assert set(rows) == {"ai", "policy"}
        assert ((today_overview(sec)["captured"], today_overview(sec)["merged"],
                 today_overview(sec)["kept"], today_overview(sec)["sources"])
                == (rows["ai"]["captured"], rows["ai"]["merged"],
                    rows["ai"]["kept"], rows["ai"]["sources"]) == (4, 1, 3, 1))
        assert ((today_overview(sec2)["captured"], today_overview(sec2)["merged"],
                 today_overview(sec2)["kept"], today_overview(sec2)["sources"])
                == (rows["policy"]["captured"], rows["policy"]["merged"],
                    rows["policy"]["kept"], rows["policy"]["sources"]) == (2, 0, 2, 1))

    def test_detects_corrupt_and_missing_row(self, env):
        """损坏锚：改一值 → 报该 slug 该字段两侧值；删一行 → 行集不等（单侧缺=失败）。"""
        sec, src = env
        D = DW_LIVE_DATE
        sec2 = mk_section(slug="policy", name="政策")
        src3 = mk_source(sec2, name="源C")
        mk_fetch_log(src, items_new=1, created_at=bjd(D, 1))
        mk_fetch_log(src3, items_new=1, created_at=bjd(D, 2))
        mk_item(sec, src, fetched_at=bjd(D, 10))
        mk_item(sec2, src3, fetched_at=bjd(D, 10))
        for stage in ("ods", "dim", "dwd", "dws", "ads"):
            run(dt=D, stage=stage)
        x("UPDATE {ads}.overview_1d SET captured = captured + 5"
          " WHERE dt = %s AND section_slug = 'ai'", [D])
        assert any("ai" in p and "captured" in p for p in dqc.check())
        x("DELETE FROM {ads}.overview_1d WHERE dt = %s AND section_slug = 'policy'",
          [D])
        assert any("policy" in p for p in dqc.check())

    def test_immune_to_catalog_topology_edits(self, env):
        """冻结现算基（code review 发现 1）：建日后 OLTP 删源（级联 fetchlog）、
        挪源版块、改 section slug——check() 仍绿（现算不读 catalog_*，ADS 历史不误伤）。"""
        sec, src = env
        sec2 = mk_section(slug="policy", name="政策")
        src3 = mk_source(sec2, name="源C")
        D1 = DW_LIVE_DATE - timedelta(days=1)
        for D in (D1, DW_LIVE_DATE):
            mk_fetch_log(src, items_new=1, created_at=bjd(D, 1))
            mk_fetch_log(src3, items_new=2, created_at=bjd(D, 2))
            mk_item(sec, src, fetched_at=bjd(D, 10))
            for _ in range(2):              # 校验二恒等：Σitems_new=2 须两条非判重行
                mk_item(sec2, src3, fetched_at=bjd(D, 10))
            for stage in ("ods", "dim", "dwd", "dws", "ads"):
                run(dt=D, stage=stage)
        src3.delete()                     # CASCADE 删光其 fetchlog 历史
        src.section = sec2
        src.save()                        # 挪版块
        sec.slug = "ai2"
        sec.save()                        # 改 slug
        assert dqc.check() == []

    def test_old_partition_still_checked_after_retention(self, env):
        """floor 机制随冻结基拆除（code review 发现 7）：OLTP 日志删尽的老分区
        仍被校验——ADS 损坏照报（旧代码跳过 dt < MIN(created_at) 分区=盲区）。"""
        sec, src = env
        D1 = DW_LIVE_DATE - timedelta(days=1)
        D2 = DW_LIVE_DATE
        log1 = mk_fetch_log(src, items_new=1, created_at=bjd(D1, 1))
        mk_fetch_log(src, items_new=1, created_at=bjd(D2, 1))
        mk_item(sec, src, fetched_at=bjd(D1, 10))
        mk_item(sec, src, fetched_at=bjd(D2, 10))
        for D in (D1, D2):
            for stage in ("ods", "dim", "dwd", "dws", "ads"):
                run(dt=D, stage=stage)
        log1.delete()                     # 模拟 90 天清理：老于保留期的日志已删
        assert dqc.check() == []          # 冻结基无损，绿
        x("UPDATE {ads}.overview_1d SET captured = captured + 5 WHERE dt = %s", [D1])
        assert any("captured" in p for p in dqc.check())  # 损坏照报，无盲区


# ---- M5-T5：DQC 校验二（双链交叉；修正恒等——台账 T5 查因 Ruling） ----


class TestDqcCheckTwo:
    def _build(self, sec, src, D):
        mk_fetch_log(src, items_new=2, items_dup=1, created_at=bjd(D, 1))
        mk_item(sec, src, fetched_at=bjd(D, 5))
        mk_item(sec, src, fetched_at=bjd(D, 6))
        for stage in ("ods", "dim", "dwd", "dws", "ads"):
            run(dt=D, stage=stage)

    def test_corrected_identity_green_with_title_dup_row(self, env):
        """修正恒等锚：标题判重行（duplicate_of 非空——ingest 定案 #6 先落库再挂
        dup，计 dup 不计 new）剔除后 COUNT==Σitems_new；全链含判重形态行 dqc 绿。"""
        sec, src = env
        D = DW_LIVE_DATE
        self._build(sec, src, D)
        dup_of = Item.objects.order_by("-id").first()
        mk_item(sec, src, fetched_at=bjd(D, 7), duplicate_of=dup_of)
        run(dt=D, stage="ods")   # 补投影行（dt<上线日按 fetched_at 窗，判重行 07 时入 D）
        run(dt=D, stage="dwd")
        run(dt=D, stage="dws")
        run(dt=D, stage="ads")
        assert dqc.check() == []

    def test_detects_extra_new_row(self, env):
        """差异锚：手插一条 duplicate_of NULL 的 item 行 → 剔除计数 3 != Σitems_new 2。"""
        sec, src = env
        D = DW_LIVE_DATE
        self._build(sec, src, D)
        assert dqc.check() == []
        x("INSERT INTO {dwd}.item_event_di (item_id, dt, section_id, section_slug,"
          " source_id, date_sk, category, status, published_at, fetched_at, etl_time)"
          " VALUES (987654, %s, %s, 'ai', %s, %s, '', 'llm_pending',"
          " '2026-01-01 00:00:00', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
          [D, sec.id, src.id, D.year * 10000 + D.month * 100 + D.day])
        assert any("双链交叉" in p for p in dqc.check())


# ---- M5-T6：builder.run() 闭环（DQC + 告警 + 退出码；M1-T7 欠账在此结清） ----


class TestRunClosedLoop:
    def _build_day(self, sec, src, D):
        mk_fetch_log(src, items_new=1, created_at=bjd(D, 1))
        mk_item(sec, src, fetched_at=bjd(D, 10))
        for stage in ("ods", "dim", "dwd", "dws", "ads"):
            run(dt=D, stage=stage)

    def test_dqc_failure_alerts_and_raises(self, env, monkeypatch):
        """失败路径锚：人为 UPDATE ads 一值（他日分区——本日重建不治愈）→ run 抛
        DwDqcError + send(dqc_mismatch) 被调 + 异常上抛（命令层沿 M1 传导退出码非零）。"""
        sec, src = env
        D1 = DW_LIVE_DATE - timedelta(days=1)
        D2 = DW_LIVE_DATE
        self._build_day(sec, src, D1)
        self._build_day(sec, src, D2)
        x("UPDATE {ads}.overview_1d SET captured = captured + 7 WHERE dt = %s", [D1])
        sent = []
        monkeypatch.setattr(alerts, "send",
                            lambda kind, detail: sent.append((kind, detail)))
        with pytest.raises(DwDqcError):
            run(dt=D2)
        assert sent[0][0] == "dqc_mismatch"
        assert "captured" in sent[0][1]

    def test_build_failed_alerts_with_stage(self, env, monkeypatch):
        """层内异常 → send(build_failed)（kind+stage 入文案）+ 原异常上抛。"""
        import apps.dw.builder as builder_mod

        def boom(d):
            raise RuntimeError("炸层")
        monkeypatch.setattr(builder_mod, "_build_overview_1d", boom)
        sent = []
        monkeypatch.setattr(alerts, "send",
                            lambda kind, detail: sent.append((kind, detail)))
        with pytest.raises(RuntimeError):
            run(dt=DW_LIVE_DATE)
        assert sent[0][0] == "build_failed"
        assert "stage=ads" in sent[0][1]

    def test_protect_refused_alerts(self, env, monkeypatch):
        """M1-T7 欠账结清：重跑保护拒绝 → send(protect_refused) + 仍抛 DwProtectError。"""
        sec, src = env
        D = DW_LIVE_DATE - timedelta(days=10)
        mk_fetch_log(src, created_at=bjd(DW_LIVE_DATE - timedelta(days=3), 10))
        mk_item(sec, src, fetched_at=bjd(DW_LIVE_DATE - timedelta(days=3), 10))
        _mk_old_fetch_partition(src, sec, D)
        sent = []
        monkeypatch.setattr(alerts, "send",
                            lambda kind, detail: sent.append((kind, detail)))
        with pytest.raises(DwProtectError):
            run(dt=D, stage="ods")
        assert sent[0][0] == "protect_refused"

    def test_single_stage_skips_dqc(self, env):
        """--stage 单层=调试路径不做对账（M5 Ruling 维持——单层常作分步构建原语）：
        ads 损坏不拦单层跑也不被治愈；复核走 dw_check（TestDwCheck）。"""
        sec, src = env
        D = DW_LIVE_DATE
        self._build_day(sec, src, D)
        x("UPDATE {ads}.overview_1d SET captured = captured + 7 WHERE dt = %s", [D])
        run(dt=D, stage="ods")            # 不抛
        assert dqc.check()                # 损坏仍在

    def test_ensure_failure_alerts(self, env, monkeypatch):
        """ensure_* 失败也走告警（code review 发现 3）：R1 无建库权场景
        04:00 夜夜静默死=告警盲区，违背 run() 自述「任一步异常→告警」。"""
        import apps.dw.builder as builder_mod

        def boom():
            raise RuntimeError("无 CREATE DATABASE 权")
        monkeypatch.setattr(builder_mod, "ensure_databases", boom)
        sent = []
        monkeypatch.setattr(alerts, "send",
                            lambda kind, detail: sent.append((kind, detail)))
        with pytest.raises(RuntimeError):
            run(dt=DW_LIVE_DATE)
        assert sent[0][0] == "build_failed"
        assert "stage=ensure" in sent[0][1]


class TestDwCheck:
    """dw_check 独立对账命令（code review 发现 10 修法定向）：--stage 单层修复
    （M5 Ruling 不自动查）后的复核通路；--date 限定分区日。"""

    def test_flags_ads_corruption_then_heals_green(self, env):
        sec, src = env
        D1 = DW_LIVE_DATE - timedelta(days=1)
        D2 = DW_LIVE_DATE
        for D in (D1, D2):
            mk_fetch_log(src, items_new=1, created_at=bjd(D, 1))
            mk_item(sec, src, fetched_at=bjd(D, 10))
            for stage in ("ods", "dim", "dwd", "dws", "ads"):
                run(dt=D, stage=stage)
        x("UPDATE {ads}.overview_1d SET captured = captured + 5 WHERE dt = %s", [D1])
        with pytest.raises(CommandError) as ei:
            call_command("dw_check")
        assert any("captured" in str(a) for a in ei.value.args), ei.value
        run(dt=D1, stage="ads")           # 单层治愈（不自动查）
        call_command("dw_check")          # 绿：不抛即过

    def test_dt_scoped_check(self, env):
        sec, src = env
        D1 = DW_LIVE_DATE - timedelta(days=1)
        D2 = DW_LIVE_DATE
        for D in (D1, D2):
            for stage in ("ods", "dim", "dwd", "dws", "ads"):
                run(dt=D, stage=stage)
        x("INSERT INTO {dwd}.item_event_di (item_id, dt, section_id, section_slug,"
          " source_id, date_sk, category, status, published_at, fetched_at, etl_time)"
          " VALUES (987655, %s, %s, 'ai', %s, %s, '', 'llm_pending',"
          " '2026-01-01 00:00:00', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
          [D1, sec.id, src.id,
           D1.year * 10000 + D1.month * 100 + D1.day])
        call_command("dw_check", date=D2.isoformat())     # 干净日：不抛
        with pytest.raises(CommandError):
            call_command("dw_check", date=D1.isoformat())  # 脏日：双链断裂照报


# ---- M5-T7：dw 调度配置三态锚（细化 §3/§8；照 digests 范式） ----


class FakeScheduler:
    def __init__(self):
        self.jobs = []

    def add_job(self, fn, trigger=None, **kw):
        self.jobs.append((fn, trigger, kw))


class TestDwScheduling:
    def _write_yaml(self, tmp_path, text):
        cfg = tmp_path / "config"
        cfg.mkdir(exist_ok=True)
        (cfg / "dw.yaml").write_text(text, encoding="utf-8")

    def test_missing_file_warns_not_registered(self, tmp_path, caplog):
        sch = FakeScheduler()
        with caplog.at_level("WARNING", logger="apps.dw.scheduling"):
            register_dw_job(sch, base_dir=tmp_path)
        assert sch.jobs == []
        assert any("未启用" in r.message for r in caplog.records)

    def test_disabled_warns_not_registered(self, tmp_path, caplog):
        self._write_yaml(tmp_path, "dw:\n  enabled: false\n")
        sch = FakeScheduler()
        with caplog.at_level("WARNING", logger="apps.dw.scheduling"):
            register_dw_job(sch, base_dir=tmp_path)
        assert sch.jobs == []
        assert any("未启用" in r.message for r in caplog.records)

    def test_enabled_registers_cron_shape(self, tmp_path):
        """正常注册：id=dw-build、cron 缺省 04:00、max_instances=1、coalesce、
        misfire 600；自定 cron 生效（CronTrigger tz=TIME_ZONE）。"""
        self._write_yaml(tmp_path, "dw:\n  enabled: true\n")
        sch = FakeScheduler()
        register_dw_job(sch, base_dir=tmp_path)
        [( _, trigger, kw)] = sch.jobs
        assert kw["id"] == "dw-build"
        assert (kw["max_instances"], kw["coalesce"],
                kw["misfire_grace_time"]) == (1, True, 600)
        assert "hour='4'" in str(trigger) and "minute='0'" in str(trigger)
        self._write_yaml(tmp_path, 'dw:\n  enabled: true\n  cron: "30 5 * * *"\n')
        sch2 = FakeScheduler()
        register_dw_job(sch2, base_dir=tmp_path)
        assert "hour='5'" in str(sch2.jobs[0][1])
        assert "minute='30'" in str(sch2.jobs[0][1])

    def test_empty_cron_falls_back_to_default(self, tmp_path):
        """cron 键存在但空值 → 回落 DEFAULT_CRON（code review 发现 4）——旧行为
        from_crontab(None) AttributeError 使整个 worker 起不来。"""
        self._write_yaml(tmp_path, "dw:\n  enabled: true\n  cron:\n")
        sch = FakeScheduler()
        register_dw_job(sch, base_dir=tmp_path)
        [(_, trigger, _)] = sch.jobs
        assert "hour='4'" in str(trigger)

    def test_dw_job_refreshes_db_connection(self, monkeypatch):
        """dw job 入口按防坑 #9 惯例刷连接（code review 发现 6）：调 job 即先
        close_old_connections（长驻线程；MySQL 重启/wait_timeout 自愈）。"""
        import apps.dw.scheduling as sched
        called = []
        monkeypatch.setattr(sched, "close_old_connections",
                            lambda: called.append(1))
        monkeypatch.setattr(sched, "call_command", lambda *a, **k: called.append(2))
        sched._dw_job()
        assert called == [1, 2]
