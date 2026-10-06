"""调度与退避测试（M1-T6；TC-M1-18~23、29、30）。"""
import threading
from datetime import timedelta

import httpx
import pytest
from django.db import close_old_connections
from django.utils import timezone

from apps.catalog.models import FetchLog, Section, Source
from apps.collector.base import build_client
from apps.collector.runner import backoff_delay, fetch_source
from apps.collector.scheduler import claim_source, scan_due_sources


@pytest.fixture(autouse=True)
def _no_connection_close(monkeypatch):
    """scan 入口的 close_old_connections 会关掉 pytest 事务内的连接（CONN_MAX_AGE=0）；
    单测一律替换为 no-op，生产行为由 test_scan_refreshes_stale_db_connection 钉住。"""
    from apps.collector import scheduler as sched

    monkeypatch.setattr(sched, "close_old_connections", lambda: None)


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    dead = Section.objects.create(slug="dead", name="停用版块", enabled=False)
    now = timezone.now()
    due = Source.objects.create(section=section, name="到期源", type="rss",
                                url="http://e.com/due", next_run_at=now - timedelta(minutes=1))
    Source.objects.create(section=section, name="未到期", type="rss",
                          url="http://e.com/future", next_run_at=now + timedelta(hours=1))
    Source.objects.create(section=section, name="已禁用", type="rss",
                          url="http://e.com/off", enabled=False,
                          next_run_at=now - timedelta(minutes=1))
    Source.objects.create(section=dead, name="版块停用源", type="rss",
                          url="http://e.com/dead", next_run_at=now - timedelta(minutes=1))
    return section, due


def test_backoff_delay_formula():
    """TC-M1-18：2^n×interval；大 n 封顶 24h 且不溢出。"""
    assert backoff_delay(1, 30) == timedelta(minutes=60)
    assert backoff_delay(3, 30) == timedelta(minutes=240)
    assert backoff_delay(20, 30) == timedelta(hours=24)
    assert backoff_delay(100, 30) == timedelta(hours=24)


def test_scan_only_due_sources(env):
    """TC-M1-22/23：只交出到期且启用的源（调度依据在 DB，进程重启不丢）。"""
    _, due = env
    submitted = []
    result = scan_due_sources(submit=lambda fn, sid: submitted.append(sid))
    assert result == [due.id] and submitted == [due.id]


def test_backoff_period_skipped_then_caught(env):
    """TC-M1-30：退避期（next_run_at 未到）不调度；过期后下一轮扫描接住。"""
    section, due = env
    due.consecutive_failures = 0
    due.save()
    error_client = build_client(transport=httpx.MockTransport(
        lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("boom"))))
    fetch_source(due, client=error_client)  # 失败 → 进入退避
    backed_off = Source.objects.get(pk=due.pk)
    assert backed_off.next_run_at > timezone.now()
    assert scan_due_sources(submit=lambda fn, sid: None) == []
    # 过期后接住（直接推进扫描时刻，不真等；env 里 next_run_at=+1h 的源此刻同样到期）
    caught = []
    result = scan_due_sources(
        now=backed_off.next_run_at + timedelta(seconds=1),
        submit=lambda fn, sid: caught.append(sid))
    assert backed_off.id in result and sorted(caught) == sorted(result)


def test_claim_stale_snapshot_loses(env):
    """TC-M1-29a：拿到旧快照的执行流认领失败（UPDATE 条件含 next_run_at 旧值）。"""
    _, due = env
    stale = Source.objects.get(pk=due.pk)
    fresh = Source.objects.get(pk=due.pk)
    assert claim_source(fresh) is True
    assert claim_source(stale) is False  # 手动 fetch 与调度撞车时，后到者跳过


@pytest.mark.django_db(transaction=True)
def test_claim_concurrent_exactly_one_wins(env):
    """TC-M1-29b：两执行流真并发认领同一源 → 恰有一方行数=1。"""
    _, due = env
    barrier = threading.Barrier(2)
    results = []

    def work():
        close_old_connections()
        source = Source.objects.get(pk=due.pk)
        barrier.wait()
        results.append(claim_source(source))
        close_old_connections()

    threads = [threading.Thread(target=work) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False, True]


def test_five_consecutive_failures_disable_source(env):
    """TC-M1-19：连败 5 次 → enabled=False（连败 4 次时仍启用）。"""
    section, due = env
    due.consecutive_failures = 0
    due.save()
    error_client = build_client(transport=httpx.MockTransport(
        lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("boom"))))
    for i in range(1, 6):
        fetch_source(due, client=error_client)
        src = Source.objects.get(pk=due.pk)
        assert src.consecutive_failures == i
        assert src.enabled is (i < 5)
    assert FetchLog.objects.filter(status=FetchLog.Status.ERROR).count() == 5


def test_success_resets_and_schedules_next(env):
    """TC-M1-20：失败 3 次后成功 → 清零、退避清除、排下轮。"""
    section, due = env
    due.consecutive_failures = 3
    due.backoff_until = timezone.now() + timedelta(hours=2)
    due.save()
    ok_feed = (
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
        b"<item><title>A</title><link>http://e.com/a</link></item></channel></rss>"
    )
    fetch_source(due, client=build_client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, content=ok_feed))))
    src = Source.objects.get(pk=due.pk)
    assert src.consecutive_failures == 0
    assert src.backoff_until is None
    assert src.next_run_at is not None
    assert src.next_run_at > timezone.now() + timedelta(minutes=20)


def test_not_modified_resets_failures(env):
    """TC-M1-21：304 与成功同口径清零、排下轮。"""
    section, due = env
    due.consecutive_failures = 2
    due.backoff_until = timezone.now() + timedelta(hours=2)
    due.save()
    fetch_source(due, client=build_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(304))))
    src = Source.objects.get(pk=due.pk)
    assert src.consecutive_failures == 0
    assert src.backoff_until is None
    assert src.next_run_at > timezone.now()


@pytest.mark.django_db
def test_seeded_sources_without_next_run_at_are_due(db):
    """C1 回归：seed 出的源 next_run_at=NULL（从未抓过）→ 首轮扫描即到期（否则新部署永远不抓）。"""
    from apps.collector.core import load_section
    from apps.collector.core.seed import sync_section

    cfg = load_section("ai")
    sync_section(cfg)
    enabled = Source.objects.filter(enabled=True, section__enabled=True).count()
    assert enabled > 0
    submitted = scan_due_sources(submit=lambda fn, sid: None)
    assert sorted(submitted) == sorted(
        Source.objects.filter(enabled=True, section__enabled=True)
        .values_list("id", flat=True))


@pytest.mark.django_db
def test_scan_refreshes_stale_db_connection(env, monkeypatch):
    """I2 回归：scan 是长驻线程，入口必须 close_old_connections（MySQL 重启自愈）。"""
    from apps.collector import scheduler as sched

    called = []
    monkeypatch.setattr(sched, "close_old_connections", lambda: called.append(1))
    scan_due_sources(submit=lambda fn, sid: None)
    assert called == [1]