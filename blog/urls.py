from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import api
from . import views

app_name = "blog"

api_v1_patterns = [
    path(
        "api/<str:version>/auth/token/",
        api.ThrottledObtainAuthToken.as_view(),
        name="api_token",
    ),
    path(
        "api/<str:version>/auth/logout/",
        api.token_logout,
        name="api_logout",
    ),
    path(
        "api/<str:version>/bookmarks/",
        api.bookmarked_posts,
        name="api_v1_bookmarks",
    ),
    path("api/<str:version>/posts/", api.post_list, name="api_v1_posts"),
    path("api/<str:version>/posts/<int:pk>/", api.post_detail, name="api_v1_post"),
    path(
        "api/<str:version>/posts/<int:pk>/comments/",
        api.post_comments,
        name="api_v1_post_comments",
    ),
    path(
        "api/<str:version>/comments/<int:pk>/",
        api.comment_detail,
        name="api_v1_comment",
    ),
    path(
        "api/<str:version>/posts/<int:pk>/like/",
        api.post_like,
        name="api_v1_post_like",
    ),
    path(
        "api/<str:version>/posts/<int:pk>/bookmark/",
        api.post_bookmark,
        name="api_v1_post_bookmark",
    ),
]

urlpatterns = [
    path(
        "api/schema/",
        SpectacularAPIView.as_view(api_version="v1", patterns=api_v1_patterns),
        name="api_schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="blog:api_schema"),
        name="api_docs",
    ),
    *api_v1_patterns,
    # Keep the original paths available while clients migrate to /api/v1/.
    path("api/posts/", api.legacy_endpoint(api.post_list), name="api_posts"),
    path(
        "api/posts/<int:pk>/",
        api.legacy_endpoint(api.post_detail),
        name="api_post",
    ),
    path(
        "api/posts/<int:pk>/comments/",
        api.legacy_endpoint(api.post_comments),
        name="api_post_comments",
    ),
    path(
        "api/comments/<int:pk>/",
        api.legacy_endpoint(api.comment_detail),
        name="api_comment",
    ),
    path(
        "api/posts/<int:pk>/like/",
        api.legacy_endpoint(api.post_like),
        name="api_post_like",
    ),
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
    path("posts/<int:pk>/comments/<int:comment_id>/reply/", views.post_reply, name="reply"),
    path("posts/<int:pk>/bookmark/", views.post_bookmark_toggle, name="bookmark"),
    path("posts/<int:pk>/report/", views.post_report, name="report"),
    path("comments/<int:pk>/edit/", views.comment_update, name="comment_update"),
    path("comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
    path("drafts/", views.drafts, name="drafts"),
    path("reading-list/", views.reading_list, name="reading_list"),
    path("notifications/", views.notifications, name="notifications"),
    path("feed/", views.following_feed, name="following_feed"),
    path("authors/<str:username>/", views.profile, name="profile"),
    path("authors/<str:username>/follow/", views.follow_author, name="follow"),
    path("categories/<slug:slug>/", views.category, name="category"),
    path("tags/<slug:slug>/", views.tag, name="tag"),
]
