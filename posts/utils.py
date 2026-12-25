"""Small helpers for safely deleting post-related uploads."""


def delete_post_files(post):
    """Remove every uploaded file belonging to a post from storage.

    Call this before deleting the Post row: Django does not delete files from
    storage automatically when a model row is removed.
    """
    for image in list(post.images.all()):
        if image.image:
            image.image.delete(save=False)
        if image.thumbnail:
            image.thumbnail.delete(save=False)
    if post.project_file:
        post.project_file.delete(save=False)
