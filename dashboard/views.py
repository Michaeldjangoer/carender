"""Staff-only admin dashboard: metrics, moderation and contact management."""

from datetime import timedelta
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from marketplace.models import Order, Product
from marketplace.payments import registry_summary
from marketplace.payments.registry import enabled_gateway_names
from pages.models import ContactMessage
from posts.models import Post
from projects.models import Project

RECENT_LIMIT = 20
CONTACTS_PER_PAGE = 20


def staff_required(view_func):
    """Allow active staff; redirect anonymous users to login, 403 others.

    The check runs before the view (and before method checks) so non-staff
    never reach dashboard data or toggle behaviour.
    """

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_staff:
            raise PermissionDenied("Staff access is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


def _money_display(amount, currency):
    value = amount or Decimal("0.00")
    if currency == Product.Currency.TOMAN:
        return f"{value:,.0f} Toman"
    return f"{currency} {value:,.2f}"


def _paid_sales_metrics():
    """Gross/fee/net paid sales grouped by currency, plus safe overall totals."""
    paid_orders = Order.objects.filter(payment_status=Order.PaymentStatus.PAID)
    totals = paid_orders.aggregate(
        gross=Sum("amount"),
        fees=Sum("platform_fee"),
    )
    gross_total = totals["gross"] or Decimal("0.00")
    fees_total = totals["fees"] or Decimal("0.00")
    net_total = gross_total - fees_total

    rows = {}
    for code in (Product.Currency.USD, Product.Currency.TOMAN):
        rows[code] = {
            "currency": code,
            "order_count": 0,
            "gross": Decimal("0.00"),
            "fees": Decimal("0.00"),
            "net": Decimal("0.00"),
        }
    currency_rows = (
        paid_orders.values("currency")
        .annotate(
            order_count=Count("id"),
            gross=Sum("amount"),
            fees=Sum("platform_fee"),
        )
        .order_by("currency")
    )
    for row in currency_rows:
        code = row["currency"] or Product.Currency.USD
        gross = row["gross"] or Decimal("0.00")
        fees = row["fees"] or Decimal("0.00")
        rows[code] = {
            "currency": code,
            "order_count": row["order_count"],
            "gross": gross,
            "fees": fees,
            "net": gross - fees,
        }

    sales_rows = []
    for code in sorted(rows):
        row = rows[code]
        row["gross_display"] = _money_display(row["gross"], row["currency"])
        row["fees_display"] = _money_display(row["fees"], row["currency"])
        row["net_display"] = _money_display(row["net"], row["currency"])
        sales_rows.append(row)

    return {
        "sales_by_currency": sales_rows,
        "gross_total": gross_total,
        "platform_fees_total": fees_total,
        "net_earnings_estimate": net_total,
    }


def _health_diagnostics():
    """Read-only configuration booleans; never exposes secret values."""
    gateway_summary = registry_summary()
    mock_only = not enabled_gateway_names()

    cache_url = str(getattr(settings, "CACHE_URL", "") or "").strip()
    cache_configured = bool(cache_url)

    email_backend = str(getattr(settings, "EMAIL_BACKEND", "") or "").strip()
    email_host = str(getattr(settings, "EMAIL_HOST", "") or "").strip().lower()
    smtp_configured = (
        "smtp" in email_backend.lower()
        and bool(email_host)
        and email_host not in {"localhost", "127.0.0.1", "::1"}
    )

    return {
        "gateway_summary": gateway_summary,
        "mock_only": mock_only,
        "cache_configured": cache_configured,
        "smtp_configured": smtp_configured,
        "serve_media": bool(getattr(settings, "SERVE_MEDIA", False)),
    }


def _safe_next_url(request):
    next_url = (request.POST.get("next") or "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""


def _redirect_back(request, fallback_name, *args):
    next_url = _safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect(fallback_name, *args)


@staff_required
@require_GET
def index(request):
    now = timezone.now()
    week_ago = now - timedelta(days=7)

    user_stats = User.objects.aggregate(
        total=Count("id"),
        new_7d=Count("id", filter=Q(date_joined__gte=week_ago)),
    )
    post_stats = Post.objects.aggregate(
        total=Count("id"),
        published=Count("id", filter=Q(is_draft=False)),
        drafts=Count("id", filter=Q(is_draft=True)),
        hidden=Count("id", filter=Q(is_hidden=True)),
    )
    project_stats = Project.objects.aggregate(
        total=Count("id"),
        public=Count("id", filter=Q(visibility=Project.Visibility.PUBLIC)),
        private=Count("id", filter=Q(visibility=Project.Visibility.PRIVATE)),
    )
    product_stats = Product.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_active=True)),
        inactive=Count("id", filter=Q(is_active=False)),
    )
    order_stats = Order.objects.aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(payment_status=Order.PaymentStatus.PENDING)),
        paid=Count("id", filter=Q(payment_status=Order.PaymentStatus.PAID)),
        cancelled=Count("id", filter=Q(payment_status=Order.PaymentStatus.CANCELLED)),
    )
    contact_stats = ContactMessage.objects.aggregate(
        total=Count("id"),
        open=Count("id", filter=Q(is_handled=False)),
    )
    metrics = {
        "users_total": user_stats["total"],
        "users_new_7d": user_stats["new_7d"],
        "posts_total": post_stats["total"],
        "posts_published": post_stats["published"],
        "posts_drafts": post_stats["drafts"],
        "posts_hidden": post_stats["hidden"],
        "projects_total": project_stats["total"],
        "projects_public": project_stats["public"],
        "projects_private": project_stats["private"],
        "products_total": product_stats["total"],
        "products_active": product_stats["active"],
        "products_inactive": product_stats["inactive"],
        "orders_total": order_stats["total"],
        "orders_pending": order_stats["pending"],
        "orders_paid": order_stats["paid"],
        "orders_cancelled": order_stats["cancelled"],
        "contacts_total": contact_stats["total"],
        "contacts_open": contact_stats["open"],
    }
    metrics.update(_paid_sales_metrics())

    recent_users = list(
        User.objects.order_by("-date_joined", "-id")[:RECENT_LIMIT]
    )
    recent_posts = list(
        Post.objects.select_related("author", "project")
        .order_by("-created_at", "-id")[:RECENT_LIMIT]
    )
    recent_orders = list(
        Order.objects.select_related("buyer", "seller", "product")
        .order_by("-created_at", "-id")[:RECENT_LIMIT]
    )
    recent_contacts = list(
        ContactMessage.objects.order_by("-created_at", "-id")[:RECENT_LIMIT]
    )
    recent_paid_orders = list(
        Order.objects.filter(payment_status=Order.PaymentStatus.PAID)
        .select_related("buyer", "seller", "product")
        .order_by("-paid_at", "-created_at", "-id")[:RECENT_LIMIT]
    )
    products = list(
        Product.objects.select_related("seller", "post", "post__project")
        .order_by("-created_at", "-id")
    )

    return render(
        request,
        "dashboard/index.html",
        {
            "metrics": metrics,
            "diagnostics": _health_diagnostics(),
            "recent_users": recent_users,
            "recent_posts": recent_posts,
            "recent_orders": recent_orders,
            "recent_contacts": recent_contacts,
            "recent_paid_orders": recent_paid_orders,
            "products": products,
        },
    )


@staff_required
@require_POST
def toggle_post_hidden(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author"), pk=pk
    )
    post.is_hidden = not post.is_hidden
    post.save(update_fields=["is_hidden"])
    if post.is_hidden:
        messages.success(
            request,
            f'Post "{post.title}" is now hidden by moderator. Only its author can see it.',
        )
    else:
        messages.success(
            request,
            f'Post "{post.title}" is visible to the public again.',
        )
    return _redirect_back(request, "dashboard:index")


@staff_required
@require_POST
def toggle_product_active(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("seller", "post"), pk=pk
    )
    product.is_active = not product.is_active
    product.save(update_fields=["is_active"])
    if product.is_active:
        messages.success(
            request, f'Listing "{product.display_title}" is active again.'
        )
    else:
        messages.info(
            request, f'Listing "{product.display_title}" was deactivated.'
        )
    return _redirect_back(request, "dashboard:index")


def _contact_filters(request):
    q = request.GET.get("q", "").strip()[:100]
    email = request.GET.get("email", "").strip()[:100]
    subject = request.GET.get("subject", "").strip()[:100]
    status = request.GET.get("status", "").strip().lower()
    if status not in {"open", "handled"}:
        status = ""
    if not status:
        handled_param = request.GET.get("handled", "").strip().lower()
        if handled_param in {"0", "false", "no"}:
            status = "open"
        elif handled_param in {"1", "true", "yes"}:
            status = "handled"
    date_from_raw = request.GET.get("date_from", "").strip()[:10]
    date_to_raw = request.GET.get("date_to", "").strip()[:10]
    date_from = parse_date(date_from_raw) if date_from_raw else None
    date_to = parse_date(date_to_raw) if date_to_raw else None
    return {
        "q": q,
        "email": email,
        "subject": subject,
        "status": status,
        "date_from": date_from,
        "date_to": date_to,
        "date_from_raw": date_from_raw,
        "date_to_raw": date_to_raw,
    }


@staff_required
@require_GET
def contact_list(request):
    filters = _contact_filters(request)
    contacts = ContactMessage.objects.all()
    if filters["status"] == "open":
        contacts = contacts.filter(is_handled=False)
    elif filters["status"] == "handled":
        contacts = contacts.filter(is_handled=True)
    if filters["q"]:
        q = filters["q"]
        contacts = contacts.filter(
            Q(name__icontains=q)
            | Q(email__icontains=q)
            | Q(subject__icontains=q)
        )
    if filters["email"]:
        contacts = contacts.filter(email__icontains=filters["email"])
    if filters["subject"]:
        contacts = contacts.filter(subject__icontains=filters["subject"])
    if filters["date_from"]:
        contacts = contacts.filter(created_at__date__gte=filters["date_from"])
    if filters["date_to"]:
        contacts = contacts.filter(created_at__date__lte=filters["date_to"])
    contacts = contacts.order_by("-created_at", "-id")

    paginator = Paginator(contacts, CONTACTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/contact_list.html",
        {
            "page_obj": page_obj,
            "total_contacts": paginator.count,
            "filters": filters,
            "is_filtered": bool(
                filters["q"]
                or filters["email"]
                or filters["subject"]
                or filters["status"]
                or filters["date_from"]
                or filters["date_to"]
            ),
        },
    )


@staff_required
@require_GET
def contact_detail(request, pk):
    contact = get_object_or_404(ContactMessage, pk=pk)
    return render(
        request,
        "dashboard/contact_detail.html",
        {"contact": contact},
    )


@staff_required
@require_POST
def toggle_contact_handled(request, pk):
    contact = get_object_or_404(ContactMessage, pk=pk)
    contact.is_handled = not contact.is_handled
    contact.save(update_fields=["is_handled"])
    if contact.is_handled:
        messages.success(
            request, f'Marked "{contact.subject}" as handled.'
        )
    else:
        messages.info(
            request, f'Marked "{contact.subject}" as open again.'
        )
    return _redirect_back(
        request, "dashboard:contact_detail", contact.pk
    )
