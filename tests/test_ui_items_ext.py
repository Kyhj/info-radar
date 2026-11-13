"""M3-T1 列表端点扩展契约测试（TC-M3-01~05，测试用例 §3.1；policy_items fixture）。

覆盖：extra 原样返回 / region 枚举过滤（非法 400）/ min_importance 扩档 /
order=deadline 与 effective_date（Coalesce 哨兵 NULL 沉底）/ 报错文案含新枚举。
"""
import json
from datetime import datetime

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


# ---- hotfix 2026-10-30：region 分组键（组键→服务端 region__in）+ h=168 七天窗 ----

def _mk_region_item(section, title, region, published, heat=1):
    """测试内造辖区条目（fixture._mk 不外露；字段同口径）。"""

    from django.utils import timezone

    from apps.catalog.models import Item, Source

    return Item.objects.create(
        section=section, source=Source.objects.get(section=section),
        url=f"http://e.com/{title}", url_hash=f"h-{title}", title=title,
        hook="导读", summary_zh="摘要", content_snip="正文",
        category="出口管制与制裁", importance=3, heat_score=heat,
        published_at=timezone.make_aware(published),
        status=Item.Status.PROCESSED, extra={"region": region})


def test_region_group_key_expands_server_side(client, policy_items):
    """组键 ME → 服务端 region__in=(SA,AE)，items/counts 同基联动；单码 SA 仍精确。"""
    _mk_region_item(policy_items, "阿联酋VAT", "AE", datetime(2026, 10, 24, 5), heat=5)
    _mk_region_item(policy_items, "沙特新规", "SA", datetime(2026, 10, 27, 6))
    assert titles(client.get("/api/ui/policy/items?h=all&region=ME")) == \
        ["阿联酋VAT", "沙特新规"]  # heat 降序
    assert titles(client.get("/api/ui/policy/items?h=all&region=SA")) == ["沙特新规"]
    counts = body(client.get("/api/ui/policy/counts?h=all&region=ME"))["data"]
    assert counts["total"] == 2


def test_all_group_keys_expand_and_isolate(client, policy_items):
    """2026-11-13 组表锚（review 提出）：全部组键端到端可用不 400，且组间互不误收——
    每组以首成员码造一条，组键命中自身、不出现在任何他组结果里。"""
    from apps.api.api import REGION_GROUP_CODES

    for key, codes in REGION_GROUP_CODES.items():
        _mk_region_item(policy_items, f"组锚{key}", codes[0], datetime(2026, 10, 26, 5), heat=5)
    got = {k: set(titles(client.get(f"/api/ui/policy/items?h=all&region={k}")))
           for k in REGION_GROUP_CODES}
    for key in REGION_GROUP_CODES:
        assert f"组锚{key}" in got[key]
        for other, s in got.items():
            if other != key:
                assert f"组锚{key}" not in s


def test_window_h168_seven_days(client, policy_items, fake_now):
    """h=168 = now−168h 滚动窗：US 三条入窗；缺省 24h 同数据为空（线上 bug 形态回归锚）。"""
    from django.utils import timezone

    fake_now(timezone.make_aware(datetime(2026, 10, 28, 12, 0)))
    assert titles(client.get("/api/ui/policy/items?region=US&h=168")) == \
        ["丁", "边界内", "边界外"]
    assert titles(client.get("/api/ui/policy/items?region=US")) == []
