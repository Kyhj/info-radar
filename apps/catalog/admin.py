"""七表 Admin 注册（M0-T2，配置即得）：能进、能搜、列表有数据列。

只调运行时状态（enabled/interval/weight）；结构性变更以 YAML 为源（架构 §11）。
"""
from django.contrib import admin

from .models import Digest, FetchLog, Item, LLMUsage, PushLog, Section, Source


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "enabled", "heat_half_life_hours", "created_at")
    list_filter = ("enabled",)
    search_fields = ("slug", "name")


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = (
        "name", "section", "type", "enabled", "interval_minutes", "weight",
        "next_run_at", "last_run_at", "consecutive_failures")
    list_filter = ("enabled", "type", "section")
    search_fields = ("name", "url")
    readonly_fields = ("last_run_at",)


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = (
        "title", "section", "source", "status", "category", "importance",
        "heat_score", "relevant", "published_at", "fetched_at")
    list_filter = ("status", "section", "category")
    search_fields = ("title", "url")
    date_hierarchy = "published_at"


@admin.register(Digest)
class DigestAdmin(admin.ModelAdmin):
    list_display = ("title", "section", "period", "period_key")
    list_filter = ("period", "section")
    search_fields = ("title",)


@admin.register(PushLog)
class PushLogAdmin(admin.ModelAdmin):
    list_display = ("digest", "channel", "status", "target", "sent_at")
    list_filter = ("status", "channel")


@admin.register(FetchLog)
class FetchLogAdmin(admin.ModelAdmin):
    list_display = (
        "source", "status", "items_new", "items_dup", "duration_ms", "created_at")
    list_filter = ("status",)
    date_hierarchy = "created_at"


@admin.register(LLMUsage)
class LLMUsageAdmin(admin.ModelAdmin):
    list_display = (
        "model", "section", "items_count", "prompt_tokens",
        "completion_tokens", "cost_cny", "created_at")
    date_hierarchy = "created_at"
