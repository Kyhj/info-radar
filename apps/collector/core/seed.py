"""seed 同步业务（M0-T4）：YAML 定义 → DB。冲突策略是本任务全部难点。

口径（细化 §M0-T4 表）：结构性字段更新列差异；运行状态字段
（enabled/etag/last_modified/last_run_at/next_run_at/consecutive_failures/backoff_until）
永不碰；YAML 删除留库提示，由人决定是否禁用（FetchLog 历史要挂靠）。命令只编排，业务在这。
"""
from dataclasses import dataclass, field
from decimal import Decimal

from apps.catalog.models import Section, Source

# seed 允许更新的结构性定义字段；note 也是 YAML 定义字段，故列入（表外补漏，运行状态仍在保护清单外）
SOURCE_DEFINITION_FIELDS = (
    "name", "url", "type", "parser", "config", "interval_minutes", "weight", "note")
SECTION_DEFINITION_FIELDS = (
    "name", "description", "enabled", "heat_half_life_hours",
    "default_source_weight", "weight_min", "weight_max")


@dataclass
class SyncReport:
    slug: str
    sources_added: list = field(default_factory=list)
    sources_updated: list = field(default_factory=list)  # (name, [差异串])
    sources_removed: list = field(default_factory=list)  # YAML 已移除，DB 保留
    section_updated: list = field(default_factory=list)  # 版块定义字段差异串

    @property
    def changed(self) -> bool:
        return bool(
            self.sources_added or self.sources_updated
            or self.sources_removed or self.section_updated)


def _dec(v) -> Decimal:
    """YAML 数值 → DecimalField(3,2) 对齐值（float 直接 Decimal 会带二进制尾巴）。"""
    return Decimal(str(v)).quantize(Decimal("0.01"))


def _source_values(s: dict) -> dict:
    """YAML source dict → DB 字段值（类型对齐），供插入与差异比较共用。"""
    return {
        "name": s["name"],
        "url": s["url"],
        "type": s["type"],
        "parser": s.get("parser", ""),
        "config": s.get("config") or {},
        "interval_minutes": s.get("interval_minutes", 30),
        "weight": _dec(s.get("weight", 1)),
        "note": s.get("note", ""),
    }


def _sync_section_row(cfg) -> tuple[Section, list]:
    heat = cfg.section.get("heat", {})
    weight_range = heat.get("weight_range") or [0.5, 2.0]
    defaults = {
        "name": cfg.section.get("name", cfg.slug),
        "description": cfg.section.get("description", ""),
        "enabled": cfg.section.get("enabled", True),
        "heat_half_life_hours": heat.get("half_life_hours", 36),
        "default_source_weight": _dec(heat.get("default_source_weight", 1)),
        "weight_min": _dec(weight_range[0]),
        "weight_max": _dec(weight_range[1]),
    }
    section = Section.objects.filter(slug=cfg.slug).first()
    if section is None:
        return Section.objects.create(slug=cfg.slug, **defaults), []

    diffs = []
    for f, new in defaults.items():
        old = getattr(section, f)
        if old != new:
            diffs.append(f"{f}: {old} → {new}")
            setattr(section, f, new)
    if diffs:
        section.save(update_fields=list(defaults))
    return section, diffs


def sync_section(cfg) -> SyncReport:
    """把一个版块的七件套定义同步入库，返回带差异明细的报告。"""
    report = SyncReport(slug=cfg.slug)
    section, section_diffs = _sync_section_row(cfg)
    report.section_updated = section_diffs

    existing = {s.name: s for s in Source.objects.filter(section=section)}
    yaml_names = set()
    for s in cfg.sources:
        vals = _source_values(s)
        yaml_names.add(vals["name"])
        src = existing.get(vals["name"])
        if src is None:
            Source.objects.create(
                section=section, enabled=s.get("enabled", True), **vals)
            report.sources_added.append(vals["name"])
            continue
        diffs = []
        for f in SOURCE_DEFINITION_FIELDS:
            old, new = getattr(src, f), vals[f]
            if old != new:
                diffs.append(f"{f}: {old} → {new}")
                setattr(src, f, new)
        if diffs:
            src.save(update_fields=list(SOURCE_DEFINITION_FIELDS))
            report.sources_updated.append((vals["name"], diffs))

    report.sources_removed = [n for n in existing if n not in yaml_names]
    return report
