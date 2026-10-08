"""ES 同步层（M3-T1/T2，细化 §7.2）：全项目唯一 import elasticsearch 的地方。

ES 是派生层：只存七字段（item_id/section/title/summary_zh/category/importance/
published_at），URL/heat/entities 不进——搜完拿 item_id 回 MySQL 取详情。
同步失败进 RETRY_SET（内存清单），worker 每 60s flush 重投；重启丢失没关系，
rebuild_es 从 MySQL 全量重建是终极兜底（定案：不建重试表）。
"""
import logging
from datetime import timedelta

import elasticsearch
from django.conf import settings
from django.utils import timezone
from elasticsearch import helpers

from apps.catalog.models import Item

logger = logging.getLogger(__name__)

INDEX = "inforadar"
MAPPING = {
    "settings": {"number_of_shards": 1, "number_of_replicas": 0},
    "mappings": {"properties": {
        "item_id": {"type": "long"},
        "section": {"type": "keyword"},
        "title": {"type": "text", "analyzer": "ik_max_word", "search_analyzer": "ik_smart"},
        "summary_zh": {"type": "text", "analyzer": "ik_max_word", "search_analyzer": "ik_smart"},
        "category": {"type": "keyword"},
        "importance": {"type": "short"},
        "published_at": {"type": "date"},
    }},
}

_client = None


def get_client():
    """惰性建 ES client（7.13.x 写死，8.x 与服务端不兼容）；测试 monkeypatch 此函数。"""
    global _client
    if _client is None:
        _client = elasticsearch.Elasticsearch(settings.ELASTICSEARCH_URL)
    return _client


def init_index(force=False):
    """建索引 + mapping。已存在则校验 mapping 只提示不重建；force 仅供 rebuild 内部。

    返回 True=新建 / False=已存在（校验路径）。
    """
    es = get_client()
    if es.indices.exists(index=INDEX):
        if force:
            es.indices.delete(index=INDEX)
        else:
            _check_mapping(es)
            return False
    es.indices.create(index=INDEX, body=MAPPING)
    logger.info("ES 索引 %s 已建立（IK mapping 七字段）", INDEX)
    return True


def _check_mapping(es):
    """已存在时校验 mapping：字段集与类型/分词器对不上只告警，不重建不自愈。"""
    got = next(iter(es.indices.get_mapping(index=INDEX).values()))["mappings"]
    want = MAPPING["mappings"]["properties"]
    bad = [
        f"{name}: 期望 {expect} 实际 {got['properties'].get(name)}"
        for name, expect in want.items()
        if got["properties"].get(name) != expect]
    if bad:
        logger.warning("ES 索引 %s mapping 与预期不符（不自动重建，需要时跑 rebuild_es）：%s",
                       INDEX, "; ".join(bad))
    else:
        logger.info("ES 索引 %s 已存在，mapping 校验一致", INDEX)


# ---- 写入（实时钩子与 rebuild 共用；TC-M3-19/25）----

def _es_body(item: Item) -> dict:
    """七字段 doc 体；published_at 转 ISO8601 字符串（ES date 类型）。"""
    return {
        "item_id": item.pk,
        "section": item.section.slug,
        "title": item.title,
        "summary_zh": item.summary_zh,
        "category": item.category,
        "importance": item.importance,
        "published_at": item.published_at.isoformat(),
    }


def index_item(item: Item) -> None:
    """单条写入七字段。幂等：_id=item.pk，同 id 覆盖。调用方保证字段是库里的新值。"""
    get_client().index(index=INDEX, id=item.pk, body=_es_body(item))


# ---- 写入失败重试（worker 60s 重投；重启丢失靠 rebuild 兜底）----

RETRY_SET: set[int] = set()


def flush_retry_set() -> int:
    """重投 RETRY_SET：成功或条目已消失则移出，仍失败留下轮。返回本轮落库条数。"""
    done = 0
    for pk in list(RETRY_SET):
        try:
            index_item(Item.objects.select_related("section").get(pk=pk))
        except Item.DoesNotExist:
            logger.info("ES 重试清单 %s 条目已消失，移出", pk)
        except Exception as e:
            logger.warning("ES 重投 %s 仍失败，留下轮：%s", pk, e)
            continue
        RETRY_SET.discard(pk)
        done += 1
    return done


# ---- 搜索（看板与 API 共用；列表查询不走这里）----

SEARCH_PAGE_SIZE = 20


def search(q, section, days=30, category=None, page=1, since=None, until=None):
    """ES 检索：q 命中 title+summary_zh，section/category/时间（days 滑窗或 since/until
    显式区间）过滤，带高亮。

    返回 {total, hits:[{item_id, highlight}]}；连接异常向上抛，由调用方降级。
    """
    filters = [{"term": {"section": section}}]
    if category:
        filters.append({"term": {"category": category}})
    if days or since or until:
        rng = {}
        if since:
            rng["gte"] = since.isoformat()
        elif days:
            rng["gte"] = (timezone.now() - timedelta(days=days)).isoformat()
        if until:
            rng["lt"] = until.isoformat()
        filters.append({"range": {"published_at": rng}})
    body = {
        "query": {"bool": {
            "must": [{"multi_match": {
                "query": q, "fields": ["title", "summary_zh"],
                "minimum_should_match": "75%",  # 防 GPT-6 之类的单 token 过匹配
            }}],
            "filter": filters,
        }},
        "highlight": {"fields": {"title": {}, "summary_zh": {}}},
        "from": (page - 1) * SEARCH_PAGE_SIZE,
        "size": SEARCH_PAGE_SIZE,
    }
    resp = get_client().search(index=INDEX, body=body)
    return {
        "total": resp["hits"]["total"]["value"],
        "hits": [{"item_id": h["_source"]["item_id"],
                  "highlight": h.get("highlight", {})} for h in resp["hits"]["hits"]],
    }


# ---- 全量重建（补账与自愈唯一手段）----

def rebuild() -> int:
    """删索引 → 重建 → MySQL 全量 processed 分批 bulk（helpers.bulk 默认 500/批）。

    返回写入 doc 数（= MySQL processed 数，重复执行不翻倍——索引是删了重建的）。
    """
    init_index(force=True)
    qs = (Item.objects.filter(status=Item.Status.PROCESSED).select_related("section")
          .order_by("id")
          .only("id", "title", "summary_zh", "category", "importance",
                "published_at", "section"))
    actions = ({"_op_type": "index", "_index": INDEX, "_id": it.pk, "_source": _es_body(it)}
               for it in qs)
    ok, _ = helpers.bulk(get_client(), actions)
    logger.info("rebuild_es 完成：%d 条 processed 已重建入 ES", ok)
    return ok
