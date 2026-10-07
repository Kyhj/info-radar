"""飞书自定义机器人渠道（M4-T3）：interactive 卡片；必须检查 body 的 code（HTTP 200 ≠ 成功）。

卡片 markdown 是飞书子集：支持加粗/链接/标题，表格不支持——builder 渲染别用表格。
"""
import httpx
from django.conf import settings

from apps.catalog.models import PushLog
from apps.digests.channels.base import BasePushChannel

TIMEOUT_SECONDS = 30


class FeishuChannel(BasePushChannel):
    name = PushLog.Channel.FEISHU

    def send(self, digest):
        url = settings.FEISHU_WEBHOOK_URL
        if not url:
            raise RuntimeError("FEISHU_WEBHOOK_URL 未配置（.env 填写后重建容器生效）")
        card_md = f"{digest.lead}\n\n{digest.content_md}" if digest.lead else digest.content_md
        resp = httpx.post(url, json={
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": digest.title},
                    "template": "blue",
                },
                "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": card_md}}],
            },
        }, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        body = resp.json()
        if body.get("code") != 0:  # 关键词不匹配/限流都是 200 + code≠0
            raise RuntimeError(
                f"飞书返回 code={body.get('code')}：{str(body.get('msg'))[:200]}")
