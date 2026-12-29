from drf_spectacular.utils import OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..api_serializers import APIErrorSerializer, BookmarkResponseSerializer
from ..models import Post, PostBookmark, PostLike
from .common import SESSION_OR_TOKEN_AUTH, api_error


@extend_schema(
    methods=["POST"],
    operation_id="like_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=None,
    responses={
        200: OpenApiResponse(
            response=OpenApiTypes.OBJECT,
            description="Current like state and total like count.",
        ),
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["DELETE"],
    operation_id="unlike_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=None,
    responses={
        200: OpenApiResponse(
            response=OpenApiTypes.OBJECT,
            description="Current like state and total like count.",
        ),
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@api_view(["POST", "DELETE"])
def post_like(request, pk, version=None):
    post = Post.objects.filter(pk=pk).first()
    if post is None:
        return api_error("Post not found.", 404)
    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    if post.author_id == request.user.pk:
        return api_error("You cannot like your own post.", 403)

    if request.method == "POST":
        PostLike.objects.get_or_create(post=post, user=request.user)
        liked = True
    else:
        post.likes.filter(user=request.user).delete()
        liked = False

    return Response(
        {
            "liked": liked,
            "like_count": post.likes.count(),
        }
    )


@extend_schema(
    methods=["POST"],
    operation_id="bookmark_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=None,
    responses={
        200: BookmarkResponseSerializer,
        401: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["DELETE"],
    operation_id="unbookmark_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=None,
    responses={
        200: BookmarkResponseSerializer,
        401: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@api_view(["POST", "DELETE"])
def post_bookmark(request, pk, version=None):
    post = Post.objects.filter(pk=pk).first()
    if post is None:
        return api_error("Post not found.", 404)
    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)

    if request.method == "POST":
        PostBookmark.objects.get_or_create(post=post, user=request.user)
        bookmarked = True
    else:
        PostBookmark.objects.filter(post=post, user=request.user).delete()
        bookmarked = False

    return Response(
        {
            "bookmarked": bookmarked,
            "bookmark_count": post.bookmarks.count(),
        }
    )
