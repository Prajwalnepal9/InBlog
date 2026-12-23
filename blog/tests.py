from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.test import TestCase
from django.urls import reverse

from .models import Post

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
        create_response = self.client.post(
            reverse("blog:create"),
            {"title": "A new story", "excerpt": "A short intro", "body": "The full story."},
        )

        post = Post.objects.get(title="A new story")
        self.assertEqual(post.author, self.author)
        self.assertRedirects(create_response, post.get_absolute_url())

        edit_response = self.client.post(
            reverse("blog:update", args=[post.pk]),
            {"title": "An updated story", "excerpt": "", "body": "An updated body."},
        )
        post.refresh_from_db()
        self.assertEqual(post.title, "An updated story")
        self.assertRedirects(edit_response, post.get_absolute_url())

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
