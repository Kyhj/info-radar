"""飞书自定义机器人渠道（M4-T3）：interactive 卡片；必须检查 body 的 code（HTTP 200 ≠ 成功）。

卡片 markdown 是飞书子集：支持加粗/链接/标题，表格不支持——builder 渲染别用表格。

hotfix 20261010：错误分级——网络异常 / HTTP 429·5xx / 频控 11232 抛 RetryablePushError
（push_retry 会延后补推）；关键词不匹配、卡片内容错误、URL 未配置等永久错误照旧 RuntimeError。
"""
import httpx
from django.conf import settings

from apps.catalog.models import PushLog
from apps.digests.channels.base import BasePushChannel, RetryablePushError

TIMEOUT_SECONDS = 30
RETRYABLE_BODY_CODES = {11232}  # 飞书频控（frequency limited）；实测单次发送也会偶发命中


def post_feishu(url: str, payload: dict, timeout: int = TIMEOUT_SECONDS) -> None:
    """飞书 webhook 传输尾（共用，code review 发现 9）：HTTP+body code 检查与
    可重试分级一处维护——429/5xx/传输异常/频控 11232 抛 RetryablePushError，
    其余（关键词不匹配、内容错误等）照旧 RuntimeError。日报渠道与 dw 告警共用。"""
    try:
        resp = httpx.post(url, json=payload, timeout=timeout)
        resp.raise_for_status()
    except httpx.HTTPStatusError as e:
        status = e.response.status_code if e.response is not None else 0
        if status == 429 or status >= 500:
            raise RetryablePushError(f"飞书 HTTP {status}") from e
        raise
    except httpx.TransportError as e:  # 超时/连接失败等传输层瞬时异常
        raise RetryablePushError(f"飞书网络异常：{e}") from e
    body = resp.json()
    if body.get("code") != 0:  # 关键词不匹配/限流都是 200 + code≠0
        msg = f"飞书返回 code={body.get('code')}：{str(body.get('msg'))[:200]}"
        if body.get("code") in RETRYABLE_BODY_CODES:
            raise RetryablePushError(msg)
        raise RuntimeError(msg)


class FeishuChannel(BasePushChannel):
    name = PushLog.Channel.FEISHU

    def send(self, digest):
        url = settings.FEISHU_WEBHOOK_URL
        if not url:
            raise RuntimeError("FEISHU_WEBHOOK_URL 未配置（.env 填写后重建容器生效）")
        card_md = f"{digest.lead}\n\n{digest.content_md}" if digest.lead else digest.content_md
        post_feishu(url, {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": digest.title},
                    "template": "blue",
                },
                "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": card_md}}],
            },
        })
