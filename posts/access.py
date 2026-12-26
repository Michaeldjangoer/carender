"""Visibility helpers shared by gallery, profiles and project views."""

from django.db.models import Q


def visible_posts(user, queryset=None):
    """Return posts the visitor may see.

    Published, not-hidden posts outside a project or inside a public project
    are visible to everyone. Drafts and hidden posts are visible only to their
    author. Items in a private project are visible to that project's owner
    (and are excluded from galleries, search and other profiles for everyone
    else).
    """
    from .models import Post

    qs = queryset if queryset is not None else Post.objects.all()
    public_filter = Q(is_draft=False, is_hidden=False) & (
        Q(project__isnull=True) | Q(project__visibility="public")
    )
    if user is not None and user.is_authenticated:
        return qs.filter(
            public_filter
            | Q(author=user)
            | Q(is_draft=False, is_hidden=False, project__owner=user)
        )
    return qs.filter(public_filter)


def can_view_post(user, post):
    is_authenticated = bool(user is not None and user.is_authenticated)
    is_author = is_authenticated and post.author_id == user.id
    if post.is_hidden:
        return is_author
    if post.is_draft:
        return is_author
    if not post.project_id:
        return True
    if not post.project.is_private:
        return True
    return bool(is_authenticated and post.project.owner_id == user.id)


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
