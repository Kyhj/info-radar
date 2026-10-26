"""开发设置：docker compose up（合并 override）时生效。"""
from .base import *  # noqa: F401,F403

DEBUG = True

# 本地开发/测试默认不探测 robots（不打外网）；按源 config.respect_robots: true 可单开，
# 全局口径与覆盖关系见 apps/collector/robots.py
INFORADAR_RESPECT_ROBOTS = False

# vite dev 代理下写请求 Origin=:5173（SPA 经 :5173 → proxy → :8000），
# Django 4 CSRF Origin 校验需显式信任（生产同源不受影响）。
CSRF_TRUSTED_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
