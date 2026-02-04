from django.urls import path
from . import views

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('get-video-info/', views.get_video_info, name='get_video_info'),
    path('download-file/', views.download_file, name='download_file'),
    path('history/', views.DownloadHistoryView.as_view(), name='download_history'),
    path('download/<uuid:pk>/', views.DownloadDetailView.as_view(), name='download_detail'),
    path('download/<uuid:pk>/delete/', views.delete_download, name='delete_download'),
    path('about/', views.about, name='about'),
    path('terms/', views.terms, name='terms'),
    path('privacy/', views.privacy, name='privacy'),
    path('register/', views.register, name='register'),
]
