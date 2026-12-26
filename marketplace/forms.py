import re

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from accounts.models import Profile
from cdsm.validators import HTTP_URL_VALIDATOR

from .models import Product, ProductVideo
from .payments import gateway_choices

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


class SellerPaymentSettingsForm(forms.ModelForm):
    """Seller payment preferences and optional direct-bank transfer details."""

    enabled_gateways = forms.MultipleChoiceField(
        required=False,
        choices=(),
        widget=forms.CheckboxSelectMultiple,
        label="Allowed gateways",
        help_text=(
            "Leave all unchecked to allow the platform default gateways. "
            "Choose specific gateways to restrict which ones buyers can use."
        ),
    )

    class Meta:
        model = Profile
        fields = (
            "payment_mode",
            "enabled_gateways",
            "bank_account_name",
            "bank_card_number",
            "bank_iban",
        )
        widgets = {
            "payment_mode": forms.Select(attrs={"class": INPUT_CLASS}),
            "bank_account_name": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "Name on the bank account",
                    "autocomplete": "name",
                }
            ),
            "bank_card_number": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "e.g. 6037 1234 5678 9012",
                    "inputmode": "numeric",
                    "autocomplete": "off",
                }
            ),
            "bank_iban": forms.TextInput(
                attrs={
                    "class": INPUT_CLASS,
                    "placeholder": "IR...",
                    "autocomplete": "off",
                }
            ),
        }
        labels = {
            "payment_mode": "Payment mode",
            "bank_account_name": "Account holder name",
            "bank_card_number": "Bank card number",
            "bank_iban": "IBAN (optional)",
        }
        help_texts = {
            "payment_mode": (
                "Platform checkout charges the platform commission. Direct "
                "bank transfer shows your bank details to buyers and has 0% "
                "platform commission."
            ),
            "bank_account_name": "Shown to buyers with your bank details.",
            "bank_card_number": "Shown to buyers when direct bank mode is selected; masked in admin.",
            "bank_iban": "Shown to buyers when direct bank mode is selected; masked in admin.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["enabled_gateways"].choices = gateway_choices()
        if self.instance and self.instance.pk and not self.is_bound:
            self.initial["enabled_gateways"] = (
                self.instance.enabled_gateways or []
            )

    def clean_enabled_gateways(self):
        selected = self.cleaned_data.get("enabled_gateways") or []
        valid_names = {name for name, _label in gateway_choices()}
        return [name for name in selected if name in valid_names]

    def clean_bank_card_number(self):
        raw = self.cleaned_data.get("bank_card_number", "")
        compact = re.sub(r"[\s-]+", "", raw)
        if compact and not compact.isdigit():
            raise ValidationError("Use digits only for the card number.")
        if compact and not (12 <= len(compact) <= 19):
            raise ValidationError("Enter a valid card number (12 to 19 digits).")
        return compact

    def clean_bank_iban(self):
        raw = self.cleaned_data.get("bank_iban", "")
        compact = re.sub(r"\s+", "", raw).upper()
        if compact and not compact.isalnum():
            raise ValidationError("Use letters and digits only for the IBAN.")
        if compact and not (15 <= len(compact) <= 34):
            raise ValidationError("Enter a valid IBAN (15 to 34 characters).")
        return compact

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("payment_mode") == Profile.PaymentMode.DIRECT_BANK and not (
            cleaned.get("bank_card_number") or cleaned.get("bank_iban")
        ):
            self.add_error(
                "bank_card_number",
                "Add a bank card number or IBAN for direct bank transfers.",
            )
        return cleaned
