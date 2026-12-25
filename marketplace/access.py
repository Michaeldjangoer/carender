"""Purchase checks shared by marketplace and post views."""

from .models import Order, Product

SELLABLE_POST_KINDS = ("file", "article", "readme")


def product_for_post(post):
    """Return the post's marketplace listing, or None."""
    if post is None:
        return None
    try:
        return post.marketplace_listing
    except Product.DoesNotExist:
        return None


def can_list_post_for_sale(post):
    """Whether the owner can create a public marketplace listing for a post."""
    if post is None or post.kind not in SELLABLE_POST_KINDS:
        return False
    if post.is_draft or post.is_in_private_project:
        return False
    if post.kind == "file":
        return bool(post.project_file)
    return bool(post.body.strip())


def has_purchased(user, product):
    """True only for an authenticated buyer with a paid order."""
    if product is None or not getattr(user, "is_authenticated", False):
        return False
    return Order.objects.filter(
        buyer=user,
        product=product,
        payment_status=Order.PaymentStatus.PAID,
    ).exists()


def can_access_product(user, product):
    """Sellers own their content; buyers unlock it with a paid order."""
    if product is None:
        return True
    if getattr(user, "is_authenticated", False) and user.id == product.seller_id:
        return True
    return has_purchased(user, product)


def can_access_post_content(user, post):
    """Gate post body, file download and 3D model once a listing exists."""
    product = product_for_post(post)
    if product is None:
        return True
    return can_access_product(user, product)
