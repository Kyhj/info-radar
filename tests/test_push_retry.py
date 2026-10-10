"""push_retry 补推调度测试（hotfix 20261010）。不碰真实 scheduler/网络。"""

from datetime import timedelta

import pytest
from django.utils import timezone as dj_tz

from apps.catalog.models import Digest, Section
from apps.digests import push_retry
from apps.digests import scheduling as digest_scheduling


class FakeScheduler:
    def __init__(self):
        self.jobs = []

    def add_job(self, fn, trigger, **kw):
        self.jobs.append({"fn": fn, "trigger": trigger, **kw})


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    return Digest.objects.create(
        section=section, period="daily", period_key="2026-10-10",
        title="AI 情报雷达日报 · 2026-10-10", lead="", content_md="## x\n- [甲](http://e.com)——h【x】★4",
        item_ids=[])


@pytest.fixture
def fake_sched(monkeypatch):
    sched = FakeScheduler()
    monkeypatch.setattr(digest_scheduling, "_scheduler", sched)
    return sched


def test_schedule_attempt2_adds_job_in_5min(env, fake_sched):
    push_retry.schedule(env.pk, "feishu", 2)

    assert len(fake_sched.jobs) == 1
    job = fake_sched.jobs[0]
    assert job["id"] == f"push-retry-feishu-{env.pk}-2"
    assert callable(job["fn"])
    assert timedelta(minutes=4) < job["trigger"].run_date - dj_tz.now() < timedelta(minutes=6)


def test_schedule_attempt3_delays_15min(env, fake_sched):
    push_retry.schedule(env.pk, "feishu", 3)

    delay = fake_sched.jobs[0]["trigger"].run_date - dj_tz.now()
    assert timedelta(minutes=14) < delay < timedelta(minutes=16)


def test_schedule_beyond_cap_is_noop(env, fake_sched):
    push_retry.schedule(env.pk, "feishu", 4)  # 上限=首发+2 次补推

    assert fake_sched.jobs == []


def test_schedule_without_scheduler_is_noop(env, monkeypatch):
    monkeypatch.setattr(digest_scheduling, "_scheduler", None)
    push_retry.schedule(env.pk, "feishu", 2)  # 不抛（测试/未启动场景静默）


@pytest.mark.django_db
def test_retry_job_reruns_push_with_attempt(env, fake_sched, monkeypatch):
    calls = []
    monkeypatch.setattr(push_retry.REGISTRY["feishu"], "push",
                        lambda digest, attempt=1: calls.append((digest.pk, attempt)))

    push_retry.schedule(env.pk, "feishu", 2)
    fake_sched.jobs[0]["fn"]()

    assert calls == [(env.pk, 2)]


@pytest.mark.django_db
def test_retry_job_survives_missing_digest(env, fake_sched):
    push_retry.schedule(env.pk + 999, "feishu", 2)
    fake_sched.jobs[0]["fn"]()  # digest 已删：静默返回不抛
