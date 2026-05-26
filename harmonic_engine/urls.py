"""
URL configuration for Harmonic Discovery Engine.

Routes the root URL to the music app and includes admin.
"""

from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('music.urls')),
]
