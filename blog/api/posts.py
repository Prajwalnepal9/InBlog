from django.db.models import Q
from django.utils.text import slugify
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    PolymorphicProxySerializer,
    extend_schema,
)
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..api_serializers import (
    APIErrorSerializer,
    PostInputSerializer,
    PostPageResponseSerializer,
    PostResponseSerializer,
)
from ..models import Category, Post, Tag
from .common import (
    MAX_PAGE_SIZE,
    SESSION_OR_TOKEN_AUTH,
    api_error,
    parse_json_body,
    parse_pagination,
    post_collection_response,
    posts_for_api,
    validation_error,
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
        {
            "title",
            "excerpt",
            "body",
            "status",
            "category",
            "country",
            "tags",
            "meta_description",
            "canonical_url",
        },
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
        {
            "title",
            "excerpt",
            "body",
            "status",
            "category",
            "country",
            "tags",
            "meta_description",
            "canonical_url",
        },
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
