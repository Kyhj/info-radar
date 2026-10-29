"""M1-T1 Section.layout 全链路（TC-M1-01~03）：yaml → seed → 落库 → /api/ui/sections。

坑 12 口径：断言落库值（Section.layout），不是「seed 不报错」。
"""
import pytest
from django.test import Client

from apps.catalog.models import Section
from apps.collector.core import load_section
from apps.collector.core.seed import sync_section


def _set_yaml_layout(section_dir, value):
    """改 fixture 的 ai/section.yaml 的 layout 键：None = 删键，否则设该值。"""
    p = section_dir / "ai" / "section.yaml"
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()
             if not ln.startswith("layout:")]
    if value is not None:
        lines.insert(lines.index("enabled: true") + 1, f"layout: {value}")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return load_section("ai", base_dir=section_dir)


@pytest.mark.django_db
def test_layout_seeds_from_yaml_and_idempotent(section_dir):
    """TC-M1-01：yaml layout 非默认值 → 落库该值；二跑值不变。"""
    cfg = _set_yaml_layout(section_dir, "geo_action")
    sync_section(cfg)
    assert Section.objects.get(slug="ai").layout == "geo_action"
    sync_section(cfg)
    assert Section.objects.get(slug="ai").layout == "geo_action"


@pytest.mark.django_db
def test_layout_missing_key_defaults(section_dir):
    """TC-M1-02：yaml 缺 layout 键 → 落库 "default"（断言落库值——坑 12）。"""
    cfg = _set_yaml_layout(section_dir, None)
    sync_section(cfg)
    assert Section.objects.get(slug="ai").layout == "default"


@pytest.mark.django_db
def test_sections_endpoint_returns_layout(ai_section):
    """TC-M1-03：/api/ui/sections 每项含 layout 且与库一致（非视图硬编码）。"""
    sync_section(ai_section)
    Section.objects.create(slug="custom", name="自定义", layout="geo_action")
    data = Client().get("/api/ui/sections").json()["data"]
    by_slug = {s["slug"]: s for s in data}
    assert by_slug["ai"]["layout"] == "default"
    assert by_slug["custom"]["layout"] == "geo_action"
