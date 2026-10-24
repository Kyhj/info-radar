"""Pydantic 输出校验测试（M2-T2；TC-M2-01~05）。

fixtures：tests/fixtures/llm/ 四件（好输出 / 坏 JSON / 围栏 / 越界）。
schema 只管类型与范围；category ∈ taxonomy 的校验归 processor（TC-M2-23，铁律 #4）。
"""
from pathlib import Path

import pytest
from pydantic import ValidationError

from apps.pipeline.schemas import LLMBatchOut, LLMItemOut, parse_items

FIXTURES = Path(__file__).parent / "fixtures" / "llm"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_good_output_parses_fully():
    """TC-M2-01：好输出 → LLMBatchOut 全字段解析，index 与输入对齐。"""
    raw = _read("good_output.json")
    batch = LLMBatchOut.model_validate({"items": parse_items(raw)})
    assert [it.index for it in batch.items] == [0, 1, 2]
    first = batch.items[0]
    assert first.hook.startswith("OpenAI 发布")
    assert first.summary_zh and first.category == "模型发布"
    assert first.importance == 4
    assert first.entities.companies == ["OpenAI"]
    assert first.relevant is True
    assert batch.items[2].relevant is False


def test_bad_json_is_request_level_failure():
    """TC-M2-02：非法 JSON → 请求级失败（ValueError，消费循环据此置 llm_failed）。"""
    with pytest.raises(ValueError):
        parse_items(_read("bad_json.txt"))


def test_out_of_range_is_per_item_repairable():
    """TC-M2-03：字段越界（importance=6 / hook 类型错）→ 单条 ValidationError（修复性重试语义）。"""
    entries = parse_items(_read("out_of_range.json"))
    assert len(entries) == 2
    with pytest.raises(ValidationError):
        LLMItemOut.model_validate(entries[0])  # importance=6
    with pytest.raises(ValidationError):
        LLMItemOut.model_validate(entries[1])  # hook=123 非字符串


def test_extra_fields_forbidden():
    """TC-M2-04：输出多带未定义字段 → 校验失败（extra=forbid）。"""
    entry = {
        "index": 0, "hook": "h", "summary_zh": "s", "category": "模型发布",
        "importance": 3, "entities": {"companies": [], "people": [], "products": []},
        "relevant": True, "confidence": 0.9,
    }
    with pytest.raises(ValidationError):
        LLMItemOut.model_validate(entry)


def test_fenced_output_stripped_then_parsed():
    """TC-M2-05：剥 ```json 围栏后可解析（只剥首尾一层）。"""
    batch = LLMBatchOut.model_validate({"items": parse_items(_read("fenced_output.txt"))})
    assert batch.items[0].category == "模型发布"


def test_inner_fence_not_stripped():
    """防坑：正文/内容中间天然含 ``` 的场景不被误剥——只有首尾围栏被剥。"""
    raw = '{"items": [], "note": "code fence ``` inside"}'
    assert parse_items(raw) == []
    with pytest.raises(ValueError):
        parse_items("```json 截断的围栏没有结尾")


# ------------------------------------------------ v2.1 extra 字段（M2-T5；TC-M2-24）
def _base_item(**kw):
    entry = {
        "index": 0, "hook": "导读", "summary_zh": "摘要" * 20, "category": "模型发布",
        "importance": 3, "entities": {"companies": [], "people": [], "products": []},
    }
    entry.update(kw)
    return entry


def test_llm_item_out_accepts_extra_dict():
    """TC-M2-24：LLMItemOut 收合法 extra dict；缺省空 dict。"""
    item = LLMItemOut.model_validate(_base_item(extra={"issuer": "商务部", "level": "国家"}))
    assert item.extra == {"issuer": "商务部", "level": "国家"}
    assert LLMItemOut.model_validate(_base_item()).extra == {}


def test_llm_item_out_top_level_unknown_still_rejected():
    """TC-M2-24：顶层 extra=forbid 回归——未知键仍拒（extra 字段本身除外）。"""
    with pytest.raises(ValidationError):
        LLMItemOut.model_validate(_base_item(bogus_key=1))
