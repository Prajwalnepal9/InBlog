import json

from django.core.paginator import EmptyPage, Paginator
from django.db.models import BooleanField, Count, Exists, OuterRef, Value
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import exception_handler

from ..api_serializers import PostPageResponseSerializer, PostResponseSerializer
from ..models import Post, PostBookmark, PostLike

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
    return request.build_absolute_uri(f"{request.path}?{query_params.urlencode()}")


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
