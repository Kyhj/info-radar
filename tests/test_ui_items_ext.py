"""M3-T1 列表端点扩展契约测试（TC-M3-01~05，测试用例 §3.1；policy_items fixture）。

覆盖：extra 原样返回 / region 枚举过滤（非法 400）/ min_importance 扩档 /
order=deadline 与 effective_date（Coalesce 哨兵 NULL 沉底）/ 报错文案含新枚举。
"""
import json

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return Client()


def body(resp):
    return json.loads(resp.content)


def items(resp):
    return body(resp)["data"]["items"]


def titles(resp):
    return [i["title"] for i in items(resp)]


# ---- TC-M3-01：extra 原样返回 ----

def test_extra_returned_as_stored(client, policy_items):
    """B7：每条 extra 与库内一致（校验后子集原样，六字段全带）。"""
    resp = client.get("/api/ui/policy/items?h=all&page_size=100")
    assert resp.status_code == 200
    out = {i["title"]: i["extra"] for i in items(resp)}
    assert "region" in out["甲"] and "deadline" in out["甲"]
    assert "region" not in out["无区A"]  # 未打标原样（不带 region 键）
    from apps.catalog.models import Item
    for it in Item.objects.filter(section__slug="policy"):
        assert out[it.title] == it.extra, f"{it.title} extra 不一致"


# ---- TC-M3-02：region 过滤 ----

def test_region_filter_and_invalid(client, policy_items):
    """B8：region=US → 仅 US 条目；region=XX → 400 code=1001；counts 同基联动。"""
    assert titles(client.get("/api/ui/policy/items?h=all&region=US")) == \
        ["丁", "边界内", "边界外", "前周US"]
    resp = client.get("/api/ui/policy/items?region=XX")
    assert resp.status_code == 400 and body(resp)["code"] == 1001
    counts = body(client.get("/api/ui/policy/counts?h=all&region=US"))["data"]
    assert counts["total"] == 4  # 分类 chips 在辖区筛选下的计数联动


# ---- TC-M3-03：min_importance 扩档 ----

def test_min_importance_extended(client, policy_items):
    """B10：=5 → 仅 ★5；=4 行为同现状（≥4 全集）。"""
    assert sorted(titles(client.get("/api/ui/policy/items?h=all&min_importance=5"))) == \
        ["丁", "甲"]
    assert sorted(titles(client.get("/api/ui/policy/items?h=all&min_importance=4"))) == \
        ["丁", "乙", "前周CN", "甲"]  # 码点序：丁<乙<前<甲


# ---- TC-M3-04：order=deadline 沉底 ----

def test_order_deadline_null_sink(client, policy_items):
    """B9：升序、无值沉底、最近截止第一。"""
    got = titles(client.get("/api/ui/policy/items?h=all&order=deadline&page_size=100"))
    assert got[:3] == ["甲", "乙", "欧盟旧"]  # 10-30 < 11-15 < 12-01，NULL 全部沉底
    assert "丙" in got[3:] and "无区A" in got[3:]


# ---- TC-M3-05：order=effective_date 沉底 + 文案 ----

def test_order_effective_date_and_message(client, policy_items):
    """B9：同上；heat/time 既有行为；非法 order 报错文案含新枚举。"""
    got = titles(client.get(
        "/api/ui/policy/items?h=all&order=effective_date&page_size=100"))
    assert got[:2] == ["丁", "甲"]  # 10-29 < 11-05，其余无 effective_date 沉底
    assert titles(client.get("/api/ui/policy/items?h=all&order=heat&page_size=3"))[0] == "甲"
    assert titles(client.get("/api/ui/policy/items?h=all&order=time"))[0] == "甲"
    resp = client.get("/api/ui/policy/items?order=bogus")
    assert resp.status_code == 400
    msg = body(resp)["message"]
    assert "deadline" in msg and "effective_date" in msg
    assert "heat" in msg and "time" in msg
