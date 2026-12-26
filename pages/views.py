from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from cdsm.ratelimit import rate_limit

from .forms import ContactForm

DEFAULT_CONTACT_EMAIL = "contact@carender.example"


def _contact_email():
    email = str(getattr(settings, "CONTACT_EMAIL", "") or "").strip()
    return email or DEFAULT_CONTACT_EMAIL


def about(request):
    return render(
        request,
        "pages/about.html",
        {"contact_email": _contact_email()},
    )


@rate_limit("contact")
def contact(request):
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Thanks for your message. We'll get back to you as soon as we can.",
            )
            return redirect("contact")
    else:
        form = ContactForm()
    return render(
        request,
        "pages/contact.html",
        {"form": form, "contact_email": _contact_email()},
    )
