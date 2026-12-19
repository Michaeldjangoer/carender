from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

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
from .utils import delete_post_files

POSTS_PER_PAGE = 12
GALLERY_3D_PER_PAGE = 12
GALLERY_3D_MODES = ("cylindrical", "spherical")
MODEL_CONTENT_TYPES = {
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
}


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

    posts = (
        visible_posts(request.user, Post.objects.all())
        .select_related("author", "author__profile", "project")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("-created_at")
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

    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "posts/gallery.html",
        {
            "page_obj": page_obj,
            "total_posts": paginator.count,
            "current_feed": current_feed,
            "search_query": search_query,
            "selected_kind": selected_kind,
            "selected_kind_label": selected_kind_label,
            "kind_choices": kind_choices,
            "is_filtered": bool(search_query or selected_kind),
        },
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
    paginator = Paginator(posts, GALLERY_3D_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "posts/gallery_3d.html",
        {
            "page_obj": page_obj,
            "total_posts": paginator.count,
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
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            form.save_images(post)
            messages.success(request, "Your post is live in the gallery!")
            return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm(user=request.user)

    return render(
        request,
        "posts/post_create.html",
        {"form": form, "submit_label": "Publish post"},
    )


@login_required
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

    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post, user=request.user)
        if form.is_valid():
            post = form.save(commit=False)
            post.save()
            form.save_images(post)
            messages.success(request, "Post updated.")
            return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm(instance=post, user=request.user)

    return render(
        request,
        "posts/post_create.html",
        {
            "form": form,
            "post": post,
            "existing_images": list(post.images.all()),
            "submit_label": "Save changes",
            "is_edit": True,
        },
    )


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


@login_required
@require_POST
def post_like(request, pk):
    post = get_object_or_404(visible_posts(request.user).select_related("project"), pk=pk)
    like, created = Like.objects.get_or_create(user=request.user, post=post)
    if created:
        messages.success(request, "You liked this design.")
    else:
        like.delete()
        messages.info(request, "Like removed.")
    return redirect("post_detail", pk=post.pk)


@login_required
@require_POST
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
