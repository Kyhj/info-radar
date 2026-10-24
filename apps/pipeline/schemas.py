"""LLM 输出校验 schema（M2-T2）：pipeline 与 API 层共用类型的基础（架构 §10.3）。

分层口径：这里只管类型与范围（字段齐全、importance 1..5、extra=forbid）；
category ∈ taxonomy 的版块归属校验放 processor——schema 是通用层，不感知版块（铁律 #4）。
parse_items 把「剥围栏 + json.loads + 取 items」归到一处：解析失败=请求级失败
（ValueError，消费循环置 llm_failed），单条字段错=修复性重试（ValidationError 归调用方逐条收）。
"""
import json

from pydantic import BaseModel, ConfigDict, Field


class Entities(BaseModel):
    """实体三列表：companies / people / products。"""

    model_config = ConfigDict(extra="forbid")

    companies: list[str] = []
    people: list[str] = []
    products: list[str] = []


class LLMItemOut(BaseModel):
    """单条 LLM 输出（字段与细化 §6.4 一致）。"""

    model_config = ConfigDict(extra="forbid")

    index: int
    hook: str
    summary_zh: str
    category: str
    importance: int = Field(ge=1, le=5)
    entities: Entities
    relevant: bool = True
    extra: dict[str, str] = Field(default_factory=dict)  # v2.1：版块扩展字段（细化 §1.5）


class LLMBatchOut(BaseModel):
    """整批输出：items 按 index 对齐输入。"""

    model_config = ConfigDict(extra="forbid")

    items: list[LLMItemOut]


def strip_json_fence(text: str) -> str:
    """剥 ```json 围栏，只剥首尾各一层（§6.9：正文里天然含 ``` 别误剥中间内容）。"""
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else ""
        if s.rstrip().endswith("```"):
            s = s.rstrip()[: -len("```")]
    return s.strip()


def parse_items(raw: str) -> list[dict]:
    """原始输出 → items 原始 dict 列表；坏 JSON / 非 dict / 缺 items → ValueError（请求级失败）。"""
    data = json.loads(strip_json_fence(raw))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("LLM 输出缺少 items 数组")
    return data["items"]
