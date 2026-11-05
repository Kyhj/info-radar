"""所有环境共享的 Django 配置。密钥一律来自 .env（compose env_file 注入），不进 git。"""
import os
from decimal import Decimal
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# .env 未提供 SECRET_KEY 时直接启动失败——防带弱密钥上线
SECRET_KEY = os.environ["SECRET_KEY"]
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # 业务 apps（骨架，M0 起逐个充实；依赖规则见架构设计文档 §5.2）
    "apps.catalog",
    "apps.collector",
    "apps.pipeline",
    "apps.digests",
    "apps.dashboard",
    "apps.api",
    "apps.dw",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "inforadar.urls"
WSGI_APPLICATION = "inforadar.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

env = environ.Env()
# MySQL：DATABASE_URL（mysql://user:pass@host:port/db）由 django-environ 解析；
# 库级 utf8mb4 见部署指南 §1.1
DATABASES = {
    "default": {**env.db(), "OPTIONS": {"charset": "utf8mb4"}},
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hans"
# 存 UTC（架构文档 §6.1），模板展示转本地时区；APScheduler 触发时区由容器 TZ 环境变量控制
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- 版块配置（加载器唯一读 YAML 的地方；测试经 base_dir 参数注入临时目录）----
INFORADAR_SECTIONS_DIR = BASE_DIR / "config" / "sections"

# ---- 采集运行常量 ----
INFORADAR_MIN_REQUEST_INTERVAL = int(
    os.environ.get("INFORADAR_MIN_REQUEST_INTERVAL", "3"))  # 每域最小请求间隔（秒，礼貌限速）
# html/playwright 页面采集遵守 robots.txt（rss/search 不套；按源 config.respect_robots 可覆盖）
INFORADAR_RESPECT_ROBOTS = os.environ.get("INFORADAR_RESPECT_ROBOTS", "1") == "1"
# 标题相似判重阈值（difflib ratio，M1-T4）
INFORADAR_TITLE_SIMILARITY_THRESHOLD = float(
    os.environ.get("INFORADAR_TITLE_SIMILARITY_THRESHOLD", "0.88"))

# ---- 外部服务与渠道（业务模块只从 settings 读，不直接碰 os.environ）----
ELASTICSEARCH_URL = os.environ.get("ELASTICSEARCH_URL", "http://host.docker.internal:9200")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_DAILY_COST_LIMIT_CNY = float(os.environ.get("LLM_DAILY_COST_LIMIT_CNY", "3"))
# 单价（元/百万 token）：现用智谱 glm-5.3-flash 常规价（0.8/2.8，2026-08）；换厂商改 .env
LLM_PRICE_IN = Decimal(os.environ.get("LLM_PRICE_IN", "0.8"))
LLM_PRICE_OUT = Decimal(os.environ.get("LLM_PRICE_OUT", "2.8"))
# 一次 LLM 请求的条数（架构 §15 平衡点=10；glm-5.3-flash 实测 10 条 >300s 超时，.env 调 3）
LLM_BATCH = int(os.environ.get("LLM_BATCH", "10"))
INFORADAR_API_KEY = os.environ.get("INFORADAR_API_KEY", "")
FEISHU_WEBHOOK_URL = os.environ.get("FEISHU_WEBHOOK_URL", "")
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

# ---- 日志：容器 stdout + logs/app.log（架构文档 §12：10MB 轮转）----
# ponytail: 按大小轮转保留 30 个备份，非严格"保留 30 天"；需按天用 TimedRotatingFileHandler
(BASE_DIR / "logs").mkdir(exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "{asctime} {levelname} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": BASE_DIR / "logs" / "app.log",
            "maxBytes": 10 * 1024 * 1024,
            "backupCount": 30,
            "encoding": "utf-8",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
}
