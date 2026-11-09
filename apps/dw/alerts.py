"""数仓告警（细化 §7）：飞书 webhook 文案首冠「【雷达】」（坑 1，机器人关键词过滤）。

kind ∈ build_failed / dqc_mismatch / protect_refused（M5-T6 在 builder.run 接线）；
发送失败只 log warning 不抛（不影响主流程）；限频类瞬时失败补一次重试
（code review 发现 9——04:00 束状告警恰最易命中频控）。测试锚一律
monkeypatch _post / post_feishu（勿真发）。
"""
import logging
import time

from django.conf import settings

from apps.digests.channels.base import RetryablePushError
from apps.digests.channels.feishu import post_feishu

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10
RETRY_WAIT_SECONDS = 2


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
    """传输层（测试 monkeypatch 缝）：共用 digests 的 post_feishu（HTTP+body code
    检查与可重试分级一处维护）；限频/瞬时失败 2s 后补发一次。"""
    try:
        post_feishu(url, payload, timeout=TIMEOUT_SECONDS)
    except RetryablePushError:
        time.sleep(RETRY_WAIT_SECONDS)
        post_feishu(url, payload, timeout=TIMEOUT_SECONDS)
