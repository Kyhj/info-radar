"""ES 同步层（M3-T1/T2，细化 §7.2）：全项目唯一 import elasticsearch 的地方。

ES 是派生层：只存七字段（item_id/section/title/summary_zh/category/importance/
published_at），URL/heat/entities 不进——搜完拿 item_id 回 MySQL 取详情。
"""
import logging

import elasticsearch
from django.conf import settings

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
