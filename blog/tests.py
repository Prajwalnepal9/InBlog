import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import PasswordResetOTP, Post, PostComment, PostLike

User = get_user_model()


class BlogWorkflowTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username="author",
            email="author@example.com",
            password="A-secure-test-password-42!",
        )
        self.reader = User.objects.create_user(
            username="reader",
            password="Another-secure-test-password-42!",
        )

    def test_password_visibility_controls_render_on_auth_forms(self):
        for url, expected_controls in (
            (reverse("login"), 1),
            (reverse("blog:signup"), 2),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.content.count(b'data-password-toggle'),
                    expected_controls,
                )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_sends_otp_and_resets_password(self):
        request_response = self.client.post(
            reverse("blog:password_reset"),
            {"email": self.author.email},
        )
        self.assertEqual(request_response.status_code, 200)
        self.assertContains(request_response, "a code is on its way")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("expires in 5 minutes", mail.outbox[0].body)
        otp = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

        reset_response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author.email,
                "otp": otp,
                "new_password1": "A-different-secure-password-91!",
                "new_password2": "A-different-secure-password-91!",
            },
        )

        self.assertRedirects(reset_response, reverse("login"))
        self.author.refresh_from_db()
        self.assertTrue(self.author.check_password("A-different-secure-password-91!"))
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.author).exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_unknown_email_receives_generic_reset_response_without_email(self):
        response = self.client.post(
            reverse("blog:password_reset"),
            {"email": "unknown@example.com"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an account matches")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(PasswordResetOTP.objects.exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_invalid_reset_code_increments_attempt_count(self):
        self.client.post(
            reverse("blog:password_reset"),
            {"email": self.author.email},
        )
        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author.email,
                "otp": "000000",
                "new_password1": "A-different-secure-password-91!",
                "new_password2": "A-different-secure-password-91!",
            },
        )

        self.assertEqual(response.status_code, 200)
        otp_record = PasswordResetOTP.objects.get(user=self.author)
        self.assertEqual(otp_record.attempts, 1)

        for _ in range(4):
            self.client.post(
                reverse("blog:password_reset_verify"),
                {
                    "email": self.author.email,
                    "otp": "000000",
                    "new_password1": "A-different-secure-password-91!",
                    "new_password2": "A-different-secure-password-91!",
                },
            )
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.author).exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_valid_code_with_weak_password_shows_password_error(self):
        self.client.post(
            reverse("blog:password_reset"),
            {"email": self.author.email},
        )
        otp = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author.email,
                "otp": otp,
                "new_password1": "short",
                "new_password2": "short",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["new_password1"])
        self.assertFalse(response.context["form"].non_field_errors())
        self.assertTrue(PasswordResetOTP.objects.filter(user=self.author).exists())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_expired_reset_code_is_rejected_and_deleted(self):
        self.client.post(
            reverse("blog:password_reset"),
            {"email": self.author.email},
        )
        otp_record = PasswordResetOTP.objects.get(user=self.author)
        PasswordResetOTP.objects.filter(pk=otp_record.pk).update(
            created_at=timezone.now() - timedelta(minutes=6)
        )

        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author.email,
                "otp": re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1),
                "new_password1": "A-different-secure-password-91!",
                "new_password2": "A-different-secure-password-91!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.author).exists())

    def test_signup_creates_user_with_bcrypt_hash_and_logs_them_in(self):
        response = self.client.post(
            reverse("blog:signup"),
            {
                "username": "newwriter",
                "email": "writer@example.com",
                "password1": "A-new-secure-password-42!",
                "password2": "A-new-secure-password-42!",
            },
        )

        self.assertRedirects(response, reverse("blog:home"))
        user = User.objects.get(username="newwriter")
        self.assertEqual(identify_hasher(user.password).algorithm, "bcrypt_sha256")
        self.assertIn("_auth_user_id", self.client.session)

    def test_authenticated_author_can_create_and_edit_post(self):
        self.client.force_login(self.author)
        long_story = "thought " * 500
        create_response = self.client.post(
            reverse("blog:create"),
            {"title": "A new story", "excerpt": "A short intro", "body": long_story},
        )

        post = Post.objects.get(title="A new story")
        self.assertEqual(post.author, self.author)
        self.assertRedirects(create_response, post.get_absolute_url())

        edit_response = self.client.post(
            reverse("blog:update", args=[post.pk]),
            {"title": "An updated story", "excerpt": "", "body": long_story},
        )
        post.refresh_from_db()
        self.assertEqual(post.title, "An updated story")
        self.assertRedirects(edit_response, post.get_absolute_url())

    def test_post_requires_at_least_500_words(self):
        self.client.force_login(self.author)

        short_response = self.client.post(
            reverse("blog:create"),
            {"title": "Too short", "excerpt": "", "body": "word " * 499},
        )
        self.assertEqual(short_response.status_code, 200)
        self.assertIn("500 words", str(short_response.context["form"].errors))
        self.assertFalse(Post.objects.filter(title="Too short").exists())

        exact_minimum_response = self.client.post(
            reverse("blog:create"),
            {"title": "Just enough", "excerpt": "", "body": "word " * 500},
        )
        self.assertRedirects(
            exact_minimum_response,
            reverse("blog:detail", args=[Post.objects.get(title="Just enough").pk]),
        )

    def test_other_users_can_like_and_unlike_a_post(self):
        post = Post.objects.create(title="A story", body="Story", author=self.author)
        self.client.force_login(self.reader)

        like_response = self.client.post(reverse("blog:like", args=[post.pk]))
        self.assertRedirects(like_response, post.get_absolute_url())
        self.assertTrue(PostLike.objects.filter(post=post, user=self.reader).exists())

        unlike_response = self.client.post(reverse("blog:like", args=[post.pk]))
        self.assertRedirects(unlike_response, post.get_absolute_url())
        self.assertFalse(PostLike.objects.filter(post=post, user=self.reader).exists())

    def test_author_cannot_like_their_own_post(self):
        post = Post.objects.create(title="My story", body="Story", author=self.author)
        self.client.force_login(self.author)

        self.client.post(reverse("blog:like", args=[post.pk]))

        self.assertFalse(PostLike.objects.filter(post=post).exists())

    def test_anonymous_users_are_sent_to_login_before_interacting(self):
        post = Post.objects.create(title="A story", body="Story", author=self.author)

        response = self.client.post(reverse("blog:like", args=[post.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("login")))
        self.assertIn(post.get_absolute_url(), response.url)
        self.assertFalse(PostLike.objects.filter(post=post).exists())

    def test_api_lists_and_returns_post_details(self):
        post = Post.objects.create(
            title="API story",
            body="A story for the API.",
            author=self.author,
        )

        list_response = self.client.get(reverse("blog:api_posts"))
        detail_response = self.client.get(reverse("blog:api_post", args=[post.pk]))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.json()[0]["title"], "API story")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.json()["author"], self.author.username)

    def test_api_requires_authentication_and_validates_post_creation(self):
        url = reverse("blog:api_posts")
        data = {"title": "New story", "excerpt": "", "body": "word " * 500}

        unauthenticated_response = self.client.post(
            url,
            data=data,
            content_type="application/json",
        )
        self.assertEqual(unauthenticated_response.status_code, 401)

        self.client.force_login(self.reader)
        invalid_response = self.client.post(
            url,
            data={**data, "body": "too short"},
            content_type="application/json",
        )
        self.assertEqual(invalid_response.status_code, 400)
        self.assertIn("body", invalid_response.json()["errors"])

        response = self.client.post(url, data=data, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        post = Post.objects.get(title="New story")
        self.assertEqual(post.author, self.reader)

    def test_api_updates_and_deletes_only_the_post_owner_can_manage(self):
        post = Post.objects.create(
            title="Original story",
            body="word " * 500,
            author=self.author,
        )
        url = reverse("blog:api_post", args=[post.pk])
        self.client.force_login(self.reader)

        forbidden_response = self.client.patch(
            url,
            data={"title": "Changed"},
            content_type="application/json",
        )
        self.assertEqual(forbidden_response.status_code, 403)

        self.client.force_login(self.author)
        update_response = self.client.patch(
            url,
            data={"title": "Updated story"},
            content_type="application/json",
        )
        self.assertEqual(update_response.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.title, "Updated story")

        delete_response = self.client.delete(url)
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(Post.objects.filter(pk=post.pk).exists())

    def test_api_rejects_malformed_and_non_object_json(self):
        self.client.force_login(self.author)
        url = reverse("blog:api_posts")

        for body in ("{", "[]"):
            with self.subTest(body=body):
                response = self.client.post(
                    url,
                    data=body,
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)

    def test_other_users_can_comment_on_a_post(self):
        post = Post.objects.create(title="A story", body="Story", author=self.author)
        self.client.force_login(self.reader)

        response = self.client.post(
            reverse("blog:comment", args=[post.pk]),
            {"body": "I enjoyed reading this."},
        )

        self.assertRedirects(response, post.get_absolute_url())
        comment = PostComment.objects.get(post=post)
        self.assertEqual(comment.author, self.reader)
        self.assertContains(self.client.get(post.get_absolute_url()), "I enjoyed reading this.")

    def test_non_author_cannot_edit_or_delete_post(self):
        post = Post.objects.create(title="Private edit", body="Story", author=self.author)
        self.client.force_login(self.reader)

        self.assertEqual(
            self.client.get(reverse("blog:update", args=[post.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("blog:delete", args=[post.pk])).status_code,
            404,
        )
        self.assertTrue(Post.objects.filter(pk=post.pk).exists())

    def test_author_can_delete_post(self):
        post = Post.objects.create(title="Remove me", body="Story", author=self.author)
        self.client.force_login(self.author)

        response = self.client.post(reverse("blog:delete", args=[post.pk]))

        self.assertRedirects(response, reverse("blog:home"))
        self.assertFalse(Post.objects.filter(pk=post.pk).exists())
