"""公共 fixture（测试用例 §0.1 规格）。M0 先落 section_dir / ai_section / httpx_mock；llm_mock / fake_now 随 M2 补。"""  # noqa: E501
import shutil
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def section_dir(tmp_path):
    """可写的七件套目录：运行时 copytree 仓库 config/sections/ai → tmp（不放静态副本，永不漂移）。"""  # noqa: E501
    src = REPO_ROOT / "config" / "sections" / "ai"
    dst = tmp_path / "sections" / "ai"
    shutil.copytree(src, dst)
    return tmp_path / "sections"


@pytest.fixture
def ai_section(section_dir):
    """加载好的 AI 版块配置（经 base_dir 注入——加载器硬性设计要求）。"""
    from apps.collector.core import load_section

    return load_section("ai", base_dir=section_dir)


@pytest.fixture
def search_source(db):
    """最小 search 源（v2.1 测试用例 §0.1）：config 缺省可跑一轮，用例内按需覆盖键。"""
    from apps.catalog.models import Section, Source

    section = Section.objects.create(slug="t", name="测试版块")
    return Source.objects.create(
        section=section, name="测试搜索", type="search",
        url="https://cn.bing.com/search",
        config={"engines": ["bing"], "queries": [["出海", "政策"]],
                "recency_days": 7, "max_results_per_query": 10,
                "filter": {"min_title_relevance": 0.5}})


@pytest.fixture
def httpx_mock():
    """假 HTTP：测试传 handler 得到 MockTransport，经 build_client(transport=…) 注入采集器。"""

    def _make(handler):
        return httpx.MockTransport(handler)

    return _make


@pytest.fixture
def llm_mock(monkeypatch):
    """假 LLM：patch 源头 apps.pipeline.llm.complete_batch。调用方必须
    `from apps.pipeline import llm` 后取属性——谁 from-import 谁绕过 patch。
    用法：llm_mock(返回文本的函数)；调用后 llm.last_usage 同步成假值供记账断言。"""
    from apps.pipeline import llm

    def _make(fn):
        def fake(entries, prompt, taxonomy):
            out = fn(entries, prompt, taxonomy)
            llm.last_usage = (100, 50)
            return out

        monkeypatch.setattr(llm, "complete_batch", fake)
        return fn

    return _make


@pytest.fixture
def fake_now(monkeypatch):
    """冻结时间：patch 源头 django.utils.timezone.now（不引 freezegun，防 from-import 绕过）。
    用法：dt = fake_now(datetime(...))；可重复调用推进时间。"""
    from django.utils import timezone as dj_timezone

    def _freeze(dt):
        monkeypatch.setattr(dj_timezone, "now", lambda: dt)
        return dt

    return _freeze


@pytest.fixture
def policy_items(db):
    """v2.3 M3 复用（测试用例 §0.1）：policy 版块 + 跨三周条目。

    基准时点 2026-10-28 12:00（北京墙钟——make_aware 按 TIME_ZONE 解释 naive）——
    近 7 天窗 = 北京 10-22 00:00 起（= UTC 10-21 16:00），前 7 天窗 = 北京 10-15 起；
    边界内/边界外卡北京自然日边界两侧。
    region：CN×3 / US×3 / EU×1 / 缺失×2（回填用例：BIS→US、肯尼亚→KE）；
    deadline 甲<乙<欧盟旧（均未来，fake_now 基准下）；effective_date 丁(10-29)<甲(11-05)。
    返回 Section。
    """
    from datetime import datetime

    from django.utils import timezone

    from apps.catalog.models import Item, Section, Source

    section = Section.objects.create(slug="policy", name="出海政策")
    source = Source.objects.create(section=section, name="源P", type="rss", url="http://e.com/p")

    def _mk(title, published, importance=3, heat=1, extra_=None):
        extra = {"issuer": f"{title}的发文机关", "doc_number": f"P-{title}", "level": "国家"}
        extra.update(extra_ or {})
        return Item.objects.create(
            section=section, source=source, url=f"http://e.com/{title}",
            url_hash=f"h-{title}", title=title, hook="导读", summary_zh="摘要",
            content_snip="正文", category="出口管制与制裁", importance=importance,
            heat_score=heat, published_at=timezone.make_aware(published),
            status=Item.Status.PROCESSED, extra=extra)

    T = datetime  # 调用处可读性别名：published 一律裸 naive（=北京墙钟），helper 内统一 make_aware
    _mk("甲", T(2026, 10, 27, 2), 5, 5,
        {"region": "CN", "deadline": "2026-10-30T18:00:00", "effective_date": "2026-11-05"})
    _mk("乙", T(2026, 10, 26, 2), 4, 4,
        {"region": "CN", "deadline": "2026-11-15T12:00:00"})
    _mk("丙", T(2026, 10, 25, 2), 3, 3, {"region": "CN"})
    _mk("丁", T(2026, 10, 24, 2), 5, 2,
        {"region": "US", "effective_date": "2026-10-29"})
    _mk("边界内", T(2026, 10, 22, 0, 30), 3, 1, {"region": "US"})   # 北京 10-22 00:30（窗内首日）
    _mk("边界外", T(2026, 10, 21, 15, 30), 3, 1, {"region": "US"})  # 北京 10-21 15:30（上一窗尾）
    _mk("前周CN", T(2026, 10, 17, 2), 4, 2, {"region": "CN"})
    _mk("前周US", T(2026, 10, 16, 2), 3, 1, {"region": "US"})
    _mk("欧盟旧", T(2026, 10, 1, 2), 3, 1,
        {"region": "EU", "deadline": "2026-12-01T00:00:00"})
    _mk("无区A", T(2026, 10, 23, 2), 3, 1,
        {"issuer": "美国商务部工业与安全局（BIS）"})
    _mk("无区B", T(2026, 10, 23, 3), 3, 1, {"issuer": "肯尼亚税务局"})
    _mk("无区C", T(2026, 10, 23, 4), 3, 1, {"issuer": "日内瓦国际贸易中心"})  # 规则不命中→LLM 档
    return section


class FakeFetcher:
    """假页面驱动（v1.1 测试用例 §0.1）：不起真浏览器，记录 open/close/html 调用序列。

    用法：FakeFetcher(pages={url: html})；error 注入后 html() 必抛（转译路径用例）。
    """

    def __init__(self, pages=None, error=None):
        self.pages = dict(pages or {})
        self.error = error
        self.calls = []
        self.opened = 0
        self.closed = 0

    def open(self):
        self.opened += 1
        self.calls.append("open")

    def html(self, url, wait_selector=""):
        self.calls.append(f"html:{url}")
        if self.error is not None:
            raise self.error
        return self.pages.get(url, "")

    def close(self):
        self.closed += 1
        self.calls.append("close")


@pytest.fixture
def fake_fetcher():
    """假驱动类（测试内实例化并经 monkeypatch 注入 browser.PlaywrightFetcher）。"""
    return FakeFetcher


class FakeFetcherWaitSelector(FakeFetcher):
    """FakeFetcher 扩展：记录 html() 收到的 wait_selector（v1.1 渲染等待布线用）。"""

    def __init__(self, pages=None, error=None):
        super().__init__(pages=pages, error=error)
        self.waits = []

    def html(self, url, wait_selector=""):
        self.waits.append(wait_selector)
        return super().html(url)
