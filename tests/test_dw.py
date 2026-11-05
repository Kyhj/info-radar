"""dw 数仓分层测试（v2.4；测试组织=细化 §9：单文件分节，四类锚）。

M1-T4：dw_dbs 五库 fixture（自建自删，坑 7）+ seed helpers（时间注入）+ fetch 链幂等锚。
用例间清理=五库逐表 TRUNCATE；OLTP 侧由 transactional_db 的 flush 负责——
dw 测试一律走 transactional（TRUNCATE 隐式提交与 atomic 回滚互斥，坑 3）。
"""
from datetime import UTC, datetime, timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.catalog.models import FetchLog, Item, Section, Source
from apps.dw.builder import DW_LIVE_DATE, DwProtectError, run
from apps.dw.dbnames import dw_names, ensure_databases
from apps.dw.ddl import ensure_ddl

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
