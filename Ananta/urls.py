"""
URL configuration for Ananta project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('anantaapp.urls')),
    path('delivery/', include('delivery_panel.urls')),
]

# Django's static() helper only serves media while DEBUG=True. The seeded
# catalogue images live in the repository's media/ directory, so serve them
# explicitly in production too. User uploads on Render's free filesystem are
# still ephemeral; use external object storage for permanent uploads.
# Render's blueprint currently sets MEDIA_URL=/static/media/ and
# MEDIA_ROOT=.../static/media, while seeded images are committed under
# media/. Serve both prefixes from the repository media directory so
# category/product images load regardless of those environment values.
media_root = settings.BASE_DIR / 'media'
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': media_root}),
    re_path(r'^static/media/(?P<path>.*)$', serve, {'document_root': media_root}),
]
