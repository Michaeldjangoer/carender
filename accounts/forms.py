import os
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models.fields.files import FieldFile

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
            attrs={"class": INPUT_CLASS, "placeholder": "How your name appears on Carender"}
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


class StyledPasswordResetForm(PasswordResetForm):
    """Password reset request form using the shared auth field styling."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update(
            {
                "class": INPUT_CLASS,
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "autofocus": True,
            }
        )


class StyledSetPasswordForm(SetPasswordForm):
    """New-password form for the reset confirmation page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ("new_password1", "new_password2"):
            self.fields[field_name].widget.attrs.update(
                {"class": INPUT_CLASS, "autocomplete": "new-password"}
            )


class AvatarClearableInput(forms.ClearableFileInput):
    """File input whose 'clear' control is rendered in our own layout."""

    template_name = "widgets/avatar_input.html"
    clear_checkbox_label = "Remove current avatar"


class ResumeClearableInput(forms.ClearableFileInput):
    template_name = "widgets/avatar_input.html"
    clear_checkbox_label = "Remove current resume PDF"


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
    resume_file = forms.FileField(
        required=False,
        label="Resume PDF (optional)",
        widget=ResumeClearableInput(
            attrs={
                "id": "id_resume_file",
                "class": "visually-hidden-file",
                "accept": ".pdf,application/pdf",
            }
        ),
        help_text="Upload a PDF resume, up to 5 MB.",
    )

    class Meta:
        model = Profile
        fields = (
            "display_name",
            "headline",
            "bio",
            "location",
            "website",
            "instagram_url",
            "artstation_url",
            "behance_url",
            "linkedin_url",
            "avatar",
            "resume",
            "resume_file",
        )
        field_order = [
            "avatar",
            "display_name",
            "headline",
            "bio",
            "location",
            "website",
            "instagram_url",
            "artstation_url",
            "behance_url",
            "linkedin_url",
            "resume",
            "resume_file",
        ]
        labels = {
            "headline": "Headline",
            "location": "Location",
            "website": "Personal website / portfolio",
            "instagram_url": "Instagram",
            "artstation_url": "ArtStation",
            "behance_url": "Behance",
            "linkedin_url": "LinkedIn",
            "resume": "Resume (Markdown)",
        }
        help_texts = {
            "headline": "A short line under your name, e.g. Concept car designer & 3D artist.",
            "location": "City or country — optional.",
            "website": "Personal site or portfolio. Must start with http:// or https://.",
            "instagram_url": "Full profile link, e.g. https://instagram.com/yourname.",
            "artstation_url": "Full profile link, e.g. https://www.artstation.com/yourname.",
            "behance_url": "Full profile link, e.g. https://www.behance.net/yourname.",
            "linkedin_url": "Full profile link, e.g. https://www.linkedin.com/in/yourname.",
            "resume": "Write your experience, skills and contact in Markdown: headings, lists, links and bold text are supported.",
        }
        widgets = {
            "display_name": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 80,
                    "placeholder": "How your name appears on Carender",
                }
            ),
            "headline": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 120,
                    "placeholder": "Concept car designer & 3D artist",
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
            "location": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 100,
                    "placeholder": "Tehran, Iran",
                }
            ),
            "website": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 200,
                    "placeholder": "https://your-portfolio.example",
                    "inputmode": "url",
                }
            ),
            "instagram_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 200,
                    "placeholder": "https://instagram.com/yourname",
                    "inputmode": "url",
                }
            ),
            "artstation_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 200,
                    "placeholder": "https://www.artstation.com/yourname",
                    "inputmode": "url",
                }
            ),
            "behance_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 200,
                    "placeholder": "https://www.behance.net/yourname",
                    "inputmode": "url",
                }
            ),
            "linkedin_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 200,
                    "placeholder": "https://www.linkedin.com/in/yourname",
                    "inputmode": "url",
                }
            ),
            "resume": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 10,
                    "placeholder": "## Experience\n\n- 2024–present: Concept designer at …\n\n## Skills\n\nBlender, Photoshop, …",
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

    def clean(self):
        cleaned = super().clean()
        for field_name in (
            "website",
            "instagram_url",
            "artstation_url",
            "behance_url",
            "linkedin_url",
        ):
            value = (cleaned.get(field_name) or "").strip()
            if not value:
                cleaned[field_name] = ""
                continue
            parsed = urlsplit(value)
            if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
                self.add_error(
                    field_name,
                    "Enter a valid URL starting with http:// or https://.",
                )
            else:
                cleaned[field_name] = value
        return cleaned

    def clean_resume_file(self):
        resume_file = self.cleaned_data.get("resume_file")
        if not resume_file:
            return resume_file
        # Existing stored files were validated when uploaded; don't touch
        # storage on every profile edit.
        if isinstance(resume_file, FieldFile):
            return resume_file

        name = getattr(resume_file, "name", "") or ""
        ext = os.path.splitext(name)[1].lower()
        if ext != ".pdf":
            raise ValidationError("Resume must be a PDF file.")

        if getattr(resume_file, "size", 0) > settings.MAX_RESUME_SIZE:
            limit_mb = settings.MAX_RESUME_SIZE // (1024 * 1024)
            raise ValidationError(f"Resume PDFs must be {limit_mb} MB or smaller.")

        try:
            resume_file.seek(0)
            header = resume_file.read(5)
            resume_file.seek(0)
        except (OSError, ValueError):
            header = b""
        if header != b"%PDF-":
            raise ValidationError("Resume must be a valid PDF file.")
        return resume_file
