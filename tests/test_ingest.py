"""ingest 去重落库测试（M0-T5；TC-M0-10~13、28、29、30）。"""
import hashlib
import threading

import pytest
from django.db import close_old_connections
from django.utils import timezone

from apps.catalog.models import Item, Section, Source
from apps.collector.base import RawItem
from apps.pipeline.ingest import ingest


@pytest.fixture
def ai_models(db):
    section = Section.objects.create(slug="ai", name="AI 情报")
    source = Source.objects.create(
        section=section, name="测试源", type="rss", url="http://e.com/rss")
    return section, source


def _raw(url, title="标题", **kw):
    return RawItem(url=url, title=title, **kw)


def test_new_items_persisted(ai_models):
    """TC-M0-10：新条目落库——new=2/dup=0，status=llm_pending，url_hash=sha256(归一化 URL)。"""
    section, source = ai_models
    result = ingest(section, source, [
        _raw("http://e.com/a", "第一条"),
        _raw("http://e.com/b", "第二条"),
    ])
    assert (result.new, result.dup) == (2, 0)
    assert Item.objects.count() == 2
    item = Item.objects.get(url="http://e.com/a")
    assert item.status == Item.Status.LLM_PENDING
    assert item.url_hash == hashlib.sha256(b"http://e.com/a").hexdigest()
    assert item.section_id == section.id and item.source_id == source.id


def test_same_url_ingested_twice(ai_models):
    """TC-M0-11：同一 RawItem 交两次 → 只落 1 条，第二次 dup=1。"""
    section, source = ai_models
    raws = [_raw("http://e.com/a")]
    assert ingest(section, source, raws).new == 1
    result = ingest(section, source, raws)
    assert (result.new, result.dup) == (0, 1)
    assert Item.objects.count() == 1


def test_normalized_url_collision(ai_models):
    """TC-M0-12：归一化后命中——utm 版与干净版视为同条。"""
    section, source = ai_models
    ingest(section, source, [_raw("http://e.com/a?utm_source=x")])
    result = ingest(section, source, [_raw("http://e.com/a")])
    assert result.dup == 1 and result.new == 0
    assert Item.objects.count() == 1


def test_published_at_fallback(ai_models):
    """TC-M0-13：published_at 缺失回退入库时刻，不抛错不挂整轮。"""
    section, source = ai_models
    result = ingest(section, source, [_raw("http://e.com/no-time", published_at=None)])
    assert result.new == 1
    item = Item.objects.get(url="http://e.com/no-time")
    assert item.published_at is not None
    assert abs((timezone.now() - item.published_at).total_seconds()) < 60


def test_overlong_url_skipped(ai_models):
    """TC-M0-28：归一化后 >768 字符 → 跳过 + 日志，不抛异常不 500。"""
    section, source = ai_models
    long_url = "http://e.com/" + "x" * 800
    result = ingest(section, source, [_raw(long_url), _raw("http://e.com/ok")])
    assert (result.new, result.dup) == (1, 0)
    assert not Item.objects.filter(url__startswith="http://e.com/xxxx").exists()


def test_content_snip_truncated(ai_models):
    """TC-M0-30：raw_content 6000 字符 → content_snip 长度=4000（定案 #8）。"""
    section, source = ai_models
    ingest(section, source, [
        _raw("http://e.com/long", raw_content="正" * 6000)])
    assert len(Item.objects.get(url="http://e.com/long").content_snip) == 4000


def test_bad_item_does_not_kill_batch(ai_models):
    """评审 Important#1：单条坏数据不炸整批——坏端口 URL / 超长标题跳过并记日志，好条目照常入库。"""
    section, source = ai_models
    result = ingest(section, source, [
        # netloc 端口非数字 → urlsplit.port ValueError
        _raw("http://e.com:badport/x"),
        _raw("http://e.com/long-title", "标" * 600),   # title 超 CharField(512) → DataError
        _raw("http://e.com/good"),
    ])
    assert result.new == 1
    assert Item.objects.filter(url="http://e.com/good").exists()
    assert Item.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_same_url_race(ai_models):
    """TC-M0-29：两线程同时 ingest 同一 URL → 只落 1 条，IntegrityError 被吞为 dup。"""
    section, source = ai_models
    raws = [_raw("http://e.com/race")]
    results = []

    def work():
        close_old_connections()  # 线程入口（防坑 #9）
        results.append(ingest(section, source, raws))
        close_old_connections()

    threads = [threading.Thread(target=work) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert Item.objects.count() == 1
    assert sum(r.new for r in results) == 1
    assert sum(r.dup for r in results) == 1


# ---- M1-T5：ingest 接判重三件套 ----

def test_title_exact_dup_in_batch(ai_models):
    """M1-T5 DoD：同批同标题不同 URL → 先落库再挂 duplicate_of（指向最早），dup 计数。"""
    section, source = ai_models
    result = ingest(section, source, [
        _raw("http://e.com/first", "GPT-5 发布"),
        _raw("http://e.com/second", "GPT-5 发布"),
    ])
    assert (result.new, result.dup) == (1, 1)
    first = Item.objects.get(url="http://e.com/first")
    second = Item.objects.get(url="http://e.com/second")
    assert second.duplicate_of_id == first.id
    assert Item.objects.count() == 2  # 留库可审计，不丢弃


def test_title_similar_dup_links_to_earliest(ai_models):
    """M1-T5 DoD：相似标题（ratio ≥0.88）→ duplicate_of 指向最早条目。"""
    section, source = ai_models
    result = ingest(section, source, [
        _raw("http://e.com/a", "DeepMind 发布 Gemini 3.0 Pro"),
        _raw("http://e.com/b", "DeepMind 发布 Gemini 3.5 Pro"),
    ])
    assert (result.new, result.dup) == (1, 1)
    first = Item.objects.get(url="http://e.com/a")
    second = Item.objects.get(url="http://e.com/b")
    assert second.duplicate_of_id == first.id


@pytest.mark.django_db
def test_url_dup_across_sections():
    """TC-M1-11：同 URL 跨版块 → 后者不落库（URL 判重全局，不分版块）。"""
    sec_a = Section.objects.create(slug="ai", name="AI 情报")
    sec_b = Section.objects.create(slug="tech", name="科技")
    src_a = Source.objects.create(section=sec_a, name="源A", type="rss", url="http://a.com/rss")
    src_b = Source.objects.create(section=sec_b, name="源B", type="rss", url="http://b.com/rss")
    assert ingest(sec_a, src_a, [_raw("http://shared.com/news")]).new == 1
    result = ingest(sec_b, src_b, [_raw("http://shared.com/news")])
    assert (result.new, result.dup) == (0, 1)
    assert Item.objects.count() == 1


def test_relevant_blank_allowed_in_forms():
    """M0 评审遗留：relevant blank=True——Admin 表单可存「未判定」。"""
    from django import forms

    class ItemForm(forms.ModelForm):
        class Meta:
            model = Item
            fields = ["relevant"]

    assert ItemForm(data={}).is_valid()
