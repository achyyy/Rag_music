"""
URL routing for the music app.
"""

from django.urls import path
from . import views

app_name = 'music'

urlpatterns = [
    path('', views.index, name='index'),
    path('api/songs/', views.api_songs, name='api_songs'),
    path('api/chat/', views.api_chat, name='api_chat'),
    path('api/tutor/', views.api_tutor, name='api_tutor'),
    path('api/get-yt-url/', views.api_get_yt_url, name='api_get_yt_url'),
    path('api/export-playlist/', views.api_export_playlist, name='api_export_playlist'),
]
