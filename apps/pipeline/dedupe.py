"""标题判重三件套（M1-T4，细化 §5.5）：归一化 → 精确 → 相似（difflib）。

内存比对不加列不加索引：ingest 每批经 window_candidates 取一次同版块 7 天窗口
（按 fetched_at，定案 #9），逐条在内存里先精确、再相似；命中取 id 最小（dup 链收敛）。
"""
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher

from django.conf import settings
from django.utils import timezone

from apps.catalog.models import Item

WINDOW_DAYS = 7


def normalize_title(title: str) -> str:
    """strip → NFKC（全半角归一）→ 保留字母数字与空白（剔标点）→ 空白折叠 → casefold。"""
    s = unicodedata.normalize("NFKC", title.strip())
    kept = "".join(ch for ch in s if ch.isalnum() or ch.isspace())
    return " ".join(kept.split()).casefold()


def window_candidates(section, now=None):
    """同版块 7 天窗口候选（ingest 每批取一次，内存比对——3500 条量级毫秒级，勿优化）。"""
    now = now or timezone.now()
    return list(Item.objects.filter(
        section=section, fetched_at__gte=now - timedelta(days=WINDOW_DAYS),
    ).only("id", "title"))


def find_duplicate(title: str, candidates, exclude_pk=None) -> Item | None:
    """窗口候选内判重：精确命中优先，其次相似 ≥ 阈值；命中一律取 id 最小者。"""
    norm = normalize_title(title)
    if not norm:
        return None
    threshold = getattr(settings, "INFORADAR_TITLE_SIMILARITY_THRESHOLD", 0.88)
    exact = similar = None
    for cand in candidates:
        if exclude_pk is not None and cand.id == exclude_pk:
            continue
        cand_norm = normalize_title(cand.title)
        if not cand_norm:
            continue
        if cand_norm == norm:
            if exact is None or cand.id < exact.id:
                exact = cand
        elif similar is None or cand.id < similar.id:
            if SequenceMatcher(None, norm, cand_norm).ratio() >= threshold:
                similar = cand
    return exact or similar
