"""看板视图测试（评审 I2/I3）：include_irrelevant 开关、分类计数走查询服务。"""
import pytest
from django.test import Client

from apps.catalog.models import Item, Section, Source


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    return section, source


def _item(section, source, title, **kw):
    from django.utils import timezone

    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook="导读", summary_zh="摘要", category="模型发布", importance=3,
        published_at=timezone.now(), status=Item.Status.PROCESSED, heat_score=1)
    defaults.update(kw)
    return Item.objects.create(**defaults)


def test_list_default_hides_irrelevant(env):
    """评审 I2 前半：看板默认不显示 relevant=False 条目。"""
    section, source = env
    _item(section, source, "正常条目")
    _item(section, source, "无关条目", relevant=False)
    html = Client().get("/s/ai/?h=all").content.decode()
    assert "正常条目" in html
    assert "无关条目" not in html


def test_include_irrelevant_switch(env):
    """评审 I2 后半：看板 ?include_irrelevant=1 放行 relevant=False（duplicate 始终滤）。"""
    section, source = env
    ok = _item(section, source, "正常条目")
    _item(section, source, "无关条目", relevant=False)
    _item(section, source, "重复条目", duplicate_of=ok)
    html = Client().get("/s/ai/?h=all&include_irrelevant=1").content.decode()
    assert "无关条目" in html
    assert "重复条目" not in html


def test_category_counts_render(env):
    """评审 I3：左栏分类计数由 query_services 供给并渲染（当前筛选基）。"""
    section, source = env
    _item(section, source, "甲")
    _item(section, source, "乙", category="研究进展")
    html = Client().get("/s/ai/?h=all").content.decode()
    assert "模型发布" in html and "研究进展" in html
    from apps.catalog import query_services

    counts = query_services.category_counts(section, {"h": "all"})
    assert counts["模型发布"] == 1 and counts["研究进展"] == 1
