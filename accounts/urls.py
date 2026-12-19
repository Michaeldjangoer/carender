from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.CDSMLoginView.as_view(), name="login"),
    path("logout/", views.CDSMLogoutView.as_view(), name="logout"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/follow/", views.toggle_follow, name="toggle_follow"),
]
