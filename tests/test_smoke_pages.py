"""36kr 真实站冒烟（SMOKE-01；v1.1 P2-T4）。手动执行，不入常规回归：

    docker compose run --rm web pytest -m smoke -v

需真网 + 镜像含 chromium；全程真实限速（3s/页，约 3 分钟）。
"""
from types import SimpleNamespace

import pytest

from apps.collector.base import get_collector
from apps.collector.core.loader import load_page_rule
from apps.collector.page_rules import PageRule

LIST_URL = "https://36kr.com/information/web_news/"


@pytest.mark.smoke
def test_36kr_real_list_smoke():
    """B12：真实抓 36kr 列表 ≥1 条 RawItem，链接形态正确且至少一条拿到详情正文。"""
    rule = PageRule.model_validate(load_page_rule("ai", "kr36"))
    assert rule.list.item == ".kr-flow-article-item"  # 规则来自仓库落配而非测试内嵌

    source = SimpleNamespace(
        url=LIST_URL, name="36kr", config={"rules": "kr36"},
        section=SimpleNamespace(slug="ai"))
    result = get_collector("playwright").fetch(source)

    assert len(result.items) >= 1
    assert all(i.url.startswith("https://36kr.com/p/") for i in result.items)
    assert all(i.title for i in result.items)
    assert any(len(i.raw_content) > 200 for i in result.items)  # 详情正文真实落到条目
