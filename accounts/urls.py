from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.CDSMLoginView.as_view(), name="login"),
    path("logout/", views.CDSMLogoutView.as_view(), name="logout"),
    path(
        "password-reset/",
        views.CDSMPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        views.CDSMPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        views.CDSMPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        views.CDSMPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("u/<str:username>/edit/", views.profile_edit, name="profile_edit"),
    path("u/<str:username>/follow/", views.toggle_follow, name="toggle_follow"),
    path("u/<str:username>/projects/", views.profile_projects, name="profile_projects"),
    path("u/<str:username>/articles/", views.profile_articles, name="profile_articles"),
    path("u/<str:username>/videos/", views.profile_videos, name="profile_videos"),
    path("u/<str:username>/files/", views.profile_files, name="profile_files"),
    path("u/<str:username>/resume/", views.profile_resume, name="profile_resume"),
    path("u/<str:username>/drafts/", views.profile_drafts, name="profile_drafts"),
    path("u/<str:username>/", views.profile, name="profile"),
]
