import mimetypes

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.core.paginator import Page, Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from cdsm.caching import (
    GALLERY_CACHE,
    CachedPaginator,
    page_cache_timeout,
    versioned_cache_key,
)
from cdsm.ratelimit import rate_limit
from marketplace.access import (
    can_access_post_content,
    can_access_product,
    can_list_post_for_sale,
    has_purchased,
    product_for_post,
)

from .access import can_view_post, visible_posts
from .forms import CommentForm, PostForm
from .models import Comment, Like, Post
from .utils import UPLOAD_TOO_LARGE_MESSAGE, delete_post_files

POSTS_PER_PAGE = 12
GALLERY_3D_PER_PAGE = 12
HOME_VISUAL_LIMIT = 12
HOME_ARTICLES_LIMIT = 10
HOME_VIDEOS_LIMIT = 6
HOME_FILES_LIMIT = 6
VISUAL_KINDS = (
    Post.Kind.RENDER_3D,
    Post.Kind.RENDER_2D,
    Post.Kind.SKETCH,
)
ARTICLE_KINDS = (Post.Kind.ARTICLE, Post.Kind.README)
VIDEO_KINDS = (Post.Kind.VIDEO,)
FILE_KINDS = (Post.Kind.FILE,)
GALLERY_3D_MODES = ("cylindrical", "spherical")
GALLERY_QUERY_KEYS = frozenset({"q", "kind", "feed", "sort", "page"})
GALLERY_SORTS = (
    ("newest", "Newest"),
    ("oldest", "Oldest"),
    ("liked", "Most liked"),
)
GALLERY_SORT_ALIASES = {
    "newest": "newest",
    "latest": "newest",
    "oldest": "oldest",
    "liked": "liked",
    "most-liked": "liked",
    "most_liked": "liked",
    "popular": "liked",
}
MODEL_CONTENT_TYPES = {
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
}


def _hydrate_posts(post_ids, *, with_counts):
    """Fetch card data for cached IDs while keeping the cached order."""
    if not post_ids:
        return []
    posts = (
        Post.objects.filter(pk__in=post_ids)
        .select_related(
            "author",
            "author__profile",
            "project",
            "marketplace_listing",
        )
        .prefetch_related("images")
    )
    if with_counts:
        posts = posts.annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
    by_id = {post.pk: post for post in posts}
    return [by_id[pk] for pk in post_ids if pk in by_id]


def _cached_post_page(request, cache_slug, queryset, per_page, *, with_counts, extra_parts=()):
    """Cache the expensive filtered/ordered page ID list and total count.

    The rendered card metadata is fetched fresh for the page's IDs, so cached
    entries stay small and templates still use normal model objects. Write
    signals bump the gallery cache generation, making edits visible at once.
    """
    timeout = page_cache_timeout()
    cache_key = None
    if timeout > 0:
        user_key = request.user.pk if request.user.is_authenticated else 0
        cache_key = versioned_cache_key(
            GALLERY_CACHE,
            cache_slug,
            user_key,
            request.GET.get("page", ""),
            *extra_parts,
        )
        payload = cache.get(cache_key)
        if payload is not None:
            posts = _hydrate_posts(payload["ids"], with_counts=with_counts)
            paginator = CachedPaginator(payload["total"], payload["per_page"])
            return (
                Page(posts, payload["number"], paginator),
                payload["total"],
            )

    paginator = Paginator(queryset, per_page)
    page_obj = paginator.get_page(request.GET.get("page"))
    total = paginator.count
    if timeout > 0 and cache_key is not None:
        cache.set(
            cache_key,
            {
                "ids": [post.pk for post in page_obj.object_list],
                "total": total,
                "number": page_obj.number,
                "per_page": per_page,
            },
            timeout,
        )
    return page_obj, total


def _cached_home_posts(request, section, queryset, limit, *, with_counts=False):
    """Cache a landing section's ordered IDs and hydrate fresh card data.

    Keys use the shared versioned gallery domain so post, project, profile and
    marketplace signals invalidate the homepage sections too.
    """
    timeout = page_cache_timeout()
    user_key = request.user.pk if request.user.is_authenticated else 0
    cache_key = versioned_cache_key(
        GALLERY_CACHE,
        f"home:{section}",
        user_key,
    )
    post_ids = None
    if timeout > 0:
        post_ids = cache.get(cache_key)
    if post_ids is None:
        post_ids = list(queryset.values_list("pk", flat=True)[:limit])
        if timeout > 0:
            cache.set(cache_key, post_ids, timeout)
    return _hydrate_posts(post_ids, with_counts=with_counts)


@require_GET
def home(request):
    """Curated landing page: modest sections and links to full lists.

    Old gallery bookmarks (/?q=..., /?kind=..., /?feed=...) permanently move
    to the dedicated /gallery/ list so shared links keep working.
    """
    if any(key in request.GET for key in GALLERY_QUERY_KEYS):
        target = reverse("gallery")
        query_string = request.META.get("QUERY_STRING", "")
        if query_string:
            target = f"{target}?{query_string}"
        return redirect(target, permanent=True)

    base = visible_posts(request.user, Post.objects.all()).order_by(
        "-created_at", "-id"
    )
    visual_posts = _cached_home_posts(
        request,
        "visual",
        base.filter(kind__in=VISUAL_KINDS),
        HOME_VISUAL_LIMIT,
        with_counts=True,
    )
    article_posts = _cached_home_posts(
        request,
        "articles",
        base.filter(kind__in=ARTICLE_KINDS),
        HOME_ARTICLES_LIMIT,
    )
    video_posts = _cached_home_posts(
        request,
        "videos",
        base.filter(kind__in=VIDEO_KINDS),
        HOME_VIDEOS_LIMIT,
    )
    file_posts = _cached_home_posts(
        request,
        "files",
        base.filter(kind__in=FILE_KINDS),
        HOME_FILES_LIMIT,
    )
    return render(
        request,
        "posts/home.html",
        {
            "visual_posts": visual_posts,
            "article_posts": article_posts,
            "video_posts": video_posts,
            "file_posts": file_posts,
        },
    )


def gallery(request):
    # "latest" for everyone; "following" is a personal feed for logged-in users.
    current_feed = request.GET.get("feed", "latest")
    if current_feed != "following" or not request.user.is_authenticated:
        current_feed = "latest"

    search_query = request.GET.get("q", "").strip()[:100]
    kind_choices = list(Post.Kind.choices)
    kind_labels = dict(kind_choices)
    selected_kind = request.GET.get("kind", "").strip()
    if selected_kind not in kind_labels:
        selected_kind = ""
    selected_kind_label = kind_labels.get(selected_kind, "")
    raw_sort = request.GET.get("sort", "").strip().lower()[:32]
    selected_sort = GALLERY_SORT_ALIASES.get(raw_sort, "newest")
    sort_choices = list(GALLERY_SORTS)

    posts = (
        visible_posts(request.user, Post.objects.all())
        .select_related("author", "author__profile", "project")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
    )
    if current_feed == "following":
        following_ids = request.user.following.values_list("following_id", flat=True)
        posts = posts.filter(Q(author__in=following_ids) | Q(author=request.user))
    if selected_kind:
        posts = posts.filter(kind=selected_kind)
    if search_query:
        posts = posts.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(body__icontains=search_query)
            | Q(author__username__icontains=search_query)
            | Q(author__profile__display_name__icontains=search_query)
            | Q(project__title__icontains=search_query)
        )
    if selected_sort == "oldest":
        posts = posts.order_by("created_at", "id")
    elif selected_sort == "liked":
        posts = posts.order_by("-like_total", "-created_at", "-id")
    else:
        posts = posts.order_by("-created_at", "-id")

    page_obj, total_posts = _cached_post_page(
        request,
        "classic",
        posts,
        POSTS_PER_PAGE,
        with_counts=True,
        extra_parts=(current_feed, selected_kind, search_query, selected_sort),
    )
    return render(
        request,
        "posts/gallery.html",
        {
            "page_obj": page_obj,
            "total_posts": total_posts,
            "current_feed": current_feed,
            "search_query": search_query,
            "selected_kind": selected_kind,
            "selected_kind_label": selected_kind_label,
            "kind_choices": kind_choices,
            "selected_sort": selected_sort,
            "sort_choices": sort_choices,
            "is_filtered": bool(search_query or selected_kind),
        },
    )


def _content_list(
    request,
    *,
    allowed_kinds,
    cache_slug,
    section_title,
    section_heading,
    section_description,
    list_url_name,
    empty_title,
    empty_copy,
):
    """Shared full-list view for articles, videos and 3D files.

    Mirrors the classic gallery's search, kind filter, following feed, sorting,
    cached pagination and owner-safe visibility rules for one content section.
    """
    current_feed = request.GET.get("feed", "latest")
    if current_feed != "following" or not request.user.is_authenticated:
        current_feed = "latest"

    search_query = request.GET.get("q", "").strip()[:100]
    allowed_set = set(allowed_kinds)
    kind_choices = [
        (value, label)
        for value, label in Post.Kind.choices
        if value in allowed_set
    ]
    kind_labels = dict(kind_choices)
    selected_kind = request.GET.get("kind", "").strip()
    if selected_kind not in kind_labels:
        selected_kind = ""
    selected_kind_label = kind_labels.get(selected_kind, "")
    raw_sort = request.GET.get("sort", "").strip().lower()[:32]
    selected_sort = GALLERY_SORT_ALIASES.get(raw_sort, "newest")
    sort_choices = list(GALLERY_SORTS)

    posts = (
        visible_posts(request.user, Post.objects.filter(kind__in=allowed_kinds))
        .select_related(
            "author",
            "author__profile",
            "project",
            "marketplace_listing",
        )
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
    )
    if current_feed == "following":
        following_ids = request.user.following.values_list("following_id", flat=True)
        posts = posts.filter(Q(author__in=following_ids) | Q(author=request.user))
    if selected_kind:
        posts = posts.filter(kind=selected_kind)
    if search_query:
        posts = posts.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(body__icontains=search_query)
            | Q(author__username__icontains=search_query)
            | Q(author__profile__display_name__icontains=search_query)
            | Q(project__title__icontains=search_query)
        )
    if selected_sort == "oldest":
        posts = posts.order_by("created_at", "id")
    elif selected_sort == "liked":
        posts = posts.order_by("-like_total", "-created_at", "-id")
    else:
        posts = posts.order_by("-created_at", "-id")

    page_obj, total_posts = _cached_post_page(
        request,
        cache_slug,
        posts,
        POSTS_PER_PAGE,
        with_counts=True,
        extra_parts=(current_feed, selected_kind, search_query, selected_sort),
    )
    return render(
        request,
        "posts/content_list.html",
        {
            "page_obj": page_obj,
            "total_posts": total_posts,
            "current_feed": current_feed,
            "search_query": search_query,
            "selected_kind": selected_kind,
            "selected_kind_label": selected_kind_label,
            "kind_choices": kind_choices,
            "selected_sort": selected_sort,
            "sort_choices": sort_choices,
            "is_filtered": bool(search_query or selected_kind),
            "section_title": section_title,
            "section_heading": section_heading,
            "section_description": section_description,
            "list_url_name": list_url_name,
            "empty_title": empty_title,
            "empty_copy": empty_copy,
        },
    )


@require_GET
def article_list(request):
    return _content_list(
        request,
        allowed_kinds=ARTICLE_KINDS,
        cache_slug="articles",
        section_title="Articles",
        section_heading="Latest articles",
        section_description=(
            "Long-form car design articles and READMEs: process breakdowns, "
            "tool notes and lessons from the garage."
        ),
        list_url_name="article_list",
        empty_title="No articles yet",
        empty_copy=(
            "Write a process breakdown, a tool guide or a README for your "
            "latest car design and it will appear here."
        ),
    )


@require_GET
def video_list(request):
    return _content_list(
        request,
        allowed_kinds=VIDEO_KINDS,
        cache_slug="videos",
        section_title="Videos",
        section_heading="Latest videos",
        section_description=(
            "Modeling timelapses, design walkthroughs and video courses from "
            "car designers."
        ),
        list_url_name="video_list",
        empty_title="No videos yet",
        empty_copy=(
            "Share a timelapse, walkthrough or course video link and it will "
            "appear here."
        ),
    )


@require_GET
def file_list(request):
    return _content_list(
        request,
        allowed_kinds=FILE_KINDS,
        cache_slug="files",
        section_title="3D Files",
        section_heading="Latest 3D files",
        section_description=(
            "Downloadable 3D models and project files shared by the Carender "
            "community."
        ),
        list_url_name="file_list",
        empty_title="No 3D files yet",
        empty_copy=(
            "Upload a model or project file to share it with other designers "
            "or list it in the marketplace."
        ),
    )


def gallery_3d(request):
    """Optional 3D gallery page with classic cards as its server fallback.

    Only posts with at least one image are shown; visibility rules are the
    same as the classic gallery. The mode is also used by the mobile/weak
    device fallback UI and by the lazy-loaded Three.js runtime.
    """
    requested_mode = request.GET.get("mode", "cylindrical").strip().lower()
    if requested_mode == "classic":
        return redirect("gallery")
    mode = requested_mode if requested_mode in GALLERY_3D_MODES else "cylindrical"

    posts = (
        visible_posts(
            request.user,
            Post.objects.filter(images__isnull=False).distinct(),
        )
        .select_related("author", "author__profile", "project")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    page_obj, total_posts = _cached_post_page(
        request,
        "gallery3d",
        posts,
        GALLERY_3D_PER_PAGE,
        with_counts=False,
    )
    return render(
        request,
        "posts/gallery_3d.html",
        {
            "page_obj": page_obj,
            "total_posts": total_posts,
            "mode": mode,
        },
    )


def post_detail(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author", "author__profile", "project").prefetch_related(
            "images"
        ),
        pk=pk,
    )
    if not can_view_post(request.user, post):
        raise Http404("Post not found.")

    like_count = post.likes.count()
    liked = (
        request.user.is_authenticated
        and Like.objects.filter(user=request.user, post=post).exists()
    )
    comments = list(post.comments.select_related("author", "author__profile"))
    is_owner = request.user.is_authenticated and request.user == post.author
    marketplace_product = product_for_post(post)
    marketplace_purchased = has_purchased(request.user, marketplace_product)
    marketplace_has_access = can_access_product(request.user, marketplace_product)
    return render(
        request,
        "posts/post_detail.html",
        {
            "post": post,
            "images": list(post.images.all()),
            "like_count": like_count,
            "liked": liked,
            "comments": comments,
            "comment_form": CommentForm(),
            "is_owner": is_owner,
            "marketplace_product": marketplace_product,
            "marketplace_purchased": marketplace_purchased,
            "marketplace_has_access": marketplace_has_access,
            "marketplace_locked": bool(
                marketplace_product and not marketplace_has_access
            ),
            "marketplace_can_sell": (
                is_owner
                and marketplace_product is None
                and can_list_post_for_sale(post)
            ),
        },
    )


@login_required
@rate_limit("upload")
def post_create(request):
    upload_error = ""
    if request.method == "POST":
        try:
            form = PostForm(request.POST, request.FILES, user=request.user)
        except RequestDataTooBig:
            form = PostForm(user=request.user)
            upload_error = UPLOAD_TOO_LARGE_MESSAGE
        else:
            if form.is_valid():
                post = form.save(commit=False)
                post.author = request.user
                post.save()
                form.save_images(post)
                if post.is_draft:
                    message = "Draft saved. Only you can see it until you publish."
                else:
                    message = "Your post is live in the gallery!"
                if (
                    not post.project_file
                    and not post.external_url
                    and (
                        post.kind == Post.Kind.FILE
                        or post.kind in Post.VISUAL_KINDS
                    )
                ):
                    message += (
                        " You can add a project file later by editing this post."
                    )
                messages.success(request, message)
                return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm(user=request.user)

    context = {
        "form": form,
        "submit_label": "Publish post",
        "debug": settings.DEBUG,
    }
    if upload_error:
        context["upload_error"] = upload_error
    response = render(request, "posts/post_create.html", context)
    if upload_error:
        response.status_code = 413
    return response


@login_required
@rate_limit("upload")
def post_edit(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("project", "author", "author__profile").prefetch_related(
            "images"
        ),
        pk=pk,
    )
    if not can_view_post(request.user, post):
        raise Http404("Post not found.")
    if post.author_id != request.user.id:
        raise PermissionDenied("You can only edit your own posts.")

    upload_error = ""
    if request.method == "POST":
        old_project_file = post.project_file.name if post.project_file else ""
        old_project_file_storage = (
            post.project_file.storage if post.project_file else None
        )
        try:
            form = PostForm(request.POST, request.FILES, instance=post, user=request.user)
        except RequestDataTooBig:
            form = PostForm(instance=post, user=request.user)
            upload_error = UPLOAD_TOO_LARGE_MESSAGE
        else:
            if form.is_valid():
                post = form.save(commit=False)
                post.save()
                if old_project_file and old_project_file != post.project_file.name:
                    old_project_file_storage.delete(old_project_file)
                form.save_images(post)
                if post.is_draft:
                    messages.success(
                        request, "Draft saved. Only you can see it until you publish."
                    )
                else:
                    messages.success(request, "Post updated.")
                return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm(instance=post, user=request.user)

    context = {
        "form": form,
        "post": post,
        "existing_images": list(post.images.all()),
        "submit_label": "Save changes",
        "is_edit": True,
        "debug": settings.DEBUG,
    }
    if upload_error:
        context["upload_error"] = upload_error
    response = render(request, "posts/post_create.html", context)
    if upload_error:
        response.status_code = 413
    return response


@login_required
def post_delete(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("project", "author"),
        pk=pk,
    )
    if not can_view_post(request.user, post):
        raise Http404("Post not found.")
    if post.author_id != request.user.id:
        raise PermissionDenied("You can only delete your own posts.")

    if request.method == "POST":
        title = post.title
        username = post.author.username
        delete_post_files(post)
        post.delete()
        messages.info(request, f'Post "{title}" was deleted.')
        return redirect("profile", username=username)

    return render(request, "posts/post_confirm_delete.html", {"post": post})


@require_GET
def post_cover(request, pk):
    """Serve a post cover only when the post is visible to the requester.

    Public content keeps using its direct media URL in templates. Cards for
    private-project and draft posts point here so non-owners get a 404 instead
    of a public media URL. Cards receive the stored thumbnail when one exists
    (falling back to the original upload for legacy images).
    """
    post = get_object_or_404(
        visible_posts(request.user, Post.objects.select_related("project")),
        pk=pk,
    )
    image = post.images.first()
    if image is None:
        raise Http404("This post has no cover image.")
    cover = image.thumbnail if image.thumbnail else image.image
    if not cover:
        raise Http404("This post has no cover image.")
    try:
        file_handle = cover.open("rb")
    except OSError as exc:
        if cover is image.thumbnail and image.image:
            try:
                cover = image.image
                file_handle = cover.open("rb")
            except OSError as fallback_exc:
                raise Http404("This post has no cover image.") from fallback_exc
        else:
            raise Http404("This post has no cover image.") from exc
    content_type = (
        mimetypes.guess_type(cover.name)[0]
        or ("image/webp" if cover.name.lower().endswith(".webp") else "application/octet-stream")
    )
    response = FileResponse(file_handle, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
@rate_limit("like")
def post_like(request, pk):
    post = get_object_or_404(visible_posts(request.user).select_related("project"), pk=pk)
    like, created = Like.objects.get_or_create(user=request.user, post=post)
    if created:
        message = "You liked this design."
        messages.success(request, message)
    else:
        like.delete()
        message = "Like removed."
        messages.info(request, message)

    wants_json = (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )
    if wants_json:
        return JsonResponse(
            {
                "liked": created,
                "like_count": post.likes.count(),
                "message": message,
                "redirect_url": reverse("post_detail", kwargs={"pk": post.pk}),
            }
        )
    return redirect("post_detail", pk=post.pk)


@login_required
@require_POST
@rate_limit("comment")
def comment_create(request, pk):
    post = get_object_or_404(visible_posts(request.user).select_related("project"), pk=pk)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.save()
        messages.success(request, "Your comment was posted.")
    else:
        messages.error(request, "Your comment could not be posted. Please write something first.")
    return redirect(f"{reverse('post_detail', args=[post.pk])}#comments")


@login_required
@require_POST
def comment_delete(request, pk):
    comment = get_object_or_404(
        Comment.objects.select_related("post", "post__project"), pk=pk
    )
    if not can_view_post(request.user, comment.post):
        raise Http404("Comment not found.")
    # Comment authors and the post's author can remove a comment.
    if request.user not in (comment.author, comment.post.author):
        raise PermissionDenied("You can only delete your own comments.")
    post_pk = comment.post_id
    comment.delete()
    messages.info(request, "Comment deleted.")
    return redirect(f"{reverse('post_detail', args=[post_pk])}#comments")


@require_GET
def post_download(request, pk):
    post = get_object_or_404(
        visible_posts(request.user).select_related("project"), pk=pk
    )
    if not post.project_file:
        raise Http404("This post has no project file.")
    if not can_access_post_content(request.user, post):
        raise PermissionDenied("Purchase this item to download the project file.")

    filename = post.project_file_name
    response = FileResponse(
        post.project_file.open("rb"),
        as_attachment=True,
        filename=filename,
    )
    return response


@require_GET
def post_model(request, pk):
    """Serve an uploaded .glb/.gltf inline for the lazy Three.js viewer.

    Uses the same visibility filter as downloads, so models attached to
    private projects stay hidden from non-owners.
    """
    post = get_object_or_404(
        visible_posts(request.user).select_related("project"), pk=pk
    )
    if not can_access_post_content(request.user, post):
        raise PermissionDenied("Purchase this item to view the 3D model.")
    content_type = MODEL_CONTENT_TYPES.get(post.project_file_extension)
    if not post.is_viewable_model or not content_type:
        raise Http404("This post has no viewable 3D model.")

    return FileResponse(
        post.project_file.open("rb"),
        as_attachment=False,
        filename=post.project_file_name,
        content_type=content_type,
    )
