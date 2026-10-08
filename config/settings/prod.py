"""生产设置：docker compose -f docker-compose.yml up -d 时生效（waitress + whitenoise）。"""
from .base import *  # noqa: F401,F403

DEBUG = False

# 云端 TLS 由 Caddy 网关终结（docker-compose.cloud.yml），据此识别 https 供 CSRF/安全头判断；
# 直连形态无此头，不受影响
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
