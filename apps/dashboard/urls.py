"""看板路由（架构 §10.1 MVP 部分）：/ 与 /s/{slug}/ 与卡片流 partial。"""
from django.urls import path

from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("s/<slug:slug>/", views.section_view, name="section"),
    path("s/<slug:slug>/partial/items", views.items_partial, name="items"),
]
