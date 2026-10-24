"""批处理（M2-T4，细化 §6.5）：认领条目 → 组装 → LLM → 逐条校验 → 写回 + 记账。

失败分级（§6.4 表）：解析失败/空批/HTTP 异常 = 请求级（LLMRequestError，消费循环置
llm_failed 自动重拾）；单条字段错/category 越界 = 修复性重试 ≤2（错误串附回 prompt），
仍败该条 human_review 其余照写。幻觉 index 忽略 + 日志。正文直接用 content_snip
（ingest 已截 4000，定案 #8），组装时再按版块 content_max_chars 截一道。
写回 processed 后同步 ES（M3-T2 钩子）：失败进 es_sync.RETRY_SET，worker 60s 重投。
"""
import logging
from decimal import Decimal

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone
from pydantic import ValidationError

from apps.catalog.models import Item, LLMUsage, Section
from apps.collector.core import SectionConfigError, load_section
from apps.pipeline import es_sync, llm, queue, schemas
from apps.pipeline.extra_fields import validate_extra
from apps.pipeline.heat import compute_heat

logger = logging.getLogger(__name__)

MAX_CALLS = 3  # 1 次正常 + 修复性重试 ≤2（§6.5：同一请求最多调 3 次 LLM）


class LLMRequestError(llm.LLMError):
    """请求级失败：LLM 返回非法 JSON / 空批——整批 llm_failed 自动重拾。"""


def process_batch(items: list[Item], cfg, now=None) -> None:
    """处理一批（同一版块）条目：写回 processed，修不好的置 human_review。

    请求级失败抛 LLMRequestError 由调用方分级（消费循环 / process 命令共用）。
    """
    now = now or timezone.now()
    max_chars = cfg.section.get("processing", {}).get("content_max_chars", 4000)
    half_life = cfg.section["heat"]["half_life_hours"]
    entries = [
        {"index": i, "title": it.title, "content": (it.content_snip or "")[:max_chars]}
        for i, it in enumerate(items)]
    base_prompt = cfg.prompt
    prompt = base_prompt
    results: dict[int, schemas.LLMItemOut] = {}
    for _call_no in range(MAX_CALLS):
        raw = llm.complete_batch(entries, prompt, cfg.taxonomy)
        _record_usage(items, len(entries))
        try:
            outs = schemas.parse_items(raw)
        except ValueError as e:
            raise LLMRequestError(
                f"LLM 返回无法解析的 JSON：{e}；原始返回片段：{raw[:2000]}") from e
        if not outs:
            raise LLMRequestError("LLM 返回空 items")
        errors: list[str] = []
        for d in outs:
            try:
                out = schemas.LLMItemOut.model_validate(d)
            except ValidationError as e:
                idx = d.get("index") if isinstance(d, dict) else "?"
                errors.append(f"index={idx}: {'; '.join(str(x['msg']) for x in e.errors())}")
                continue
            if not 0 <= out.index < len(items):
                logger.warning("幻觉 index=%s 忽略（本批输入 %d 条）", out.index, len(items))
                continue
            if out.category not in cfg.taxonomy:
                errors.append(
                    f"index={out.index}: category {out.category!r} 不在版块分类体系内，"
                    "必须从 taxonomy 给出的候选中选")
                continue
            results[out.index] = out  # 后次覆盖前次：修复轮的输出更可信
        if not errors:
            break
        prompt = base_prompt + "\n\n上次输出存在以下错误，请修正：\n- " + "\n- ".join(errors)
    _write_back(items, results, half_life, now, cfg.schema_fields)
    missing = [it for i, it in enumerate(items) if i not in results]
    if missing:
        # 原始返回随日志留证（TC-M2-20：human_review 的可审计落点）
        logger.warning("批内 %d 条缺失/未过校验，置 human_review；末次原始返回：%s",
                       len(missing), raw[:2000])
        queue.mark_human_review(missing)


def _write_back(items, results, half_life, now, schema_fields) -> None:
    """有效输出落字段：processed + LLM 五件套 + relevant + heat + extra（relevant 不影响热度）。"""
    pks = []
    for i, out in results.items():
        item = items[i]
        weight = ((item.source.weight if item.source_id else None)
                  or item.section.default_source_weight)
        heat = compute_heat(weight=weight, importance=out.importance,
                            published_at=item.published_at, half_life_hours=half_life, now=now)
        Item.objects.filter(pk=item.pk).update(
            hook=out.hook[:256], summary_zh=out.summary_zh, category=out.category,
            importance=out.importance, entities=out.entities.model_dump(),
            relevant=out.relevant, heat_score=heat,
            extra=validate_extra(out.extra, schema_fields),  # v2.1：schema 空则恒 {}
            status=Item.Status.PROCESSED, updated_at=now)
        pks.append(item.pk)
    _sync_es(pks)


def _sync_es(pks: list[int]) -> None:
    """processed → ES 钩子（细化 §7.2）：回库取新值写入；失败进内存重试清单。"""
    for item in Item.objects.filter(pk__in=pks).select_related("section"):
        try:
            es_sync.index_item(item)
        except Exception as e:
            es_sync.RETRY_SET.add(item.pk)
            logger.warning("ES 写入失败 %s 进重试清单：%s", item.pk, e)


def consume_once(limit: int | None = None) -> int:
    """消费一轮（runworker 30s job 与 process 命令共用，两入口只编排）：
    reset_stale → 逐 enabled 版块认领并处理，直到队列空或达 limit。返回处理条数。

    版块配置加载失败只跳过该版块（长驻进程不能被一个坏配置打死）。
    """
    close_old_connections()  # 长驻线程入口（防坑 #9）
    queue.reset_stale()
    done = 0
    for section in Section.objects.filter(enabled=True):
        try:
            cfg = load_section(section.slug)
        except SectionConfigError:
            logger.exception("版块配置加载失败，本轮跳过：%s", section.slug)
            continue
        while limit is None or done < limit:
            items = queue.claim(section, n=settings.LLM_BATCH)
            if not items:
                break
            try:
                process_batch(items, cfg)
            except llm.LLMError as e:
                queue.mark_failed(items)
                logger.warning("请求级失败，%d 条置 llm_failed：%s", len(items), e)
                break  # LLM 大概率整体不可用；冷却 5min 内不会重拾，别空转
            done += len(items)
    return done


def _record_usage(items, count: int) -> None:
    """每次 LLM 调用记一行账（只记账不拦截）；tokens 读 llm.last_usage。"""
    if not llm.last_usage:
        return
    p, c = llm.last_usage
    cost = ((Decimal(p) * settings.LLM_PRICE_IN + Decimal(c) * settings.LLM_PRICE_OUT)
            / Decimal(1_000_000)).quantize(Decimal("0.0001"))
    LLMUsage.objects.create(
        section=items[0].section, model=settings.LLM_MODEL,
        prompt_tokens=p, completion_tokens=c, cost_cny=cost, items_count=count)
