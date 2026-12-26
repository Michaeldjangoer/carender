from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("gallery/", views.gallery, name="gallery"),
    path("articles/", views.article_list, name="article_list"),
    path("videos/", views.video_list, name="video_list"),
    path("files/", views.file_list, name="file_list"),
    path("gallery-3d/", views.gallery_3d, name="gallery_3d"),
    path("post/new/", views.post_create, name="post_create"),
    path("post/<int:pk>/", views.post_detail, name="post_detail"),
    path("post/<int:pk>/cover/", views.post_cover, name="post_cover"),
    path("post/<int:pk>/edit/", views.post_edit, name="post_edit"),
    path("post/<int:pk>/delete/", views.post_delete, name="post_delete"),
    path("post/<int:pk>/like/", views.post_like, name="post_like"),
    path("post/<int:pk>/comment/", views.comment_create, name="comment_create"),
    path("post/<int:pk>/download/", views.post_download, name="post_download"),
    path("post/<int:pk>/model/", views.post_model, name="post_model"),
    path("comment/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
]
