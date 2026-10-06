"""标题归一化与判重三件套测试（M1-T4；TC-M1-10~17、26~28、32）。"""
from difflib import SequenceMatcher

import pytest
from django.utils import timezone

from apps.catalog.models import Item, Section, Source
from apps.pipeline.dedupe import find_duplicate, normalize_title, window_candidates

LOW_PAIR = ("qwen2 发布", "qwen3 发布")            # 归一化后 ratio=14/16=0.875，落在 [0.87, 0.88)
HIGH_PAIR = ("DeepMind 发布 Gemini 3.0 Pro", "DeepMind 发布 Gemini 3.5 Pro")


# ---- normalize_title（TC-M1-10/32，纯函数表驱动）----

@pytest.mark.parametrize(
    "a, b",
    [
        ("OpenAI 发布ＧＰＴ！", "openai 发布gpt"),            # 全半角 + 标点 + casefold
        ("  GPT-5   发布会  ", "gpt5 发布会"),                 # 空白折叠 + 标点剔除
        ("ＡＩ：大模型", "AI大模型"),                          # 全角冒号剔除（不补空格）
        ("DeepMind vs OpenAI", "deepmind VS openai"),          # casefold
    ],
)
def test_normalize_title_equivalence(a, b):
    assert normalize_title(a) == normalize_title(b)


def test_normalize_title_idempotent():
    once = normalize_title("  Ｈｅｌｌｏ，世界！  ")
    assert normalize_title(once) == once


def test_low_pair_ratio_in_boundary_band():
    """TC-M1-14 前提实测：固定一对中文标题 ratio 落在 [0.87, 0.88)。"""
    ratio = SequenceMatcher(None, normalize_title(LOW_PAIR[0]),
                            normalize_title(LOW_PAIR[1])).ratio()
    assert 0.87 <= ratio < 0.88, ratio


# ---- 判重（TC-M1-11~17、26~28，DB）----

@pytest.fixture
def env(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    other = Section.objects.create(slug="tech", name="科技")
    source = Source.objects.create(section=section, name="测试源", type="rss",
                                   url="http://e.com/rss")
    return section, other, source


def _item(section, source, title, url, **kw):
    kw.setdefault("published_at", timezone.now())
    return Item.objects.create(section=section, source=source, title=title,
                               url=url, url_hash=url, **kw)


def test_exact_title_hits_earliest(env):
    """TC-M1-12：同版块同标题不同 URL → 命中最早条目（id 最小）。"""
    section, _, source = env
    first = _item(section, source, "GPT-5 发布", "http://e.com/1")
    _item(section, source, "GPT-5 发布", "http://e.com/2")
    dup = find_duplicate("GPT-5 发布", window_candidates(section))
    assert dup is not None and dup.id == first.id


def test_similar_title_hits(env):
    """TC-M1-13：ratio ≥0.88 的换标题转载 → 命中。"""
    section, _, source = env
    first = _item(section, source, HIGH_PAIR[0], "http://e.com/1")
    dup = find_duplicate(HIGH_PAIR[1], window_candidates(section))
    assert dup is not None and dup.id == first.id


def test_threshold_boundary(env):
    """TC-M1-14：0.875 不判重、≥0.88 判重（阈值 settings 可调）。"""
    section, _, source = env
    _item(section, source, LOW_PAIR[0], "http://e.com/1")
    assert find_duplicate(LOW_PAIR[1], window_candidates(section)) is None
    _item(section, source, HIGH_PAIR[0], "http://e.com/2")
    assert find_duplicate(HIGH_PAIR[1], window_candidates(section)) is not None


def test_cross_section_no_match(env):
    """TC-M1-15：相同标题、跨版块 → 不互判（ingest 真实用法：建后判重 exclude 自身）。"""
    section, other, source = env
    _item(section, source, "同一条大新闻", "http://e.com/1")
    other_source = Source.objects.create(section=other, name="它源", type="rss",
                                         url="http://other.com/rss")
    mine = _item(other, other_source, "同一条大新闻", "http://other.com/1")
    assert find_duplicate("同一条大新闻", window_candidates(other),
                          exclude_pk=mine.pk) is None


def test_window_by_fetched_at(env):
    """TC-M1-16/26：窗口按 fetched_at——8 天前入库不判重；published_at 回填旧值不影响。"""
    section, _, source = env
    old = _item(section, source, "很久以前的新闻", "http://e.com/old")
    Item.objects.filter(pk=old.pk).update(
        fetched_at=timezone.now() - timezone.timedelta(days=8),
        published_at=timezone.now() - timezone.timedelta(days=30))
    assert find_duplicate("很久以前的新闻", window_candidates(section)) is None

    recent = _item(section, source, "今天的新新闻", "http://e.com/new")
    Item.objects.filter(pk=recent.pk).update(
        published_at=timezone.now() - timezone.timedelta(days=30))  # 源回填旧文
    dup = find_duplicate("今天的新新闻", window_candidates(section))
    assert dup is not None and dup.id == recent.id


def test_multiple_candidates_converge_to_min_id(env):
    """TC-M1-17/27：命中多候选 → 取 id 最小（dup 链收敛到最早原文，不成链）。"""
    section, _, source = env
    first = _item(section, source, HIGH_PAIR[0], "http://e.com/1")
    _item(section, source, HIGH_PAIR[1], "http://e.com/2")  # 与 first 相似的转载
    # 第三个变体：与候选 A/B 都相似 → 收敛到 id 最小的 A
    dup = find_duplicate("DeepMind 发布 Gemini 3.9 Pro", window_candidates(section))
    assert dup.id == first.id


def test_exclude_self(env):
    """§5.5：查询窗口 exclude(自身)，否则新条目与自己 ratio=1 恒判重。"""
    section, _, source = env
    item = _item(section, source, HIGH_PAIR[0], "http://e.com/1")
    candidates = window_candidates(section)
    assert find_duplicate(item.title, candidates, exclude_pk=item.pk) is None


def test_dup_target_delete_sets_null(env):
    """TC-M1-28：duplicate_of 目标被删 → SET_NULL，无悬挂引用。"""
    section, _, source = env
    first = _item(section, source, "原创新闻", "http://e.com/1")
    second = _item(section, source, "原创新闻", "http://e.com/2",
                   duplicate_of=first)
    first.delete()
    second.refresh_from_db()
    assert second.duplicate_of is None


def test_empty_normalized_title_never_matches(env):
    """纯标点标题归一化为空 → 不参与判重（防垃圾标题互咬）。"""
    section, _, source = env
    _item(section, source, "！！！！！", "http://e.com/1")
    assert find_duplicate("？？？？", window_candidates(section)) is None
