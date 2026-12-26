from decimal import Decimal
from .models import Category, SubCategory, Product
from django.db.models import Prefetch
from .rbac import (
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    ROLE_DELIVERY,
    get_customer_session_user,
    get_delivery_session_user,
    get_role_code,
)

def header_categories(request):
    subcats = (
        SubCategory.objects.filter(is_active=True)
        .only('id', 'subcat_name', 'cat_id')
        .order_by('subcat_name')
    )
    categories = (
        Category.objects.filter(is_active=True)
        .only('id', 'cat_name', 'cat_image')
        .order_by('cat_name')
        .prefetch_related(Prefetch('subcategory_set', queryset=subcats))
    )
    return {
        'header_categories': categories
    }


def cart_summary(request):
    cart = request.session.get('cart', {})
    if not isinstance(cart, dict) or not cart:
        return {
            'cart_count': 0,
            'cart_total': Decimal('0.00'),
        }

    product_ids = list(cart.keys())
    products = Product.objects.filter(id__in=product_ids, is_active=True)

    subtotal = Decimal('0.00')
    count = 0
    for product in products:
        qty = cart.get(str(product.id), 0)
        if qty:
            count += qty
            subtotal += product.pro_price * qty

    return {
        'cart_count': count,
        'cart_total': subtotal,
    }


def auth_popup(request):
    login_popup_message = request.session.pop('login_success_popup', '')
    logout_popup_message = request.session.pop('logout_success_popup', '')
    return {
        'login_success_popup': login_popup_message,
        'logout_success_popup': logout_popup_message,
    }


def role_context(request):
    customer_user = get_customer_session_user(request)
    delivery_user = get_delivery_session_user(request)
    # Prefer delivery session on delivery panel URLs to avoid cross-session identity mix.
    if request.path.startswith('/delivery/'):
        active_user = delivery_user or customer_user
    else:
        active_user = customer_user or delivery_user
    role_code = get_role_code(active_user) if active_user else None
    return {
        'current_user_role': role_code,
        'is_admin_role': role_code == ROLE_ADMIN,
        'is_customer_role': role_code == ROLE_CUSTOMER,
        'is_delivery_role': role_code == ROLE_DELIVERY,
    }
