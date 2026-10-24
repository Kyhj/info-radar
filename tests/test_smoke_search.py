"""真实搜索冒烟（M2-T6；SMOKE-02/B16）——仅 smoke 标记，手动 `pytest -m smoke`。

真网真实引擎（本地住宅 IP，cn.bing 直连可用——云上形态另见细化 §5 附加发现）：
seed 出 AI 版块搜索源 → fetch_source 整链（SERP→详情→ingest→FetchLog）→ ok 且 ≥1 条。
"""
import pytest

from apps.catalog.models import FetchLog, Source
from apps.collector.core import load_section
from apps.collector.core.seed import sync_section
from apps.collector.runner import fetch_source

pytestmark = [pytest.mark.smoke, pytest.mark.django_db]


@pytest.fixture(autouse=True)
def _direct_egress(monkeypatch):
    """绕过宿主 Clash（.env 代理；Clash 未开时 Errno 111 拒连）：
    cn.bing 直连本地可用（细化 §5 实测），本冒烟无 LLM 调用，不需要代理。"""
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(var, raising=False)


def test_ai_search_source_real_round():
    """SMOKE-02/B16：AI 版块搜索源真实一轮 → FetchLog ok、≥1 条入库。"""
    cfg = load_section("ai")
    sync_section(cfg)
    src = Source.objects.get(section__slug="ai", type="search")
    log = fetch_source(src)
    assert log.status == FetchLog.Status.OK, log.error
    assert log.items_new + log.items_dup >= 1
