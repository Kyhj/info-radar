"""状态机与认领（M2-T5，细化 §6.5）：claim / reset_stale / 失败分级 / --retry。

认领 = select_for_update(skip_locked=True) 同事务内 .update() 置 processing；
`.update()` 不触发 auto_now，而 updated_at 是滞留判定的命门——所有状态迁移都手动写它（防坑 #10）。
M1 评审补充：认领排除 duplicate_of 非空与 relevant=False（判重/无关条目不烧 token）。
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.catalog.models import Item

logger = logging.getLogger(__name__)

CLAIM_BATCH = 10          # 一次请求 10 条：成本与限速的平衡点（架构 §15），写死
FAILED_COOLDOWN = timedelta(minutes=5)   # llm_failed 冷却 5min 再拾
MAX_ATTEMPTS = 3          # llm_attempts ≥3 停在 llm_failed 等人工
STALE_AFTER = timedelta(minutes=10)      # processing 滞留 10min 视为卡死


def claim(section, n: int = CLAIM_BATCH, now=None) -> list[Item]:
    """认领一个版块的待处理条目（含过冷却的 llm_failed），置 processing 后返回。"""
    now = now or timezone.now()
    with transaction.atomic():
        items = list(
            Item.objects
            .select_for_update(skip_locked=True)
            .filter(section=section)
            .exclude(duplicate_of__isnull=False)
            .exclude(relevant=False)
            .filter(
                Q(status=Item.Status.LLM_PENDING)
                | Q(status=Item.Status.LLM_FAILED,
                    llm_attempts__lt=MAX_ATTEMPTS, updated_at__lt=now - FAILED_COOLDOWN))
            .order_by("id")[:n])
        Item.objects.filter(pk__in=[i.pk for i in items]).update(
            status=Item.Status.PROCESSING, updated_at=now)
    return items


def reset_stale(now=None) -> int:
    """滞留重置：processing 超过 10min → 回队列重走（每轮消费开头跑）。"""
    now = now or timezone.now()
    return Item.objects.filter(
        status=Item.Status.PROCESSING, updated_at__lt=now - STALE_AFTER,
    ).update(status=Item.Status.LLM_PENDING, updated_at=now)


def mark_failed(items: list[Item]) -> None:
    """请求级失败（超时/网络/坏 JSON）：置 llm_failed，attempts+1，冷却锚点=updated_at。"""
    now = timezone.now()
    Item.objects.filter(pk__in=[i.pk for i in items]).update(
        status=Item.Status.LLM_FAILED, llm_attempts=F("llm_attempts") + 1, updated_at=now)
    logger.warning("LLM 请求级失败 %d 条置 llm_failed（第 %s 次尝试）",
                   len(items), [i.llm_attempts + 1 for i in items])


def mark_human_review(items: list[Item]) -> None:
    """内容级失败（重试后仍校验不过 / 批内缺 index）：停 human_review 等人工。"""
    Item.objects.filter(pk__in=[i.pk for i in items]).update(
        status=Item.Status.HUMAN_REVIEW, updated_at=timezone.now())


def retry_human_reviews() -> int:
    """process --retry：human_review → llm_pending 且 attempts=0，原样重走全流程。"""
    return Item.objects.filter(status=Item.Status.HUMAN_REVIEW).update(
        status=Item.Status.LLM_PENDING, llm_attempts=0, updated_at=timezone.now())
