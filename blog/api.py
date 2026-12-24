import json

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from .forms import PostForm
from .models import Post


def serialize_post(post):
    return {
        "id": post.pk,
        "title": post.title,
        "excerpt": post.excerpt,
        "body": post.body,
        "author": post.author.username,
        "author_id": post.author_id,
        "created_at": post.created_at.isoformat(),
        "updated_at": post.updated_at.isoformat(),
        "word_count": post.word_count,
    }


def parse_json_body(request):
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse(
            {"error": "Request body must be valid JSON."},
            status=400,
        )

    if not isinstance(payload, dict):
        return None, JsonResponse({"error": "JSON body must be an object."}, status=400)

    allowed_fields = {"title", "excerpt", "body"}
    unknown_fields = set(payload) - allowed_fields
    if unknown_fields:
        return None, JsonResponse(
            {"error": "Unknown fields.", "fields": sorted(unknown_fields)},
            status=400,
        )

    return payload, None


@require_http_methods(["GET", "POST"])
def post_list(request):
    if request.method == "GET":
        posts = Post.objects.select_related("author").all()
        return JsonResponse([serialize_post(post) for post in posts], safe=False)

    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    payload, error = parse_json_body(request)
    if error:
        return error

    form = PostForm(payload)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)

    post = form.save(commit=False)
    post.author = request.user
    post.save()
    return JsonResponse(serialize_post(post), status=201)


@require_http_methods(["GET", "PUT", "PATCH", "DELETE"])
def post_detail(request, pk):
    post = get_object_or_404(Post.objects.select_related("author"), pk=pk)
    if request.method == "GET":
        return JsonResponse(serialize_post(post))

    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)
    if post.author_id != request.user.pk:
        return JsonResponse({"error": "You do not own this post."}, status=403)
    if request.method == "DELETE":
        post.delete()
        return HttpResponse(status=204)

    payload, error = parse_json_body(request)
    if error:
        return error

    if request.method == "PATCH":
        payload = {
            "title": post.title,
            "excerpt": post.excerpt,
            "body": post.body,
            **payload,
        }

    form = PostForm(payload, instance=post)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)

    post = form.save()
    return JsonResponse(serialize_post(post))
