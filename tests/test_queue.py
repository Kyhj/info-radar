"""状态机与认领测试（M2-T5；TC-M2-17~20、25~27）。

SKIP LOCKED / 认领互斥必须跑 MySQL（transaction=True，默认事务包裹测不出真行为）。
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Item, Section, Source
from apps.pipeline import queue

FROZEN = timezone.now()  # 模块加载时刻，各测试用相对偏移


def make_item(section, source, title="条目", **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        published_at=FROZEN, status=Item.Status.LLM_PENDING)
    defaults.update(kw)
    return Item.objects.create(**defaults)


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/rss")
    return section, source


def test_claim_two_transactions_no_overlap(env):
    """TC-M2-17：25 条 pending，两事务先后认领 ×10 → 无重复、共 20、均 processing。"""
    section, source = env
    for i in range(25):
        make_item(section, source, title=f"t{i}")
    first = queue.claim(section)
    second = queue.claim(section)
    assert len(first) == 10 and len(second) == 10
    assert {i.pk for i in first}.isdisjoint({i.pk for i in second})
    for i in first + second:
        i.refresh_from_db()
        assert i.status == Item.Status.PROCESSING


def test_claim_excludes_duplicate_and_irrelevant(env):
    """M1 评审补充：dup 与 relevant=False 条目不认领（不烧 token）。"""
    section, source = env
    kept = make_item(section, source, title="正常")
    make_item(section, source, title="重复", duplicate_of=kept)
    make_item(section, source, title="无关", relevant=False)
    claimed = queue.claim(section)
    assert [i.pk for i in claimed] == [kept.pk]


def test_reset_stale_only_old_processing(env):
    """TC-M2-18：processing 且 updated_at >10min → 重置回 pending；10min 内不动。"""
    section, source = env
    now = timezone.now()
    stale = make_item(section, source, title="滞留", status=Item.Status.PROCESSING)
    fresh = make_item(section, source, title="在处理", status=Item.Status.PROCESSING)
    Item.objects.filter(pk=stale.pk).update(updated_at=now - timedelta(minutes=11))
    assert queue.reset_stale() == 1
    stale.refresh_from_db()
    fresh.refresh_from_db()
    assert stale.status == Item.Status.LLM_PENDING
    assert fresh.status == Item.Status.PROCESSING


def test_mark_failed_then_cooldown_and_giveup(env):
    """TC-M2-19：请求级失败 → llm_failed、attempts+1；冷却期内不拾、过期拾、≥3 次放弃。"""
    section, source = env
    item = make_item(section, source, title="失败者", status=Item.Status.PROCESSING)
    queue.mark_failed([item])
    item.refresh_from_db()
    assert item.status == Item.Status.LLM_FAILED
    assert item.llm_attempts == 1
    # 冷却期内（updated_at=刚失败）不被拾
    assert queue.claim(section) == []
    # 过冷却 + attempts<3 → 重拾
    Item.objects.filter(pk=item.pk).update(updated_at=timezone.now() - timedelta(minutes=6))
    assert [i.pk for i in queue.claim(section)] == [item.pk]
    # attempts 累加到 3 → 永不再拾（冷却过期也没用）
    queue.mark_failed([item])
    queue.mark_failed([item])
    item.refresh_from_db()
    assert item.llm_attempts == 3
    Item.objects.filter(pk=item.pk).update(updated_at=timezone.now() - timedelta(hours=1))
    assert queue.claim(section) == []


def test_mark_human_review(env):
    """TC-M2-20：内容级失败去向 → human_review（原始返回由 processor 写日志）。"""
    section, source = env
    item = make_item(section, source, title="三败", status=Item.Status.PROCESSING)
    queue.mark_human_review([item])
    item.refresh_from_db()
    assert item.status == Item.Status.HUMAN_REVIEW


def test_claim_manually_refreshes_updated_at(env, fake_now):
    """TC-M2-25：claim 用 .update() 置 processing，必须手动写 updated_at（auto_now 不触发）。"""
    section, source = env
    make_item(section, source, title="待领")
    frozen = fake_now(timezone.now() + timedelta(hours=1))
    claimed = queue.claim(section)
    assert len(claimed) == 1
    claimed[0].refresh_from_db()
    assert claimed[0].updated_at == frozen


def test_failed_cooldown_boundary(fake_now, db):
    """TC-M2-26：失败后 5min 内不被拾、过冷却被拾（fake_now 推进验证）。"""
    section = Section.objects.create(slug="ai2", name="AI 情报二")
    source = Source.objects.create(section=section, name="源二", type="rss", url="http://e.com/r2")
    t0 = fake_now(FROZEN)
    item = make_item(section, source, title="冷却", status=Item.Status.PROCESSING)
    queue.mark_failed([item])
    fake_now(t0 + timedelta(minutes=4, seconds=59))
    assert queue.claim(section) == []
    fake_now(t0 + timedelta(minutes=5, seconds=1))
    assert [i.pk for i in queue.claim(section)] == [item.pk]


def test_retry_resets_human_review(env):
    """TC-M2-27：--retry 语义 = 重置不是跳过：human_review → llm_pending 且 attempts=0。"""
    section, source = env
    item = make_item(section, source, title="人审", status=Item.Status.HUMAN_REVIEW,
                     llm_attempts=3)
    assert queue.retry_human_reviews() == 1
    item.refresh_from_db()
    assert item.status == Item.Status.LLM_PENDING
    assert item.llm_attempts == 0
    assert [i.pk for i in queue.claim(section)] == [item.pk]
