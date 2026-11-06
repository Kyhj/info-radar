"""数仓告警（细化 §7）：飞书 webhook 文案首冠「【雷达】」（坑 1，机器人关键词过滤）。

kind ∈ build_failed / dqc_mismatch / protect_refused（M5-T6 在 builder.run 接线）；
发送失败只 log warning 不抛（不影响主流程）；测试锚一律 monkeypatch _post（勿真发）。
"""
import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10


def send(kind: str, detail: str) -> None:
    """kind+detail 组文案发送；未配置 URL / 传输炸 / 飞书拒都只落日志。"""
    text = f"【雷达】数仓告警[{kind}] {detail}"
    url = settings.FEISHU_WEBHOOK_URL
    if not url:
        logger.warning("FEISHU_WEBHOOK_URL 未配置，告警只落日志：%s", text)
        return
    try:
        _post(url, {"msg_type": "text", "content": {"text": text}})
    except Exception:  # 告警是旁路：任何失败不许影响主流程
        logger.warning("飞书告警发送失败（不影响主流程）：%s", text, exc_info=True)


def _post(url: str, payload: dict) -> None:
    """传输层（测试 monkeypatch 缝）；HTTP 200 ≠ 成功，须查 body code（feishu 渠道同坑）。"""
    resp = httpx.post(url, json=payload, timeout=TIMEOUT_SECONDS)
    resp.raise_for_status()
    body = resp.json()
    if body.get("code") != 0:
        raise RuntimeError(f"飞书 code={body.get('code')}：{body.get('msg')}")
