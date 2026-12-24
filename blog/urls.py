from django.urls import path

from . import api
from . import views

app_name = "blog"

urlpatterns = [
    path("api/posts/", api.post_list, name="api_posts"),
    path("api/posts/<int:pk>/", api.post_detail, name="api_post"),
    path("", views.home, name="home"),
    path("signup/", views.signup, name="signup"),
    path("password-reset/", views.password_reset, name="password_reset"),
    path(
        "password-reset/verify/",
        views.password_reset_verify,
        name="password_reset_verify",
    ),
    path("posts/new/", views.post_create, name="create"),
    path("posts/<int:pk>/", views.post_detail, name="detail"),
    path("posts/<int:pk>/edit/", views.post_update, name="update"),
    path("posts/<int:pk>/delete/", views.post_delete, name="delete"),
    path("posts/<int:pk>/like/", views.post_like, name="like"),
    path("posts/<int:pk>/comments/", views.post_comment, name="comment"),
]
