"""stats 命令测试（M1-T7；TC-M1-25：当日量按 localdate 切，与 SQL 对账一致）。"""
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.catalog.models import FetchLog, Section, Source


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    sources = [
        Source.objects.create(section=section, name=f"源{i}", type="rss",
                              url=f"http://e.com/{i}")
        for i in range(3)
    ]
    return section, sources


def _log(source, status="ok", new=0, dup=0, **kw):
    return FetchLog.objects.create(source=source, status=status, items_new=new,
                                  items_dup=dup, **kw)


def test_stats_today_counts(env, capsys):
    """TC-M1-25：当日 items_new 合计 N → stats 输出 N；昨日日志不计入；error 不进成功源。"""
    section, sources = env
    _log(sources[0], new=5, dup=1)
    _log(sources[1], new=3)
    _log(sources[2], status="not_modified")
    _log(sources[0], status="error")  # error 不计入成功源数（items 本就是 0）
    yesterday = _log(sources[0], new=99, dup=99)
    FetchLog.objects.filter(pk=yesterday.pk).update(
        created_at=timezone.now() - timedelta(days=1))

    call_command("stats")
    out = capsys.readouterr().out
    assert "净入库 8 条" in out          # 5+3，昨日 99 不算
    assert "判重 1 条" in out
    assert "捕获 9 条" in out
    assert "成功源 3 个" in out          # error 不扣已有源、99 的昨日不掺和


def test_stats_empty_day(env, capsys):
    """无任何 FetchLog → 输出 0，不抛错。"""
    call_command("stats")
    out = capsys.readouterr().out
    assert "净入库 0 条" in out
