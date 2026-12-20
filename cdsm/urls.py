import re
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from .media import serve_media

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("projects.urls")),
    path("", include("posts.urls")),
    path("", include("accounts.urls")),
    path("", include("marketplace.urls")),
]

_media = urlsplit(settings.MEDIA_URL)
_media_path = _media.path.strip("/")
if _media_path and not _media.scheme and not _media.netloc:
    urlpatterns.append(
        re_path(
            rf"^{re.escape(_media_path)}/(?P<path>.*)$",
            serve_media,
            name="serve_media",
        )
    )
