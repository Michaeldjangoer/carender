from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.core.paginator import Paginator
from django.db.models import Count, Max, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from cdsm.ratelimit import rate_limit
from posts.access import can_view_project, visible_posts, visible_projects
from posts.forms import PostForm
from posts.models import Post
from posts.utils import UPLOAD_TOO_LARGE_MESSAGE, delete_post_files

from .forms import ProjectForm
from .models import Project

PROJECTS_PER_PAGE = 12


def project_list(request):
    projects = (
        visible_projects(request.user)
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
    paginator = Paginator(projects, PROJECTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "projects/project_list.html",
        {"page_obj": page_obj, "total_projects": paginator.count},
    )


def project_detail(request, slug):
    project = get_object_or_404(
        Project.objects.select_related("owner", "owner__profile"),
        slug=slug,
    )
    if not can_view_project(request.user, project):
        raise Http404("Project not found.")

    items = list(
        visible_posts(request.user, project.items.all())
        .select_related("author", "author__profile")
        .prefetch_related("images")
        .annotate(
            like_total=Count("likes", distinct=True),
            comment_total=Count("comments", distinct=True),
        )
        .order_by("order_in_project", "created_at", "id")
    )
    is_owner = request.user.is_authenticated and request.user == project.owner
    return render(
        request,
        "projects/project_detail.html",
        {"project": project, "items": items, "is_owner": is_owner},
    )


@login_required
def project_create(request):
    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.owner = request.user
            project.save()
            messages.success(request, "Project created. Add your first item to it.")
            return redirect(project.get_absolute_url())
    else:
        form = ProjectForm()
    return render(
        request,
        "projects/project_form.html",
        {"form": form, "submit_label": "Create project"},
    )


@login_required
@rate_limit("upload")
def project_add_item(request, slug):
    project = get_object_or_404(Project, slug=slug)
    if project.owner_id != request.user.id:
        raise PermissionDenied("You can only add items to your own projects.")

    upload_error = ""
    if request.method == "POST":
        try:
            form = PostForm(
                request.POST,
                request.FILES,
                user=request.user,
                locked_project=project,
            )
        except RequestDataTooBig:
            form = PostForm(user=request.user, locked_project=project)
            upload_error = UPLOAD_TOO_LARGE_MESSAGE
        else:
            if form.is_valid():
                post = form.save(commit=False)
                post.author = request.user
                post.project = project
                highest = project.items.aggregate(Max("order_in_project"))["order_in_project__max"]
                post.order_in_project = 0 if highest is None else highest + 1
                post.save()
                form.save_images(post)
                if post.is_draft:
                    message = (
                        "Draft item saved to the project. Only you can see it until you publish."
                    )
                else:
                    message = "Item added to the project."
                if (
                    not post.project_file
                    and not post.external_url
                    and (
                        post.kind == Post.Kind.FILE
                        or post.kind in Post.VISUAL_KINDS
                    )
                ):
                    message += " You can add a project file later by editing this post."
                messages.success(request, message)
                return redirect(project.get_absolute_url())
    else:
        form = PostForm(user=request.user, locked_project=project)

    context = {
        "form": form,
        "project": project,
        "submit_label": "Add to project",
        "debug": settings.DEBUG,
    }
    if upload_error:
        context["upload_error"] = upload_error
    response = render(request, "posts/post_create.html", context)
    if upload_error:
        response.status_code = 413
    return response


@login_required
def project_edit(request, slug):
    project = get_object_or_404(Project, slug=slug)
    if project.owner_id != request.user.id:
        raise PermissionDenied("You can only edit your own projects.")

    if request.method == "POST":
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request, "Project updated.")
            return redirect(project.get_absolute_url())
    else:
        form = ProjectForm(instance=project)
    return render(
        request,
        "projects/project_form.html",
        {"form": form, "project": project, "submit_label": "Save changes"},
    )


@login_required
def project_delete(request, slug):
    project = get_object_or_404(Project, slug=slug)
    if project.owner_id != request.user.id:
        raise PermissionDenied("You can only delete your own projects.")

    items = list(project.items.all())
    if request.method == "POST":
        for item in items:
            delete_post_files(item)
            item.delete()
        title = project.title
        project.delete()
        messages.info(request, f'Project "{title}" was deleted.')
        return redirect("project_list")

    return render(
        request,
        "projects/project_confirm_delete.html",
        {"project": project, "items": items},
    )
