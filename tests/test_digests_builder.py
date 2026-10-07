"""日报组装测试（M4-T1/T2；TC-M4-01~05、12、14；测试用例 §5）。LLM mock，无真实调用。"""
from datetime import timedelta

import pytest
from django.utils import timezone as dj_tz

from apps.catalog.models import Digest, Item, Section, Source
from apps.collector.core.loader import SectionConfig
from apps.digests import builder

DIGEST_YAML = {
    "daily": {
        "enabled": True, "cron": "0 8 * * *", "window_hours": 24, "min_importance": 4,
        "max_items": 15, "channels": ["feishu"],
        "title_template": "AI 情报日报 · {date}", "lead_intro": True,
    },
    "weekly": {"enabled": False, "cron": "0 9 * * 1"},
    "deadline_reminder": None,
}


@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(section=section, name="源A", type="rss", url="http://e.com/a")
    cfg = SectionConfig(
        slug="ai", section={}, sources=[],
        taxonomy={"模型发布": "g1", "行业动态": "g2"},
        prompt="", schema_fields=[], digest=DIGEST_YAML, search={})
    return section, source, cfg


def _item(section, source, title, **kw):
    defaults = dict(
        section=section, source=source, url=f"http://e.com/{title}", url_hash=f"h-{title}",
        title=title, hook=f"{title}的导读", content_snip="正文", category="模型发布",
        importance=4, published_at=dj_tz.now(), status=Item.Status.PROCESSED)
    defaults.update(kw)
    return Item.objects.create(**defaults)


# ---- TC-M4-01：取条目口径 ----

def test_select_filters_window_importance_relevant_dup_status(env):
    """窗口外、重要度不足、无关、重复、未 processed 都不进日报。"""
    section, source, cfg = env
    keep1 = _item(section, source, "入选A", published_at=dj_tz.now() - timedelta(hours=2))
    _item(section, source, "窗口外", importance=5,
          published_at=dj_tz.now() - timedelta(hours=25))
    _item(section, source, "三星", importance=3)
    _item(section, source, "无关", importance=5, relevant=False)
    _item(section, source, "重复", importance=5, duplicate_of=keep1)
    _item(section, source, "未处理", importance=5, status=Item.Status.LLM_PENDING)

    digest = builder.build_digest("ai", dry_run=True, cfg=cfg)
    assert digest.item_ids == [keep1.id]


def test_select_order_and_cap(env):
    """-published_at 倒序；超过 max_items 截断。"""
    section, source, cfg = env
    for i in range(16):
        _item(section, source, f"条{i:02d}", published_at=dj_tz.now() - timedelta(minutes=i))

    digest = builder.build_digest("ai", dry_run=True, cfg=cfg)
    items = Item.objects.in_bulk(digest.item_ids)
    assert len(digest.item_ids) == DIGEST_YAML["daily"]["max_items"]
    times = [items[i].published_at for i in digest.item_ids]
    assert times == sorted(times, reverse=True)


# ---- TC-M4-02：分组与渲染 ----

def test_render_groups_and_line_format(env):
    """按 taxonomy 分组；行格式 `- [标题](url)——hook【分类】★n`；dry-run 不落库。"""
    section, source, cfg = env
    a = _item(section, source, "甲", category="模型发布", importance=4,
              published_at=dj_tz.now() - timedelta(hours=1))
    b = _item(section, source, "乙", category="行业动态", importance=5,
              published_at=dj_tz.now() - timedelta(hours=2))

    digest = builder.build_digest("ai", dry_run=True, cfg=cfg)
    key = dj_tz.localtime().date().isoformat()
    assert digest.title == f"AI 情报日报 · {key}"
    assert digest.period == "daily" and digest.period_key == key
    assert digest.item_ids == [a.id, b.id] and digest.lead == ""
    text = digest.content_md
    assert text.index("## 模型发布") < text.index("## 行业动态")  # taxonomy 顺序
    assert "- [甲](http://e.com/甲)——甲的导读【模型发布】★4" in text
    assert "- [乙](http://e.com/乙)——乙的导读【行业动态】★5" in text
    assert digest.pk is None and not Digest.objects.exists()  # dry-run 只生成


# ---- TC-M4-03：标题转义 ----

def test_title_brackets_escaped(env):
    """标题含 [ ] 渲染前转义，不打断链接语法。"""
    section, source, cfg = env
    _item(section, source, "R[1] 发布")

    digest = builder.build_digest("ai", dry_run=True, cfg=cfg)
    assert "- [R\\[1\\] 发布](http://e.com/R[1] 发布)——" in digest.content_md


# ---- TC-M4-04：幂等约束 ----

def test_second_run_blocked_force_overwrites_unpushed(env):
    """同 section+period+period_key 重跑 → None；--force 且未推送 → 覆盖同一行。"""
    section, source, cfg = env
    _item(section, source, "入选A")
    first = builder.build_digest("ai", cfg=cfg)
    assert first.pk and Digest.objects.count() == 1

    assert builder.build_digest("ai", cfg=cfg) is None
    assert Digest.objects.count() == 1

    _item(section, source, "入选B")
    again = builder.build_digest("ai", cfg=cfg, force=True)
    assert again.pk == first.pk and Digest.objects.count() == 1
    assert "入选B" in again.content_md
    assert list(again.item_ids) != list(first.item_ids)


# ---- TC-M4-14：--force 只覆盖未推送 ----

def test_force_refused_when_already_sent(env):
    """已有 sent PushLog 的 digest → --force 拒绝（返回 None 不改动）。"""
    section, source, cfg = env
    _item(section, source, "入选A")
    digest = builder.build_digest("ai", cfg=cfg)
    from apps.catalog.models import PushLog
    PushLog.objects.create(digest=digest, channel="feishu", status=PushLog.Status.SENT)

    assert builder.build_digest("ai", cfg=cfg, force=True) is None
    assert Digest.objects.count() == 1


# ---- TC-M4-05：空窗版 ----

def test_empty_window_still_builds(env):
    """窗口内无入选 → 「今日无重要动态」版照常生成（不静默、不为 None）。"""
    section, source, cfg = env
    _item(section, source, "三星", importance=3)

    digest = builder.build_digest("ai", dry_run=True, cfg=cfg)
    assert digest is not None and digest.item_ids == []
    assert "今日无重要动态" in digest.content_md
