"""站点规则模型测试（v1.1 P1-T2；TC-P1-01~05）。

模型深校验（pydantic extra=forbid）+ get_rule_for 前置校验；加载路径的
文件级校验归 loader（TC-P1-06~09），此处不打文件系统（除 get_rule_for 短路路径）。
"""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from apps.collector.base import CollectorError
from apps.collector.page_rules import PageRule, get_rule_for

FULL_RULE = {
    "list": {
        "item": ".article-item",
        "fields": {
            "title": ".title",
            "link": "a@href",
            "excerpt": ".abstract",
            "published_at": ".time",
        },
        "time_format": "%Y-%m-%d",
    },
    "detail": {"content": ".articleDetailContent", "drop": [".recommend"]},
}


def _source(config):
    return SimpleNamespace(
        name="36kr", config=config, section=SimpleNamespace(slug="ai"))


def test_full_rule_dict_parses_with_optional_detail():
    """TC-P1-01：含 list+detail 全字段 dict → PageRule 各字段就位；无 detail 也合法。"""
    rule = PageRule.model_validate(FULL_RULE)
    assert rule.list.item == ".article-item"
    assert rule.list.fields.title == ".title"
    assert rule.list.fields.link == "a@href"
    assert rule.list.fields.excerpt == ".abstract"
    assert rule.list.fields.published_at == ".time"
    assert rule.list.time_format == "%Y-%m-%d"
    assert rule.detail.content == ".articleDetailContent"
    assert rule.detail.drop == [".recommend"]

    list_only = PageRule.model_validate({"list": FULL_RULE["list"]})
    assert list_only.detail is None


@pytest.mark.parametrize("missing", ["title", "link"])
def test_missing_required_field_names_it(missing):
    """TC-P1-02：fields 缺 title/link → ValidationError 且信息指明字段名。"""
    fields = {k: v for k, v in FULL_RULE["list"]["fields"].items() if k != missing}
    with pytest.raises(ValidationError) as ei:
        PageRule.model_validate({"list": {**FULL_RULE["list"], "fields": fields}})
    assert missing in str(ei.value)


def test_unknown_field_rejected():
    """TC-P1-03：规则写 pagging（typo）→ extra=forbid 报 ValidationError，防选择器静默失效。"""
    bad = {"list": {**FULL_RULE["list"], "pagging": ".item"}}
    with pytest.raises(ValidationError):
        PageRule.model_validate(bad)


def test_source_without_rules_ref_errors():
    """TC-P1-04：source.config 无 rules → CollectorError，信息含 config.rules。"""
    with pytest.raises(CollectorError) as ei:
        get_rule_for(_source({}))
    assert "config.rules" in str(ei.value)


def test_illegal_rule_name_rejected():
    """TC-P1-05：rules: ../etc → CollectorError（白名单 [a-z0-9_-]+），不发生路径拼接。"""
    with pytest.raises(CollectorError) as ei:
        get_rule_for(_source({"rules": "../etc"}))
    assert "../etc" in str(ei.value)
