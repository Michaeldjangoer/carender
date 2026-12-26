import re
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import admin
from django.core.exceptions import RequestDataTooBig
from django.shortcuts import render
from django.urls import include, path, re_path
from django.views.defaults import bad_request

from posts.utils import UPLOAD_TOO_LARGE_MESSAGE

from .media import serve_media


def handler400(request, exception=None):
    """Return a readable 413 page when Django rejects an oversized upload.

    Django's CSRF middleware reads request.POST before the view runs, so a
    RequestDataTooBig raised there reaches the 400 handler instead of the
    upload view's own try/except.
    """
    if isinstance(exception, RequestDataTooBig):
        return render(
            request,
            "413.html",
            {"message": UPLOAD_TOO_LARGE_MESSAGE},
            status=413,
        )
    return bad_request(request, exception)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("pages.urls")),
    path("", include("projects.urls")),
    path("", include("posts.urls")),
    path("", include("accounts.urls")),
    path("", include("marketplace.urls")),
    path("dashboard/", include("dashboard.urls")),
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
