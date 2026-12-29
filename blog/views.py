import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model, login, password_validation
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db.models import BooleanField, Count, Exists, F, OuterRef, Q, Value
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework.authtoken.models import Token

from .forms import (
    PasswordResetOTPForm,
    PasswordResetRequestForm,
    PostCommentForm,
    PostForm,
    PostReportForm,
    ProfileForm,
    SignUpForm,
)
from .email_security import find_user_by_email, get_account_email
from .models import (
    Category,
    Follow,
    Notification,
    PasswordResetOTP,
    Post,
    PostBookmark,
    PostComment,
    PostLike,
    PostReport,
    PostView,
    Profile,
    Tag,
)

OTP_EXPIRY = timedelta(minutes=5)
OTP_MAX_ATTEMPTS = 5


def posts_with_like_state(posts, user):
    posts = posts.annotate(like_count=Count("likes", distinct=True))
    if user.is_authenticated:
        return posts.annotate(
            is_liked=Exists(
                PostLike.objects.filter(post_id=OuterRef("pk"), user_id=user.pk)
            )
        )
    return posts.annotate(is_liked=Value(False, output_field=BooleanField()))


def home(request):
    posts = Post.objects.filter(status=Post.Status.PUBLISHED).select_related("author")
    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()
    if category_slug:
        posts = posts.filter(category__slug=category_slug)
    if query:
        posts = posts.filter(
            Q(title__icontains=query)
            | Q(excerpt__icontains=query)
            | Q(body__icontains=query)
            | Q(author__username__icontains=query)
        )
    posts = posts_with_like_state(posts, request.user)
    categories = Category.objects.all()
    selected_category_name = (
        categories.filter(slug=category_slug).values_list("name", flat=True).first()
        if category_slug
        else ""
    )
    return render(
        request,
        "blog/home.html",
        {
            "posts": posts,
            "query": query,
            "categories": categories,
            "selected_category": category_slug,
            "selected_category_name": selected_category_name,
        },
    )


@login_required
def post_detail(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author").annotate(like_count=Count("likes")),
        pk=pk,
    )
    if post.status != Post.Status.PUBLISHED and post.author != request.user:
        return redirect("blog:home")
    if request.user.is_authenticated:
        PostView.objects.update_or_create(post=post, user=request.user)
    return render(
        request,
        "blog/detail.html",
        {
            "post": post,
            "reading_time": max(1, (post.word_count + 199) // 200),
            "comments": post.comments.filter(parent__isnull=True).select_related("author"),
            "comment_form": PostCommentForm(),
            "is_liked": (
                request.user.is_authenticated
                and PostLike.objects.filter(post=post, user=request.user).exists()
            ),
        },
    )


def signup(request):
    if request.user.is_authenticated:
        return redirect("blog:home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to InBlog. Your account is ready.")
        return redirect("blog:home")
    return render(request, "registration/signup.html", {"form": form})


def password_reset(request):
    form = PasswordResetRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = find_user_by_email(email)
        if user:
            otp = f"{secrets.randbelow(1_000_000):06d}"
            PasswordResetOTP.objects.update_or_create(
                user=user,
                defaults={"code_hash": make_password(otp), "attempts": 0},
            )
            send_mail(
                "Your InBlog password reset code",
                f"Your password reset code is {otp}. It expires in 5 minutes.",
                settings.DEFAULT_FROM_EMAIL,
                [get_account_email(user)],
                fail_silently=False,
            )
        return render(
            request,
            "registration/password_reset_verify.html",
            {
                "form": PasswordResetOTPForm(initial={"email": email}),
                "email_submitted": True,
            },
        )
    return render(request, "registration/password_reset.html", {"form": form})


def password_reset_verify(request):
    form = PasswordResetOTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = find_user_by_email(email)
        otp_record = (
            PasswordResetOTP.objects.filter(user=user).first() if user else None
        )

        if otp_record and timezone.now() < otp_record.created_at + OTP_EXPIRY:
            if check_password(form.cleaned_data["otp"], otp_record.code_hash):
                try:
                    password_validation.validate_password(
                        form.cleaned_data["new_password1"], user=user
                    )
                except ValidationError as error:
                    form.add_error("new_password1", error)
                    return render(
                        request,
                        "registration/password_reset_verify.html",
                        {"form": form},
                    )
                else:
                    user.set_password(form.cleaned_data["new_password1"])
                    user.save(update_fields=["password"])
                    Token.objects.filter(user=user).delete()
                    otp_record.delete()
                    messages.success(
                        request, "Your password has been reset. You can now sign in."
                    )
                    return redirect("login")
            else:
                PasswordResetOTP.objects.filter(pk=otp_record.pk).update(
                    attempts=F("attempts") + 1
                )
                PasswordResetOTP.objects.filter(
                    pk=otp_record.pk, attempts__gte=OTP_MAX_ATTEMPTS
                ).delete()
        elif otp_record:
            otp_record.delete()

        form.add_error(None, "The code is invalid or expired. Request a new code and try again.")
    return render(request, "registration/password_reset_verify.html", {"form": form})


@login_required
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.author = request.user
        post.save()
        messages.success(request, "Your post has been published.")
        return redirect(post)
    return render(request, "blog/post_form.html", {"form": form, "is_edit": False})


@login_required
def post_update(request, pk):
    post = get_object_or_404(Post, pk=pk, author=request.user)
    form = PostForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your post has been updated.")
        return redirect(post)
    return render(
        request,
        "blog/post_form.html",
        {"form": form, "is_edit": True, "post": post},
    )


@login_required
def post_delete(request, pk):
    post = get_object_or_404(Post, pk=pk, author=request.user)
    if request.method == "POST":
        post.delete()
        messages.success(request, "Your post has been deleted.")
        return redirect("blog:home")
    return render(request, "blog/post_confirm_delete.html", {"post": post})


@require_POST
def post_like(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if not request.user.is_authenticated:
        return redirect_to_login(post.get_absolute_url())
    if post.author_id == request.user.pk:
        messages.error(request, "You can’t like your own story.")
        return redirect(post)

    like, created = PostLike.objects.get_or_create(post=post, user=request.user)
    if created:
        Notification.objects.create(
            recipient=post.author,
            actor=request.user,
            notification_type=Notification.Type.LIKE,
            post=post,
        )
        messages.success(request, "You liked this story.")
    else:
        like.delete()
        messages.success(request, "You removed your like.")
    return redirect(post)


@require_POST
def post_comment(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if not request.user.is_authenticated:
        return redirect_to_login(post.get_absolute_url())
    form = PostCommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.save()
        Notification.objects.create(
            recipient=post.author,
            actor=request.user,
            notification_type=Notification.Type.COMMENT,
            post=post,
            comment=comment,
        )
        messages.success(request, "Your comment has been added.")
        return redirect(post)

    post = get_object_or_404(
        Post.objects.select_related("author").annotate(like_count=Count("likes")),
        pk=pk,
    )
    return render(
        request,
        "blog/detail.html",
        {
            "post": post,
            "comments": post.comments.filter(parent__isnull=True).select_related("author"),
            "comment_form": form,
            "is_liked": PostLike.objects.filter(post=post, user=request.user).exists(),
        },
    )


@login_required
@require_POST
def post_reply(request, pk, comment_id):
    post = get_object_or_404(Post, pk=pk, status=Post.Status.PUBLISHED)
    parent = get_object_or_404(PostComment, pk=comment_id, post=post)
    form = PostCommentForm(request.POST)
    if form.is_valid():
        reply = form.save(commit=False)
        reply.post = post
        reply.parent = parent
        reply.author = request.user
        reply.save()
        Notification.objects.create(
            recipient=parent.author,
            actor=request.user,
            notification_type=Notification.Type.REPLY,
            post=post,
            comment=reply,
        )
        messages.success(request, "Your reply has been added.")
    return redirect(post)


@login_required
@require_POST
def post_bookmark_toggle(request, pk):
    post = get_object_or_404(Post, pk=pk, status=Post.Status.PUBLISHED)
    bookmark, created = PostBookmark.objects.get_or_create(post=post, user=request.user)
    if not created:
        bookmark.delete()
        messages.success(request, "Removed from your reading list.")
    else:
        messages.success(request, "Saved to your reading list.")
    return redirect(post)


@login_required
def reading_list(request):
    posts = (
        Post.objects.filter(status=Post.Status.PUBLISHED, bookmarks__user=request.user)
        .select_related("author")
        .order_by("-bookmarks__created_at")
    )
    return render(request, "blog/reading_list.html", {"posts": posts})


@login_required
def drafts(request):
    posts = Post.objects.filter(author=request.user, status=Post.Status.DRAFT)
    return render(request, "blog/drafts.html", {"posts": posts})


@login_required
@require_POST
def follow_author(request, username):
    other = get_object_or_404(get_user_model(), username=username)
    if other == request.user:
        messages.error(request, "You cannot follow yourself.")
        return redirect("blog:profile", username=username)
    follow, created = Follow.objects.get_or_create(
        follower=request.user,
        following=other,
    )
    if created:
        Notification.objects.create(
            recipient=other,
            actor=request.user,
            notification_type=Notification.Type.FOLLOW,
        )
        messages.success(request, f"You are now following {other.username}.")
    else:
        follow.delete()
        messages.success(request, f"You unfollowed {other.username}.")
    return redirect("blog:profile", username=username)


def profile(request, username):
    user = get_object_or_404(get_user_model(), username=username)
    profile, _ = Profile.objects.get_or_create(user=user)
    posts = Post.objects.filter(author=user, status=Post.Status.PUBLISHED)
    is_following = request.user.is_authenticated and Follow.objects.filter(
        follower=request.user,
        following=user,
    ).exists()
    if request.user == user:
        profile_form = ProfileForm(request.POST or None, request.FILES or None, instance=profile)
        if request.method == "POST" and profile_form.is_valid():
            profile_form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("blog:profile", username=username)
    else:
        profile_form = None
    return render(
        request,
        "blog/profile.html",
        {
            "profile_user": user,
            "profile": profile,
            "posts": posts,
            "is_following": is_following,
            "profile_form": profile_form,
        },
    )


@login_required
def following_feed(request):
    following_ids = Follow.objects.filter(follower=request.user).values("following_id")
    followed_posts = (
        Post.objects.filter(
            status=Post.Status.PUBLISHED,
            author_id__in=following_ids,
        )
        .select_related("author")
        .order_by("-created_at")
    )
    posts = followed_posts
    if not posts.exists():
        posts = Post.objects.filter(status=Post.Status.PUBLISHED).select_related("author")

    category_slug = request.GET.get("category", "").strip()
    query = request.GET.get("q", "").strip()
    if category_slug:
        posts = posts.filter(category__slug=category_slug)
    if query:
        posts = posts.filter(
            Q(title__icontains=query)
            | Q(excerpt__icontains=query)
            | Q(body__icontains=query)
            | Q(author__username__icontains=query)
        )
    posts = posts_with_like_state(posts, request.user)
    return render(
        request,
        "blog/feed.html",
        {
            "posts": posts,
            "categories": Category.objects.all(),
            "selected_category": category_slug,
            "query": query,
            "has_following": following_ids.exists(),
        },
    )


@login_required
def notifications(request):
    items = Notification.objects.filter(recipient=request.user).select_related(
        "actor", "post", "comment"
    )
    items.filter(is_read=False).update(is_read=True)
    return render(request, "blog/notifications.html", {"notifications": items})


def category(request, slug):
    category = get_object_or_404(Category, slug=slug)
    posts = Post.objects.filter(category=category, status=Post.Status.PUBLISHED)
    return render(request, "blog/category.html", {"category": category, "posts": posts})


def tag(request, slug):
    tag = get_object_or_404(Tag, slug=slug)
    posts = tag.posts.filter(status=Post.Status.PUBLISHED)
    return render(request, "blog/tag.html", {"tag": tag, "posts": posts})


@login_required
@require_POST
def post_report(request, pk):
    post = get_object_or_404(Post, pk=pk, status=Post.Status.PUBLISHED)
    form = PostReportForm(request.POST)
    if form.is_valid():
        PostReport.objects.update_or_create(
            post=post,
            reporter=request.user,
            defaults={"reason": form.cleaned_data["reason"], "resolved": False},
        )
        messages.success(request, "Thanks. Your report has been submitted.")
    return redirect(post)


@login_required
def comment_update(request, pk):
    comment = get_object_or_404(PostComment, pk=pk, author=request.user)
    form = PostCommentForm(request.POST or None, instance=comment)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your comment has been updated.")
        return redirect(comment.post)
    return render(request, "blog/comment_form.html", {"form": form, "comment": comment})


@login_required
def comment_delete(request, pk):
    comment = get_object_or_404(PostComment, pk=pk, author=request.user)
    post = comment.post
    if request.method == "POST":
        comment.delete()
        messages.success(request, "Your comment has been deleted.")
        return redirect(post)
    return render(request, "blog/comment_confirm_delete.html", {"comment": comment})
