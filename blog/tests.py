import json
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher, make_password
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token

from .forms import PostForm
from .email_security import email_lookup_hash, get_account_email
from .models import (
    AccountEmail,
    Category,
    PasswordResetOTP,
    Post,
    PostBookmark,
    PostComment,
    PostLike,
)

User = get_user_model()


class BlogWorkflowTests(TestCase):
    def setUp(self):
        self.author_email = "author@example.com"
        self.author = User.objects.create_user(
            username="author",
            email=self.author_email,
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
        Token.objects.create(user=self.author)
        request_response = self.client.post(
            reverse("blog:password_reset"),
            {"email": self.author_email},
        )
        self.assertEqual(request_response.status_code, 200)
        self.assertContains(request_response, "a code is on its way")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("expires in 5 minutes", mail.outbox[0].body)
        otp = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

        reset_response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author_email,
                "otp": otp,
                "new_password1": "A-different-secure-password-91!",
                "new_password2": "A-different-secure-password-91!",
            },
        )

        self.assertRedirects(reset_response, reverse("login"))
        self.author.refresh_from_db()
        self.assertTrue(self.author.check_password("A-different-secure-password-91!"))
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.author).exists())
        self.assertFalse(Token.objects.filter(user=self.author).exists())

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
            {"email": self.author_email},
        )
        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author_email,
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
                    "email": self.author_email,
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
            {"email": self.author_email},
        )
        otp = re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1)

        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author_email,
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
            {"email": self.author_email},
        )
        otp_record = PasswordResetOTP.objects.get(user=self.author)
        PasswordResetOTP.objects.filter(pk=otp_record.pk).update(
            created_at=timezone.now() - timedelta(minutes=6)
        )

        response = self.client.post(
            reverse("blog:password_reset_verify"),
            {
                "email": self.author_email,
                "otp": re.search(r"\b(\d{6})\b", mail.outbox[0].body).group(1),
                "new_password1": "A-different-secure-password-91!",
                "new_password2": "A-different-secure-password-91!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.author).exists())

    def test_signup_uses_argon2_and_protects_the_email(self):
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
        self.assertEqual(identify_hasher(user.password).algorithm, "argon2")
        self.assertEqual(user.email, "")
        self.assertEqual(get_account_email(user), "writer@example.com")
        self.assertIn("_auth_user_id", self.client.session)

    def test_existing_bcrypt_passwords_verify_and_upgrade_to_argon2(self):
        self.author.password = make_password(
            "A-secure-test-password-42!",
            hasher="bcrypt_sha256",
        )
        self.author.save(update_fields=["password"])

        self.assertTrue(self.author.check_password("A-secure-test-password-42!"))
        self.author.refresh_from_db()
        self.assertEqual(identify_hasher(self.author.password).algorithm, "argon2")

    def test_account_email_is_encrypted_and_indexed_by_keyed_hash(self):
        protected_email = AccountEmail.objects.get(user=self.author)

        self.assertEqual(self.author.email, "")
        self.assertNotIn(self.author_email, protected_email.encrypted_email)
        self.assertEqual(
            protected_email.email_hash,
            email_lookup_hash(self.author_email),
        )
        self.assertEqual(
            protected_email.email_hash,
            email_lookup_hash("AUTHOR@EXAMPLE.COM"),
        )
        self.assertEqual(get_account_email(self.author), self.author_email)

    def test_signup_rejects_an_email_already_attached_to_an_account(self):
        response = self.client.post(
            reverse("blog:signup"),
            {
                "username": "duplicateemail",
                "email": self.author_email.upper(),
                "password1": "A-new-secure-password-42!",
                "password2": "A-new-secure-password-42!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email address already exists.")
        self.assertFalse(User.objects.filter(username="duplicateemail").exists())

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

    def test_anonymous_readers_must_sign_in_to_open_an_article(self):
        post = Post.objects.create(
            title="Members only",
            body="Story",
            country="NP",
            author=self.author,
        )

        response = self.client.get(post.get_absolute_url())

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("login")))
        self.assertIn(post.get_absolute_url(), response.url)
        self.client.force_login(self.author)
        article_response = self.client.get(post.get_absolute_url())
        self.assertContains(article_response, post.created_at.strftime("%d/%m/%Y"))
        self.assertContains(article_response, "Nepal")

    def test_home_and_feed_show_like_state_and_count_on_story_cards(self):
        post = Post.objects.create(title="Card story", body="Story", author=self.author)
        PostLike.objects.create(post=post, user=self.reader)

        anonymous_response = self.client.get(reverse("blog:home"))
        self.assertContains(anonymous_response, "Sign in to like Card story")

        self.client.force_login(self.reader)
        for url in (reverse("blog:home"), reverse("blog:following_feed")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'aria-label="Unlike Card story"')
                self.assertContains(response, "<span>Liked</span>", html=True)
                self.assertContains(response, '<span class="story-like-count">1</span>', html=True)

    def test_category_and_country_dropdowns_are_populated(self):
        self.assertGreaterEqual(Category.objects.count(), 10)
        country_choices = list(PostForm().fields["country"].choices)
        self.assertGreaterEqual(len(country_choices), 200)
        self.assertIn(("US", "United States of America"), country_choices)
        self.client.force_login(self.author)
        form_response = self.client.get(reverse("blog:create"))
        self.assertContains(form_response, "Written from")
        self.assertContains(form_response, 'value="US"')
        self.assertContains(form_response, "Tech")

    def test_api_lists_and_returns_post_details(self):
        post = Post.objects.create(
            title="API story",
            body="A story for the API.",
            author=self.author,
        )

        list_response = self.client.get(reverse("blog:api_posts"))
        detail_response = self.client.get(reverse("blog:api_post", args=[post.pk]))

        self.assertEqual(list_response.status_code, 401)
        self.assertEqual(detail_response.status_code, 401)
        self.client.force_login(self.reader)
        list_response = self.client.get(reverse("blog:api_posts"))
        detail_response = self.client.get(reverse("blog:api_post", args=[post.pk]))

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.json()[0]["title"], "API story")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.json()["author"], self.author.username)
        self.assertEqual(detail_response.json()["like_count"], 0)
        self.assertEqual(detail_response.json()["comment_count"], 0)
        self.assertEqual(detail_response.json()["bookmark_count"], 0)
        self.assertFalse(detail_response.json()["is_liked"])
        self.assertFalse(detail_response.json()["is_bookmarked"])

    def test_api_post_engagement_and_sorting_filters(self):
        first_post = Post.objects.create(
            title="First story",
            body="Story",
            author=self.author,
        )
        popular_post = Post.objects.create(
            title="Popular story",
            body="Story",
            author=self.author,
        )
        PostLike.objects.create(post=popular_post, user=self.reader)
        PostComment.objects.create(
            post=popular_post,
            author=self.reader,
            body="A comment.",
        )

        self.client.force_login(self.reader)
        response = self.client.get(
            reverse("blog:api_posts"),
            {"sort": "most_liked"},
        )
        results = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(results[0]["id"], popular_post.pk)
        self.assertTrue(results[0]["is_liked"])
        self.assertEqual(results[0]["like_count"], 1)
        self.assertEqual(results[0]["comment_count"], 1)
        self.assertFalse(results[1]["is_liked"])
        self.assertEqual(results[1]["id"], first_post.pk)

        oldest_response = self.client.get(
            reverse("blog:api_posts"),
            {"sort": "oldest", "author": self.author.username},
        )
        self.assertEqual(oldest_response.json()[0]["id"], first_post.pk)
        self.assertEqual(len(oldest_response.json()), 2)

        invalid_sort_response = self.client.get(
            reverse("blog:api_posts"),
            {"sort": "random"},
        )
        self.assertEqual(invalid_sort_response.status_code, 400)
        self.assertIn("error", invalid_sort_response.json())

    def test_api_search_and_pagination(self):
        for title in ("Django API one", "Django API two", "Unrelated story"):
            Post.objects.create(title=title, body="Story", author=self.author)

        self.client.force_login(self.reader)
        search_response = self.client.get(
            reverse("blog:api_posts"),
            {"q": "django"},
        )
        self.assertEqual(search_response.status_code, 200)
        self.assertEqual(len(search_response.json()), 2)

        page_response = self.client.get(
            reverse("blog:api_posts"),
            {"q": "django", "page": 1, "page_size": 1},
        )
        page_data = page_response.json()
        self.assertEqual(page_response.status_code, 200)
        self.assertEqual(page_data["count"], 2)
        self.assertEqual(len(page_data["results"]), 1)
        self.assertIn("q=django", page_data["next"])

        invalid_page_response = self.client.get(
            reverse("blog:api_posts"),
            {"page": "invalid"},
        )
        self.assertEqual(invalid_page_response.status_code, 400)
        self.assertIn("error", invalid_page_response.json())

    def test_api_comments_can_be_created_listed_and_deleted_by_their_author(self):
        post = Post.objects.create(
            title="Commentable story",
            body="Story",
            author=self.author,
        )
        comments_url = reverse("blog:api_post_comments", args=[post.pk])
        self.assertEqual(self.client.get(comments_url).status_code, 401)

        unauthenticated_response = self.client.post(
            comments_url,
            data={"body": "A useful comment."},
            content_type="application/json",
        )
        self.assertEqual(unauthenticated_response.status_code, 401)
        self.assertIn("error", unauthenticated_response.json())

        self.client.force_login(self.reader)
        create_response = self.client.post(
            comments_url,
            data={"body": "A useful comment."},
            content_type="application/json",
        )
        self.assertEqual(create_response.status_code, 201)
        comment_id = create_response.json()["id"]

        self.client.logout()
        comment_url = reverse("blog:api_comment", args=[comment_id])
        self.assertEqual(self.client.get(comments_url).status_code, 401)
        self.assertEqual(self.client.get(comment_url).status_code, 401)
        self.client.force_login(self.reader)
        list_response = self.client.get(comments_url)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.json()[0]["body"], "A useful comment.")
        self.assertEqual(list_response.json()[0]["author"], self.reader.username)
        update_response = self.client.patch(
            comment_url,
            data={"body": "An updated comment."},
            content_type="application/json",
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["body"], "An updated comment.")
        self.assertEqual(self.client.get(comment_url).json()["id"], comment_id)

        self.client.force_login(self.author)
        forbidden_response = self.client.delete(
            comment_url
        )
        self.assertEqual(forbidden_response.status_code, 403)

        self.client.force_login(self.reader)
        delete_response = self.client.delete(comment_url)
        self.assertEqual(delete_response.status_code, 204)
        self.assertEqual(self.client.get(comments_url).json(), [])

    def test_api_likes_are_idempotent_and_cannot_be_added_to_own_post(self):
        post = Post.objects.create(
            title="Likeable story",
            body="Story",
            author=self.author,
        )
        like_url = reverse("blog:api_post_like", args=[post.pk])

        unauthenticated_response = self.client.post(like_url)
        self.assertEqual(unauthenticated_response.status_code, 401)

        self.client.force_login(self.author)
        own_like_response = self.client.post(like_url)
        self.assertEqual(own_like_response.status_code, 403)

        self.client.force_login(self.reader)
        first_like = self.client.post(like_url)
        repeated_like = self.client.post(like_url)
        self.assertEqual(first_like.json(), {"liked": True, "like_count": 1})
        self.assertEqual(repeated_like.json(), {"liked": True, "like_count": 1})

        first_unlike = self.client.delete(like_url)
        repeated_unlike = self.client.delete(like_url)
        self.assertEqual(first_unlike.json(), {"liked": False, "like_count": 0})
        self.assertEqual(repeated_unlike.json(), {"liked": False, "like_count": 0})

    def test_api_bookmarks_are_idempotent_and_saved_posts_are_private(self):
        first_post = Post.objects.create(
            title="First bookmark",
            body="Story",
            author=self.author,
        )
        second_post = Post.objects.create(
            title="Second bookmark",
            body="Story",
            author=self.author,
        )
        bookmarks_url = reverse("blog:api_v1_bookmarks", kwargs={"version": "v1"})
        first_bookmark_url = reverse(
            "blog:api_v1_post_bookmark",
            kwargs={"version": "v1", "pk": first_post.pk},
        )
        second_bookmark_url = reverse(
            "blog:api_v1_post_bookmark",
            kwargs={"version": "v1", "pk": second_post.pk},
        )

        self.assertEqual(self.client.get(bookmarks_url).status_code, 401)
        self.assertEqual(self.client.post(first_bookmark_url).status_code, 401)

        self.client.force_login(self.reader)
        first_save = self.client.post(first_bookmark_url)
        repeated_save = self.client.post(first_bookmark_url)
        self.assertEqual(first_save.json(), {"bookmarked": True, "bookmark_count": 1})
        self.assertEqual(repeated_save.json(), {"bookmarked": True, "bookmark_count": 1})
        self.client.post(second_bookmark_url)

        saved_posts = self.client.get(
            bookmarks_url,
            {"page": 1, "page_size": 1},
        ).json()
        self.assertEqual(saved_posts["count"], 2)
        self.assertEqual(saved_posts["results"][0]["id"], second_post.pk)
        self.assertTrue(saved_posts["results"][0]["is_bookmarked"])

        detail_url = reverse(
            "blog:api_v1_post",
            kwargs={"version": "v1", "pk": first_post.pk},
        )
        self.assertTrue(self.client.get(detail_url).json()["is_bookmarked"])

        self.client.force_login(self.author)
        self.assertEqual(self.client.get(bookmarks_url).json(), [])
        own_post_bookmark = self.client.post(first_bookmark_url)
        self.assertEqual(
            own_post_bookmark.json(),
            {"bookmarked": True, "bookmark_count": 2},
        )

        self.client.force_login(self.reader)
        first_remove = self.client.delete(first_bookmark_url)
        repeated_remove = self.client.delete(first_bookmark_url)
        self.assertEqual(first_remove.json(), {"bookmarked": False, "bookmark_count": 1})
        self.assertEqual(
            repeated_remove.json(),
            {"bookmarked": False, "bookmark_count": 1},
        )
        self.assertEqual(
            list(PostBookmark.objects.filter(user=self.reader).values_list("post_id", flat=True)),
            [second_post.pk],
        )

    def test_versioned_token_authentication_and_revocation(self):
        token_response = self.client.post(
            reverse("blog:api_token", kwargs={"version": "v1"}),
            data={
                "username": self.reader.username,
                "password": "Another-secure-test-password-42!",
            },
            content_type="application/json",
        )
        self.assertEqual(token_response.status_code, 200)
        token = token_response.json()["token"]
        api_url = reverse("blog:api_v1_posts", kwargs={"version": "v1"})
        data = {"title": "Token story", "excerpt": "", "body": "word " * 500}

        create_response = self.client.post(
            api_url,
            data=data,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Token {token}",
        )
        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(Post.objects.get(title="Token story").author, self.reader)

        logout_response = self.client.post(
            reverse("blog:api_logout", kwargs={"version": "v1"}),
            HTTP_AUTHORIZATION=f"Token {token}",
        )
        self.assertEqual(logout_response.status_code, 204)
        revoked_response = self.client.post(
            api_url,
            data={**data, "title": "Revoked token story"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Token {token}",
        )
        self.assertEqual(revoked_response.status_code, 401)
        self.assertFalse(Post.objects.filter(title="Revoked token story").exists())

    def test_openapi_schema_and_docs_are_available_for_v1(self):
        schema_response = self.client.get(
            reverse("blog:api_schema"),
            HTTP_ACCEPT="application/vnd.oai.openapi+json",
        )
        self.assertEqual(schema_response.status_code, 200)
        schema = json.loads(schema_response.content)
        self.assertIn("/api/v1/posts/", schema["paths"])
        self.assertIn("/api/v1/bookmarks/", schema["paths"])
        self.assertIn("/api/v1/posts/{id}/bookmark/", schema["paths"])
        self.assertNotIn("/api/posts/", schema["paths"])
        token_operation = schema["paths"]["/api/v1/auth/token/"]["post"]
        self.assertNotIn("security", token_operation)
        logout_security = schema["paths"]["/api/v1/auth/logout/"]["post"]["security"]
        self.assertEqual(logout_security, [{"tokenAuth": []}])
        post_security = schema["paths"]["/api/v1/posts/"]["post"]["security"]
        self.assertEqual(
            post_security,
            [{"tokenAuth": []}, {"cookieAuth": []}],
        )
        get_security = schema["paths"]["/api/v1/posts/"]["get"]["security"]
        self.assertEqual(
            get_security,
            [{"tokenAuth": []}, {"cookieAuth": []}],
        )

        docs_response = self.client.get(reverse("blog:api_docs"))
        self.assertEqual(docs_response.status_code, 200)
        self.assertContains(docs_response, "SwaggerUIBundle")

        unsupported_version_response = self.client.get("/api/v2/posts/")
        self.assertEqual(unsupported_version_response.status_code, 404)
        self.assertIn("error", unsupported_version_response.json())

    def test_anonymous_api_requests_are_throttled(self):
        url = reverse("blog:api_v1_posts", kwargs={"version": "v1"})
        for _ in range(100):
            response = self.client.get(url, REMOTE_ADDR="198.51.100.42")
            self.assertEqual(response.status_code, 401)

        throttled_response = self.client.get(url, REMOTE_ADDR="198.51.100.42")
        self.assertEqual(throttled_response.status_code, 429)
        self.assertIn("error", throttled_response.json())
        self.assertIn("Retry-After", throttled_response)

    def test_token_login_attempts_are_throttled(self):
        url = reverse("blog:api_token", kwargs={"version": "v1"})
        for _ in range(5):
            response = self.client.post(
                url,
                data={"username": "unknown", "password": "invalid"},
                content_type="application/json",
                REMOTE_ADDR="198.51.100.43",
            )
            self.assertEqual(response.status_code, 400)

        throttled_response = self.client.post(
            url,
            data={"username": "unknown", "password": "invalid"},
            content_type="application/json",
            REMOTE_ADDR="198.51.100.43",
        )
        self.assertEqual(throttled_response.status_code, 429)
        self.assertIn("error", throttled_response.json())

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
        self.assertEqual(invalid_response.json()["error"], "Validation failed.")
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
                self.assertIn("error", response.json())

        method_response = self.client.put(url)
        self.assertEqual(method_response.status_code, 405)
        self.assertIn("GET", method_response["Allow"])
        self.assertIn("POST", method_response["Allow"])
        self.assertIn("error", method_response.json())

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
