import os
import uuid
from datetime import date
from urllib.parse import urlsplit

from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator
from django.db import models

from cdsm.validators import HTTP_URL_VALIDATOR

SOCIAL_LINK_FIELDS = (
    ("website", "Website"),
    ("instagram_url", "Instagram"),
    ("artstation_url", "ArtStation"),
    ("behance_url", "Behance"),
    ("linkedin_url", "LinkedIn"),
)


def _is_http_url(value):
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.netloc)


def avatar_upload_path(instance, filename):
    """Collision-free avatar path that keeps the original extension."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"avatars/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


def resume_upload_path(instance, filename):
    """Collision-free resume path; only PDF resumes are accepted by the form."""
    ext = os.path.splitext(filename)[1].lower()
    today = date.today()
    return f"resumes/{today:%Y/%m}/{uuid.uuid4().hex}{ext}"


def _compact_card_number(value):
    return "".join(ch for ch in (value or "") if ch.isdigit())


def mask_bank_card(value):
    """Mask a bank card number so only the last four digits are visible."""
    digits = _compact_card_number(value)
    if not digits:
        return ""
    if len(digits) <= 4:
        return f"**** {digits}"
    return f"**** **** **** {digits[-4:]}"


def mask_bank_iban(value):
    """Mask an IBAN, keeping only the country prefix and last four characters."""
    compact = "".join(ch for ch in (value or "") if ch.isalnum()).upper()
    if not compact:
        return ""
    if len(compact) <= 8:
        return "****"
    return f"{compact[:2]}****{compact[-4:]}"


class Profile(models.Model):
    """Extra public information about a user.

    Kept separate from Django's User model so the MVP can grow (avatar,
    links, bio) without touching auth internals.
    """

    class PaymentMode(models.TextChoices):
        PLATFORM = "platform", "Platform checkout"
        DIRECT_BANK = "direct_bank", "Direct bank transfer"

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    display_name = models.CharField(max_length=80, blank=True)
    headline = models.CharField(max_length=120, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    location = models.CharField(max_length=100, blank=True)
    website = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
    )
    instagram_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="Instagram profile URL, e.g. https://instagram.com/yourname.",
    )
    artstation_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="ArtStation profile URL.",
    )
    behance_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="Behance profile URL.",
    )
    linkedin_url = models.URLField(
        max_length=200,
        blank=True,
        validators=[HTTP_URL_VALIDATOR],
        help_text="LinkedIn profile URL.",
    )
    avatar = models.ImageField(upload_to=avatar_upload_path, blank=True)
    resume = models.TextField(
        blank=True,
        help_text="Markdown resume text (experience, skills, contact).",
    )
    resume_file = models.FileField(
        upload_to=resume_upload_path,
        blank=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text="Optional PDF resume, up to 5 MB.",
    )
    # Marketplace seller payment preferences. Direct bank UI is exposed only
    # when MARKETPLACE_DIRECT_BANK_ENABLED is true.
    payment_mode = models.CharField(
        max_length=20,
        choices=PaymentMode.choices,
        default=PaymentMode.PLATFORM,
    )
    enabled_gateways = models.JSONField(
        default=list,
        blank=True,
        help_text="Gateway names this seller allows; empty means platform default.",
    )
    bank_account_name = models.CharField(max_length=100, blank=True)
    bank_card_number = models.CharField(max_length=32, blank=True)
    bank_iban = models.CharField(max_length=34, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.display_name or self.user.username

    @property
    def name(self):
        return self.display_name or self.user.get_full_name() or self.user.username

    @property
    def initial(self):
        return self.name[:1].upper()

    @property
    def social_links(self):
        """Valid http(s) portfolio/social links for safe template buttons."""
        links = []
        for field_name, label in SOCIAL_LINK_FIELDS:
            value = (getattr(self, field_name) or "").strip()
            if value and _is_http_url(value):
                links.append(
                    {
                        "key": field_name,
                        "label": label,
                        "url": value,
                    }
                )
        return links

    @property
    def has_social_links(self):
        return bool(self.social_links)

    @property
    def has_direct_bank_details(self):
        return bool(
            (self.bank_card_number or "").strip()
            or (self.bank_iban or "").strip()
        )

    @property
    def masked_bank_card(self):
        return mask_bank_card(self.bank_card_number)

    @property
    def masked_bank_iban(self):
        return mask_bank_iban(self.bank_iban)

    @property
    def completeness(self):
        """Small, cache-free checklist used by the profile and edit pages."""
        items = [
            {"key": "avatar", "label": "Avatar", "done": bool(self.avatar)},
            {
                "key": "display_name",
                "label": "Display name",
                "done": bool((self.display_name or "").strip()),
            },
            {
                "key": "headline",
                "label": "Headline",
                "done": bool((self.headline or "").strip()),
            },
            {
                "key": "bio",
                "label": "Bio",
                "done": bool((self.bio or "").strip()),
            },
            {
                "key": "social_link",
                "label": "At least one social link",
                "done": self.has_social_links,
            },
            {
                "key": "resume",
                "label": "Resume",
                "done": bool((self.resume or "").strip() or self.resume_file),
            },
        ]
        completed = sum(1 for item in items if item["done"])
        total = len(items)
        return {
            "items": items,
            "completed": completed,
            "total": total,
            "percentage": round(completed * 100 / total),
            "complete": completed == total,
            "missing": [item["label"] for item in items if not item["done"]],
        }


class Follow(models.Model):
    follower = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="following",
    )
    following = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="followers",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["following", "-created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "following"],
                name="unique_follow",
            ),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("following")),
                name="prevent_self_follow",
            ),
        ]

    def __str__(self):
        return f"{self.follower.username} follows {self.following.username}"
