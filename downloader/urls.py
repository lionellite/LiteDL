from django.urls import path

from LiteDL.views import DownloadDetailView, DownloadHistoryView, delete_download

urlpatterns = [
    path("history/", DownloadHistoryView.as_view(), name="download_history"),
    path("history/<uuid:pk>/", DownloadDetailView.as_view(), name="download-detail"),
    path("history/<uuid:pk>/delete/", delete_download, name="delete_download"),
]
