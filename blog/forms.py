from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Post


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ("title", "excerpt", "body")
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
