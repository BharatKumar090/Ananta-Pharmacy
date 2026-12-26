import random
import string
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.core.files.storage import default_storage
from django.db.models import Q, Sum
from django.utils.dateparse import parse_date
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.conf import settings

from anantaapp.models import (
    EmailOTP,
    Order,
    Order_Item,
    Order_Status,
    OrderTracking,
    Payment,
    Prescription,
    User,
    User_Role,
)
from anantaapp.notifications import notify_delivery_otp_generated, notify_order_status_changed
from anantaapp.views import (
    ALLOWED_IDENTITY_PROOF_MIME_TYPES,
    ALLOWED_IDENTITY_PROOF_TYPES,
    MAX_IDENTITY_PROOF_SIZE_MB,
    generate_otp,
    send_otp_email,
)

from .decorators import delivery_role_required
from .forms import (
    DeliveryPasswordForm,
    DeliveryProfileForm,
    DeliveryStatusUpdateForm,
)

DELIVERY_OTP_VALIDITY = timedelta(minutes=2)


def _delivery_role():
    role, _ = User_Role.objects.get_or_create(role_name='Delivery Person')
    return role


def _delivery_role_ids():
    primary_role = _delivery_role()
    role_ids = list(
        User_Role.objects.filter(
            Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
        ).values_list('id', flat=True)
    )
    if primary_role.id not in role_ids:
        role_ids.append(primary_role.id)
    return role_ids


def _password_matches(raw_password, stored_password):
    if not stored_password:
        return False
    raw_candidates = [raw_password]
    raw_stripped = (raw_password or '').strip()
    if raw_stripped != raw_password:
        raw_candidates.append(raw_stripped)

    stored_candidates = [stored_password]
    stored_stripped = (stored_password or '').strip()
    if stored_stripped != stored_password:
        stored_candidates.append(stored_stripped)

    for raw in raw_candidates:
        for stored in stored_candidates:
            if stored == raw:
                return True
            try:
                if check_password(raw, stored):
                    return True
            except Exception:
                continue
    return False


def _generate_otp():
    return ''.join(random.choices(string.digits, k=6))


def _active_delivery_otp(order, now=None):
    now = now or timezone.now()
    otp = (order.delivery_otp or '').strip()
    created_at = getattr(order, 'delivery_otp_created_at', None)
    if not otp or not created_at:
        return False
    return now <= (created_at + DELIVERY_OTP_VALIDITY)


def _get_delivery_user(request):
    delivery_user_id = request.session.get('delivery_user_id')
    if not delivery_user_id:
        return None
    return User.objects.filter(id=delivery_user_id, role_id_id__in=_delivery_role_ids(), is_active=True).first()


def _delivery_context(request, delivery_user):
    return {
        'delivery_name': delivery_user.u_name,
    }


def _assigned_orders_queryset(delivery_user, include_closed=False):
    qs = Order.objects.filter(
        Q(delivery_user=delivery_user)
    ).select_related('u_id', 'status_id', 'delivery_user').distinct()
    if include_closed:
        return qs
    return qs.exclude(status_id__status_name__in=['Delivered', 'Completed'])


def _status_tone(status_name):
    status = (status_name or '').strip()
    if status in {'Delivered', 'Completed'}:
        return 'success'
    if status in {'Delivery Failed', 'Returned', 'Cancelled'}:
        return 'danger'
    if status == 'Out for Delivery':
        return 'primary'
    if status in {'Assigned', 'Packed', 'Pending', 'Picked Up', 'Pickup'}:
        return 'warn'
    return 'muted'


def _next_delivery_step(order):
    status = (order.status_name or '').strip()
    if status in {'Assigned', 'Packed'} and order.can_transition_to('Picked Up'):
        return 'Pickup', 'Mark Pickup'
    if status in {'Picked Up', 'Pickup', 'Shipped'} and order.can_transition_to('Out for Delivery'):
        return 'Out For Delivery', 'Start Delivery'
    if status == 'Out for Delivery' and order.can_transition_to('Delivered'):
        return 'Delivered', 'Mark Delivered'
    return '', ''


def _normalize_delivery_status(status_name):
    normalized = (status_name or '').strip()
    alias_map = {
        'Pickup': 'Picked Up',
        'Out For Delivery': 'Out for Delivery',
    }
    return alias_map.get(normalized, normalized)


def _display_delivery_status(status_name):
    status = (status_name or '').strip()
    display_alias = {
        'Picked Up': 'Pickup',
        'Out for Delivery': 'Out For Delivery',
    }
    return display_alias.get(status, status)


def _is_locked_status(status_name):
    return (status_name or '').strip() in {'Delivered', 'Completed', 'Delivery Failed', 'Cancelled', 'Returned'}


def _flow_step_status(status_name):
    status = (status_name or '').strip()
    if status in {'Delivered', 'Completed'}:
        return 'Delivered'
    if status in {'Delivery Failed', 'Cancelled', 'Returned'}:
        return 'Out For Delivery'
    if status in {'Out for Delivery'}:
        return 'Out For Delivery'
    if status in {'Picked Up', 'Pickup', 'Shipped'}:
        return 'Pickup'
    if status in {'Pending', 'Confirmed', 'Packed', 'Assigned'}:
        return 'Assigned'
    return ''


def _flow_terminal_status(status_name):
    status = (status_name or '').strip()
    if status in {'Delivery Failed', 'Cancelled', 'Returned'}:
        return status
    return ''


def _allowed_status_values(order):
    base_options = ['Pickup', 'Out For Delivery', 'Delivered', 'Delivery Failed', 'Cancelled', 'Returned']
    if _is_locked_status(order.status_name):
        return []
    allowed = list(base_options)
    current_display = _display_delivery_status(order.status_name)
    if current_display in base_options and current_display not in allowed:
        allowed.insert(0, current_display)
    return allowed


def _prepare_order_cards(order_qs):
    cards = list(order_qs)
    for order in cards:
        next_status, next_label = _next_delivery_step(order)
        map_query = (order.delivery_address or '').replace(' ', '+')
        order.status_tone = _status_tone(order.status_name)
        order.next_step_status = next_status
        order.next_step_label = next_label
        order.can_next_step = bool(next_status)
        order.current_status_display = _display_delivery_status(order.status_name)
        order.flow_step = _flow_step_status(order.status_name)
        order.flow_terminal = _flow_terminal_status(order.status_name)
        order.is_completed = _is_locked_status(order.status_name)
        order.can_update_status = not order.is_completed
        order.allowed_status_values = _allowed_status_values(order)
        order.google_maps_url = f'https://www.google.com/maps/search/?api=1&query={map_query}' if map_query else ''
        order.is_failed = order.status_name in {'Delivery Failed', 'Returned', 'Cancelled'}
        order.is_pending_pickup = order.status_name in {'Assigned', 'Packed', 'Picked Up'}
        order.can_update_payment_status = (order.payment_method or '').strip().upper() == 'COD'
        order.allowed_payment_status_values = ['PENDING', 'VERIFIED', 'FAILED']
    return cards


def _status_obj(status_name, status_code):
    return (
        Order_Status.objects.filter(status_code=status_code).first()
        or Order_Status.objects.filter(status_name=status_name).first()
        or Order_Status.objects.create(status_name=status_name, status_code=status_code, sequence=999, is_active=True)
    )


def _json_order_payload(order):
    return {
        'id': order.id,
        'status_name': order.status_name,
        'status_display': _display_delivery_status(order.status_name),
        'status_tone': _status_tone(order.status_name),
        'flow_step': _flow_step_status(order.status_name),
        'flow_terminal': _flow_terminal_status(order.status_name),
        'can_update_status': not _is_locked_status(order.status_name),
        'allowed_status_values': _allowed_status_values(order),
        'payment_status': (order.payment_status or '').strip().upper(),
        'payment_status_display': (order.payment_status or '').strip().upper(),
        'updated_at': (order.status_updated_at or order.order_date).isoformat() if (order.status_updated_at or order.order_date) else '',
    }


def _unified_delivery_login_url(next_url=''):
    url = reverse('delivery_login')
    if next_url:
        connector = '&' if '?' in url else '?'
        url = f"{url}{connector}next={next_url}"
    return url


def _unified_delivery_register_url():
    return reverse('delivery_register')


def _safe_delivery_next_url(request, fallback):
    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


def delivery_login(request):
    if _get_delivery_user(request):
        return redirect('delivery_dashboard')
    next_url = _safe_delivery_next_url(request, reverse('delivery_dashboard'))

    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''

        if not email or not password:
            messages.error(request, 'Email and password are required.')
            return render(request, 'delivery_panel/login.html', {'email': email, 'next_url': next_url})

        user = User.objects.filter(email__iexact=email).first()
        if not user:
            messages.error(request, 'User not found.')
            return render(request, 'delivery_panel/login.html', {'email': email, 'next_url': next_url})

        if not _password_matches(password, user.password):
            messages.error(request, 'Invalid password.')
            return render(request, 'delivery_panel/login.html', {'email': email, 'next_url': next_url})

        if not user.role_id_id or user.role_id_id not in _delivery_role_ids():
            messages.error(request, 'This account is not registered as Delivery Partner.')
            return render(request, 'delivery_panel/login.html', {'email': email, 'next_url': next_url})

        if not user.email_verified and EmailOTP.objects.filter(user=user, otp_type='registration').exists():
            messages.error(request, 'Please verify your email before logging in.')
            return render(request, 'delivery_panel/login.html', {'email': email, 'next_url': next_url})

        if not user.email_verified:
            user.email_verified = True
            user.save(update_fields=['email_verified'])

        # Keep delivery and customer sessions independent in the same browser.
        request.session['delivery_user_id'] = user.id
        request.session['delivery_user_name'] = user.u_name
        request.session['delivery_user_email'] = user.email
        return render(request, 'delivery_panel/auth_success.html', {
            'message': f'Welcome back, {user.u_name}!',
            'panel_url': next_url,
            'continue_url': reverse('home'),
        })

    return render(request, 'delivery_panel/login.html', {'next_url': next_url})


def delivery_register(request):
    if request.method == 'POST':
        form_data = {
            'u_name': (request.POST.get('u_name') or '').strip(),
            'email': (request.POST.get('email') or '').strip(),
            'contact_no': (request.POST.get('contact_no') or '').strip(),
            'vehicle_type': (request.POST.get('vehicle_type') or '').strip(),
            'license_number': (request.POST.get('license_number') or '').strip(),
            'identity_proof_type': (request.POST.get('identity_proof_type') or '').strip().lower(),
        }
        password = (request.POST.get('password') or '').strip()
        identity_proof_file = request.FILES.get('identity_proof_file')

        if not all([form_data['u_name'], form_data['email'], password, form_data['contact_no'], form_data['vehicle_type'], form_data['license_number'], form_data['identity_proof_type'], identity_proof_file]):
            messages.error(request, 'All fields are required.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        if form_data['identity_proof_type'] not in ALLOWED_IDENTITY_PROOF_TYPES:
            messages.error(request, 'Please select a valid identity proof type.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        if identity_proof_file.size > MAX_IDENTITY_PROOF_SIZE_MB * 1024 * 1024:
            messages.error(request, f'Identity proof must be under {MAX_IDENTITY_PROOF_SIZE_MB}MB.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        if identity_proof_file.content_type not in ALLOWED_IDENTITY_PROOF_MIME_TYPES:
            messages.error(request, 'Identity proof must be a JPG, PNG, or PDF file.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        if User.objects.filter(email__iexact=form_data['email']).exists():
            messages.error(request, 'Email already exists.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        if User.objects.filter(contact_no=form_data['contact_no']).exists():
            messages.error(request, 'Contact number already exists.')
            return render(request, 'delivery_panel/register.html', {'form_data': form_data})

        original_name = identity_proof_file.name or 'identity_proof'
        safe_name = f"{timezone.now().strftime('%Y%m%d%H%M%S')}_{original_name}"
        temp_proof_path = default_storage.save(f"temp_identity_proofs/{safe_name}", identity_proof_file)

        request.session['registration_data'] = {
            'u_name': form_data['u_name'],
            'email': form_data['email'],
            'password': password,
            'contact_no': form_data['contact_no'],
            'vehicle_type': form_data['vehicle_type'],
            'license_number': form_data['license_number'],
            'identity_proof_type': form_data['identity_proof_type'],
            'identity_proof_temp_path': temp_proof_path,
            'role': 'delivery',
        }

        otp = generate_otp()
        if send_otp_email(form_data['email'], otp, 'registration'):
            request.session['registration_otp'] = otp
            request.session['otp_user_email'] = form_data['email']
            request.session['otp_purpose'] = 'registration'
            messages.success(request, 'OTP sent to your email. Please verify to complete registration.')
            return redirect('verify_otp')

        if settings.DEBUG:
            request.session['registration_otp'] = otp
            request.session['otp_user_email'] = form_data['email']
            request.session['otp_purpose'] = 'registration'
            messages.warning(request, f'Email failed. Use OTP {otp} to verify (debug mode).')
            return redirect('verify_otp')

        reg_data = request.session.get('registration_data') or {}
        temp_path = reg_data.get('identity_proof_temp_path')
        if temp_path:
            try:
                default_storage.delete(temp_path)
            except Exception:
                pass
        request.session.pop('registration_data', None)
        messages.error(request, 'Failed to send OTP. Please try again.')
        return render(request, 'delivery_panel/register.html', {'form_data': form_data})

    return render(request, 'delivery_panel/register.html')


def delivery_verify_otp(request):
    return redirect('verify_otp')


@delivery_role_required
def delivery_dashboard(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    assigned_orders = _assigned_orders_queryset(delivery_user)
    all_assigned_orders = _assigned_orders_queryset(delivery_user, include_closed=True)

    total_assigned = assigned_orders.count()
    pending_pickup_count = assigned_orders.filter(
        Q(status_id__status_name__iexact='Assigned') 
        | Q(status_id__status_name__iexact='Packed') 
        | Q(status_id__status_name__iexact='Picked Up') 
        | Q(status_id__status_name__iexact='Pickup')
    ).count()
    out_for_delivery_count = assigned_orders.filter(status_id__status_name__iexact='Out for Delivery').count()
    delivered_today_count = all_assigned_orders.filter(
        status_id__status_name__in=['Delivered', 'Completed'],
        delivered_at__date=timezone.localdate(),
    ).count()
    failed_deliveries_count = assigned_orders.filter(status_id__status_name__iexact='Delivery Failed').count()

    cod_earnings = Payment.objects.filter(
        order__in=all_assigned_orders.filter(status_id__status_name__in=['Delivered', 'Completed']),
        payment_method__iexact='COD',
    ).aggregate(total=Sum('order__final_amount'))['total'] or 0

    recent_orders = _prepare_order_cards(assigned_orders.order_by('-order_date')[:8])
    actionable_orders = [order for order in recent_orders if order.can_next_step]
    daily_target = max(5, total_assigned)
    progress_pct = 0 if daily_target == 0 else min(100, int((delivered_today_count / daily_target) * 100))

    context = {
        **_delivery_context(request, delivery_user),
        'total_assigned': total_assigned,
        'pending_pickup_count': pending_pickup_count,
        'out_for_delivery_count': out_for_delivery_count,
        'delivered_today_count': delivered_today_count,
        'failed_deliveries_count': failed_deliveries_count,
        'cod_earnings': cod_earnings,
        'recent_orders': recent_orders,
        'actionable_orders': actionable_orders,
        'daily_target': daily_target,
        'progress_pct': progress_pct,
    }
    return render(request, 'delivery_panel/dashboard.html', context)


@delivery_role_required
def delivery_orders(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    orders = _prepare_order_cards(_assigned_orders_queryset(delivery_user).order_by('-order_date'))

    context = {
        **_delivery_context(request, delivery_user),
        'orders': orders,
    }
    return render(request, 'delivery_panel/orders.html', context)


@delivery_role_required
def delivery_live_status(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return JsonResponse({'ok': False, 'message': 'Not authenticated.'}, status=401)

    orders = _assigned_orders_queryset(delivery_user).order_by('-order_date')
    payload = [_json_order_payload(order) for order in orders]
    return JsonResponse({'ok': True, 'orders': payload})


@delivery_role_required
def pickup_orders(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    orders = _prepare_order_cards(
        _assigned_orders_queryset(delivery_user).filter(
            Q(status_id__status_name__iexact='Assigned')
            | Q(status_id__status_name__iexact='Packed')
            | Q(status_id__status_name__iexact='Picked Up')
            | Q(status_id__status_name__iexact='Pickup')
        ).order_by('-order_date')
    )
    return render(request, 'delivery_panel/pickup_orders.html', {
        **_delivery_context(request, delivery_user),
        'orders': orders,
    })


@delivery_role_required
def out_for_delivery_orders(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    orders = _prepare_order_cards(_assigned_orders_queryset(delivery_user).filter(
        status_id__status_name__iexact='Out for Delivery'
    ).order_by('-order_date'))
    return render(request, 'delivery_panel/out_for_delivery.html', {
        **_delivery_context(request, delivery_user),
        'orders': orders,
    })


@delivery_role_required
def delivery_history(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    status_filter = (request.GET.get('status') or '').strip()
    date_filter = parse_date((request.GET.get('date') or '').strip())

    orders_qs = _assigned_orders_queryset(delivery_user, include_closed=True).filter(
        status_id__status_name__in=['Delivered', 'Completed', 'Delivery Failed', 'Cancelled', 'Returned']
    ).order_by('-status_updated_at', '-order_date')

    if status_filter:
        orders_qs = orders_qs.filter(status_id__status_name=status_filter)
    if date_filter:
        orders_qs = orders_qs.filter(status_updated_at__date=date_filter)
    orders = _prepare_order_cards(orders_qs)

    return render(request, 'delivery_panel/history.html', {
        **_delivery_context(request, delivery_user),
        'orders': orders,
        'status_filter': status_filter,
        'date_filter': request.GET.get('date') or '',
    })


@delivery_role_required
def delivery_order_detail(request, order_id):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    order = get_object_or_404(_assigned_orders_queryset(delivery_user, include_closed=True), id=order_id)
    next_status, next_label = _next_delivery_step(order)
    map_query = (order.delivery_address or '').replace(' ', '+')
    order.status_tone = _status_tone(order.status_name)
    order.next_step_status = next_status
    order.next_step_label = next_label
    order.can_next_step = bool(next_status)
    order.current_status_display = _display_delivery_status(order.status_name)
    order.flow_step = _flow_step_status(order.status_name)
    order.flow_terminal = _flow_terminal_status(order.status_name)
    order.is_completed = _is_locked_status(order.status_name)
    order.can_update_status = not order.is_completed
    order.allowed_status_values = _allowed_status_values(order)
    order.google_maps_url = f'https://www.google.com/maps/search/?api=1&query={map_query}' if map_query else ''
    order.is_failed = order.status_name in {'Delivery Failed', 'Returned', 'Cancelled'}
    order.is_pending_pickup = order.status_name in {'Assigned', 'Packed', 'Picked Up'}
    order.can_update_payment_status = (order.payment_method or '').strip().upper() == 'COD'
    order.allowed_payment_status_values = ['PENDING', 'VERIFIED', 'FAILED']
    order_items = Order_Item.objects.filter(order_id=order).select_related('pro_id').order_by('id')
    prescription = Prescription.objects.filter(user=order.u_id).order_by('-created_at').first()
    tracking_entries = OrderTracking.objects.filter(order=order).order_by('-updated_at')
    status_options = ['Pickup', 'Out For Delivery', 'Delivered', 'Delivery Failed', 'Cancelled', 'Returned']
    allowed_status_options = [
        name for name in status_options if order.can_transition_to(_normalize_delivery_status(name))
    ]

    return render(request, 'delivery_panel/order_detail.html', {
        **_delivery_context(request, delivery_user),
        'order': order,
        'order_items': order_items,
        'prescription': prescription,
        'tracking_entries': tracking_entries,
        'google_maps_url': order.google_maps_url,
        'allowed_status_options': allowed_status_options,
    })


@delivery_role_required
@require_POST
def update_order_status(request, order_id):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    order = get_object_or_404(_assigned_orders_queryset(delivery_user, include_closed=True), id=order_id)
    previous_status = order.status_name
    prev_payment_status = (order.payment_status or '').strip()
    form = DeliveryStatusUpdateForm(request.POST)

    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'
    if not form.is_valid():
        if is_ajax:
            return JsonResponse({'ok': False, 'message': 'Please provide valid status details.'}, status=400)
        messages.error(request, 'Please provide valid status details.')
        return redirect('delivery_orders')

    status_name = _normalize_delivery_status(form.cleaned_data['status_name'])
    if _is_locked_status(order.status_name):
        if is_ajax:
            return JsonResponse({'ok': False, 'message': 'Finalized orders cannot be modified from delivery panel.'}, status=403)
        messages.error(request, 'Finalized orders cannot be modified from delivery panel.')
        return redirect('delivery_orders')
    if status_name not in {'Picked Up', 'Out for Delivery', 'Delivered', 'Delivery Failed', 'Cancelled', 'Returned'}:
        if is_ajax:
            return JsonResponse({'ok': False, 'message': 'You can only update delivery statuses.'}, status=400)
        messages.error(request, 'You can only update delivery statuses.')
        return redirect('delivery_orders')
    delivery_notes = (form.cleaned_data.get('delivery_notes') or '').strip()
    delivery_otp = (form.cleaned_data.get('delivery_otp') or '').strip()
    selected_payment_status = (form.cleaned_data.get('payment_status') or '').strip().upper()
    delivery_photo = form.cleaned_data.get('delivery_photo')
    now = timezone.now()
    otp_is_active = _active_delivery_otp(order, now=now)

    if status_name in {'Delivered', 'Cancelled'}:
        if status_name == 'Cancelled' and not delivery_notes:
            if is_ajax:
                return JsonResponse({'ok': False, 'message': 'Cancellation reason is required in notes.'}, status=400)
            messages.error(request, 'Cancellation reason is required in notes.')
            return redirect('delivery_orders')
        if not otp_is_active:
            order.delivery_otp = _generate_otp()
            order.delivery_otp_created_at = now
            order.otp_verified = False
            order.save(update_fields=['delivery_otp', 'delivery_otp_created_at', 'otp_verified'])
            notify_delivery_otp_generated(order)
            if is_ajax:
                return JsonResponse(
                    {'ok': False, 'message': 'OTP sent to customer. It is valid for 2 minutes.'},
                    status=400,
                )
            messages.error(request, 'OTP sent to customer. It is valid for 2 minutes.')
            return redirect('delivery_orders')
        if not delivery_otp:
            if is_ajax:
                return JsonResponse({'ok': False, 'message': 'Delivery OTP is required for final status update.'}, status=400)
            messages.error(request, 'Delivery OTP is required for final status update.')
            return redirect('delivery_orders')
        if delivery_otp and order.delivery_otp and delivery_otp != order.delivery_otp:
            if is_ajax:
                return JsonResponse({'ok': False, 'message': 'Invalid delivery OTP.'}, status=400)
            messages.error(request, 'Invalid delivery OTP.')
            return redirect('delivery_orders')

    status_code_map = {
        'Picked Up': 'PICKED_UP',
        'Out for Delivery': 'OUT_DELIVERY',
        'Delivered': 'DELIVERED',
        'Delivery Failed': 'DELIVERY_FAILED',
        'Cancelled': 'CANCELLED',
        'Returned': 'RETURNED',
    }
    status_obj = _status_obj(status_name, status_code_map.get(status_name, f'STATUS_{status_name.upper().replace(" ", "_")}'))
    order.status_id = status_obj
    order.status_updated_at = timezone.now()

    order.cancel_reason = ''
    order.delivery_notes = delivery_notes
    otp_generated = False
    if status_name == 'Out for Delivery':
        if not otp_is_active:
            order.delivery_otp = _generate_otp()
            order.delivery_otp_created_at = now
            order.otp_verified = False
            otp_generated = True
    if delivery_photo:
        order.delivery_photo = delivery_photo
    if status_name in {'Delivered', 'Cancelled'} and delivery_otp:
        order.otp_verified = True
    if status_name == 'Cancelled':
        order.cancel_reason = delivery_notes or 'Cancelled from delivery panel.'

    order._tracking_updated_by = delivery_user.u_name or 'Delivery'
    order._tracking_notes = delivery_notes or 'Status updated from delivery panel.'
    fields_to_update = ['status_id', 'status_updated_at', 'cancel_reason', 'delivery_notes', 'delivery_attempts']
    if status_name == 'Out for Delivery' and otp_generated:
        fields_to_update.extend(['delivery_otp', 'delivery_otp_created_at', 'otp_verified'])
    if delivery_photo:
        fields_to_update.append('delivery_photo')
    if status_name == 'Delivered' and delivery_otp:
        fields_to_update.append('otp_verified')
    fields_to_update.extend(order.sync_status_side_effects())

    if (order.payment_method or '').strip().upper() == 'COD' and selected_payment_status:
        if selected_payment_status not in {'PENDING', 'VERIFIED', 'FAILED'}:
            if is_ajax:
                return JsonResponse({'ok': False, 'message': 'Invalid payment status selected.'}, status=400)
            messages.error(request, 'Invalid payment status selected.')
            return redirect('delivery_orders')
        if (order.payment_status or '').strip().upper() != selected_payment_status:
            order.payment_status = selected_payment_status
            fields_to_update.append('payment_status')

    order.save(update_fields=list(set(fields_to_update)))

    if otp_generated:
        notify_delivery_otp_generated(order)

    if previous_status != status_name:
        notify_order_status_changed(
            order=order,
            previous_status=previous_status,
            new_status=status_name,
            updated_by=delivery_user.u_name or 'Delivery',
            notes=delivery_notes or 'Status updated from delivery panel.',
        )

    payment_status_now = (order.payment_status or '').strip().upper()
    payment_obj, _ = Payment.objects.get_or_create(
        order=order,
        defaults={
            'payment_method': order.payment_method,
            'payment_status': payment_status_now if payment_status_now in {'PENDING', 'VERIFIED', 'FAILED'} else 'PENDING',
        },
    )
    payment_update_fields = []
    if (payment_obj.payment_method or '').strip().upper() != (order.payment_method or '').strip().upper():
        payment_obj.payment_method = order.payment_method
        payment_update_fields.append('payment_method')
    if (payment_obj.payment_status or '').strip().upper() != payment_status_now and payment_status_now in {'PENDING', 'VERIFIED', 'FAILED'}:
        payment_obj.payment_status = payment_status_now
        payment_update_fields.append('payment_status')
    if payment_update_fields:
        payment_obj.save(update_fields=payment_update_fields)

    next_status, next_label = _next_delivery_step(order)
    if is_ajax:
        return JsonResponse({
            'ok': True,
            'message': f'Order #{order.id} status updated to {status_name}.',
            'status_name': status_name,
            'status_display': _display_delivery_status(status_name),
            'status_tone': _status_tone(status_name),
            'next_step_status': next_status,
            'next_step_label': next_label,
            'can_next_step': bool(next_status),
            'can_update_status': not _is_locked_status(status_name),
            'allowed_status_values': _allowed_status_values(order),
            'payment_status': payment_status_now,
            'payment_status_display': payment_status_now,
            'flow_step': _flow_step_status(status_name),
            'flow_terminal': _flow_terminal_status(status_name),
            'updated_at': (order.status_updated_at or timezone.now()).isoformat(),
        })
    messages.success(request, f'Order #{order.id} status updated to {status_name}.')
    return redirect('delivery_orders')


@delivery_role_required
def delivery_profile(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    initial = {
        'u_name': delivery_user.u_name,
        'email': delivery_user.email,
        'contact_no': delivery_user.contact_no,
        'address': delivery_user.address,
    }

    form = DeliveryProfileForm(request.POST or None, delivery_user=delivery_user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        delivery_user = form.save()
        request.session['delivery_user_name'] = delivery_user.u_name
        request.session['delivery_user_email'] = delivery_user.email
        messages.success(request, 'Profile updated successfully.')
        return redirect('delivery_profile')

    assigned_orders = _assigned_orders_queryset(delivery_user, include_closed=True)
    total_deliveries = assigned_orders.filter(status_id__status_name__in=['Delivered', 'Completed']).count()
    failed_deliveries = assigned_orders.filter(status_id__status_name='Delivery Failed').count()
    attempted = total_deliveries + failed_deliveries
    success_rate = round((total_deliveries / attempted) * 100, 1) if attempted else 0

    context = {
        **_delivery_context(request, delivery_user),
        'form': form,
        'assigned_count': assigned_orders.count(),
        'total_deliveries': total_deliveries,
        'failed_deliveries': failed_deliveries,
        'success_rate': success_rate,
    }
    return render(request, 'delivery_panel/profile.html', context)


@delivery_role_required
def delivery_change_password(request):
    delivery_user = _get_delivery_user(request)
    if not delivery_user:
        return redirect(_unified_delivery_login_url(request.get_full_path()))

    form = DeliveryPasswordForm(request.POST or None, delivery_user=delivery_user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Password changed successfully.')
        return redirect('delivery_profile')

    context = {
        **_delivery_context(request, delivery_user),
        'form': form,
    }
    return render(request, 'delivery_panel/change_password.html', context)


@delivery_role_required
def delivery_logout(request):
    request.session.pop('delivery_user_id', None)
    request.session.pop('delivery_user_name', None)
    request.session.pop('delivery_user_email', None)
    messages.success(request, 'Logged out successfully.')
    return redirect(_unified_delivery_login_url())
