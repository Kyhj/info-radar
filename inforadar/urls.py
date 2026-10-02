"""根路由：Admin + 探活。看板/InfoRadar API 路由在 M3 接入。"""
from django.contrib import admin
from django.http import JsonResponse
from django.urls import path


def healthz(request):
    """容器 healthcheck 探活端点（compose healthcheck 指向这里）"""
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("healthz/", healthz),
    path("admin/", admin.site.urls),
]
