"""热度（M2）：公式单一落点，写回（processor）与每小时重算 job 共用（细化 §6.6）。"""
import logging
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.db import close_old_connections
from django.utils import timezone

from apps.catalog.models import Item

logger = logging.getLogger(__name__)

TWO = Decimal(2)
RECENT_WINDOW = timedelta(days=7)  # 7 天外分数趋零不必算（§6.6）


def compute_heat(*, weight, importance, published_at, half_life_hours, now=None) -> Decimal:
    """heat = 来源权重 × 重要度 × 2^(-Δt/半衰期)，quantize 两位小数。

    Δt 按 published_at（与重算的 7 天窗口同口径），aware datetime 相减取小时。
    """
    now = now or timezone.now()
    # 钳非负：feed 未来时间（年份错/时钟坏）会让 2^(大正数) 超出 Decimal 精度，
    # quantize 抛 InvalidOperation 且非 LLMError——绕过失败计数形成无限重试（评审 C1）
    hours = max(Decimal(0), Decimal((now - published_at).total_seconds()) / Decimal(3600))
    decay = TWO ** (-hours / Decimal(half_life_hours))
    return (Decimal(weight) * Decimal(importance) * decay).quantize(Decimal("0.01"))


def _flush(buffer: list[Item]) -> int:
    n = len(buffer)
    Item.objects.bulk_update(buffer, ["heat_score"])
    buffer.clear()
    close_old_connections()  # 防坑 #9：跑批每批一关
    return n


def recompute_heat(now=None, sections=None, batch_size: int = 500) -> int:
    """近 7 天 processed 批量重算热度；半衰期只读版块配置（铁律 #4）。返回重算条数。

    sections 默认逐目录 load_section——坏一个版块只跳过该版块（与 consume_once 同口径，
    长驻 job 不能被一个坏配置打死）；测试经 sections 参数注入（TC-M2-22）。
    """
    close_old_connections()  # 长驻 job 线程入口
    now = now or timezone.now()
    if sections is None:
        from django.conf import settings as dj_settings

        from apps.collector.core import SectionConfigError, load_section

        cfgs = {}
        for child in sorted(Path(dj_settings.INFORADAR_SECTIONS_DIR).iterdir()):
            if not child.is_dir():
                continue
            try:
                cfg = load_section(child.name)
            except SectionConfigError:
                logger.exception("版块配置加载失败，热度重算跳过：%s", child.name)
                continue
            cfgs[cfg.slug] = cfg
    else:
        cfgs = {c.slug: c for c in sections}
    total = 0
    buffer: list[Item] = []
    qs = (Item.objects
          .filter(status=Item.Status.PROCESSED, published_at__gte=now - RECENT_WINDOW)
          .select_related("source", "section")
          .order_by("id"))
    for item in qs:
        cfg = cfgs.get(item.section.slug)
        if cfg is None or item.importance is None:
            continue  # 版块配置已移除 / 无重要度（不该有，防御）
        weight = ((item.source.weight if item.source_id else None)
                  or item.section.default_source_weight)
        item.heat_score = compute_heat(
            weight=weight, importance=item.importance, published_at=item.published_at,
            half_life_hours=cfg.section["heat"]["half_life_hours"], now=now)
        buffer.append(item)
        if len(buffer) >= batch_size:
            total += _flush(buffer)
    total += _flush(buffer)
    logger.info("热度重算完成：%d 条（近 %d 天 processed）", total, RECENT_WINDOW.days)
    return total
