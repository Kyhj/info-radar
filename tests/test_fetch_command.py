"""fetch 命令测试（M0-T5；TC-M0-33）。"""
import pytest
from django.core.management import CommandError, call_command

from apps.catalog.models import FetchLog, Section, Source


@pytest.mark.django_db
def test_unknown_source_friendly_exit(capsys):
    """TC-M0-33：--source 不存在的源 → 友好提示退出，非 traceback。"""
    section = Section.objects.create(slug="ai", name="AI 情报")
    Source.objects.create(section=section, name="机器之心", type="rss", url="http://e.com/rss")
    with pytest.raises(CommandError) as ei:
        call_command("fetch", "--source", "不存在的源")
    assert "不存在的源" in str(ei.value)


@pytest.mark.django_db
def test_fetch_skips_non_rss_types(capsys):
    """M0 边界：api 类型源不接（M1-T3），跳过不报错（arXiv 不混入 type 分派）。"""
    section = Section.objects.create(slug="ai", name="AI 情报")
    Source.objects.create(
        section=section, name="arXiv", type="api", url="http://e.com/api",
        parser="arxiv_atom", enabled=True)
    call_command("fetch", "--once")
    out = capsys.readouterr().out
    assert "跳过" in out and "arXiv" in out


@pytest.mark.django_db
def test_unknown_section_friendly_exit():
    """M0 评审遗留：--section 未知 slug → 友好提示退出，非 traceback。"""
    with pytest.raises(CommandError) as ei:
        call_command("fetch", "--section", "nosuch")
    assert "nosuch" in str(ei.value)


@pytest.mark.django_db
def test_fetch_skips_disabled_section(capsys):
    """M0 评审遗留：版块 enabled=false → 整版块不抓（M1 调度同口径）。"""
    section = Section.objects.create(slug="ai", name="AI 情报", enabled=False)
    Source.objects.create(section=section, name="量子位", type="rss",
                          url="http://e.com/feed", enabled=True)
    call_command("fetch", "--once")
    assert FetchLog.objects.count() == 0
    assert "量子位" not in capsys.readouterr().out
