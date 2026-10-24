"""extra 字段校验纯函数（M2-T5，细化 §1.5）：按版块 schema 裁剪/校验/规范化。

丢弃一律静默（记 debug 日志），不进 human_review——政策页缺文号太常见，
别为此烧人工（定案）。datetime 规范化为 UTC naive ISO：MySQL 生成列
CAST(... AS DATETIME) 的直接输入（models.Item.deadline 绑死 deadline 字段名）。
naive 输入按北京时间 +08:00 语义（2026-10-24 审查裁定：LLM 丢偏移时按 UTC
存会早 8h，项目语境全中国）。
"""
import logging
from datetime import UTC, date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)

_BEIJING = timezone(timedelta(hours=8))


def _norm_date(raw: str) -> str | None:
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def _norm_datetime(raw: str) -> str | None:
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if not parsed.tzinfo:
        parsed = parsed.replace(tzinfo=_BEIJING)
    return parsed.astimezone(UTC).replace(tzinfo=None).isoformat()


def validate_extra(raw: dict, schema_fields: list) -> dict:
    """LLM 输出 extra + 版块 schema fields → 规范化后的合法子集（不抛）。"""
    out: dict[str, str] = {}
    for field in schema_fields or []:
        name = field.get("name")
        value = raw.get(name)
        if not isinstance(value, str) or not (value := value.strip()):
            continue
        ftype = field.get("type", "string")
        if ftype == "enum":
            if value not in (field.get("options") or []):
                logger.debug("extra.%s 枚举越界丢弃：%r", name, value)
                continue
            out[name] = value
        elif ftype == "date":
            if (normed := _norm_date(value)) is None:
                logger.debug("extra.%s 非法日期丢弃：%r", name, value)
                continue
            out[name] = normed
        elif ftype == "datetime":
            if (normed := _norm_datetime(value)) is None:
                logger.debug("extra.%s 非法时间丢弃：%r", name, value)
                continue
            out[name] = normed
        else:  # string
            out[name] = value
    undeclared = set(raw) - {f.get("name") for f in schema_fields or []}
    if undeclared:
        logger.debug("extra 未声明键丢弃：%s", sorted(undeclared))
    return out
