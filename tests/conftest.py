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
