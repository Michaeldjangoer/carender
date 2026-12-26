"""Production media serving for single-service deployments such as Render.

Local development and tests serve ``MEDIA_URL`` through this view as well, so
behaviour matches production. It is intentionally allow-listed:

- ``avatars/``, ``resumes/`` and ``marketplace/covers/`` are public images/PDFs.
- ``posts/images/`` and ``posts/previews/`` are served only when the linked
  post is visible to the requester (private-project, draft and hidden media
  return 404 to everyone else) and are marked ``private, no-store`` when the
  post belongs to a private project, is a draft or is hidden by moderator.
- ``posts/files/`` is never served here: project files stay behind the
  visibility- and purchase-checked ``/post/<id>/download/`` and
  ``/post/<id>/model/`` endpoints.
- Every other path is refused, so future private upload folders do not leak.

For high-traffic sites, point storage at object storage/CDN instead and leave
``DJANGO_SERVE_MEDIA`` disabled.
"""

import posixpath

from django.conf import settings
from django.http import Http404
from django.views.decorators.http import require_safe
from django.views.static import serve

PUBLIC_MEDIA_PREFIXES = (
    "avatars/",
    "resumes/",
    "marketplace/covers/",
)
POST_IMAGE_PREFIX = "posts/images/"
POST_PREVIEW_PREFIX = "posts/previews/"
PROJECT_FILE_PREFIX = "posts/files/"

PUBLIC_CACHE_CONTROL = "public, max-age=604800"
PRIVATE_CACHE_CONTROL = "private, no-store"


def _authorize_post_media(request, path, field_name):
    """Return the cache policy for visible post media or raise Http404."""
    from posts.access import can_view_post
    from posts.models import PostImage

    image = (
        PostImage.objects.select_related("post__project")
        .filter(**{field_name: path})
        .first()
    )
    if image is None or not can_view_post(request.user, image.post):
        raise Http404("Media not found.")
    post = image.post
    if post.is_draft or post.is_hidden or (post.project_id and post.project.is_private):
        return PRIVATE_CACHE_CONTROL
    return PUBLIC_CACHE_CONTROL


@require_safe
def serve_media(request, path):
    """Serve an allowed media file from ``MEDIA_ROOT``."""
    if not getattr(settings, "SERVE_MEDIA", False):
        raise Http404("Media serving is disabled.")

    normalized = posixpath.normpath(path).lstrip("/")
    if (
        not normalized
        or normalized in (".", "..")
        or normalized.startswith("../")
        or normalized.startswith(PROJECT_FILE_PREFIX)
    ):
        raise Http404("Media not found.")

    if normalized.startswith(POST_IMAGE_PREFIX):
        cache_control = _authorize_post_media(request, normalized, "image")
    elif normalized.startswith(POST_PREVIEW_PREFIX):
        cache_control = _authorize_post_media(request, normalized, "thumbnail")
    elif normalized.startswith(PUBLIC_MEDIA_PREFIXES):
        cache_control = PUBLIC_CACHE_CONTROL
    else:
        raise Http404("Media not found.")

    response = serve(request, normalized, document_root=settings.MEDIA_ROOT)
    response["Cache-Control"] = cache_control
    return response
