"""ingest：条目落库唯一入口（铁律 #1，绕过即绕过判重）。M0 只做 URL 级查重。"""
import hashlib
import logging
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.catalog.models import Item, Section, Source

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
    """逐条：归一化 → 超长跳过 → 预查命中计数 → 建库（竞态 IntegrityError 计数）。"""
    result = IngestResult()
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
                    Item.objects.create(
                        section=section, source=source, url=u, url_hash=h,
                        title=raw.title,
                        content_snip=(raw.raw_content or "")[:CONTENT_SNIP_MAX],
                        published_at=raw.published_at or timezone.now(),
                        status=Item.Status.LLM_PENDING)  # MVP 粗筛关闭，直通入队（§2.6）
            except IntegrityError:
                result.dup += 1  # 并发竞态兜底（防坑 #4），别让它 500
                continue
        except Exception:
            # 单条坏数据（坏端口 ValueError / 超长标题 DataError 等）不许挂掉整轮抓取（评审 #1）
            logger.warning("ingest 单条失败，跳过：%r", raw, exc_info=True)
            continue
        result.new += 1
    return result
