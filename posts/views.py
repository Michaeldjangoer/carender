from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import CommentForm, PostForm
from .models import Comment, Like, Post, PostImage

POSTS_PER_PAGE = 12


def gallery(request):
    # "latest" for everyone; "following" is a personal feed for logged-in users.
    current_feed = request.GET.get("feed", "latest")
    if current_feed != "following" or not request.user.is_authenticated:
        current_feed = "latest"

    posts = (
        Post.objects.select_related("author", "author__profile")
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

    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "posts/gallery.html",
        {
            "page_obj": page_obj,
            "total_posts": paginator.count,
            "current_feed": current_feed,
        },
    )


def post_detail(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author", "author__profile").prefetch_related("images"),
        pk=pk,
    )
    like_count = post.likes.count()
    liked = (
        request.user.is_authenticated
        and Like.objects.filter(user=request.user, post=post).exists()
    )
    comments = list(post.comments.select_related("author", "author__profile"))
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
        },
    )


@login_required
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            for index, image in enumerate(form.cleaned_data["images"]):
                PostImage.objects.create(post=post, image=image, order=index)
            messages.success(request, "Your design is live in the gallery!")
            return redirect("post_detail", pk=post.pk)
    else:
        form = PostForm()

    return render(request, "posts/post_create.html", {"form": form})


@login_required
@require_POST
def post_like(request, pk):
    post = get_object_or_404(Post, pk=pk)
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
    post = get_object_or_404(Post, pk=pk)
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
    comment = get_object_or_404(Comment.objects.select_related("post"), pk=pk)
    # Comment authors and the post's author can remove a comment.
    if request.user not in (comment.author, comment.post.author):
        raise PermissionDenied("You can only delete your own comments.")
    post_pk = comment.post_id
    comment.delete()
    messages.info(request, "Comment deleted.")
    return redirect(f"{reverse('post_detail', args=[post_pk])}#comments")


def post_download(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if not post.project_file:
        raise Http404("This post has no project file.")

    filename = post.project_file_name
    response = FileResponse(
        post.project_file.open("rb"),
        as_attachment=True,
        filename=filename,
    )
    return response
