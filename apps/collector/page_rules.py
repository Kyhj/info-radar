"""站点规则模型（v1.1 P1-T2）：pages/<key>.yaml 的 pydantic 深校验。

loader 只做文件级轻校验（M0 手写校验传统），字段结构在这里深校验；
extra="forbid" 让选择器 typo（如 pagging）即时报错而非静默失效。
采集器只依赖 PageRule（DIP），不直接碰 YAML。
"""
import re

from pydantic import BaseModel, ConfigDict, ValidationError

from apps.collector.base import CollectorError
from apps.collector.core.loader import SectionConfigError, load_page_rule

RULE_NAME_RE = re.compile(r"[a-z0-9_-]+")


class ListFields(BaseModel):
    """列表条目字段选择器；title/link 必填，excerpt 是详情失败时的兜底。"""

    model_config = ConfigDict(extra="forbid")
    title: str
    link: str
    excerpt: str = ""
    published_at: str = ""


class ListRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: str
    fields: ListFields
    time_format: str = ""  # 空 = 先试 ISO、失败回退 None（parse.py 口径）


class DetailRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str
    drop: list[str] = []  # 正文内先剔除的选择器（脚本/推荐块等）


class PageRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    list: ListRule
    detail: DetailRule | None = None  # 缺省 = 不抓详情页，raw_content 用 excerpt


def get_rule_for(source) -> PageRule:
    """source.config.rules → PageRule；缺引用/非法名/加载或校验失败一律 CollectorError。

    全部走 CollectorError 而非 SectionConfigError/ValidationError：runner 只捕获
    CollectorError 走退避，其他异常会炸 worker 循环。
    """
    name = getattr(source, "name", "?")
    key = (getattr(source, "config", None) or {}).get("rules")
    if not key or not isinstance(key, str):
        raise CollectorError(
            f"源 {name}：config.rules 未配置（html/playwright 源必须指向 pages/<key>.yaml）")
    if not RULE_NAME_RE.fullmatch(key):
        raise CollectorError(
            f"源 {name}：规则名 {key!r} 非法（只允许 [a-z0-9_-]+）")
    try:
        data = load_page_rule(source.section.slug, key)
        return PageRule.model_validate(data)
    except SectionConfigError as e:
        raise CollectorError(f"源 {name}：{e}") from e
    except ValidationError as e:
        raise CollectorError(f"源 {name}：规则 {key}.yaml 字段校验失败：{e}") from e
    except (OSError, UnicodeDecodeError) as e:
        # 规则文件读不了（权限/IO 竞态/存成 GBK）同样转译：runner 只接 CollectorError 走退避
        raise CollectorError(f"源 {name}：规则 {key}.yaml 读取失败：{e}") from e
