from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import PostForm
from .models import Like, Post, PostImage

POSTS_PER_PAGE = 12


def gallery(request):
    posts = (
        Post.objects.select_related("author", "author__profile")
        .prefetch_related("images")
        .annotate(like_total=Count("likes", distinct=True))
        .order_by("-created_at")
    )
    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "posts/gallery.html",
        {"page_obj": page_obj, "total_posts": paginator.count},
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
    return render(
        request,
        "posts/post_detail.html",
        {
            "post": post,
            "images": list(post.images.all()),
            "like_count": like_count,
            "liked": liked,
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
