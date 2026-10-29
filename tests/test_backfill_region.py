"""M3-T4 backfill_region 命令测试（TC-M3-08~09，测试用例 §3.3）。

规则表命中（含美国商务部≠中国商务部的顺序陷阱）/ 幂等二跑零变更 / dry-run 只读 + 三档计数。
"""
import io
import json
from datetime import datetime

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.catalog.models import Item, Section, Source

pytestmark = pytest.mark.django_db


def _extra(pk):
    return Item.objects.get(pk=pk).extra


def _mock_regions(value):
    """llm_mock 的返回工厂：对每条输入回固定枚举值。"""

    def _fn(entries, prompt, taxonomy):
        return json.dumps({"items": [{"index": e["index"], "region": value}
                                     for e in entries]})

    return _fn


def test_rules_and_idempotent(policy_items, llm_mock):
    """TC-M3-08：BIS→US（美国商务部不得误判 CN）、肯尼亚→KE；二跑更新 0 条。"""
    llm_mock(_mock_regions("RW"))
    call_command("backfill_region", section="policy")
    assert _extra(Item.objects.get(title="无区A").pk)["region"] == "US"
    assert _extra(Item.objects.get(title="无区B").pk)["region"] == "KE"
    buf = io.StringIO()
    call_command("backfill_region", section="policy", stdout=buf)
    assert "更新 0 条" in buf.getvalue()  # 幂等：全量已有 region，零变更


def test_dry_run_readonly_and_report(policy_items, llm_mock):
    """TC-M3-09：--dry-run 三档计数正确（规则 2 / LLM 1 / OTHER 0）、库零写入。"""
    llm_mock(_mock_regions("RW"))
    buf = io.StringIO()
    call_command("backfill_region", section="policy", dry_run=True, stdout=buf)
    out = buf.getvalue()
    assert "规则命中 2" in out and "LLM 1" in out and "OTHER 0" in out
    assert "无区C" in out and "RW" in out  # 抽样对照表含 LLM 档条目
    for title in ("无区A", "无区B", "无区C"):  # 库零写入
        assert "region" not in Item.objects.get(title=title).extra
    assert "更新 0 条" in out  # dry-run 不写库


def _mk_raw(title, issuer):
    sec = Section.objects.get(slug="policy")
    src = Source.objects.filter(section=sec).first()
    return Item.objects.create(
        section=sec, source=src, url=f"http://e.com/{title}",
        url_hash=f"h-{title}", title=title, hook="h", summary_zh="s",
        content_snip="c", category="关税与贸易壁垒", importance=3, heat_score=1,
        published_at=timezone.make_aware(datetime(2026, 10, 23, 5)),
        status=Item.Status.PROCESSED, extra={"issuer": issuer})


def test_cn_rule_after_us_trap(policy_items, llm_mock):
    """TC-M3-08 补臂（review Minor-4）：纯中国机关（不含「美国」）→ CN——CN 规则压轴仍命中。"""
    _mk_raw("无区D", "国务院关税税则委员会")
    llm_mock(_mock_regions("RW"))
    call_command("backfill_region", section="policy")
    assert _extra(Item.objects.get(title="无区D").pk)["region"] == "CN"


def test_refuses_section_without_region_field(db):
    """review Minor-5：--section 指向未声明 region 的版块（ai）→ 拒绝，不跨版块打标。"""
    Section.objects.create(slug="ai", name="AI 情报")
    with pytest.raises(CommandError, match="region"):
        call_command("backfill_region", section="ai")


def test_llm_string_index_coerced(policy_items, llm_mock):
    """LLM 回字符串型 index：收编 int 正确打标，不误落 OTHER（OCR 审查修复回归锁）。"""

    def _str_fn(entries, prompt, taxonomy):
        return json.dumps({"items": [{"index": str(e["index"]), "region": "INT"}
                                     for e in entries]})

    llm_mock(_str_fn)
    call_command("backfill_region", section="policy")
    assert _extra(Item.objects.get(title="无区C").pk)["region"] == "INT"
