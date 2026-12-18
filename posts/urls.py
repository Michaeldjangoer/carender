from django.urls import path

from . import views

urlpatterns = [
    path("", views.gallery, name="gallery"),
    path("post/new/", views.post_create, name="post_create"),
    path("post/<int:pk>/", views.post_detail, name="post_detail"),
    path("post/<int:pk>/like/", views.post_like, name="post_like"),
    path("post/<int:pk>/download/", views.post_download, name="post_download"),
]
