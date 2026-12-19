from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from posts.access import visible_posts
from posts.models import Post

from .forms import ProfileForm, RegisterForm, StyledLoginForm
from .models import Follow

POSTS_PER_PAGE = 12


def register(request):
    if request.user.is_authenticated:
        return redirect("gallery")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome to CDSM, {user.profile.name}!")
            return redirect("gallery")
    else:
        form = RegisterForm()

    return render(request, "accounts/register.html", {"form": form})


class CDSMLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledLoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, "Welcome back!")
        return super().form_valid(form)


class CDSMLogoutView(LogoutView):
    next_page = "gallery"


def profile(request, username):
    profile_user = get_object_or_404(
        User.objects.select_related("profile"), username=username
    )
    posts = (
        visible_posts(request.user, Post.objects.filter(author=profile_user))
        .select_related("project")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("-created_at")
    )

    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))

    is_self = request.user.is_authenticated and request.user == profile_user
    is_following = (
        request.user.is_authenticated
        and not is_self
        and Follow.objects.filter(follower=request.user, following=profile_user).exists()
    )

    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": profile_user,
            "page_obj": page_obj,
            "is_self": is_self,
            "is_following": is_following,
            "followers_count": profile_user.followers.count(),
            "following_count": profile_user.following.count(),
        },
    )


@login_required
def profile_edit(request, username):
    if request.user.username != username:
        raise PermissionDenied("You can only edit your own profile.")

    profile = request.user.profile
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile was updated.")
            return redirect("profile", username=request.user.username)
    else:
        form = ProfileForm(instance=profile)

    return render(
        request,
        "accounts/profile_edit.html",
        {"form": form, "profile_user": request.user},
    )


@login_required
@require_POST
def toggle_follow(request, username):
    target = get_object_or_404(User.objects.select_related("profile"), username=username)
    if target == request.user:
        messages.error(request, "You cannot follow yourself.")
        return redirect("profile", username=target.username)

    follow, created = Follow.objects.get_or_create(follower=request.user, following=target)
    if created:
        messages.success(request, f"You are now following {target.profile.name}.")
    else:
        follow.delete()
        messages.info(request, f"You unfollowed {target.profile.name}.")
    return redirect("profile", username=target.username)
