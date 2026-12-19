from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from cdsm.validators import HTTP_URL_VALIDATOR

from .models import Product, ProductVideo

INPUT_CLASS = "field-input"


def _default_currency():
    value = getattr(settings, "MARKETPLACE_DEFAULT_CURRENCY", Product.Currency.USD)
    return value if value in Product.Currency.values else Product.Currency.USD


class PostListingForm(forms.ModelForm):
    """Price/availability controls for a 3D-file or article listing."""

    class Meta:
        model = Product
        fields = ("price", "currency", "is_active")
        widgets = {
            "price": forms.NumberInput(
                attrs={
                    "class": INPUT_CLASS,
                    "step": "0.01",
                    "min": "0.01",
                    "inputmode": "decimal",
                }
            ),
            "currency": forms.Select(attrs={"class": INPUT_CLASS}),
            "is_active": forms.CheckboxInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.is_bound:
            self.initial["currency"] = _default_currency()


class CourseForm(forms.ModelForm):
    """Create/edit a video course: title, description, price and lesson URLs."""

    video_urls = forms.CharField(
        label="Video links",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": INPUT_CLASS,
                "rows": 6,
                "placeholder": "https://www.youtube.com/watch?v=…\nhttps://vimeo.com/…",
                "inputmode": "url",
            }
        ),
        help_text="One lesson link per line. At least one http(s) link is required.",
    )

    class Meta:
        model = Product
        fields = (
            "title",
            "description",
            "price",
            "currency",
            "cover_image",
            "is_active",
        )
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "maxlength": 150,
                    "placeholder": "e.g. Car design fundamentals",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": INPUT_CLASS,
                    "rows": 5,
                    "placeholder": "What will students learn? Markdown is supported.",
                }
            ),
            "price": forms.NumberInput(
                attrs={
                    "class": INPUT_CLASS,
                    "step": "0.01",
                    "min": "0.01",
                    "inputmode": "decimal",
                }
            ),
            "currency": forms.Select(attrs={"class": INPUT_CLASS}),
            "cover_image": forms.ClearableFileInput(
                attrs={"accept": "image/*"}
            ),
            "is_active": forms.CheckboxInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = True
        self.fields["description"].required = True
        if not self.instance.pk and not self.is_bound:
            self.initial["currency"] = _default_currency()
        if self.instance.pk:
            self.fields["video_urls"].initial = "\n".join(
                self.instance.videos.values_list("url", flat=True)
            )

    def clean_video_urls(self):
        raw = self.cleaned_data.get("video_urls", "")
        urls = [line.strip() for line in raw.splitlines() if line.strip()]
        if not urls:
            raise ValidationError("Add at least one video link.")
        errors = []
        for index, url in enumerate(urls, start=1):
            try:
                HTTP_URL_VALIDATOR(url)
            except ValidationError:
                errors.append(
                    f"Line {index}: enter a valid URL starting with http:// or https://."
                )
        if errors:
            raise ValidationError(errors)
        return urls

    def save_videos(self, product):
        """Replace the course's lesson links with the submitted list."""
        urls = self.cleaned_data.get("video_urls") or []
        product.videos.all().delete()
        ProductVideo.objects.bulk_create(
            [
                ProductVideo(product=product, url=url, order=index)
                for index, url in enumerate(urls)
            ]
        )
