"""dw cron 注册（细化 §3/§8，照 digests 范式）：config/dw.yaml 缺文件/缺 dw 键
/enabled 非 true = 未启用（warning 不注册——沿 digest.yaml enabled:false 先例语义；
手动 dw_build 不受影响）。04:00 job 构建昨日分区。
"""
import logging
from pathlib import Path

import yaml
from apscheduler.triggers.cron import CronTrigger
from django.conf import settings
from django.core.management import call_command
from django.db import close_old_connections

logger = logging.getLogger(__name__)

MISFIRE_GRACE_SECONDS = 600  # 细化 §8（digests 300；dw 全链回填宽容 10min）
DEFAULT_CRON = "0 4 * * *"


def load_dw_config(base_dir=None) -> dict:
    """读 dw.yaml 的 dw 键；缺文件/缺键/语法错 → {}（=未启用）。"""
    base = Path(base_dir) if base_dir else settings.BASE_DIR
    path = base / "config" / "dw.yaml"
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    except yaml.YAMLError:
        logger.warning("dw.yaml 语法错误，视为未启用：%s", path)
        return {}
    dw = cfg.get("dw")
    return dw if isinstance(dw, dict) else {}


def _dw_job() -> None:
    """04:00 job 入口：按仓内防坑 #9 惯例先刷连接（长驻线程；MySQL 重启/
    wait_timeout 自愈——scheduler/processor/heat 各 job 同款），再构建。"""
    close_old_connections()
    call_command("dw_build")


def register_dw_job(scheduler, base_dir=None) -> None:
    cfg = load_dw_config(base_dir)
    if not cfg.get("enabled"):
        logger.warning("dw 调度未启用（config/dw.yaml 缺文件/缺 dw 键/enabled 非 true）")
        return
    cron = cfg.get("cron") or DEFAULT_CRON  # 空值也回落缺省（from_crontab(None) 会炸）
    scheduler.add_job(
        _dw_job,
        CronTrigger.from_crontab(cron, timezone=settings.TIME_ZONE),
        id="dw-build", max_instances=1, coalesce=True,
        misfire_grace_time=MISFIRE_GRACE_SECONDS)
    logger.info("已注册数仓 job：dw-build cron=%s", cron)
