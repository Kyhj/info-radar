"""热度（M2）：公式单一落点，写回（processor）与每小时重算（heat job）共用（细化 §6.6）。"""
from decimal import Decimal

from django.utils import timezone

TWO = Decimal(2)


def compute_heat(*, weight, importance, published_at, half_life_hours, now=None) -> Decimal:
    """heat = 来源权重 × 重要度 × 2^(-Δt/半衰期)，quantize 两位小数。

    Δt 按 published_at（与重算的 7 天窗口同口径），aware datetime 相减取小时。
    """
    now = now or timezone.now()
    hours = Decimal((now - published_at).total_seconds()) / Decimal(3600)
    decay = TWO ** (-hours / Decimal(half_life_hours))
    return (Decimal(weight) * Decimal(importance) * decay).quantize(Decimal("0.01"))
