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
