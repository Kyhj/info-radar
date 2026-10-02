# InfoRadar 运行镜像（web/worker 容器共用；docker compose build 构建）
# 仅 pyproject.toml 依赖变更后需重新 build；纯代码变更经 bind mount 生效
# Playwright 兜底采集（browser extra）暂不进镜像，M5 需要时再扩展
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# mysqlclient 编译依赖（apt/pip 走国内镜像；Docker 网络下 HTTP 出口极慢，必须用 HTTPS，海外部署时改回官方源）
RUN sed -i 's@http://deb.debian.org@https://mirrors.aliyun.com@g' /etc/apt/sources.list.d/debian.sources || \
    sed -i 's@http://deb.debian.org@https://mirrors.aliyun.com@g' /etc/apt/sources.list
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc pkg-config default-libmysqlclient-dev \
 && rm -rf /var/lib/apt/lists/*
COPY . .
# dev 依赖（pytest/pytest-django/ruff）进镜像：提交前自查 ruff check 与 pytest 是文档规定的标准流程
RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple ".[dev]"
