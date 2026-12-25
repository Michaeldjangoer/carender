from urllib.parse import urlsplit

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Max

from projects.models import Project

from .models import Comment, Post, PostImage
from .tasks import schedule_post_image_preview
from .validators import (
    PROJECT_FILE_EXTENSIONS,
    validate_image_content,
    validate_image_extension,
    validate_image_size,
)

MAX_IMAGES_PER_POST = 10
INPUT_CLASS = "field-input"


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class ProjectFileInput(forms.ClearableFileInput):
    template_name = "widgets/project_file_input.html"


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
    kind = forms.ChoiceField(
        choices=Post.Kind.choices,
        required=False,
        initial=Post.Kind.RENDER_3D,
        label="Content type",
        widget=forms.Select(attrs={"class": INPUT_CLASS, "id": "id_kind"}),
    )
    project = forms.ModelChoiceField(
        queryset=Project.objects.none(),
        required=False,
        label="Project",
        empty_label="No project (standalone post)",
        widget=forms.Select(attrs={"class": INPUT_CLASS}),
    )
    images = MultipleImageField(
        required=False,
        label="Design images",
        help_text=(
            "JPG, PNG, WebP or GIF, up to 10 files and 15 MB each. Published "
            "3D renders, 2D renders and sketches need at least one image; "
            "drafts can be saved without images. Large images are resized and "
            "converted to WebP in your browser before upload when supported."
        ),
    )

    class Meta:
        model = Post
        fields = (
            "kind",
            "title",
            "description",
            "project",
            "body",
            "video_url",
            "external_url",
            "project_file",
            "is_draft",
        )
        field_order = [
            "kind",
            "title",
            "description",
            "project",
            "body",
            "video_url",
            "external_url",
            "images",
            "project_file",
            "is_draft",
        ]
        labels = {
            "description": "Short description",
            "body": "Article / README content (Markdown)",
            "video_url": "Video link",
            "external_url": "External file link",
            "project_file": "Project file (optional)",
            "is_draft": "Save as draft (only visible to me)",
        }
        help_texts = {
            "body": "Markdown is supported: headings, lists, links, code blocks and tables. HTML is sanitized.",
            "video_url": "External video link only (YouTube, Vimeo, etc.). Must start with http:// or https://.",
            "external_url": "Link to an external 3D file or download, e.g. 3DSky. Must start with http:// or https://.",
            "project_file": ".blend, .fbx, .obj, .glb, .zip and more - up to 200 MB. Images and the project file can be uploaded separately; you can add or replace the project file later by editing the post.",
            "is_draft": "Leave unchecked to publish now: published posts appear in the gallery, search and your profile. Checked drafts are hidden from everyone else and can be published later from Edit post.",
        }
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
                    "rows": 4,
                    "placeholder": "Tell the story behind the work, tools used, inspiration…",
                }
            ),
            "body": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 12,
                    "placeholder": "# Overview\n\nWrite your article or README in Markdown…",
                }
            ),
            "video_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "https://www.youtube.com/watch?v=…",
                    "inputmode": "url",
                }
            ),
            "external_url": forms.URLInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "https://example.com/model",
                    "inputmode": "url",
                }
            ),
            "project_file": ProjectFileInput(
                attrs={
                    "id": "id_project_file",
                    "class": "visually-hidden-file",
                    "accept": ",".join(sorted(PROJECT_FILE_EXTENSIONS)),
                }
            ),
            "is_draft": forms.CheckboxInput(),
        }

    def __init__(self, *args, user=None, locked_project=None, **kwargs):
        self.locked_project = locked_project
        super().__init__(*args, **kwargs)
        if user is not None and "project" in self.fields:
            self.fields["project"].queryset = Project.objects.filter(
                owner=user
            ).order_by("-created_at")
        if locked_project is not None:
            self.fields.pop("project", None)

    def clean_video_url(self):
        return self._clean_http_url(self.cleaned_data.get("video_url", ""))

    def clean_external_url(self):
        return self._clean_http_url(self.cleaned_data.get("external_url", ""))

    @staticmethod
    def _clean_http_url(value):
        value = (value or "").strip()
        if not value:
            return ""
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            raise ValidationError("Enter a valid URL starting with http:// or https://.")
        return value

    def clean_images(self):
        files = self.cleaned_data.get("images") or []
        if len(files) > MAX_IMAGES_PER_POST:
            raise ValidationError(f"Please upload at most {MAX_IMAGES_PER_POST} images at once.")

        errors = []
        for upload in files:
            name = getattr(upload, "name", "file")
            try:
                validate_image_extension(upload)
                validate_image_size(upload)
                validate_image_content(upload)
            except ValidationError as exc:
                errors.append(f"{name}: {' '.join(exc.messages)}")

        if errors:
            raise ValidationError(errors)
        return files

    def clean(self):
        cleaned = super().clean()
        if "kind" in self.errors:
            return cleaned

        # Default to a 3D render when kind is omitted (e.g. older clients).
        kind = cleaned.get("kind") or Post.Kind.RENDER_3D
        cleaned["kind"] = kind

        images = cleaned.get("images") or []
        existing_images = self.instance.images.count() if self.instance.pk else 0
        body = (cleaned.get("body") or "").strip()
        video_url = cleaned.get("video_url") or ""
        external_url = cleaned.get("external_url") or ""
        project_file = cleaned.get("project_file")
        is_draft = bool(cleaned.get("is_draft"))

        # Drafts may be incomplete; publishing enforces kind-specific content.
        if not is_draft:
            if kind in Post.VISUAL_KINDS:
                if existing_images + len(images) < 1:
                    self.add_error("images", "Please choose at least one image.")
            elif kind in Post.BODY_KINDS:
                if not body:
                    message = (
                        "Please write the README content."
                        if kind == Post.Kind.README
                        else "Please write the article content."
                    )
                    self.add_error("body", message)
            elif kind == Post.Kind.VIDEO:
                if not video_url:
                    self.add_error("video_url", "Please paste a link to the video.")
            elif kind == Post.Kind.FILE:
                if (
                    not project_file
                    and not external_url
                    and not images
                    and existing_images < 1
                ):
                    self.add_error(
                        "external_url",
                        "Upload a project file, paste an external download link, or "
                        "choose at least one image. You can add a project file later "
                        "by editing the post.",
                    )

        # Fields that do not belong to the chosen kind are stored empty.
        if kind not in Post.BODY_KINDS:
            cleaned["body"] = ""
        if kind != Post.Kind.VIDEO:
            cleaned["video_url"] = ""
        if kind != Post.Kind.FILE:
            cleaned["external_url"] = ""
        return cleaned

    def save_images(self, post):
        """Attach newly uploaded images to the post, continuing the order."""
        files = self.cleaned_data.get("images") or []
        if not files:
            return []
        current_max = post.images.aggregate(Max("order"))["order__max"]
        start = 0 if current_max is None else current_max + 1
        created = []
        for index, image in enumerate(files, start=start):
            post_image = PostImage.objects.create(post=post, image=image, order=index)
            created.append(post_image)
            schedule_post_image_preview(post_image.pk)
        return created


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
