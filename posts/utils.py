"""Small helpers for safely deleting post-related uploads."""

UPLOAD_TOO_LARGE_MESSAGE = (
    "This upload is too large for the server to accept in one request. "
    "Please upload the images and the project file separately (for example, "
    "publish the images first and add the project file with Edit post), or "
    "choose smaller files."
)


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
