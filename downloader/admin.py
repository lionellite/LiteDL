from django.contrib import admin

from .models import Download, DownloadJob, DownloadLimit, SearchHistory


@admin.register(DownloadJob)
class DownloadJobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "status",
        "download_type",
        "created_at",
        "finished_at",
    )
    list_filter = ("status", "download_type")
    search_fields = ("title", "url", "user__username")
    readonly_fields = ("created_at", "started_at", "finished_at")


@admin.register(Download)
class DownloadAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "download_type", "file_size", "created_at")
    list_filter = ("download_type", "created_at")
    search_fields = ("title", "video_id", "user__username")
    readonly_fields = ("created_at", "updated_at")


admin.site.register(SearchHistory)
admin.site.register(DownloadLimit)
