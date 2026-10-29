"""版块加载器测试（M0-T3；TC-M0-14~20、31）。

坏例不放假副本：section_dir 从仓库 config/sections/ai copytree 到 tmp，
测试内变异构造——副本不漂移，坏例不占仓库空间（测试用例 §0.1）。
"""
import pytest

from apps.collector.core import SectionConfigError, load_section


def test_full_config_loads(ai_section):
    """TC-M0-14：完整配置加载——20 源（19 rss/api + v1.1 的 36kr）/ 7 类，八件套齐备。"""
    assert ai_section.slug == "ai"
    assert len(ai_section.sources) == 20
    assert len(ai_section.taxonomy) == 7
    assert ai_section.taxonomy["模型发布"]
    assert ai_section.prompt and "JSON" in ai_section.prompt
    assert ai_section.schema_fields == []
    assert ai_section.digest["daily"]["cron"] == "0 8 * * *"
    assert ai_section.search["queries"]
    assert ai_section.section["heat"]["half_life_hours"] == 36


def test_missing_file_reports_filename(section_dir):
    """TC-M0-15：缺文件报错指明缺哪个文件。"""
    (section_dir / "ai" / "prompt.md").unlink()
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "prompt.md" in str(ei.value)


def test_bad_source_type(section_dir):
    """TC-M0-16：source type 非法（合法集 rss/api/html/search/playwright）。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace("    type: rss", "    type: nosuch", 1),
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "nosuch" in str(ei.value)


def test_duplicate_category_name(section_dir):
    """TC-M0-17：分类名重复，报错指明哪一行。"""
    p = section_dir / "ai" / "taxonomy.yaml"
    text = p.read_text(encoding="utf-8")
    p.write_text(text + "\n  - name: 模型发布\n    guide: 重复的分类\n", encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "模型发布" in str(ei.value)


def test_slug_mismatch_dirname(section_dir):
    """TC-M0-18：目录 ai/ 内 slug 写 ai2 → 报错。"""
    p = section_dir / "ai" / "section.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace("slug: ai", "slug: ai2"),
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "ai2" in str(ei.value)


def test_interval_below_politeness_floor(section_dir):
    """TC-M0-19：interval_minutes: 4 低于礼貌下限 5 → 报错。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace("interval_minutes: 30", "interval_minutes: 4", 1),
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "4" in str(ei.value)


def test_api_source_missing_parser(section_dir):
    """TC-M0-20：type 改成 api 但没带 parser → 报错。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8").replace("    type: rss", "    type: api", 1),
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    assert "parser" in str(ei.value)


def test_duplicate_source_name(section_dir):
    """M0 评审遗留：source.name 版块内重复（seed 以 name 为身份键）→ 报错带定位。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8")
        + "\n  - name: 量子位\n    type: rss\n    url: https://e.com/dup\n"
          "    interval_minutes: 30\n",
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    msg = str(ei.value)
    assert "量子位" in msg and "[sources.yaml" in msg


# TC-M0-31：三种坏例的报错信息都含 [文件名 与 第 N 行
@pytest.mark.parametrize(
    "filename, mutate",
    [
        ("sources.yaml", lambda t: t.replace("    type: rss", "    type: nosuch", 1)),
        ("taxonomy.yaml", lambda t: t + "\n  - name: 模型发布\n    guide: 重复的分类\n"),
        ("sources.yaml", lambda t: t.replace("interval_minutes: 30", "interval_minutes: 4", 1)),
    ],
)
def test_errors_carry_file_and_line(section_dir, filename, mutate):
    p = section_dir / "ai" / filename
    p.write_text(mutate(p.read_text(encoding="utf-8")), encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    msg = str(ei.value)
    assert f"[{filename}" in msg, msg
    assert "第" in msg and "行" in msg, msg


# ==================== v1.1 扩展（TC-P1-06~09）：pages/ 规则加载 ====================

def test_page_rule_file_missing(section_dir):
    """TC-P1-06：pages/<key>.yaml 不存在 → 报错带 [kr36.yaml 风格定位。

    （用例锚 key 用 nosuch：仓库 ai 版块已落配真实 kr36.yaml，copytree 随行进 tmp。）
    """
    from apps.collector.core import load_page_rule

    with pytest.raises(SectionConfigError) as ei:
        load_page_rule("ai", "nosuch", base_dir=section_dir)
    assert "[nosuch.yaml" in str(ei.value)


def test_page_rule_top_level_not_mapping(section_dir):
    """TC-P1-07：规则文件顶层是列表 → 报错带行号。"""
    from apps.collector.core import load_page_rule

    pages = section_dir / "ai" / "pages"
    pages.mkdir(exist_ok=True)  # 仓库 ai 版块已带 pages/（kr36），copytree 随行
    (pages / "bad.yaml").write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_page_rule("ai", "bad", base_dir=section_dir)
    msg = str(ei.value)
    assert "[bad.yaml" in msg and "第" in msg and "行" in msg


def test_html_source_without_rules_rejected(section_dir):
    """TC-P1-08：html 源没带 config.rules → load_section 报错指明该源。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8")
        + "\n  - name: 网页示例源\n    type: html\n    url: https://e.com/\n"
          "    interval_minutes: 30\n",
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    msg = str(ei.value)
    assert "网页示例源" in msg and "config.rules" in msg


def test_html_source_with_rules_and_rss_api_untouched(section_dir):
    """TC-P1-09：html 源带 config.rules 照常加载；既有 rss/api 源无 config 不受影响。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8")
        + "\n  - name: 网页示例源\n    type: html\n    url: https://e.com/\n"
          "    interval_minutes: 30\n    config:\n      rules: kr36\n",
        encoding="utf-8")
    cfg = load_section("ai", base_dir=section_dir)
    html_src = [s for s in cfg.sources if s["name"] == "网页示例源"]
    assert len(html_src) == 1
    assert html_src[0]["config"] == {"rules": "kr36"}
    # 带 rules 的源恰为网页类（真实 36kr 落配 + 测试追加），rss/api 均不带也照常加载
    assert {s["name"] for s in cfg.sources if s.get("config", {}).get("rules")} == \
        {"网页示例源", "36kr"}


def test_html_source_config_non_mapping_rejected(section_dir):
    """config 手写成标量（YAML typo）→ 仍按 SectionConfigError 定位报错，不炸 AttributeError。"""
    p = section_dir / "ai" / "sources.yaml"
    p.write_text(
        p.read_text(encoding="utf-8")
        + "\n  - name: 网页示例源\n    type: html\n    url: https://e.com/\n"
          "    interval_minutes: 30\n    config: kr36\n",  # 少缩进一层 → 标量
        encoding="utf-8")
    with pytest.raises(SectionConfigError) as ei:
        load_section("ai", base_dir=section_dir)
    msg = str(ei.value)
    assert "网页示例源" in msg and "config.rules" in msg


# ============ v2.1 policy 版块（M3-T2；TC-M3-01，直接读仓库 policy 目录） ============

POLICY_TAXONOMY = {
    "出海扶持与补贴", "关税与贸易壁垒", "出口管制与制裁",
    "海外合规与准入", "协定与自贸区", "跨境电商专项",
}


def test_policy_section_loads():
    """TC-M3-01/B17：load_section("policy") 通过——八件套齐、taxonomy 六类名唯一、
    search dict 各键（engines/queries/site_limits/filter）齐、schema 六字段在
    （v2.3 M3 增 region，与 MySQL 生成列绑死，顺序=schema.yaml 声明序）。"""
    cfg = load_section("policy")
    assert cfg.slug == "policy"
    assert cfg.section["name"] == "出海政策"
    assert cfg.section["heat"]["half_life_hours"] == 720
    assert set(cfg.taxonomy) == POLICY_TAXONOMY  # 六类名唯一（dict 键天然去重）
    for key in ("engines", "queries", "site_limits", "filter"):
        assert key in cfg.search, key
    assert cfg.search["site_limits"] == ["site:gov.cn"]
    assert [f["name"] for f in cfg.schema_fields] == [
        "issuer", "doc_number", "level", "region", "effective_date", "deadline"]
    assert "json" in cfg.prompt.lower()  # DeepSeek JSON mode 前置，勿删
