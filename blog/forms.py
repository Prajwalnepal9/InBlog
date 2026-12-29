from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from .email_security import email_lookup_hash
from .models import AccountEmail, Category, Post, PostComment, Profile, Tag


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if AccountEmail.objects.filter(email_hash=email_lookup_hash(email)).exists():
            raise ValidationError("An account with this email address already exists.")
        return email


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField()


class PasswordResetOTPForm(forms.Form):
    email = forms.EmailField(widget=forms.HiddenInput)
    otp = forms.RegexField(
        regex=r"^\d{6}$",
        label="Email verification code",
        error_messages={"invalid": "Enter the 6-digit code sent to your email."},
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )
    new_password1 = forms.CharField(
        label="New password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("new_password1")
        password2 = cleaned_data.get("new_password2")
        if password1 and password2 and password1 != password2:
            self.add_error("new_password2", "The two password fields didn’t match.")
        return cleaned_data


class PostForm(forms.ModelForm):
    tags = forms.CharField(required=False, help_text="Separate tags with commas.")

    class Meta:
        model = Post
        fields = (
            "title",
            "excerpt",
            "country",
            "body",
            "status",
            "category",
            "tags",
            "featured_image",
            "meta_description",
            "canonical_url",
        )
        help_texts = {
            "body": "Published stories must contain at least 500 words.",
            "meta_description": "Optional SEO summary (maximum 160 characters).",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Give your story a title"}),
            "excerpt": forms.Textarea(attrs={"placeholder": "A short preview of your post (optional)", "rows": 2}),
            "body": forms.Textarea(attrs={"placeholder": "Write something worth sharing...", "rows": 12}),
            "status": forms.Select(attrs={"class": "select-control"}),
            "category": forms.Select(attrs={"class": "select-control"}),
            "country": forms.Select(attrs={"class": "select-control"}),
            "tags": forms.TextInput(attrs={"placeholder": "django, python, life"}),
            "featured_image": forms.ClearableFileInput(attrs={"class": "file-control"}),
            "meta_description": forms.Textarea(attrs={"rows": 2}),
            "canonical_url": forms.URLInput(attrs={"placeholder": "https://example.com/original-story"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].label = "Written from"
        self.fields["status"].required = False
        if not (self.is_bound and "status" in self.data):
            self.initial["status"] = Post.Status.PUBLISHED
        if self.instance and self.instance.pk:
            self.initial["tags"] = ", ".join(
                tag.name for tag in self.instance.tags.all()
            )

    def clean_status(self):
        return self.cleaned_data.get("status") or Post.Status.PUBLISHED

    def save(self, commit=True):
        post = super().save(commit=commit)
        if commit:
            names = [
                name.strip()
                for name in self.cleaned_data["tags"].split(",")
                if name.strip()
            ]
            tags = []
            for name in names[:10]:
                slug = slugify(name)
                tag, _ = Tag.objects.get_or_create(
                    slug=slug,
                    defaults={"name": name},
                )
                tags.append(tag)
            post.tags.set(tags)
        return post


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("bio", "avatar", "website", "location", "is_private")


class PostReportForm(forms.Form):
    reason = forms.CharField(
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Why are you reporting this story?"}),
    )

class PostCommentForm(forms.ModelForm):
    class Meta:
        model = PostComment
        fields = ("body",)
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "id": "id_comment_body",
                    "placeholder": "Share a thoughtful comment...",
                    "rows": 4,
                }
            )
        }
