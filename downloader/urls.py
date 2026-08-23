from django.urls import path

from LiteDL.views import (
    DownloadDetailView,
    DownloadHistoryView,
    DownloadJobStatusView,
    delete_download,
    serve_download,
)

urlpatterns = [
    path("history/", DownloadHistoryView.as_view(), name="download_history"),
    path("history/<uuid:pk>/", DownloadDetailView.as_view(), name="download-detail"),
    path("history/<uuid:pk>/file/", serve_download, name="serve-download"),
    path(
        "jobs/<uuid:pk>/", DownloadJobStatusView.as_view(), name="download-job-status"
    ),
    path("history/<uuid:pk>/delete/", delete_download, name="delete_download"),
]
