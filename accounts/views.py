from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, LogoutView
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from posts.models import Post

from .forms import RegisterForm, StyledLoginForm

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
    profile_user = get_object_or_404(User, username=username)
    posts = (
        Post.objects.filter(author=profile_user)
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("-created_at")
    )

    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": profile_user,
            "page_obj": page_obj,
        },
    )
