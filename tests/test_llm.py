"""LLM 客户端测试（M2-T1；TC-M2-06~08）。mock SDK：不真调网络。

llm.py 是全项目唯一 import openai 的地方（依赖倒置），测试只跟 llm 模块打交道。
"""
import types

import pytest
from django.test import override_settings

from apps.pipeline import llm


def _fake_client(content='{"items": []}', usage=(100, 50), error=None, choices=None):
    """构造假 OpenAI 客户端：记录构造参数与 create 参数，返回固定 content。"""
    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured["create_kwargs"] = kwargs
            if error is not None:
                raise error
            u = None if usage is None else types.SimpleNamespace(
                prompt_tokens=usage[0], completion_tokens=usage[1])
            ch = choices if choices is not None else [
                types.SimpleNamespace(message=types.SimpleNamespace(content=content))]
            return types.SimpleNamespace(choices=ch, usage=u)

    class FakeChat:
        completions = FakeCompletions()

    class FakeOpenAI:
        def __init__(self, api_key, base_url, timeout):
            captured["api_key"] = api_key
            captured["base_url"] = base_url
            captured["timeout"] = timeout
            self.chat = FakeChat()

    return FakeOpenAI, captured


ENTRIES = [{"index": 0, "title": "新模型发布", "content": "正文内容"}]
TAXONOMY = {"模型发布": "新模型发布", "研究进展": "论文与方法"}


@override_settings(LLM_API_KEY="key-test", LLM_BASE_URL="http://llm.test/v4",
                   LLM_MODEL="test-model")
def test_client_config_from_settings(monkeypatch):
    """TC-M2-06：api_key/base_url 来自 settings，超时显式传递，JSON mode + 模型名。

    超时 300s（Ruling）：30s 是按 DeepSeek 标定的；实测智谱 glm-5.3-flash 常思考，
    单条小请求 ~12s、3 条真实批 138s、10 条 >300s 超时——详见 ledger/上线事项。
    """
    fake, captured = _fake_client()
    monkeypatch.setattr(llm, "OpenAI", fake)
    llm.complete_batch(ENTRIES, "输出结构化 JSON。分类候选：{taxonomy}", TAXONOMY)
    assert captured["api_key"] == "key-test"
    assert captured["base_url"] == "http://llm.test/v4"
    assert captured["timeout"] == 300
    kwargs = captured["create_kwargs"]
    assert kwargs["model"] == "test-model"
    assert kwargs["response_format"] == {"type": "json_object"}
    # prompt 模板替换了 {taxonomy} 占位符，条目正文进请求
    content = kwargs["messages"][0]["content"]
    assert "{taxonomy}" not in content
    assert "模型发布" in content and "正文内容" in content


def test_complete_batch_returns_raw_text(monkeypatch):
    """TC-M2-07：返回原始文本，不解析不校验（职责在调用方）。"""
    raw = "这不是 JSON，调用方自己处理"
    fake, _ = _fake_client(content=raw)
    monkeypatch.setattr(llm, "OpenAI", fake)
    assert llm.complete_batch(ENTRIES, "prompt {taxonomy}", TAXONOMY) == raw


def test_usage_recorded_after_call(monkeypatch):
    """响应 usage 暴露给调用方记账（processor 读 last_usage 写 LLMUsage）。"""
    fake, _ = _fake_client(usage=(123, 45))
    monkeypatch.setattr(llm, "OpenAI", fake)
    llm.complete_batch(ENTRIES, "p {taxonomy}", TAXONOMY)
    assert llm.last_usage == (123, 45)


def test_http_exception_propagates_as_llm_error(monkeypatch):
    """TC-M2-08：限流/超时异常上抛（包装为 LLMError，重试决策归消费循环）。"""
    fake, _ = _fake_client(error=RuntimeError("429 rate limited"))
    monkeypatch.setattr(llm, "OpenAI", fake)
    with pytest.raises(llm.LLMError):
        llm.complete_batch(ENTRIES, "p {taxonomy}", TAXONOMY)


def test_malformed_responses_raise_llm_error(monkeypatch):
    """评审 I2：content filter/拒答（content=None）→ LLMError 而非 AttributeError（请求级）。"""
    fake, _ = _fake_client(content=None)
    monkeypatch.setattr(llm, "OpenAI", fake)
    with pytest.raises(llm.LLMError):
        llm.complete_batch(ENTRIES, "p {taxonomy}", TAXONOMY)


def test_empty_choices_raises_llm_error(monkeypatch):
    """评审 I2：choices 为空 → LLMError 而非 IndexError（请求级失败）。"""
    fake, _ = _fake_client(choices=[])
    monkeypatch.setattr(llm, "OpenAI", fake)
    with pytest.raises(llm.LLMError):
        llm.complete_batch(ENTRIES, "p {taxonomy}", TAXONOMY)


def test_none_usage_tolerated(monkeypatch):
    """评审 I2：usage 缺失（None）→ 不炸、返回正文、last_usage=None（记账跳过）。"""
    fake, _ = _fake_client(content='{"items": []}', usage=None)
    monkeypatch.setattr(llm, "OpenAI", fake)
    assert llm.complete_batch(ENTRIES, "p {taxonomy}", TAXONOMY) == '{"items": []}'
    assert llm.last_usage is None


# ---- M4-T2：complete_text（日报导读用的一次性文本补全） ----

@override_settings(LLM_API_KEY="key-test", LLM_BASE_URL="http://llm.test/v4",
                   LLM_MODEL="test-model")
def test_complete_text_plain_call(monkeypatch):
    """无 JSON mode、prompt 原样进 messages、返回正文。"""
    fake, captured = _fake_client(content="今日导读正文")
    monkeypatch.setattr(llm, "OpenAI", fake)
    assert llm.complete_text("写一段导读") == "今日导读正文"
    kwargs = captured["create_kwargs"]
    assert "response_format" not in kwargs
    assert kwargs["messages"] == [{"role": "user", "content": "写一段导读"}]


def test_complete_text_error_wraps_llm_error(monkeypatch):
    """异常口径与 complete_batch 一致：统一包成 LLMError。"""
    fake, _ = _fake_client(error=RuntimeError("429"))
    monkeypatch.setattr(llm, "OpenAI", fake)
    with pytest.raises(llm.LLMError):
        llm.complete_text("p")
