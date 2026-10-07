"""LLM 客户端封装（M2-T1）：全项目唯一 import openai 的地方（依赖倒置，开发流程 §3.4）。

职责：从 settings 读 key/base_url/model；JSON mode；超时 30s；暴露
complete_batch(entries, prompt, taxonomy) -> str（返回原始文本，解析与校验归调用方）。
不在这里重试——重试策略属于消费循环，要配合状态机（细化 §6.2）。

SDK 异常统一包装为 LLMError 上抛：消费循环捕获它做 llm_failed 分级，
自己不必 import openai。响应 usage 暂存 last_usage 供 processor 记账（TC-M2-10）。
# ponytail: last_usage 是模块级单值，假设同一时刻只有一个消费线程在调 LLM；
# M4 digest 并发共用时会串账——只记账不拦截，可容忍，并发化了再改成随返回值传递
"""
import logging

from django.conf import settings
from openai import OpenAI

logger = logging.getLogger(__name__)

# 实测智谱 glm-5.3-flash 常思考：单条小请求 ~12s、3 条真实批 138s、10 条 >300s——
# 30s 是按 DeepSeek 标定的旧值；换回快厂商后 300s 也无害（消费循环 max_instances=1 不堆积）
TIMEOUT_SECONDS = 300

last_usage: tuple[int, int] | None = None  # 最近一次响应 (prompt_tokens, completion_tokens)


class LLMError(Exception):
    """LLM 请求失败（网络/超时/限流/HTTP 异常）——请求级失败，消费循环据此置 llm_failed。"""


def complete_batch(entries: list[dict], prompt: str, taxonomy: dict) -> str:
    """调一次 LLM 批处理：entries=[{index,title,content}]，prompt 含 {taxonomy} 占位符。

    返回模型原始输出文本；解析、校验、重试都不在这里。
    """
    global last_usage
    client = OpenAI(
        api_key=settings.LLM_API_KEY, base_url=settings.LLM_BASE_URL, timeout=TIMEOUT_SECONDS)
    tax_text = "\n".join(f"- {name}：{guide}" for name, guide in taxonomy.items())
    items_text = "\n\n".join(
        f"### 条目 {e['index']}\n标题：{e['title']}\n正文：\n{e['content']}" for e in entries)
    user_content = f"{prompt.replace('{taxonomy}', tax_text)}\n\n## 待处理条目\n\n{items_text}"
    try:
        resp = client.chat.completions.create(
            model=settings.LLM_MODEL,
            messages=[{"role": "user", "content": user_content}],
            response_format={"type": "json_object"},  # JSON mode；prompt 文本必须含 "json" 字样
        )
        # 响应形状也归这里守（评审 I2）：content filter→content=None、choices 空、usage 缺失
        # 都会造成钱花了却拿不到正文/记不了账，且以非 LLMError 逃逸会绕过失败计数
        choice = resp.choices[0]
        content = choice.message.content
        if not content:
            raise LLMError("LLM 返回空内容（可能被内容过滤/拒答）")
        usage = resp.usage
        last_usage = ((usage.prompt_tokens, usage.completion_tokens) if usage else None)
        return content
    except LLMError:
        raise
    except Exception as e:
        logger.warning("LLM 请求失败：%s", e)
        raise LLMError(f"LLM 请求失败：{e}") from e


def complete_text(prompt: str) -> str:
    """单发一次文本补全（M4 日报导读用）：无 JSON mode，返回正文。

    不碰 last_usage——记账属于消费循环，导读日一发，混进消费线程的账会串。
    """
    client = OpenAI(
        api_key=settings.LLM_API_KEY, base_url=settings.LLM_BASE_URL, timeout=TIMEOUT_SECONDS)
    try:
        resp = client.chat.completions.create(
            model=settings.LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
        )
        content = resp.choices[0].message.content
        if not content:
            raise LLMError("LLM 返回空内容（可能被内容过滤/拒答）")
        return content
    except LLMError:
        raise
    except Exception as e:
        logger.warning("LLM 请求失败：%s", e)
        raise LLMError(f"LLM 请求失败：{e}") from e
