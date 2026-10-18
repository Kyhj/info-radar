"""seed_sections 测试（M0-T4；TC-M0-21~25、32）。

冲突口径（细化 §M0-T4 表）：结构性字段更新列差异；运行状态字段永不碰；
YAML 删除留库提示。身份键 = source.name。
"""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Section, Source
from apps.collector.core import load_section
from apps.collector.core.seed import SOURCE_DEFINITION_FIELDS, sync_section

WATCH = (*SOURCE_DEFINITION_FIELDS, "enabled", "backoff_until", "next_run_at")


def _snapshot():
    return {
        s.name: {f: getattr(s, f) for f in WATCH}
        for s in Source.objects.select_related("section").order_by("id")
    }


@pytest.fixture
def ai_cfg(section_dir):
    return load_section("ai", base_dir=section_dir)


@pytest.mark.django_db
def test_first_seed_inserts_all(ai_cfg):
    """TC-M0-21：空 DB 首次同步全量插入，逐条 + 新增。"""
    report = sync_section(ai_cfg)
    assert report.sources_added == [s["name"] for s in ai_cfg.sources]
    assert Section.objects.count() == 1
    assert Source.objects.count() == len(ai_cfg.sources)
    src = Source.objects.get(name="量子位")
    assert src.section.slug == "ai"
    assert src.enabled is True  # 插入时 enabled 取 YAML 值
    assert Source.objects.get(name="机器之心").enabled is False  # T1 已验证失效，YAML 值为 false
    assert src.weight == Decimal("1.20")


@pytest.mark.django_db
def test_seed_idempotent(ai_cfg):
    """TC-M0-22：同输入跑两遍，第二遍无 DB 变更、无差异报告。"""
    sync_section(ai_cfg)
    before = _snapshot()
    report = sync_section(ai_cfg)
    assert not report.changed
    assert _snapshot() == before


@pytest.mark.django_db
def test_seed_updates_structural_fields(ai_cfg, section_dir):
    """TC-M0-23：改 fixture 的 url/weight → seed 更新 DB 且列出差异。"""
    sync_section(ai_cfg)
    p = section_dir / "ai" / "sources.yaml"
    text = p.read_text(encoding="utf-8")
    text = text.replace(
        "    url: https://www.jiqizhixin.com/rss",
        "    url: https://www.jiqizhixin.com/rss2", 1)
    text = text.replace("    weight: 1.4", "    weight: 1.8", 1)
    p.write_text(text, encoding="utf-8")

    report = sync_section(load_section("ai", base_dir=section_dir))
    assert len(report.sources_updated) == 1
    name, diffs = report.sources_updated[0]
    assert name == "机器之心"
    assert any("url" in d for d in diffs) and any("weight" in d for d in diffs)
    src = Source.objects.get(name="机器之心")
    assert src.url == "https://www.jiqizhixin.com/rss2"
    assert src.weight == Decimal("1.80")


@pytest.mark.django_db
def test_seed_protects_runtime_fields(ai_cfg):
    """TC-M0-24：预置 enabled=False 且 backoff_until 非空的源 → seed 后原样保留。"""
    sync_section(ai_cfg)
    src = Source.objects.get(name="机器之心")
    backoff = timezone.now()
    Source.objects.filter(pk=src.pk).update(enabled=False, backoff_until=backoff)

    report = sync_section(ai_cfg)
    assert not report.changed
    src.refresh_from_db()
    assert src.enabled is False
    assert src.backoff_until == backoff


@pytest.mark.django_db
def test_seed_keeps_yaml_removed_source(ai_cfg, section_dir):
    """TC-M0-25：YAML 删一源 → DB 记录保留 + 「YAML 已移除」提示，不物理删。"""
    sync_section(ai_cfg)
    p = section_dir / "ai" / "sources.yaml"
    text = p.read_text(encoding="utf-8")
    block = text[text.index("  - name: 量子位"):text.index("  - name: AI前线")]
    p.write_text(text.replace(block, ""), encoding="utf-8")

    cfg2 = load_section("ai", base_dir=section_dir)
    report = sync_section(cfg2)
    assert "量子位" in report.sources_removed
    assert Source.objects.filter(name="量子位").exists()
    assert Source.objects.count() == len(cfg2.sources) + 1


@pytest.mark.django_db
def test_seed_updates_config(ai_cfg, section_dir):
    """TC-M0-32：只改某源 config → seed 列差异并更新（结构性字段集合含 config）。"""
    sync_section(ai_cfg)
    p = section_dir / "ai" / "sources.yaml"
    text = p.read_text(encoding="utf-8")
    text = text.replace(
        "    url: https://www.jiqizhixin.com/rss",
        "    url: https://www.jiqizhixin.com/rss\n    config:\n      page_size: 20", 1)
    p.write_text(text, encoding="utf-8")

    report = sync_section(load_section("ai", base_dir=section_dir))
    name, diffs = report.sources_updated[0]
    assert name == "机器之心" and any("config" in d for d in diffs)
    assert Source.objects.get(name="机器之心").config == {"page_size": 20}


@pytest.mark.django_db
def test_36kr_web_source_seeds_correctly(ai_cfg):
    """TC-P3-01：36kr 定义落库——type/config.rules 正确，二遍无变更。"""
    sync_section(ai_cfg)
    src = Source.objects.get(name="36kr")
    assert src.type == "playwright"
    assert src.config == {"rules": "kr36"}
    assert src.enabled is True  # YAML 值 true（P3-T2 验证期起启用，生产升级随 YAML 带入）
    assert not sync_section(ai_cfg).changed
