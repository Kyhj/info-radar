"""日报组装（M4-T1/T2）：取条目 → 分组渲染 Markdown → 落库；推送编排见 T3/T4（细化 §8.2）。

幂等锚点：Digest (section, period, period_key) 唯一；--force 只覆盖未推送的
（PushLog 无 sent 才放行）。dry-run 只生成返回（不落库不推送），供 --send 前目测。
"""
import logging
from datetime import timedelta

from django.db import IntegrityError
from django.utils import timezone as dj_tz

from apps.catalog.models import Digest, Item, PushLog, Section
from apps.collector.core.loader import SectionConfig, load_section
from apps.digests.channels import REGISTRY
from apps.pipeline import llm

EMPTY_TEXT = "今日无重要动态。"

# 导读 prompt 是 builder 常量（按版块定制时再升级进 digest.yaml，YAGNI）；
# 输入=入选条目 hook 列表，顺序=排序后（-published_at）。
LEAD_PROMPT = (
    "你是「AI 情报日报」的编辑。下面是今天入选条目的一句话导读，按发布时间从新到旧排列。"
    "请写一段 80~150 字的今日导读：概括今天最值得关注的动向和整体基调，"
    "信息密度高、语气克制，不要逐条罗列，不要用 markdown 标题或列表，直接输出正文。\n\n"
    "## 今日条目导读\n\n{hooks}"
)


def _make_lead(items: list[Item], cfg: SectionConfig) -> str:
    """今日导读：一次调用；失败不拦日报（lead 留空照发）。"""
    if not cfg.digest["daily"].get("lead_intro") or not items:
        return ""
    hooks = "\n".join(f"- {it.hook}" for it in items)
    try:
        return llm.complete_text(LEAD_PROMPT.format(hooks=hooks))
    except llm.LLMError as e:
        logging.getLogger(__name__).warning("日报导读生成失败，本期无导读：%s", e)
        return ""


def _escape_title(title: str) -> str:
    """飞书 markdown 与链接语法同款，标题里只有 [ ] 会打断。"""
    return title.replace("[", "\\[").replace("]", "\\]")


def _select(section: Section, daily: dict):
    """取条目口径（与看板默认视图对齐）：processed + relevant≠False + 非重复 + 窗口内。
    主筛选 importance≥min_importance 按 -published_at 取上限；不足 max_items 时
    其余合格条目按重要度优先补齐（hotfix-20261012），最终列表仍按 -published_at 展示。"""
    base = (Item.objects
            .filter(
                section=section, status=Item.Status.PROCESSED,
                duplicate_of__isnull=True,
                published_at__gte=dj_tz.now() - timedelta(hours=daily["window_hours"]))
            .exclude(relevant=False))
    max_items = daily["max_items"]
    items = list(base.filter(importance__gte=daily["min_importance"])
                 .order_by("-published_at")[:max_items])
    if len(items) < max_items:
        items += list(base.filter(importance__lt=daily["min_importance"])
                      .order_by("-importance", "-published_at")
                      [: max_items - len(items)])
        items.sort(key=lambda it: it.published_at, reverse=True)
    return items


def _render(items: list[Item], cfg: SectionConfig) -> str:
    """按 taxonomy 顺序分组渲染；分类不在 taxonomy 里的（防御）排在其后。"""
    groups: dict[str, list[Item]] = {}
    for it in items:
        groups.setdefault(it.category, []).append(it)
    cats = ([c for c in cfg.taxonomy if c in groups]
            + sorted(c for c in groups if c not in cfg.taxonomy))
    lines: list[str] = []
    for cat in cats:
        lines += [f"## {cat}"]
        lines += [f"- [{_escape_title(it.title)}]({it.url})——{it.hook}【{cat}】★{it.importance}"
                  for it in groups[cat]]
        lines.append("")
    return "\n".join(lines).strip()


def build_digest(section_slug: str, *, send: bool = False, force: bool = False,
                 dry_run: bool = False,
                 cfg: SectionConfig | None = None) -> Digest | None:
    """生成当期日报并落库；send=True 按配置渠道推送（push 不上抛）。

    已存在返回 None（force 且未推送则覆盖后照常 send），dry-run 只生成不落库。
    """
    cfg = cfg or load_section(section_slug)
    daily = cfg.digest["daily"]
    section = Section.objects.get(slug=section_slug)
    items = list(_select(section, daily))
    period_key = dj_tz.localtime().date().isoformat()

    existing = None
    if not dry_run:  # 幂等判定在前：no-op 重跑（误触发/重启补跑）不白烧 LLM
        existing = Digest.objects.filter(
            section=section, period=Digest.Period.DAILY, period_key=period_key).first()
        if existing:
            pushed = existing.push_logs.filter(status=PushLog.Status.SENT).exists()
            if not force or pushed:
                return None

    # lead 钳 512：LLM 跑飞超长会让 MySQL 严格模式拒写，连累整个日报
    fields = dict(
        section=section, period=Digest.Period.DAILY, period_key=period_key,
        title=daily["title_template"].format(date=period_key),
        lead=_make_lead(items, cfg)[:512],
        content_md=_render(items, cfg) or EMPTY_TEXT,
        item_ids=[it.id for it in items])

    if dry_run:
        return Digest(**fields)

    if existing:
        for name, value in fields.items():
            setattr(existing, name, value)
        existing.save(update_fields=list(fields))
        digest = existing
    else:
        try:
            digest = Digest.objects.create(**fields)
        except IntegrityError:  # cron 重叠/并发生成竞态：已存在即让位
            return None
    if send:
        _push(digest, daily)
    return digest


def _push(digest: Digest, daily: dict) -> None:
    """逐配置渠道推送；push 内部吞异常（不影响次日），未知渠道名跳过告警。"""
    for name in daily.get("channels", []):
        channel = REGISTRY.get(name)
        if channel is None:
            import logging
            logging.getLogger(__name__).warning("digest.yaml 配置了未知渠道 %r，跳过", name)
            continue
        channel.push(digest)
