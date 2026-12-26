from decimal import Decimal
from datetime import timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, F, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    LowStockAlert,
    Order,
    OrderReturnRequest,
    Product,
    User,
    User_Role,
)
from .rbac import (
    ROLE_DELIVERY,
    customer_role_required,
    get_customer_session_user,
    get_delivery_session_user,
    get_role_code,
)


def _session_user(request):
    return get_customer_session_user(request)





@require_POST
@customer_role_required
def request_order_return(request, order_uid):
    user = _session_user(request)
    if not user:
        return redirect('login')
    order = get_object_or_404(Order.objects.select_related('status_id'), order_uid=order_uid, u_id=user)

    allowed_statuses = {'Delivered', 'Completed'}
    if order.status_name not in allowed_statuses:
        messages.error(request, 'Return can be requested only for delivered orders.')
        return redirect('order_detail', order_uid=order_uid)

    delivered_at = order.delivered_at or order.status_updated_at or order.order_date
    if delivered_at:
        return_deadline = delivered_at + timedelta(days=2)
        if timezone.now() > return_deadline:
            messages.error(
                request,
                f"Return window closed. Returns are allowed within 2 days of delivery (until {return_deadline:%d %b %Y, %I:%M %p}).",
            )
            return redirect('order_detail', order_uid=order_uid)

    existing = OrderReturnRequest.objects.filter(order=order, user=user).exclude(
        status=OrderReturnRequest.ReturnStatus.REJECTED
    ).first()
    if existing:
        messages.info(request, 'Return request already exists for this order.')
        return redirect('order_detail', order_uid=order_uid)

    reason = (request.POST.get('reason') or '').strip()
    if len(reason) < 10:
        messages.error(request, 'Please provide at least 10 characters in return reason.')
        return redirect('order_detail', order_uid=order_uid)

    OrderReturnRequest.objects.create(order=order, user=user, reason=reason)
    messages.success(request, 'Return request submitted successfully.')
    return redirect('order_detail', order_uid=order_uid)


@customer_role_required
def my_return_requests(request):
    user = _session_user(request)
    if not user:
        return redirect('login')
    returns = OrderReturnRequest.objects.filter(user=user).select_related('order').order_by('-requested_at')
    return render(request, 'account/returns.html', {'return_requests': returns, 'active_tab': 'orders', 'user': user})


@staff_member_required
def admin_analytics_dashboard(request):
    orders = Order.objects.select_related('status_id')
    delivered_filter = Q(status_id__status_name__in=['Delivered', 'Completed'])
    pending_delivery_filter = Q(status_id__status_name__in=['Confirmed', 'Processing', 'Picked Up', 'Shipped', 'Out for Delivery'])
    summary = {
        'total_orders': orders.count(),
        'total_revenue': orders.filter(delivered_filter).aggregate(total=Sum('final_amount'))['total'] or Decimal('0.00'),
        'pending_deliveries': orders.filter(pending_delivery_filter).count(),
        'delivered_orders': orders.filter(delivered_filter).count(),
        'low_stock_products': Product.objects.filter(stock_quantity__lte=0).count()
        + Product.objects.filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold')).count(),
    }
    latest_low_stock = LowStockAlert.objects.select_related('product').order_by('-created_at')[:20]
    return render(request, 'admin_reports/analytics.html', {'summary': summary, 'latest_low_stock': latest_low_stock})


def delivery_dashboard_data(request):
    user = get_delivery_session_user(request) or _session_user(request)
    if not user:
        return JsonResponse({'ok': False, 'message': 'Unauthorized'}, status=401)

    if get_role_code(user) != ROLE_DELIVERY:
        return JsonResponse({'ok': False, 'message': 'Forbidden'}, status=403)

    assigned = Order.objects.filter(delivery_user=user)
    payload = {
        'ok': True,
        'assigned_orders': assigned.count(),
        'out_for_delivery_orders': assigned.filter(status_id__status_name__iexact='Out for Delivery').count(),
        'delivered_orders_history': assigned.filter(status_id__status_name__in=['Delivered', 'Completed']).count(),
    }
    return JsonResponse(payload)
