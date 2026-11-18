"""seed_sections 测试（M0-T4；TC-M0-21~25、32）。

冲突口径（细化 §M0-T4 表）：结构性字段更新列差异；运行状态字段永不碰；
YAML 删除留库提示。身份键 = source.name。
"""
from decimal import Decimal

import pytest
from django.test import Client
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
    assert report.sources_added == [s["name"] for s in ai_cfg.sources] + ["搜索采集"]
    assert Section.objects.count() == 1
    assert Source.objects.count() == len(ai_cfg.sources) + 1  # +1 = search 源（v2.1）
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
    assert Source.objects.count() == len(cfg2.sources) + 2  # 量子位留库 + search 源（v2.1）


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


# ------------------------------------------------ v2.1 search 源同步（M2-T4；TC-M2-21~23）
SEARCH_YAML = """\
enabled: true
interval_minutes: 120
recency_days: 3
max_results_per_query: 20
engines:
  - bing
  - yandex
queries:
  - ["大模型", "发布"]
filter:
  min_title_relevance: 0.5
"""


@pytest.mark.django_db
def test_search_source_created(section_dir):
    """B13/TC-M2-21：search.yaml enabled → 恰 1 条 search 源（name 缺省、config 全量）。"""
    (section_dir / "ai" / "search.yaml").write_text(SEARCH_YAML, encoding="utf-8")
    cfg = load_section("ai", base_dir=section_dir)
    report = sync_section(cfg)
    assert "搜索采集" in report.sources_added
    row = Source.objects.get(type="search")
    assert row.name == "搜索采集"
    assert row.url.startswith("https://")
    assert row.config == cfg.search          # 全量透传（采集器自解释）
    assert row.interval_minutes == 120
    assert row.weight == Decimal("1.00")     # 版块 default_source_weight
    assert row.enabled is True


@pytest.mark.django_db
def test_search_source_idempotent_and_runtime_protected(section_dir):
    """TC-M2-22：二遍无变更；预置 enabled=False 运行态不被 seed 复活（铁律 #2）。"""
    (section_dir / "ai" / "search.yaml").write_text(SEARCH_YAML, encoding="utf-8")
    cfg = load_section("ai", base_dir=section_dir)
    sync_section(cfg)
    assert not sync_section(cfg).changed
    row = Source.objects.get(type="search")
    Source.objects.filter(pk=row.pk).update(enabled=False, backoff_until=timezone.now())
    sync_section(cfg)
    row.refresh_from_db()
    assert row.enabled is False


@pytest.mark.django_db
def test_search_disabled_no_row_and_hint(section_dir):
    """TC-M2-23：enabled:false 无行不建；已存在行 → 留库 + 人工处置提示（坑 15）。"""
    disabled = SEARCH_YAML.replace("enabled: true", "enabled: false")
    (section_dir / "ai" / "search.yaml").write_text(disabled, encoding="utf-8")
    sync_section(load_section("ai", base_dir=section_dir))
    assert not Source.objects.filter(type="search").exists()

    (section_dir / "ai" / "search.yaml").write_text(SEARCH_YAML, encoding="utf-8")
    sync_section(load_section("ai", base_dir=section_dir))
    (section_dir / "ai" / "search.yaml").write_text(disabled, encoding="utf-8")
    report2 = sync_section(load_section("ai", base_dir=section_dir))
    assert any("enabled:false" in s for s in report2.sources_removed)
    assert Source.objects.filter(type="search").exists()


# ------------- v2.1 policy 版块 seed（M3-T2；TC-M3-02，直接读仓库 policy 目录） -------------

@pytest.mark.django_db
def test_policy_section_seeds():
    """TC-M3-02：policy seed 全量——Section(出海政策, 720h) + 4 html 源
    （mofcom/cifnews 启用、customs/ebrun 禁用，rules 键对）+ 1 条「政策搜索」源；
    二遍无变更（幂等）。"""
    cfg = load_section("policy")
    report = sync_section(cfg)
    assert report.sources_added == [
        "商务部政策发布", "海关总署公告", "亿邦动力出海", "雨果跨境", "政策搜索"]

    section = Section.objects.get(slug="policy")
    assert section.name == "出海政策"
    assert section.heat_half_life_hours == 720

    html = {s.name: s for s in Source.objects.filter(section=section, type="html")}
    assert set(html) == {"商务部政策发布", "海关总署公告", "亿邦动力出海", "雨果跨境"}
    enabled_map = {s.name: s.enabled for s in html.values()}
    assert enabled_map == {  # mofcom/cifnews M5-T0 前翻 true，customs/ebrun 不达标保持禁用
        "商务部政策发布": True, "雨果跨境": True,
        "海关总署公告": False, "亿邦动力出海": False}
    assert {s.config["rules"] for s in html.values()} == {"mofcom", "customs", "ebrun", "cifnews"}

    search = Source.objects.get(section=section, type="search")
    assert search.name == "政策搜索"
    assert search.url.startswith("https://")  # 第一引擎基址（信息性占位）
    assert search.config == cfg.search        # 全量透传
    assert search.weight == Decimal("1.00")

    assert not sync_section(cfg).changed      # 二遍无变更


@pytest.mark.django_db
def test_seed_layout_pro_dashboard():
    """TC-M2-02：payment YAML layout → seed 落库 → /api/ui/sections 全链路返回。"""
    cfg = load_section("payment")
    sync_section(cfg)
    assert Section.objects.get(slug="payment").layout == "pro_dashboard"
    assert not sync_section(cfg).changed
    data = Client().get("/api/ui/sections").json()["data"]
    by_slug = {s["slug"]: s for s in data}
    assert by_slug["payment"]["layout"] == "pro_dashboard"
