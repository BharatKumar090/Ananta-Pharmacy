from functools import wraps

from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from .models import User

ROLE_ADMIN = "ADMIN"
ROLE_DELIVERY = "DELIVERY"
ROLE_CUSTOMER = "CUSTOMER"
ROLE_UNKNOWN = "UNKNOWN"

ROLE_NAME_ALIASES = {
    "admin": ROLE_ADMIN,
    "administrator": ROLE_ADMIN,
    "staff": ROLE_ADMIN,
    "superuser": ROLE_ADMIN,
    "delivery": ROLE_DELIVERY,
    "delivery person": ROLE_DELIVERY,
    "delivery partner": ROLE_DELIVERY,
    "delivery_partner": ROLE_DELIVERY,
    "deliverypartner": ROLE_DELIVERY,
    "customer": ROLE_CUSTOMER,
    "user": ROLE_CUSTOMER,
}


def normalize_role_name(role_name):
    key = (role_name or "").strip().lower()
    return ROLE_NAME_ALIASES.get(key, ROLE_UNKNOWN)


def get_role_code(user):
    if not user:
        return ROLE_UNKNOWN
    if getattr(user, "is_superuser", False):
        return ROLE_ADMIN
    role_name = getattr(getattr(user, "role_id", None), "role_name", "")
    return normalize_role_name(role_name)


def get_customer_session_user(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return User.objects.select_related("role_id").filter(id=user_id, is_active=True).first()


def get_delivery_session_user(request):
    user_id = request.session.get("delivery_user_id")
    if not user_id:
        return None
    user = User.objects.select_related("role_id").filter(id=user_id, is_active=True).first()
    if get_role_code(user) != ROLE_DELIVERY:
        return None
    return user


def user_has_any_role(user, allowed_roles):
    return get_role_code(user) in set(allowed_roles or [])


def role_required(
    *allowed_roles,
    session_key="user_id",
    login_url_name="login",
    login_role_hint=None,
    forbid_instead_of_redirect=False,
):
    """
    Session-based RBAC decorator for non-Django-auth panel views.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user_id = request.session.get(session_key)
            if not user_id:
                target = reverse(login_url_name)
                if login_role_hint:
                    target = f"{target}?role={login_role_hint}&next={request.get_full_path()}"
                return redirect(target)

            user = User.objects.select_related("role_id").filter(id=user_id, is_active=True).first()
            if not user:
                request.session.pop(session_key, None)
                return redirect(reverse(login_url_name))

            request.rbac_user = user
            role_code = get_role_code(user)
            if role_code not in set(allowed_roles):
                if forbid_instead_of_redirect:
                    return HttpResponseForbidden("You do not have permission to access this page.")
                messages.error(request, "You are not authorized to access this page.")
                if role_code == ROLE_DELIVERY:
                    return redirect(reverse("delivery_dashboard"))
                return redirect(reverse("home"))

            request.rbac_role = role_code
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def customer_role_required(view_func):
    return role_required(ROLE_CUSTOMER, ROLE_ADMIN)(view_func)


def delivery_role_required(view_func):
    return role_required(
        ROLE_DELIVERY,
        session_key="delivery_user_id",
        login_url_name="delivery_login",
        login_role_hint="delivery",
    )(view_func)


def admin_role_required(view_func):
    """
    Allows Django-admin authenticated users or session users with ADMIN role.
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if getattr(request, "user", None) and request.user.is_authenticated and request.user.is_staff:
            return view_func(request, *args, **kwargs)

        user = get_customer_session_user(request)
        if user and get_role_code(user) == ROLE_ADMIN:
            request.rbac_user = user
            request.rbac_role = ROLE_ADMIN
            return view_func(request, *args, **kwargs)

        messages.error(request, "Admin access required.")
        return redirect(reverse("login"))

    return _wrapped


def scope_orders_for_user(queryset, user):
    role_code = get_role_code(user)
    if role_code == ROLE_ADMIN:
        return queryset
    if role_code == ROLE_DELIVERY:
        return queryset.filter(delivery_user=user)
    if role_code == ROLE_CUSTOMER:
        return queryset.filter(u_id=user)
    return queryset.none()


def scope_users_for_user(queryset, user):
    role_code = get_role_code(user)
    if role_code == ROLE_ADMIN:
        return queryset
    if role_code in {ROLE_CUSTOMER, ROLE_DELIVERY}:
        return queryset.filter(id=getattr(user, "id", None))
    return queryset.none()
