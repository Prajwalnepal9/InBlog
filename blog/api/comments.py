from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..api_serializers import (
    APIErrorSerializer,
    CommentInputSerializer,
    CommentResponseSerializer,
)
from ..models import Post, PostComment
from .common import (
    SESSION_OR_TOKEN_AUTH,
    api_error,
    parse_json_body,
    validation_error,
)


@extend_schema(
    methods=["GET"],
    operation_id="list_api_post_comments",
    auth=SESSION_OR_TOKEN_AUTH,
    responses={
        200: CommentResponseSerializer(many=True),
        401: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["POST"],
    operation_id="create_api_post_comment",
    auth=SESSION_OR_TOKEN_AUTH,
    request=CommentInputSerializer,
    responses={
        201: CommentResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@api_view(["GET", "POST"])
def post_comments(request, pk, version=None):
    if request.method == "GET" and not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    post = Post.objects.filter(pk=pk).first()
    if post is None:
        return api_error("Post not found.", 404)

    if request.method == "GET":
        comments = post.comments.select_related("author")
        return Response(CommentResponseSerializer(comments, many=True).data)

    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)

    payload, error = parse_json_body(request, {"body", "parent_id"})
    if error:
        return error

    serializer = CommentInputSerializer(data=payload)
    if not serializer.is_valid():
        return validation_error(serializer.errors)

    parent = None
    if serializer.validated_data.get("parent_id") is not None:
        parent = post.comments.filter(
            pk=serializer.validated_data["parent_id"],
            parent__isnull=True,
        ).first()
        if parent is None:
            return api_error("Parent comment not found.", 404)
    comment = PostComment.objects.create(
        post=post,
        author=request.user,
        body=serializer.validated_data["body"],
        parent=parent,
    )
    return Response(CommentResponseSerializer(comment).data, status=201)


@extend_schema(
    methods=["GET"],
    operation_id="retrieve_api_comment",
    auth=SESSION_OR_TOKEN_AUTH,
    responses={
        200: CommentResponseSerializer,
        401: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["PUT"],
    operation_id="replace_api_comment",
    auth=SESSION_OR_TOKEN_AUTH,
    request=CommentInputSerializer,
    responses={
        200: CommentResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["PATCH"],
    operation_id="update_api_comment",
    auth=SESSION_OR_TOKEN_AUTH,
    request=CommentInputSerializer,
    responses={
        200: CommentResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["DELETE"],
    operation_id="delete_api_comment",
    auth=SESSION_OR_TOKEN_AUTH,
    responses={204: OpenApiResponse(description="Comment deleted.")},
)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def comment_detail(request, pk, version=None):
    if request.method == "GET" and not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    comment = PostComment.objects.select_related("author").filter(pk=pk).first()
    if comment is None:
        return api_error("Comment not found.", 404)
    if request.method == "GET":
        return Response(CommentResponseSerializer(comment).data)
    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    if comment.author_id != request.user.pk:
        return api_error("You do not own this comment.", 403)

    if request.method == "DELETE":
        comment.delete()
        return Response(status=204)

    payload, error = parse_json_body(request, {"body"})
    if error:
        return error
    if request.method == "PATCH":
        payload = {"body": comment.body, **payload}

    serializer = CommentInputSerializer(data=payload)
    if not serializer.is_valid():
        return validation_error(serializer.errors)

    comment.body = serializer.validated_data["body"]
    comment.save(update_fields=["body"])
    return Response(CommentResponseSerializer(comment).data)
