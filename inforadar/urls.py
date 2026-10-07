"""根路由：Admin + 探活 + InfoRadar API（M3）。看板路由在 M3 接入。"""
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from apps.api.api import api as ninja_api


def healthz(request):
    """容器 healthcheck 探活端点（compose healthcheck 指向这里）"""
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("healthz/", healthz),
    path("admin/", admin.site.urls),
    path("api/", ninja_api.urls),
    path("", include("apps.dashboard.urls")),
]
