import os

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .models import Profile

INPUT_CLASS = "field-input"
AVATAR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": INPUT_CLASS, "autocomplete": "email"}),
        help_text="Optional, but useful for account recovery later.",
    )
    display_name = forms.CharField(
        required=False,
        max_length=80,
        label="Display name",
        widget=forms.TextInput(
            attrs={"class": INPUT_CLASS, "placeholder": "How your name appears on CDSM"}
        ),
    )

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "username"}
        )
        self.fields["password1"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "new-password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "new-password"}
        )

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            user.email = self.cleaned_data.get("email", "")
            user.save(update_fields=["email"])
            profile = user.profile
            profile.display_name = self.cleaned_data.get("display_name", "")
            profile.save(update_fields=["display_name"])
        return user


class StyledLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "username", "autofocus": True}
        )
        self.fields["password"].widget.attrs.update(
            {"class": INPUT_CLASS, "autocomplete": "current-password"}
        )


class AvatarClearableInput(forms.ClearableFileInput):
    """File input whose 'clear' control is rendered in our own layout."""

    template_name = "widgets/avatar_input.html"
    clear_checkbox_label = "Remove current avatar"


class ProfileForm(forms.ModelForm):
    avatar = forms.ImageField(
        required=False,
        label="Avatar",
        widget=AvatarClearableInput(
            attrs={
                "id": "id_avatar",
                "class": "visually-hidden-file",
                "accept": "image/jpeg,image/png,image/webp,image/gif",
            }
        ),
        help_text="JPG, PNG, WebP or GIF, up to 2 MB. A square image works best.",
    )

    class Meta:
        model = Profile
        fields = ("display_name", "bio", "avatar")
        widgets = {
            "display_name": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 80,
                    "placeholder": "How your name appears on CDSM",
                }
            ),
            "bio": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 4,
                    "maxlength": 500,
                    "placeholder": "What you design, tools you use, where you're based…",
                }
            ),
        }

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if not avatar:
            return avatar

        name = getattr(avatar, "name", "") or ""
        ext = os.path.splitext(name)[1].lower()
        if ext not in AVATAR_EXTENSIONS:
            allowed = ", ".join(sorted(AVATAR_EXTENSIONS))
            raise ValidationError(
                f"Unsupported avatar file type '{ext or 'unknown'}'. Allowed: {allowed}."
            )

        if getattr(avatar, "size", 0) > settings.MAX_AVATAR_SIZE:
            limit_mb = settings.MAX_AVATAR_SIZE // (1024 * 1024)
            raise ValidationError(f"Avatars must be {limit_mb} MB or smaller.")
        return avatar
