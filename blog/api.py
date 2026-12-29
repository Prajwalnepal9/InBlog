import json

from django.core.paginator import EmptyPage, Paginator
from django.db.models import BooleanField, Count, Exists, OuterRef, Q, Value
from django.utils.text import slugify
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_view,
)
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import exception_handler

from .api_serializers import (
    APIErrorSerializer,
    AuthTokenResponseSerializer,
    BookmarkResponseSerializer,
    CommentInputSerializer,
    CommentResponseSerializer,
    PostInputSerializer,
    PostPageResponseSerializer,
    PostResponseSerializer,
)
from .models import Category, Post, PostBookmark, PostComment, PostLike, Tag

MAX_PAGE_SIZE = 100
SESSION_OR_TOKEN_AUTH = [{"tokenAuth": []}, {"cookieAuth": []}]


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(response.data, dict) and "detail" in response.data:
        response.data = {"error": str(response.data["detail"])}
    else:
        response.data = {
            "error": "Validation failed.",
            "errors": response.data,
        }
    return response


def api_error(message, status):
    return Response({"error": message}, status=status)


def validation_error(errors):
    return Response(
        {
            "error": "Validation failed.",
            "errors": errors,
        },
        status=400,
    )


def legacy_endpoint(view):
    legacy_view = type(f"Legacy{view.cls.__name__}", (view.cls,), {})
    legacy_view = extend_schema(exclude=True)(legacy_view)
    return legacy_view.as_view(**view.initkwargs)


def posts_for_api(user):
    posts = Post.objects.select_related("author").annotate(
        like_count=Count("likes", distinct=True),
        comment_count=Count("comments", distinct=True),
        bookmark_count=Count("bookmarks", distinct=True),
    )
    if user.is_authenticated:
        posts = posts.annotate(
            is_liked=Exists(
                PostLike.objects.filter(post_id=OuterRef("pk"), user_id=user.pk)
            ),
            is_bookmarked=Exists(
                PostBookmark.objects.filter(post_id=OuterRef("pk"), user_id=user.pk)
            ),
        )
    else:
        posts = posts.annotate(
            is_liked=Value(False, output_field=BooleanField()),
            is_bookmarked=Value(False, output_field=BooleanField()),
        )
    return posts


def parse_json_body(request, allowed_fields):
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, api_error("Request body must be valid JSON.", 400)

    if not isinstance(payload, dict):
        return None, api_error("JSON body must be an object.", 400)

    unknown_fields = set(payload) - allowed_fields
    if unknown_fields:
        return None, Response(
            {"error": "Unknown fields.", "fields": sorted(unknown_fields)},
            status=400,
        )

    return payload, None


def parse_pagination(request):
    if "page" not in request.query_params and "page_size" not in request.query_params:
        return None, None

    try:
        page_number = int(request.query_params.get("page", "1"))
        page_size = int(request.query_params.get("page_size", "20"))
    except ValueError:
        return None, api_error("Page and page_size must be integers.", 400)

    if page_number < 1:
        return None, api_error("Page must be greater than zero.", 400)
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        return None, api_error(
            f"Page size must be between 1 and {MAX_PAGE_SIZE}.",
            400,
        )

    return (page_number, page_size), None


def page_url(request, number, page_size):
    query_params = request.query_params.copy()
    query_params["page"] = number
    query_params["page_size"] = page_size
    return request.build_absolute_uri(
        f"{request.path}?{query_params.urlencode()}"
    )


def post_collection_response(request, posts, pagination):
    if pagination is None:
        return Response(PostResponseSerializer(posts, many=True).data)

    page_number, page_size = pagination
    paginator = Paginator(posts, page_size)
    try:
        page = paginator.page(page_number)
    except EmptyPage:
        return api_error("Page does not exist.", 404)

    return Response(
        {
            "count": paginator.count,
            "next": (
                page_url(request, page.next_page_number(), page_size)
                if page.has_next()
                else None
            ),
            "previous": (
                page_url(request, page.previous_page_number(), page_size)
                if page.has_previous()
                else None
            ),
            "page": page.number,
            "page_size": page_size,
            "results": PostResponseSerializer(page.object_list, many=True).data,
        }
    )


@extend_schema(
    methods=["GET"],
    operation_id="list_api_posts",
    parameters=[
        OpenApiParameter("q", OpenApiTypes.STR, description="Search posts."),
        OpenApiParameter("author", OpenApiTypes.STR, description="Filter by username."),
        OpenApiParameter(
            "sort",
            OpenApiTypes.STR,
            enum=["newest", "oldest", "most_liked"],
            description="Post ordering (default: newest).",
        ),
        OpenApiParameter("page", OpenApiTypes.INT, description="Page number."),
        OpenApiParameter(
            "page_size",
            OpenApiTypes.INT,
            description=f"Results per page (1-{MAX_PAGE_SIZE}).",
        ),
    ],
    responses={
        200: PolymorphicProxySerializer(
            component_name="PostCollection",
            serializers=[
                PostResponseSerializer(many=True),
                PostPageResponseSerializer,
            ],
            resource_type_field_name=None,
            many=False,
        ),
        400: APIErrorSerializer,
        401: APIErrorSerializer,
    },
    auth=SESSION_OR_TOKEN_AUTH,
)
@extend_schema(
    methods=["POST"],
    operation_id="create_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=PostInputSerializer,
    responses={
        201: PostResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
    },
)
@api_view(["GET", "POST"])
def post_list(request, version=None):
    if request.method == "GET":
        if not request.user.is_authenticated:
            return api_error("Authentication required.", 401)
        posts = posts_for_api(request.user)
        posts = posts.filter(status=Post.Status.PUBLISHED)
        query = request.query_params.get("q", "").strip()
        if query:
            posts = posts.filter(
                Q(title__icontains=query)
                | Q(excerpt__icontains=query)
                | Q(body__icontains=query)
                | Q(author__username__icontains=query)
            )

        author = request.query_params.get("author", "").strip()
        if author:
            posts = posts.filter(author__username__iexact=author)

        sort = request.query_params.get("sort", "newest")
        sort_options = {
            "newest": ("-created_at", "-pk"),
            "oldest": ("created_at", "pk"),
            "most_liked": ("-like_count", "-created_at", "-pk"),
        }
        if sort not in sort_options:
            return api_error(
                "Sort must be one of: newest, oldest, most_liked.",
                400,
            )
        posts = posts.order_by(*sort_options[sort])

        pagination, error = parse_pagination(request)
        if error:
            return error
        return post_collection_response(request, posts, pagination)

    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)

    payload, error = parse_json_body(
        request,
        {"title", "excerpt", "body", "status", "category", "country", "tags", "meta_description", "canonical_url"},
    )
    if error:
        return error

    serializer = PostInputSerializer(data=payload)
    if not serializer.is_valid():
        return validation_error(serializer.errors)

    values = serializer.validated_data
    post = Post.objects.create(
        author=request.user,
        title=values["title"],
        excerpt=values.get("excerpt", ""),
        body=values["body"],
        country=values.get("country", ""),
        status=values.get("status", Post.Status.PUBLISHED),
        meta_description=values.get("meta_description", ""),
        canonical_url=values.get("canonical_url", ""),
    )
    category_name = values.get("category", "").strip()
    if category_name:
        category, _ = Category.objects.get_or_create(
            slug=slugify(category_name),
            defaults={"name": category_name},
        )
        post.category = category
        post.save(update_fields=["category"])
    tags = []
    for name in values.get("tags", [])[:10]:
        name = name.strip()
        if name:
            tag, _ = Tag.objects.get_or_create(
                slug=slugify(name),
                defaults={"name": name},
            )
            tags.append(tag)
    post.tags.set(tags)
    post = posts_for_api(request.user).get(pk=post.pk)
    return Response(PostResponseSerializer(post).data, status=201)


@extend_schema(
    operation_id="list_bookmarked_posts",
    auth=SESSION_OR_TOKEN_AUTH,
    parameters=[
        OpenApiParameter("page", OpenApiTypes.INT, description="Page number."),
        OpenApiParameter(
            "page_size",
            OpenApiTypes.INT,
            description=f"Results per page (1-{MAX_PAGE_SIZE}).",
        ),
    ],
    responses={
        200: PolymorphicProxySerializer(
            component_name="BookmarkedPostCollection",
            serializers=[
                PostResponseSerializer(many=True),
                PostPageResponseSerializer,
            ],
            resource_type_field_name=None,
            many=False,
        ),
        401: APIErrorSerializer,
    },
)
@api_view(["GET"])
def bookmarked_posts(request, version=None):
    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)

    posts = posts_for_api(request.user).filter(
        bookmarks__user=request.user
    ).order_by("-bookmarks__created_at", "-bookmarks__pk")
    pagination, error = parse_pagination(request)
    if error:
        return error
    return post_collection_response(request, posts, pagination)


@extend_schema(
    methods=["GET"],
    operation_id="retrieve_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    responses={200: PostResponseSerializer, 401: APIErrorSerializer, 404: APIErrorSerializer},
)
@extend_schema(
    methods=["PUT"],
    operation_id="replace_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=PostInputSerializer,
    responses={
        200: PostResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["PATCH"],
    operation_id="update_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    request=PostInputSerializer,
    responses={
        200: PostResponseSerializer,
        400: APIErrorSerializer,
        401: APIErrorSerializer,
        403: APIErrorSerializer,
        404: APIErrorSerializer,
    },
)
@extend_schema(
    methods=["DELETE"],
    operation_id="delete_api_post",
    auth=SESSION_OR_TOKEN_AUTH,
    responses={204: OpenApiResponse(description="Post deleted.")},
)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def post_detail(request, pk, version=None):
    if request.method == "GET" and not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    post = posts_for_api(request.user).filter(pk=pk).first()
    if post is None:
        return api_error("Post not found.", 404)
    if (
        post.status == Post.Status.DRAFT
        and (not request.user.is_authenticated or post.author_id != request.user.pk)
        and request.method == "GET"
    ):
        return api_error("Post not found.", 404)

    if request.method == "GET":
        return Response(PostResponseSerializer(post).data)

    if not request.user.is_authenticated:
        return api_error("Authentication required.", 401)
    if post.author_id != request.user.pk:
        return api_error("You do not own this post.", 403)
    if request.method == "DELETE":
        post.delete()
        return Response(status=204)

    payload, error = parse_json_body(
        request,
        {"title", "excerpt", "body", "status", "category", "country", "tags", "meta_description", "canonical_url"},
    )
    if error:
        return error
    if request.method == "PATCH":
        payload = {
            "title": post.title,
            "excerpt": post.excerpt,
            "body": post.body,
            "status": post.status,
            "country": str(post.country),
            **payload,
        }
    elif "excerpt" not in payload:
        payload["excerpt"] = ""

    serializer = PostInputSerializer(data=payload)
    if not serializer.is_valid():
        return validation_error(serializer.errors)

    for field, value in serializer.validated_data.items():
        if field not in {"category", "tags"}:
            setattr(post, field, value)
    post.save()
    if "category" in serializer.validated_data:
        category_name = serializer.validated_data["category"].strip()
        if category_name:
            category, _ = Category.objects.get_or_create(
                slug=slugify(category_name),
                defaults={"name": category_name},
            )
            post.category = category
        else:
            post.category = None
        post.save(update_fields=["category"])
    if "tags" in serializer.validated_data:
        tags = []
        for name in serializer.validated_data["tags"][:10]:
            name = name.strip()
            if name:
                tag, _ = Tag.objects.get_or_create(
                    slug=slugify(name),
                    defaults={"name": name},
                )
                tags.append(tag)
        post.tags.set(tags)
    post = posts_for_api(request.user).get(pk=post.pk)
    return Response(PostResponseSerializer(post).data)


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


class LoginRateThrottle(AnonRateThrottle):
    scope = "auth"


@extend_schema_view(
    post=extend_schema(
        request=AuthTokenSerializer,
        auth=[],
        responses={200: AuthTokenResponseSerializer, 400: APIErrorSerializer},
        operation_id="create_auth_token",
    )
)
class ThrottledObtainAuthToken(ObtainAuthToken):
    throttle_classes = [LoginRateThrottle]


@extend_schema(
    request=None,
    auth=[{"tokenAuth": []}],
    responses={
        204: OpenApiResponse(description="Authentication token revoked."),
        401: APIErrorSerializer,
    },
    operation_id="revoke_auth_token",
)
@api_view(["POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def token_logout(request, version=None):
    request.auth.delete()
    return Response(status=204)
