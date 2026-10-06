"""ingest：条目落库唯一入口（铁律 #1，绕过即绕过判重）。

M1-T5 接判重三件套：URL 级（跳过）+ 标题精确/相似级（先落库再 UPDATE duplicate_of，
留库可审计）。dup 计数三路径（预查 / IntegrityError 竞态 / 标题判重）都进
FetchLog.items_dup（由 runner 落账）。
"""
import hashlib
import logging
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.catalog.models import Item, Section, Source

from .dedupe import find_duplicate, window_candidates
from .normalize import MAX_URL_LENGTH, normalize_url

logger = logging.getLogger(__name__)

CONTENT_SNIP_MAX = 4000  # 定案 #8：库内只存引文，LLM 组装直接用


@dataclass
class IngestResult:
    new: int = 0
    dup: int = 0


def url_hash(normalized_url: str) -> str:
    return hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()


def ingest(section: Section, source: Source, raw_items) -> IngestResult:
    """逐条：归一化 → 超长跳过 → URL 预查 → 落库 → 标题两判挂 duplicate_of。

    标题候选每批取一次窗口（§5.5 内存比对）；本批新建条目实时追加进候选，
    同批后条也能命中先条（聚合源同批多发同事件很常见）。
    """
    result = IngestResult()
    candidates = window_candidates(section)
    for raw in raw_items:
        try:
            u = normalize_url(raw.url)
            if len(u) > MAX_URL_LENGTH:
                logger.warning("URL 归一化后超 %d 字符，跳过：%.100s", MAX_URL_LENGTH, raw.url)
                continue
            h = url_hash(u)
            if Item.objects.filter(url_hash=h).exists():
                result.dup += 1
                continue
            try:
                with transaction.atomic():
                    item = Item.objects.create(
                        section=section, source=source, url=u, url_hash=h,
                        title=raw.title,
                        content_snip=(raw.raw_content or "")[:CONTENT_SNIP_MAX],
                        published_at=raw.published_at or timezone.now(),
                        status=Item.Status.LLM_PENDING)  # MVP 粗筛关闭，直通入队（§2.6）
            except IntegrityError:
                result.dup += 1  # 并发竞态兜底（防坑 #4），别让它 500
                continue
            hit = find_duplicate(raw.title, candidates, exclude_pk=item.pk)
            if hit is not None:
                # 先落库再关联（定案 #6：留库可审计）；queryset.update 不触发 auto_now，
                # 但 updated_at 语义是状态机滞留判定（M2），挂 dup 不属于状态变更，不写
                Item.objects.filter(pk=item.pk).update(duplicate_of=hit)
                result.dup += 1
            else:
                result.new += 1
            candidates.append(item)  # 同批后条可命中先条
        except Exception:
            # 单条坏数据（坏端口 ValueError / 超长标题 DataError 等）不许挂掉整轮抓取（评审 #1）
            logger.warning("ingest 单条失败，跳过：%r", raw, exc_info=True)
            continue
    return result
