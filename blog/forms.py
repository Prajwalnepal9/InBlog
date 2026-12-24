from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Post, PostComment


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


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
    class Meta:
        model = Post
        fields = ("title", "excerpt", "body")
        help_texts = {"body": "Your story must be at least 500 words."}
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Give your story a title"}),
            "excerpt": forms.Textarea(
                attrs={
                    "placeholder": "A short preview of your post (optional)",
                    "rows": 2,
                }
            ),
            "body": forms.Textarea(
                attrs={"placeholder": "Write something worth sharing...", "rows": 12}
            ),
        }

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
