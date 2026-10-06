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
