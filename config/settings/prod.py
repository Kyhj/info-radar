"""生产设置：docker compose -f docker-compose.yml up -d 时生效（waitress + whitenoise）。"""
from .base import *  # noqa: F401,F403

DEBUG = False
