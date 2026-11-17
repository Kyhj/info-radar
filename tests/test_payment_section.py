"""v2.2 payment 版块配置测试（M1-T0；TC-M1-01~03/B-P1，直接读仓库 config/sections/payment）。

纯消费方版块：零 apps/ 改动，本文件是本版唯一新增 Python（测试文件不属
零 Python 红线——policy M3-T2 先例）。快照式只读断言，坏例仍由 ai 副本用例盖。
"""
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings

from apps.catalog.models import Section, Source
from apps.collector.core import load_all_sections, load_section
from apps.collector.core.seed import sync_section

# 列表序 = 判定优先序（细化 §1.2 taxonomy 表；稳定币排在支付机构前）
PAYMENT_TAXONOMY_ORDER = [
    "中国跨境支付监管", "海外监管与市场准入", "卡组织与银行合规",
    "稳定币与数字资产支付", "支付机构与产品", "清算与基础设施",
]


def test_payment_section_loads():
    """TC-M1-01：八件套加载与关键字段——slug/name/enabled、36h 半衰期、双语、
    taxonomy 六类顺序=判定优先序、schema 五字段与 policy 逐字一致（deadline 生成列
    红线）、13 组 queries、无 site_limits 键（云上 bing site: 降级天然规避）。"""
    cfg = load_section("payment")
    assert cfg.slug == "payment"
    assert cfg.section["name"] == "跨境支付"
    assert cfg.section["enabled"] is True
    assert cfg.section["heat"]["half_life_hours"] == 36     # 新闻类档（policy 720h 慢衰减）
    assert set(cfg.section["languages"]) == {"zh", "en"}
    assert list(cfg.taxonomy) == PAYMENT_TAXONOMY_ORDER      # dict 保序 = yaml 列表序

    policy = load_section("policy")
    assert [f["name"] for f in cfg.schema_fields] == [
        "issuer", "doc_number", "level", "region",
        "effective_date", "deadline"]  # v2.3 M3 region 对齐
    assert ([f["name"] for f in cfg.schema_fields]
            == [f["name"] for f in policy.schema_fields])   # 与 policy 逐字一致

    assert len(cfg.search["queries"]) == 13
    assert "site_limits" not in cfg.search
    assert cfg.search["engines"] == ["bing", "yandex"]
    assert cfg.search["interval_minutes"] == 120
    assert "json" in cfg.prompt.lower()  # DeepSeek JSON mode 前置，勿删
    assert "{taxonomy}" in cfg.prompt    # 分类体系注入占位符


@pytest.mark.django_db
def test_payment_section_seeds():
    """TC-M1-02：全版块 seed → payment 版块行 + 支付搜索源（config 全量透传、
    interval 120）；复跑幂等；ai/policy 既有源行存在性不红（运行态保护由既有用例盖）。"""
    reports = {cfg.slug: sync_section(cfg) for cfg in load_all_sections()}
    assert reports["payment"].sources_added == [
        "PYMNTS", "CoinDesk", "Cointelegraph", "支付搜索"]

    section = Section.objects.get(slug="payment")
    assert section.name == "跨境支付"
    assert section.heat_half_life_hours == 36
    assert section.enabled is True

    search = Source.objects.get(section=section, type="search")
    assert search.name == "支付搜索"
    assert search.url.startswith("https://")   # 第一引擎基址（信息性占位）
    assert search.interval_minutes == 120
    assert search.weight == Decimal("1.00")    # 版块 default_source_weight
    assert search.config == load_section("payment").search  # 全量透传

    # 既有版块源行存在性（不被动断言由 test_seed_sections 运行态保护用例盖）
    assert Source.objects.filter(name="政策搜索", type="search").exists()
    assert Source.objects.filter(name="量子位").exists()

    assert not sync_section(load_section("payment")).changed  # 复跑幂等


@pytest.mark.django_db
def test_payment_rss_sources_and_pages_legit():
    """TC-M1-03（2026-10-26 修订，owner 拍板偏离 Q16）：英文 RSS 三源 + pages 仅
    .gitkeep → loader 无异常；seed 后 payment 版块 3 条 rss 源 + 1 条 search 源。"""
    cfg = load_section("payment")
    assert [(s["name"], s["type"]) for s in cfg.sources] == [
        ("PYMNTS", "rss"), ("CoinDesk", "rss"), ("Cointelegraph", "rss")]
    assert all(s["url"].startswith("https://") for s in cfg.sources)

    pages = Path(settings.INFORADAR_SECTIONS_DIR) / "payment" / "pages"
    assert sorted(p.name for p in pages.iterdir()) == [".gitkeep"]

    sync_section(cfg)
    section = Section.objects.get(slug="payment")
    rows = {s.name: s.type for s in Source.objects.filter(section=section)}
    assert rows == {"PYMNTS": "rss", "CoinDesk": "rss",
                    "Cointelegraph": "rss", "支付搜索": "search"}
