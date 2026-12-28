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
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework.authtoken.models import Token

from .forms import (
    PasswordResetOTPForm,
    PasswordResetRequestForm,
    PostCommentForm,
    PostForm,
    SignUpForm,
)
from .models import PasswordResetOTP, Post, PostLike

OTP_EXPIRY = timedelta(minutes=5)
OTP_MAX_ATTEMPTS = 5


def home(request):
    posts = Post.objects.select_related("author")
    query = request.GET.get("q", "").strip()
    if query:
        posts = posts.filter(
            Q(title__icontains=query)
            | Q(excerpt__icontains=query)
            | Q(body__icontains=query)
            | Q(author__username__icontains=query)
        )
    return render(request, "blog/home.html", {"posts": posts, "query": query})


def post_detail(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author").annotate(like_count=Count("likes")),
        pk=pk,
    )
    return render(
        request,
        "blog/detail.html",
        {
            "post": post,
            "comments": post.comments.select_related("author"),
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
        users = get_user_model().objects.filter(email__iexact=email)
        if users.count() == 1:
            user = users.get()
            otp = f"{secrets.randbelow(1_000_000):06d}"
            PasswordResetOTP.objects.update_or_create(
                user=user,
                defaults={"code_hash": make_password(otp), "attempts": 0},
            )
            send_mail(
                "Your InBlog password reset code",
                f"Your password reset code is {otp}. It expires in 5 minutes.",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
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
        users = get_user_model().objects.filter(email__iexact=email)
        user = users.first() if users.count() == 1 else None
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
    form = PostForm(request.POST or None)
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
    form = PostForm(request.POST or None, instance=post)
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
            "comments": post.comments.select_related("author"),
            "comment_form": form,
            "is_liked": PostLike.objects.filter(post=post, user=request.user).exists(),
        },
    )
