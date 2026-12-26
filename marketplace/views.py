import logging
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Page, Paginator
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from cdsm.caching import (
    MARKETPLACE_CACHE,
    CachedPaginator,
    page_cache_timeout,
    versioned_cache_key,
)
from cdsm.ratelimit import rate_limit
from posts.access import can_view_post
from posts.models import Post

from .access import (
    can_access_product,
    can_list_post_for_sale,
    has_purchased,
    product_for_post,
)
from .forms import CourseForm, PostListingForm, SellerPaymentSettingsForm
from .models import Order, Product
from .payments import (
    GatewayError,
    get_active_gateways_for_order,
    registry_summary,
)
from .services import (
    InvalidOrderState,
    MarketplaceError,
    PaymentFailed,
    cancel_order,
    create_order,
    get_commission_rate,
    get_direct_bank_details,
    mark_order_paid,
    seller_uses_direct_bank,
)

logger = logging.getLogger(__name__)

PRODUCTS_PER_PAGE = 12


def _public_products():
    return Product.objects.filter(is_active=True).filter(
        Q(post__isnull=True)
        | (
            Q(post__is_draft=False, post__is_hidden=False)
            & (Q(post__project__isnull=True) | Q(post__project__visibility="public"))
        )
    )


def _product_queryset():
    return Product.objects.select_related(
        "seller",
        "seller__profile",
        "post",
        "post__author",
        "post__author__profile",
        "post__project",
    ).prefetch_related("post__images", "videos")


@require_GET
def marketplace_list(request):
    timeout = page_cache_timeout()
    cache_key = None
    if timeout > 0:
        cache_key = versioned_cache_key(
            MARKETPLACE_CACHE,
            request.GET.get("page", ""),
        )
        payload = cache.get(cache_key)
        if payload is not None:
            ids = payload["ids"]
            if ids:
                products = list(_product_queryset().filter(pk__in=ids))
                by_id = {product.pk: product for product in products}
                products = [by_id[pk] for pk in ids if pk in by_id]
            else:
                products = []
            page_obj = Page(
                products,
                payload["number"],
                CachedPaginator(payload["total"], payload["per_page"]),
            )
            return render(
                request,
                "marketplace/marketplace_list.html",
                {
                    "page_obj": page_obj,
                    "total_products": payload["total"],
                },
            )

    products = (
        _public_products()
        .select_related(
            "seller", "seller__profile", "post", "post__author", "post__author__profile"
        )
        .prefetch_related("post__images", "videos")
    )
    paginator = Paginator(products, PRODUCTS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    total_products = paginator.count
    if timeout > 0 and cache_key is not None:
        cache.set(
            cache_key,
            {
                "ids": [product.pk for product in page_obj.object_list],
                "total": total_products,
                "number": page_obj.number,
                "per_page": PRODUCTS_PER_PAGE,
            },
            timeout,
        )
    return render(
        request,
        "marketplace/marketplace_list.html",
        {
            "page_obj": page_obj,
            "total_products": total_products,
        },
    )


@require_GET
def product_detail(request, pk):
    product = get_object_or_404(_product_queryset(), pk=pk)
    if product.post_id and not can_view_post(request.user, product.post):
        raise Http404("Product not found.")

    is_owner = (
        request.user.is_authenticated and request.user.id == product.seller_id
    )
    purchased = has_purchased(request.user, product)
    has_access = can_access_product(request.user, product)
    if not product.is_active and not has_access:
        raise Http404("Product not found.")

    pending_order = None
    if (
        request.user.is_authenticated
        and not has_access
        and not is_owner
        and product.is_active
    ):
        pending_order = (
            Order.objects.filter(
                buyer=request.user,
                product=product,
                payment_status=Order.PaymentStatus.PENDING,
            )
            .order_by("-created_at")
            .first()
        )

    return render(
        request,
        "marketplace/product_detail.html",
        {
            "product": product,
            "is_owner": is_owner,
            "purchased": purchased,
            "has_access": has_access,
            "pending_order": pending_order,
            "direct_bank": get_direct_bank_details(product),
        },
    )


@login_required
@require_POST
@rate_limit("purchase")
def buy_product(request, pk):
    product = get_object_or_404(Product.objects.select_related("seller", "post"), pk=pk)
    if product.post_id and not can_view_post(request.user, product.post):
        raise Http404("Product not found.")
    try:
        order, created = create_order(request.user, product)
    except MarketplaceError as exc:
        messages.error(request, str(exc))
        return redirect("marketplace:product_detail", pk=product.pk)

    if not created and order.payment_status == Order.PaymentStatus.PAID:
        messages.info(request, "You already own this item.")
        return redirect("marketplace:product_detail", pk=product.pk)

    return redirect("marketplace:checkout", pk=order.pk)


@login_required
def checkout(request, pk):
    order = get_object_or_404(
        Order.objects.select_related("product", "product__seller"),
        pk=pk,
        buyer=request.user,
    )
    if not order.product_id:
        messages.error(request, "This product is no longer available.")
        return redirect("marketplace:list")
    if order.payment_status == Order.PaymentStatus.PAID:
        return redirect("marketplace:product_detail", pk=order.product_id)
    if order.payment_status == Order.PaymentStatus.CANCELLED:
        messages.info(request, "This order was cancelled. You can start a new purchase.")
        return redirect("marketplace:product_detail", pk=order.product_id)

    direct_bank = get_direct_bank_details(order.product)
    available_gateways = []
    gateway_error = ""
    if direct_bank is None:
        try:
            available_gateways = get_active_gateways_for_order(order)
        except GatewayError as exc:
            gateway_error = str(exc)
            logger.error(
                "Payment gateway configuration error for order %s: %s",
                order.pk,
                exc,
            )
        else:
            if not available_gateways:
                gateway_error = (
                    f"No payment gateway is available for {order.currency} payments."
                )

    return render(
        request,
        "marketplace/checkout.html",
        {
            "order": order,
            "direct_bank": direct_bank,
            "available_gateways": available_gateways,
            "gateway_error": gateway_error,
            "mock_gateway": any(
                gateway.name == "mock" for gateway in available_gateways
            ),
        },
    )


@login_required
@require_POST
@rate_limit("purchase")
def pay_order(request, pk):
    order = get_object_or_404(
        Order.objects.select_related("product"), pk=pk, buyer=request.user
    )
    if not order.product_id:
        messages.error(request, "This product is no longer available.")
        return redirect("marketplace:list")
    if seller_uses_direct_bank(order.seller):
        messages.info(
            request,
            "This seller accepts direct bank transfer. Pay them directly using "
            "the bank details on the listing.",
        )
        return redirect("marketplace:product_detail", pk=order.product_id)
    gateway_name = (request.POST.get("gateway") or "").strip() or None
    try:
        order = mark_order_paid(order, gateway_name=gateway_name)
    except GatewayError as exc:
        logger.error(
            "Payment gateway configuration error for order %s: %s",
            order.pk,
            exc,
        )
        messages.error(request, f"Payment unavailable: {exc}")
        return redirect("marketplace:checkout", pk=order.pk)
    except PaymentFailed as exc:
        messages.error(request, f"Payment failed: {exc}")
        return redirect("marketplace:checkout", pk=order.pk)
    except InvalidOrderState as exc:
        messages.error(request, str(exc))
        return redirect("marketplace:checkout", pk=order.pk)

    messages.success(request, "Payment complete — your purchase is ready.")
    return redirect(
        f"{reverse('marketplace:product_detail', kwargs={'pk': order.product_id})}"
        "#purchased-content"
    )


@login_required
@require_POST
def cancel_purchase(request, pk):
    order = get_object_or_404(
        Order.objects.select_related("product"), pk=pk, buyer=request.user
    )
    product_id = order.product_id
    try:
        cancel_order(order)
        messages.info(request, "Your order was cancelled.")
    except InvalidOrderState as exc:
        messages.error(request, str(exc))
    if product_id:
        return redirect("marketplace:product_detail", pk=product_id)
    return redirect("marketplace:list")


@login_required
@require_GET
def seller_dashboard(request):
    paid_filter = Q(orders__payment_status=Order.PaymentStatus.PAID)
    products = list(
        Product.objects.filter(seller=request.user)
        .select_related("post", "post__project")
        .prefetch_related("videos")
        .annotate(
            sales_count=Count("orders", filter=paid_filter, distinct=True),
            gross_sales=Sum("orders__amount", filter=paid_filter),
            platform_fees=Sum("orders__platform_fee", filter=paid_filter),
        )
        .order_by("-created_at")
    )
    for product in products:
        product.net_earnings = (product.gross_sales or Decimal("0.00")) - (
            product.platform_fees or Decimal("0.00")
        )

    paid_orders = Order.objects.filter(
        seller=request.user, payment_status=Order.PaymentStatus.PAID
    )
    totals = paid_orders.aggregate(
        sales_count=Count("id"),
        gross_sales=Sum("amount"),
        platform_fees=Sum("platform_fee"),
    )
    totals["net_earnings"] = (totals["gross_sales"] or Decimal("0.00")) - (
        totals["platform_fees"] or Decimal("0.00")
    )
    recent_sales = (
        paid_orders.select_related("product", "buyer")
        .order_by("-paid_at", "-created_at")[:8]
    )

    direct_bank_enabled = bool(
        getattr(settings, "MARKETPLACE_DIRECT_BANK_ENABLED", False)
    )
    context = {
        "products": products,
        "totals": totals,
        "recent_sales": recent_sales,
        "commission_percent": get_commission_rate() * 100,
        "direct_bank_enabled": direct_bank_enabled,
        "gateway_summary": registry_summary(),
    }
    if direct_bank_enabled:
        context["payment_form"] = SellerPaymentSettingsForm(
            instance=request.user.profile
        )
    return render(request, "marketplace/seller_dashboard.html", context)


@login_required
@require_POST
@rate_limit("upload")
def seller_payment_options(request):
    """Save seller payment preferences only when direct-bank mode is enabled."""
    if not getattr(settings, "MARKETPLACE_DIRECT_BANK_ENABLED", False):
        raise Http404
    form = SellerPaymentSettingsForm(request.POST, instance=request.user.profile)
    if form.is_valid():
        form.save()
        messages.success(request, "Payment options updated.")
    else:
        details = "; ".join(
            f"{field}: {', '.join(errors)}"
            for field, errors in form.errors.items()
        )
        messages.error(request, f"Payment options were not saved: {details}")
    return redirect("marketplace:seller_dashboard")


@login_required
@rate_limit("upload")
def sell_post(request, pk):
    post = get_object_or_404(
        Post.objects.select_related("author", "project", "author__profile"),
        pk=pk,
    )
    if post.author_id != request.user.id:
        raise PermissionDenied("You can only sell your own posts.")
    if not can_view_post(request.user, post):
        raise Http404("Post not found.")
    if post.is_draft:
        messages.error(request, "Publish this post before listing it for sale.")
        return redirect("post_detail", pk=post.pk)
    if not can_list_post_for_sale(post):
        messages.error(
            request,
            "Only 3D files with an uploaded file and written articles can be sold.",
        )
        return redirect("post_detail", pk=post.pk)
    if post.is_in_private_project:
        messages.error(
            request,
            "Move this post to a public project before selling it.",
        )
        return redirect("post_detail", pk=post.pk)

    existing = getattr(post, "marketplace_listing", None)
    if existing is not None:
        return redirect("marketplace:manage_product", pk=existing.pk)

    product = Product(
        seller=request.user,
        post=post,
        kind=Product.Kind.FILE if post.kind == "file" else Product.Kind.ARTICLE,
    )
    if request.method == "POST":
        form = PostListingForm(request.POST, instance=product)
        if form.is_valid():
            product = form.save()
            messages.success(request, "Your item is now listed for sale.")
            return redirect("marketplace:product_detail", pk=product.pk)
    else:
        form = PostListingForm(instance=product)

    return render(
        request,
        "marketplace/post_listing_form.html",
        {
            "form": form,
            "post": post,
            "commission_percent": get_commission_rate() * 100,
        },
    )


@login_required
@rate_limit("upload")
def course_create(request):
    product = Product(seller=request.user, kind=Product.Kind.COURSE)
    if request.method == "POST":
        form = CourseForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            product = form.save(commit=False)
            product.save()
            form.save_videos(product)
            messages.success(request, "Your video course is now listed for sale.")
            return redirect("marketplace:product_detail", pk=product.pk)
    else:
        form = CourseForm(instance=product)

    return render(
        request,
        "marketplace/course_form.html",
        {
            "form": form,
            "product": None,
            "commission_percent": get_commission_rate() * 100,
        },
    )


@login_required
@rate_limit("upload")
def manage_product(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("post", "post__author").prefetch_related("videos"),
        pk=pk,
    )
    if product.seller_id != request.user.id:
        raise PermissionDenied("You can only manage your own listings.")

    form_class = CourseForm if product.is_course else PostListingForm
    if request.method == "POST":
        form = form_class(request.POST, request.FILES, instance=product)
        if form.is_valid():
            product = form.save(commit=False)
            product.save()
            if product.is_course:
                form.save_videos(product)
            messages.success(request, "Your listing was updated.")
            return redirect("marketplace:product_detail", pk=product.pk)
    else:
        form = form_class(instance=product)

    return render(
        request,
        "marketplace/course_form.html" if product.is_course else "marketplace/post_listing_form.html",
        {
            "form": form,
            "product": product,
            "post": product.post if product.post_id else None,
            "commission_percent": get_commission_rate() * 100,
        },
    )
