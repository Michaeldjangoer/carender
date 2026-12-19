"""Validators shared by several apps."""

from django.core.validators import URLValidator

# Social/profile links and external content links must be http(s) only.
HTTP_URL_VALIDATOR = URLValidator(
    schemes=["http", "https"],
    message="Enter a valid URL starting with http:// or https://.",
)
