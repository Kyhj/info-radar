# InfoRadar 运行镜像（web/worker 容器共用；docker compose build 构建）
# 仅 pyproject.toml 依赖变更后需重新 build；纯代码变更经 bind mount 生效
# Playwright 兜底采集（v1.1）：browser extra + chromium 进镜像（实测增量 +1.2GB，非压缩口径）
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# mysqlclient 编译依赖（apt/pip 走国内镜像；Docker 网络下 HTTP 出口极慢，必须用 HTTPS，海外部署时改回官方源）
RUN sed -i 's@http://deb.debian.org@https://mirrors.aliyun.com@g' /etc/apt/sources.list.d/debian.sources || \
    sed -i 's@http://deb.debian.org@https://mirrors.aliyun.com@g' /etc/apt/sources.list
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc pkg-config default-libmysqlclient-dev \
 && rm -rf /var/lib/apt/lists/*
# 依赖层只拷构建清单（镜像 packages=[] 只承载依赖，代码经 bind mount/下方 COPY 进容器），
# 放在 COPY . . 之前：代码变更不击穿 chromium+pip 重缓存层（增量 +1.2GB）
COPY pyproject.toml README.md ./
# dev 依赖（pytest/pytest-django/ruff）+ browser extra（playwright，v1.1）进镜像
# chromium 下载走 npmmirror（细化 §6 坑 3）；--with-deps 补 slim 缺失的 chromium 系统库（坑 4）
ENV PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple ".[dev,browser]" \
 && playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*
COPY . .
