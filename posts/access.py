"""Visibility helpers shared by gallery, profiles and project views."""

from django.db.models import Q


def visible_posts(user, queryset=None):
    """Return posts the visitor may see.

    Posts outside a project or inside a public project are visible to
    everyone. Items in a private project are only visible to that project's
    owner (and are excluded from galleries, search and other profiles).
    """
    from .models import Post

    qs = queryset if queryset is not None else Post.objects.all()
    public_filter = Q(project__isnull=True) | Q(project__visibility="public")
    if user is not None and user.is_authenticated:
        return qs.filter(public_filter | Q(project__owner=user))
    return qs.filter(public_filter)


def can_view_post(user, post):
    if not post.project_id:
        return True
    if not post.project.is_private:
        return True
    return bool(user is not None and user.is_authenticated and post.project.owner_id == user.id)


def visible_projects(user, queryset=None):
    from projects.models import Project

    qs = queryset if queryset is not None else Project.objects.all()
    if user is not None and user.is_authenticated:
        return qs.filter(Q(visibility=Project.Visibility.PUBLIC) | Q(owner=user))
    return qs.filter(visibility=Project.Visibility.PUBLIC)


def can_view_project(user, project):
    if not project.is_private:
        return True
    return bool(user is not None and user.is_authenticated and project.owner_id == user.id)
