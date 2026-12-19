from PIL import Image, UnidentifiedImageError
from django import forms
from django.core.exceptions import ValidationError

from .models import Comment, Post
from .validators import (
    PROJECT_FILE_EXTENSIONS,
    validate_image_extension,
    validate_image_size,
)

MAX_IMAGES_PER_POST = 10
INPUT_CLASS = "field-input"


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    """Accepts one or more image files and validates every one of them."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault(
            "widget",
            MultipleFileInput(
                attrs={
                    "accept": "image/*",
                    "multiple": True,
                    "class": "visually-hidden-file",
                }
            ),
        )
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        # The widget returns a list because allow_multiple_selected is True.
        if isinstance(data, (list, tuple)):
            files = [single_clean(item, initial) for item in data]
        elif data:
            files = [single_clean(data, initial)]
        else:
            files = []
        return files


class PostForm(forms.ModelForm):
    images = MultipleImageField(
        required=True,
        label="Design images",
        help_text="Pick one or several renders, sketches or screenshots (JPG, PNG, WebP, GIF).",
    )

    class Meta:
        model = Post
        fields = ("title", "description", "project_file")
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. 1970s Le Mans concept — clay to final render",
                    "maxlength": 150,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 5,
                    "placeholder": "Tell the story behind the design, tools used, inspiration…",
                }
            ),
            "project_file": forms.ClearableFileInput(
                attrs={
                    "id": "id_project_file",
                    "class": "visually-hidden-file",
                    "accept": ",".join(sorted(PROJECT_FILE_EXTENSIONS)),
                }
            ),
        }

    def clean_images(self):
        files = self.cleaned_data.get("images") or []
        if not files:
            raise ValidationError("Please choose at least one image.")
        if len(files) > MAX_IMAGES_PER_POST:
            raise ValidationError(f"Please upload at most {MAX_IMAGES_PER_POST} images at once.")

        errors = []
        for upload in files:
            name = getattr(upload, "name", "file")
            try:
                validate_image_extension(upload)
                validate_image_size(upload)
                # Make sure the bytes really are an image.
                upload.seek(0)
                with Image.open(upload) as img:
                    img.verify()
                upload.seek(0)
            except ValidationError as exc:
                errors.append(f"{name}: {' '.join(exc.messages)}")
            except (UnidentifiedImageError, OSError, ValueError):
                errors.append(f"{name}: this does not look like a valid image file.")

        if errors:
            raise ValidationError(errors)
        return files


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        labels = {"body": "Add a comment"}
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 3,
                    "maxlength": 1000,
                    "placeholder": "Give feedback, ask about tools, or share what you like about this design…",
                }
            )
        }

    def clean_body(self):
        body = self.cleaned_data.get("body", "").strip()
        if not body:
            raise ValidationError("Comment cannot be empty.")
        return body
