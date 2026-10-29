"""M3-T5 stats 端点测试（TC-M3-10~11，测试用例 §3.4）。

北京时间自然日边界（fixture 基准时点 2026-10-28 12:00 北京墙钟——make_aware
按 TIME_ZONE 解释 naive；近 7 天窗=北京 10-22 00:00 起）；空上周 prev_n=0；
nearest_deadline 取最近未来值；未来时间戳条目不入窗（上界=北京明 00:00）。
"""
import json
from datetime import datetime

import pytest
from django.test import Client
from django.utils import timezone

from apps.catalog.models import Item, Section, Source

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return Client()


def body(resp):
    return json.loads(resp.content)


def test_regions_windows_and_boundary(client, policy_items, fake_now):
    """TC-M3-10：近 7 天 CN×3 → n=3；空上周 prev_n=0；跨自然日边界条目归窗正确。"""
    fake_now(timezone.make_aware(datetime(2026, 10, 28, 12)))
    data = body(client.get("/api/ui/policy/stats"))["data"]
    assert [r["region"] for r in data["regions"]] == ["CN", "US"]  # n 降序
    regions = {r["region"]: r for r in data["regions"]}
    assert regions["CN"] == {"region": "CN", "n": 3, "prev_n": 1}
    # 边界内（北京 10-22 08:30）入本周、边界外（北京 10-21 23:30）入上周
    assert regions["US"]["n"] == 2 and regions["US"]["prev_n"] == 2
    # 未来时间戳（RSS 时钟偏移/定时发布）不入窗：上界=北京明 00:00
    sec = Section.objects.get(slug="policy")
    src = Source.objects.filter(section=sec).first()
    Item.objects.create(
        section=sec, source=src, url="http://e.com/f", url_hash="h-f",
        title="未来US", hook="h", summary_zh="s", content_snip="c",
        category="出口管制与制裁", importance=3, heat_score=1,
        published_at=timezone.make_aware(datetime(2026, 10, 29, 12)),
        status=Item.Status.PROCESSED, extra={"region": "US"})
    regions = {r["region"]: r for r in
               body(client.get("/api/ui/policy/stats"))["data"]["regions"]}
    assert regions["US"]["n"] == 2  # 未来条不计
    # 空上周：独立小版块只有本周 1 条 CN → prev_n=0 不硬造
    sec = Section.objects.create(slug="stat2", name="空上周")
    src = Source.objects.create(section=sec, name="s", type="rss", url="http://e/2")
    Item.objects.create(section=sec, source=src, url="http://e/2a", url_hash="h-2a",
                        title="空上周CN", category="c", importance=3, heat_score=1,
                        published_at=timezone.make_aware(datetime(2026, 10, 27, 2)),
                        status=Item.Status.PROCESSED, extra={"region": "CN"})
    data2 = body(client.get("/api/ui/stat2/stats"))["data"]
    assert data2["regions"] == [{"region": "CN", "n": 1, "prev_n": 0}]


def test_nearest_deadline(client, policy_items, fake_now):
    """TC-M3-11：多个未来 deadline 取最近；全部过期/缺失 → null。"""
    fake_now(timezone.make_aware(datetime(2026, 10, 28, 12)))
    data = body(client.get("/api/ui/policy/stats"))["data"]
    assert data["nearest_deadline"]["title"] == "甲"
    assert data["nearest_deadline"]["date"] == "2026-10-31"  # 18:00 UTC → 北京次日 02:00
    fake_now(timezone.make_aware(datetime(2027, 1, 1)))
    data = body(client.get("/api/ui/policy/stats"))["data"]
    assert data["nearest_deadline"] is None
