"""热度重算测试（M2-T7；TC-M2-16、21、22、28）。

TC-M2-16（公式边界）落本文件而非 test_queue：公式单一落点在 heat.py（Ruling，见 ledger）。
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Item, Section, Source
from apps.collector.core import load_section
from apps.pipeline.heat import compute_heat, recompute_heat

FROZEN = timezone.now()


@pytest.fixture(autouse=True)
def _no_connection_close(monkeypatch):
    """heat job 的 close_old_connections 会杀 pytest 事务连接，单测替换 no-op
    （同 test_scheduler 先例）。"""
    from apps.pipeline import heat as heat_mod

    monkeypatch.setattr(heat_mod, "close_old_connections", lambda: None)


def make_item(section, source, title, *, published, status=Item.Status.PROCESSED, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, published_at=published, status=status,
        importance=2, heat_score=Decimal("9.99"))
    defaults.update(kw)
    return Item.objects.create(**defaults)


def test_heat_formula_boundaries():
    """TC-M2-16：Δt=0 → w×i；Δt=36h → 0.5×w×i；Δt=72h → 0.25×w×i（半衰期 36h）。"""
    kw = dict(weight=Decimal("2.00"), importance=3, half_life_hours=36)
    assert compute_heat(published_at=FROZEN, now=FROZEN, **kw) == Decimal("6.00")
    assert compute_heat(
        published_at=FROZEN - timedelta(hours=36), now=FROZEN, **kw) == Decimal("3.00")
    assert compute_heat(
        published_at=FROZEN - timedelta(hours=72), now=FROZEN, **kw) == Decimal("1.50")


def test_recompute_scope_only_recent_processed(db):
    """TC-M2-21：只重算近 7 天 processed；8 天外的与 llm_pending 不动。"""
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/r")
    recent = make_item(section, source, "近", published=FROZEN - timedelta(days=1))
    old = make_item(section, source, "旧", published=FROZEN - timedelta(days=8))
    pending = make_item(section, source, "待", published=FROZEN - timedelta(days=1),
                        status=Item.Status.LLM_PENDING)
    assert recompute_heat(now=FROZEN) == 1
    recent.refresh_from_db()
    old.refresh_from_db()
    pending.refresh_from_db()
    assert recent.heat_score != Decimal("9.99")
    assert old.heat_score == Decimal("9.99")
    assert pending.heat_score == Decimal("9.99")


def test_half_life_read_from_section_config(section_dir, db):
    """TC-M2-22：同一批条目，配置 24h vs 48h → 分数不同（半衰期只读版块配置，铁律 #4）。"""
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/r")
    item = make_item(section, source, "半衰", published=FROZEN - timedelta(hours=24),
                     importance=2)

    yaml_path = section_dir / "ai" / "section.yaml"
    text = yaml_path.read_text(encoding="utf-8")
    yaml_path.write_text(text.replace("half_life_hours: 36", "half_life_hours: 24"),
                         encoding="utf-8")
    cfg24 = load_section("ai", base_dir=section_dir)
    assert recompute_heat(now=FROZEN, sections=[cfg24]) == 1
    item.refresh_from_db()
    score24 = item.heat_score
    assert score24 == Decimal("1.00")  # 1×2×2^(-24/24) = 1.00

    yaml_path.write_text(text.replace("half_life_hours: 36", "half_life_hours: 48"),
                         encoding="utf-8")
    cfg48 = load_section("ai", base_dir=section_dir)
    assert recompute_heat(now=FROZEN, sections=[cfg48]) == 1
    item.refresh_from_db()
    assert item.heat_score != score24


def test_heat_always_two_decimals():
    """TC-M2-28：任意输入 → 两位小数 Decimal。"""
    score = compute_heat(
        weight=Decimal("1.30"), importance=2,
        published_at=FROZEN - timedelta(hours=3), half_life_hours=7, now=FROZEN)
    assert isinstance(score, Decimal)
    assert score.as_tuple().exponent == -2
    assert score == Decimal("1.93")  # 1.3×2×2^(-3/7) ≈ 1.9318 → 1.93


def test_future_published_at_clamped_not_crash():
    """评审 C1：feed 给未来时间（年份错/时钟坏）→ 不炸 InvalidOperation，按 Δt=0 满分。

    2^(-Δt/半衰期) 在 Δt 大负数时超出 Decimal 精度，quantize 抛 InvalidOperation——
    该异常非 LLMError，会绕过 llm_failed 计数形成无限重试循环（真实烧钱）。
    """
    score = compute_heat(
        weight=Decimal("2.00"), importance=3,
        published_at=FROZEN + timedelta(days=400), half_life_hours=36, now=FROZEN)
    assert score == Decimal("6.00")  # 未来内容无衰减加成，按 Δt=0


def test_recompute_skips_bad_section_config(section_dir, db, monkeypatch):
    """评审 I4：一个坏版块配置不炸整个每小时重算 job（与 consume_once 同口径）。"""
    from apps.collector.core import SectionConfigError, load_section

    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源", type="rss", url="http://e.com/r")
    item = make_item(section, source, "近好", published=FROZEN - timedelta(days=1))
    good = load_section("ai", base_dir=section_dir)

    def mixed():
        yield good
        raise SectionConfigError("[broken.yaml 第 1 行] 坏配置")

    monkeypatch.setattr("apps.collector.core.load_all_sections", mixed)
    assert recompute_heat(now=FROZEN) == 1  # 坏配置被跳过，好版块照常重算
    item.refresh_from_db()
    assert item.heat_score != Decimal("9.99")
