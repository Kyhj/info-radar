"""版块加载器测试（M0-T3；TC-M0-14~20、31）。

坏例不放假副本：section_dir 从仓库 config/sections/ai copytree 到 tmp，
测试内变异构造——副本不漂移，坏例不占仓库空间（测试用例 §0.1）。
"""
import pytest

from apps.collector.core import SectionConfigError, load_section


def test_full_config_loads(ai_section):
    """TC-M0-14：完整配置加载——19 源 / 7 类，七件套齐备。"""
    assert ai_section.slug == "ai"
    assert len(ai_section.sources) == 19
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
