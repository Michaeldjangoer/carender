from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from cdsm.ratelimit import (
    check_rate_limit,
    rate_limit,
    rate_limit_response,
)
from posts.access import visible_posts, visible_projects
from posts.models import Post
from projects.models import Project

from .forms import (
    ProfileForm,
    RegisterForm,
    StyledLoginForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from .models import Follow

POSTS_PER_PAGE = 12

VISUAL_KINDS = ("render3d", "render2d", "sketch")
ARTICLE_KINDS = ("article", "readme")
FILE_KINDS = ("file",)
VIDEO_KINDS = ("video",)


@rate_limit("register")
def register(request):
    if request.user.is_authenticated:
        return redirect("gallery")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome to Carender, {user.profile.name}!")
            return redirect("gallery")
    else:
        form = RegisterForm()

    return render(request, "accounts/register.html", {"form": form})


class CDSMLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = StyledLoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        allowed, retry_after = check_rate_limit(request, "login")
        if not allowed:
            return rate_limit_response(request, retry_after)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        messages.success(self.request, "Welcome back!")
        return super().form_valid(form)


class CDSMLogoutView(LogoutView):
    next_page = "gallery"


# ---------------------------------------------------------------------------
# Password reset (built-in Django views with Carender templates)
# ---------------------------------------------------------------------------


class CDSMPasswordResetView(PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.html"
    subject_template_name = "registration/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("password_reset_done")

    def post(self, request, *args, **kwargs):
        allowed, retry_after = check_rate_limit(request, "password_reset")
        if not allowed:
            return rate_limit_response(request, retry_after)
        return super().post(request, *args, **kwargs)


class CDSMPasswordResetDoneView(PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class CDSMPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("password_reset_complete")


class CDSMPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


# ---------------------------------------------------------------------------
# Profile sections/tabs
# ---------------------------------------------------------------------------


def _get_profile_user(username):
    return get_object_or_404(
        User.objects.select_related("profile"), username=username
    )


def _profile_context(request, profile_user, section):
    """Shared header/tabs context for every profile section."""
    is_self = request.user.is_authenticated and request.user == profile_user
    is_following = (
        request.user.is_authenticated
        and not is_self
        and Follow.objects.filter(
            follower=request.user, following=profile_user
        ).exists()
    )

    visible_qs = visible_posts(request.user, Post.objects.filter(author=profile_user))
    # Clear default ordering so the GROUP BY only groups by kind.
    kind_counts = {
        row["kind"]: row["total"]
        for row in visible_qs.order_by()
        .values("kind")
        .annotate(total=Count("id"))
    }
    projects_count = visible_projects(
        request.user, Project.objects.filter(owner=profile_user)
    ).count()
    profile = profile_user.profile

    return {
        "profile_user": profile_user,
        "section": section,
        "is_self": is_self,
        "is_following": is_following,
        "followers_count": profile_user.followers.count(),
        "following_count": profile_user.following.count(),
        "design_count": sum(kind_counts.get(kind, 0) for kind in VISUAL_KINDS),
        "projects_count": projects_count,
        "articles_count": sum(kind_counts.get(kind, 0) for kind in ARTICLE_KINDS),
        "videos_count": kind_counts.get("video", 0),
        "files_count": kind_counts.get("file", 0),
        "drafts_count": (
            Post.objects.filter(author=profile_user, is_draft=True).count()
            if is_self
            else 0
        ),
        "has_resume": bool(profile.resume.strip() or profile.resume_file),
        "completeness": profile.completeness,
    }


def _profile_posts_queryset(request, profile_user, kinds):
    return (
        visible_posts(
            request.user,
            Post.objects.filter(author=profile_user, kind__in=kinds),
        )
        .select_related("project")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("-created_at")
    )


def _render_post_section(request, username, section, kinds, template):
    profile_user = _get_profile_user(username)
    context = _profile_context(request, profile_user, section)
    posts = _profile_posts_queryset(request, profile_user, kinds)
    paginator = Paginator(posts, POSTS_PER_PAGE)
    context["page_obj"] = paginator.get_page(request.GET.get("page"))
    context["total_posts"] = paginator.count
    return render(request, template, context)


def _profile_projects_queryset(request, profile_user):
    return (
        visible_projects(request.user, Project.objects.filter(owner=profile_user))
        .select_related("owner", "owner__profile")
        .prefetch_related(
            Prefetch(
                "items",
                queryset=visible_posts(request.user, Post.objects.all())
                .order_by("order_in_project", "created_at", "id")
                .prefetch_related("images"),
            )
        )
        .order_by("-created_at")
    )


def profile(request, username):
    """Overview tab: projects plus the designer's visual work."""
    profile_user = _get_profile_user(username)
    context = _profile_context(request, profile_user, "overview")
    posts = _profile_posts_queryset(request, profile_user, VISUAL_KINDS)
    paginator = Paginator(posts, POSTS_PER_PAGE)
    context["page_obj"] = paginator.get_page(request.GET.get("page"))
    context["total_posts"] = paginator.count
    context["featured_projects"] = _profile_projects_queryset(
        request, profile_user
    )[:3]
    return render(request, "accounts/profile.html", context)


def profile_projects(request, username):
    profile_user = _get_profile_user(username)
    context = _profile_context(request, profile_user, "projects")
    projects = _profile_projects_queryset(request, profile_user)
    paginator = Paginator(projects, POSTS_PER_PAGE)
    context["page_obj"] = paginator.get_page(request.GET.get("page"))
    context["total_projects"] = paginator.count
    return render(request, "accounts/profile_projects.html", context)


def profile_files(request, username):
    return _render_post_section(
        request,
        username,
        "files",
        FILE_KINDS,
        "accounts/profile_files.html",
    )


def profile_articles(request, username):
    return _render_post_section(
        request,
        username,
        "articles",
        ARTICLE_KINDS,
        "accounts/profile_articles.html",
    )


def profile_videos(request, username):
    return _render_post_section(
        request,
        username,
        "videos",
        VIDEO_KINDS,
        "accounts/profile_videos.html",
    )


def profile_resume(request, username):
    profile_user = _get_profile_user(username)
    context = _profile_context(request, profile_user, "resume")
    return render(request, "accounts/profile_resume.html", context)


@login_required
def profile_drafts(request, username):
    """Private list of the signed-in user's own drafts."""
    if request.user.username != username:
        raise Http404("Drafts are private.")
    profile_user = request.user
    context = _profile_context(request, profile_user, "drafts")
    drafts = (
        Post.objects.filter(author=profile_user, is_draft=True)
        .select_related("author", "author__profile", "project")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("-created_at", "-id")
    )
    paginator = Paginator(drafts, POSTS_PER_PAGE)
    context["page_obj"] = paginator.get_page(request.GET.get("page"))
    context["total_drafts"] = paginator.count
    return render(request, "accounts/profile_drafts.html", context)


@login_required
@rate_limit("upload")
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
        {
            "form": form,
            "profile_user": request.user,
            "completeness": profile.completeness,
        },
    )


@login_required
@require_POST
@rate_limit("follow")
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
