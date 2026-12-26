from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
import os
import re
import random
import csv
import string
import json
import uuid
from io import BytesIO
from datetime import timedelta, date as date_cls
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.urls import reverse
from django.http import Http404
from django.http import JsonResponse
from django.http import HttpResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib import messages, auth
from django.contrib.auth.hashers import make_password, check_password
from django.db.utils import OperationalError
from django.db import transaction
from django.db.models import Q, Sum, Count, Avg, F, Exists, OuterRef, Prefetch, Value
from django.db.models.functions import TruncDate, TruncMonth, Greatest
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.files.base import File
from django.core.files.storage import default_storage
from django.contrib.admin.views.decorators import staff_member_required
from django.conf import settings
from .models import (
	User,
	User_Role,
	HIDDEN_ADMIN_USER_EMAILS,
	HIDDEN_ADMIN_ORDER_UIDS,
	Category,
	SubCategory,
	Product,
	ExpiredProduct,
	Offers,
	EmailOTP,
	
	Contact_Us,
	Order,
	Order_Item,
	Order_Status,
	Payment,
	Feedback,
	Prescription,
	OrderTracking,
	OrderReturnRequest,
	CustomerNotification,
	Cart,
	CartItem,
	CustomerAddress,
	OrderAddress,
	LowStockAlert,
)
from .order_tracking import add_tracking_entry
from .notifications import notify_order_status_changed, send_order_receipt_email
from .rbac import (
	ROLE_ADMIN,
	ROLE_CUSTOMER,
	ROLE_DELIVERY,
	admin_role_required,
	customer_role_required,
	get_customer_session_user,
	get_delivery_session_user,
	get_role_code,
	scope_orders_for_user,
)

GST_RATE_TOTAL = Decimal('0.05')
GST_RATE_CGST = Decimal('0.025')
GST_RATE_SGST = Decimal('0.025')


def _q_money(value):
	return Decimal(value or '0').quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _calculate_gst_for_taxable_amount(taxable_amount):
	base = _q_money(taxable_amount)
	if base <= 0:
		return {
			'taxable_amount': Decimal('0.00'),
			'cgst_amount': Decimal('0.00'),
			'sgst_amount': Decimal('0.00'),
			'tax_amount': Decimal('0.00'),
		}
	tax_amount = _q_money(base * GST_RATE_TOTAL)
	cgst_amount, sgst_amount = _gst_split_from_tax_amount(tax_amount)
	return {
		'taxable_amount': base,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
		'tax_amount': tax_amount,
	}


def _gst_split_from_tax_amount(tax_amount):
	total = _q_money(tax_amount)
	if total <= 0:
		return Decimal('0.00'), Decimal('0.00')
	cgst = (total / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
	sgst = total - cgst
	return _q_money(cgst), _q_money(sgst)


# OTP Utility Functions
def generate_otp():
    """Generate a 6-digit OTP"""
    return ''.join(random.choices(string.digits, k=6))

def send_otp_email(email, otp, purpose):
    """Send OTP email to user"""
    subject = f"Ananta Pharmacy - {purpose.replace('_', ' ').title()} OTP"
    message = f"""
    Hello,

    Your OTP for {purpose.replace('_', ' ')} is: {otp}

    This OTP will expire in 10 minutes.

    If you didn't request this, please ignore this email.

    Best regards,
    Ananta Pharmacy Team
    """
    
    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.EMAIL_HOST_USER,
            recipient_list=[email],
            fail_silently=False,
        )
        return True
    except UnicodeEncodeError as e:
        print(f"Email encoding failed: {e}")
        print("This is likely due to special characters in your Gmail app password.")
        print("Gmail app passwords should contain only letters and numbers.")
        print("Please generate a new app password in Gmail settings.")
        return False
    except Exception as e:
        print(f"Email sending failed: {e}")
        print("Please check your email configuration in settings.py")
        return False

def create_or_update_otp(user, otp_type):
    """Create or update OTP for user"""
    otp = generate_otp()
    expires_at = timezone.now() + timedelta(minutes=10)
    
    # Delete any existing OTP for this user and type
    EmailOTP.objects.filter(user=user, otp_type=otp_type).delete()
    
    # Create new OTP
    email_otp = EmailOTP.objects.create(
        user=user,
        otp=otp,
        otp_type=otp_type,
        expires_at=expires_at
    )
    
    return email_otp

ORDER_STATUS_DEFINITIONS = [
	{"name": "Pending", "code": "PENDING", "seq": 1, "final": False, "desc": "Order received and awaiting processing."},
	{"name": "Confirmed", "code": "CONFIRMED", "seq": 2, "final": False, "desc": "Order confirmed and validated."},
	{"name": "Packed", "code": "PACKED", "seq": 3, "final": False, "desc": "Order packed and ready for assignment."},
	{"name": "Assigned", "code": "ASSIGNED", "seq": 4, "final": False, "desc": "Assigned to delivery partner."},
	{"name": "Out for Delivery", "code": "OUT_DELIVERY", "seq": 5, "final": False, "desc": "Delivery partner is on the way."},
	{"name": "Delivered", "code": "DELIVERED", "seq": 6, "final": True, "desc": "Order delivered successfully."},
	{"name": "Delivery Failed", "code": "DELIVERY_FAILED", "seq": 7, "final": False, "desc": "Delivery attempt failed."},
	{"name": "Cancelled", "code": "CANCELLED", "seq": 8, "final": True, "desc": "Order was cancelled."},
	{"name": "Returned", "code": "RETURNED", "seq": 9, "final": True, "desc": "Order was returned."},
	{"name": "Completed", "code": "COMPLETED", "seq": 10, "final": True, "desc": "Order cycle completed."},
]
ORDER_STATUS_SEQUENCE = [item["name"] for item in ORDER_STATUS_DEFINITIONS if item["name"] not in {"Cancelled", "Returned"}]
TERMINAL_ORDER_STATUSES = [item["name"] for item in ORDER_STATUS_DEFINITIONS if item["final"]]
LEGACY_ORDER_STATUSES = {"Waiting for Prescription", "Processing", "Picked Up", "Shipped"}
MAX_PRODUCT_QTY_PER_ORDER = 25
MAX_IDENTITY_PROOF_SIZE_MB = 5
ALLOWED_IDENTITY_PROOF_TYPES = {'aadhaar', 'pan', 'driving_licence'}
ALLOWED_IDENTITY_PROOF_MIME_TYPES = {'image/jpeg', 'image/png', 'application/pdf'}


def _ensure_order_statuses():
	for item in ORDER_STATUS_DEFINITIONS:
		status_obj, _ = Order_Status.objects.get_or_create(
			status_name=item["name"],
			defaults={
				"status_code": item["code"],
				"status_desc": item["desc"],
				"sequence": item["seq"],
				"is_active": True,
				"is_final": item["final"],
			},
		)
		updated = []
		if not status_obj.status_code:
			status_obj.status_code = item["code"]
			updated.append("status_code")
		if status_obj.sequence != item["seq"]:
			status_obj.sequence = item["seq"]
			updated.append("sequence")
		if status_obj.status_desc != item["desc"]:
			status_obj.status_desc = item["desc"]
			updated.append("status_desc")
		if status_obj.is_final != item["final"]:
			status_obj.is_final = item["final"]
			updated.append("is_final")
		if not status_obj.is_active:
			status_obj.is_active = True
			updated.append("is_active")
		if updated:
			status_obj.save(update_fields=updated)

	Order_Status.objects.filter(status_name__in=LEGACY_ORDER_STATUSES).update(is_active=False)


def _active_status_names():
	return list(
		Order_Status.objects.filter(is_active=True)
		.order_by("sequence", "status_name")
		.values_list("status_name", flat=True)
	)


def _order_tracking_steps(order, completed_statuses=None):
	steps = [
		"Order Placed",
		"Confirmed",
		"Packed",
		"Assigned",
		"Out for Delivery",
		"Delivered",
	]
	completed_statuses = set(completed_statuses or [])
	status_aliases = {
		"Pending": "Order Placed",
		"Waiting for Prescription": "Order Placed",
		"Processing": "Packed",
		"Picked Up": "Assigned",
		"Shipped": "Assigned",
		"Out For Delivery": "Out for Delivery",
		"Completed": "Delivered",
	}

	current = (order.status_name or "Order Placed").strip()
	current = status_aliases.get(current, current)

	completed_normalized = set()
	for status in completed_statuses:
		mapped = status_aliases.get((status or "").strip(), (status or "").strip())
		if mapped in steps:
			completed_normalized.add(mapped)

	done_indexes = [idx for idx, name in enumerate(steps) if name in completed_normalized]
	furthest_done_index = done_indexes[-1] if done_indexes else 0

	if current in steps:
		current_index = max(steps.index(current), furthest_done_index)
	else:
		current_index = furthest_done_index

	result = []
	for idx, name in enumerate(steps):
		result.append({
			"name": name,
			"is_done": idx < current_index,
			"is_current": idx == current_index,
		})
	return result


def _safe_next_url(request, fallback):
	next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
	if not next_url:
		next_url = (request.META.get('HTTP_REFERER') or '').strip()
	if next_url and url_has_allowed_host_and_scheme(
		next_url,
		allowed_hosts={request.get_host()},
		require_https=request.is_secure(),
	):
		return next_url
	return fallback


def _max_qty_for_product(product):
	try:
		stock_qty = int(getattr(product, 'stock_quantity', 0) or 0)
	except (TypeError, ValueError):
		stock_qty = 0
	if getattr(product, 'is_out_of_stock', False) or stock_qty <= 0:
		return 0
	return min(MAX_PRODUCT_QTY_PER_ORDER, stock_qty)


def _is_online_payment_method(value):
	normalized = (value or '').strip().lower()
	return normalized in {'online', 'online payment', 'card', 'upi', 'razorpay'}


def _get_razorpay_client():
	try:
		import razorpay
	except ImportError:
		return None, 'Online payment is temporarily unavailable. Please choose cash on delivery.'

	key_id = (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip()
	key_secret = (getattr(settings, 'RAZORPAY_KEY_SECRET', '') or '').strip()
	if not key_id or not key_secret:
		return None, 'Online payment is not configured. Please choose cash on delivery.'

	return razorpay.Client(auth=(key_id, key_secret)), None


def _create_order_from_checkout(request, items, pricing, has_rx_items):
	if 'user_id' not in request.session:
		raise ValueError('Please log in to place an order.')

	user = User.objects.get(id=request.session['user_id'])
	_ensure_order_statuses()
	first_name = request.POST.get('first_name', '').strip()
	last_name = request.POST.get('last_name', '').strip()
	email = request.POST.get('email', '').strip()
	phone = request.POST.get('phone', '').strip()
	address1 = request.POST.get('address1', '').strip()
	address2 = request.POST.get('address2', '').strip()
	city = request.POST.get('city', '').strip()
	state = request.POST.get('state', '').strip()
	zip_code = request.POST.get('zip', '').strip()
	payment_method = request.POST.get('payment_method', 'COD')
	order_notes = request.POST.get('order_notes', '').strip()
	prescription_option = request.POST.get('prescription_option', 'no')
	doctor_name = request.POST.get('doctor_name', '').strip()
	prescription_file = request.FILES.get('prescription_file')
	if prescription_file and prescription_option != 'yes':
		prescription_option = 'yes'

	if prescription_option == 'yes' and not prescription_file:
		raise ValueError('Please upload a prescription file or select "No prescription to upload".')

	full_name = " ".join([part for part in [first_name, last_name] if part])

	address_parts = [address1, address2, city, state, zip_code]
	delivery_address = ", ".join([part for part in address_parts if part])
	is_online = _is_online_payment_method(payment_method)
	default_payment_status = 'PENDING'

	initial_status_name = "Pending"
	initial_status_code = "PENDING"
	initial_status = (
		Order_Status.objects.filter(status_code=initial_status_code).first()
		or Order_Status.objects.get(status_name=initial_status_name)
	)
	estimated_delivery = timezone.localdate() + timezone.timedelta(days=3)

	with transaction.atomic():
		product_ids = [item['product'].id for item in items]
		products_by_id = {
			product.id: product
			for product in Product.objects.select_for_update().filter(id__in=product_ids)
		}

		for item in items:
			product = products_by_id.get(item['product'].id)
			if not product:
				raise ValueError('One or more products are unavailable.')
			if item['quantity'] > MAX_PRODUCT_QTY_PER_ORDER:
				raise ValueError(f"Maximum allowed quantity for {product.pro_name} is {MAX_PRODUCT_QTY_PER_ORDER}.")
			if product.stock_quantity < item['quantity']:
				raise ValueError(
					f"Insufficient stock for {product.pro_name}. Available: {product.stock_quantity}."
				)

		order = Order.objects.create(
			u_id=user,
			status_id=initial_status,
			order_date=timezone.now(),
			customer_name=full_name or user.u_name,
			customer_email=email or user.email or '',
			amount=pricing['subtotal'],
			discount_amount=pricing['discount_total'],
			delivery_fee=pricing['shipping'],
			tax_amount=pricing['tax_amount'],
			final_amount=pricing['total'],
			order_source='Customer',
			delivery_address=delivery_address or user.address,
			delivery_contact_no=phone or user.contact_no,
			estimated_delivery_date=estimated_delivery,
			payment_method='ONLINE' if is_online else 'COD',
			payment_status=default_payment_status,
			packing_status='Pending',
			delivery_status='Pending',
			cancel_reason=order_notes or "",
			status_updated_at=timezone.now(),
		)

		for item in items:
			product = products_by_id[item['product'].id]
			Order_Item.objects.create(
				order_id=order,
				pro_id=product,
				unit_price=product.pro_price,
				quantity=item['quantity'],
				discount=item.get('line_discount', Decimal('0.00')),
				amount=item.get('line_total_after_discount', item['line_total']),
			)
			product.stock_quantity = max(0, product.stock_quantity - item['quantity'])
			product.is_out_of_stock = product.stock_quantity == 0
			product.save(update_fields=['stock_quantity', 'is_out_of_stock'])

		Payment.objects.create(
			order=order,
			payment_method='ONLINE' if is_online else 'COD',
			payment_status=default_payment_status,
		)

		add_tracking_entry(
			order=order,
			status='Order Placed',
			updated_by='Customer',
			notes='Order created from checkout.',
		)
		if has_rx_items:
			add_tracking_entry(
				order=order,
				status='Pending',
				updated_by='System',
				notes='Prescription verification required for one or more products.',
			)

	if prescription_file:
		requested_medicines = ", ".join([f"{item['product'].pro_name} x {item['quantity']}" for item in items])
		note_parts = []
		if doctor_name:
			note_parts.append(f"Doctor: {doctor_name}")
		if requested_medicines:
			note_parts.append(f"Requested medicines: {requested_medicines}")
		if order_notes:
			note_parts.append(f"Customer note: {order_notes}")
		Prescription.objects.create(
			user=user,
			order=order,
			notes=" | ".join(note_parts),
			prescription_file=prescription_file,
		)
	elif has_rx_items:
		existing_rx = (
			Prescription.objects
			.filter(user=user, order__isnull=True)
			.order_by('-created_at')
			.first()
		)
		if existing_rx:
			existing_rx.order = order
			existing_rx.notes = (existing_rx.notes or '').strip()
			if existing_rx.notes:
				existing_rx.notes += " | "
			existing_rx.notes += "Linked to order without new upload."
			existing_rx.save(update_fields=['order', 'notes', 'updated_at'])

	if not is_online and not has_rx_items:
		confirmed_status = Order_Status.objects.filter(status_name="Confirmed").first()
		if confirmed_status:
			order.status_id = confirmed_status
			order.status_updated_at = timezone.now()
			order.save(update_fields=['status_id', 'status_updated_at'])
			add_tracking_entry(
				order=order,
				status='Confirmed',
				updated_by='System',
				notes='Order auto-confirmed for COD.',
			)

	try:
		send_order_receipt_email(order)
	except Exception:
		pass

	return order, is_online


# Create your views here.


def home(request):
	base_products = Product.objects.filter(
		is_active=True,
		is_out_of_stock=False,
	).select_related("subcat_id__cat_id")

	limit = 8
	now = timezone.now()
	month_ago = now - timedelta(days=30)

	def _ordered_products_from_ids(product_ids, exclude_ids=None):
		exclude_ids = set(exclude_ids or [])
		unique_ids = []
		seen = set()
		for pid in product_ids:
			if pid in seen or pid in exclude_ids:
				continue
			seen.add(pid)
			unique_ids.append(pid)

		product_map = {
			p.id: p for p in base_products.filter(id__in=unique_ids)
		}
		ordered = [product_map[pid] for pid in unique_ids if pid in product_map]

		if len(ordered) < limit:
			fill = list(
				base_products.exclude(id__in=exclude_ids.union({p.id for p in ordered}))
				.order_by("-id")[: limit - len(ordered)]
			)
			ordered.extend(fill)
		return ordered[:limit]

	latest_products = list(base_products.order_by("-id")[:limit])
	used_ids = {p.id for p in latest_products}

	today = timezone.localdate()
	active_offer_qs = _active_offers_queryset(today).filter(
		Q(pro_id_id=OuterRef('pk'))
		| Q(subcat_id_id=OuterRef('subcat_id_id'))
		| Q(cat_id_id=OuterRef('subcat_id__cat_id_id'))
	)
	featured_products = list(
		base_products
		.annotate(has_active_offer=Exists(active_offer_qs))
		.filter(has_active_offer=True)
		.order_by('-id')[:limit]
	)
	featured_products = _ordered_products_from_ids([p.id for p in featured_products], exclude_ids=used_ids)
	used_ids.update(p.id for p in featured_products)

	trending_ids = list(
		Order_Item.objects.filter(
			order_id__order_date__gte=month_ago,
			pro_id__is_active=True,
			pro_id__is_out_of_stock=False,
		)
		.exclude(order_id__status_id__status_name__in=["Cancelled", "Returned"])
		.values("pro_id")
		.annotate(total_qty=Sum("quantity"))
		.order_by("-total_qty", "-pro_id")
		.values_list("pro_id", flat=True)
	)
	trending_products = _ordered_products_from_ids(trending_ids, exclude_ids=used_ids)
	used_ids.update(p.id for p in trending_products)

	top_rated_ids = list(
		Feedback.objects.filter(
			pro_id__isnull=False,
			pro_id__is_active=True,
			pro_id__is_out_of_stock=False,
			rating__isnull=False,
		)
		.values("pro_id")
		.annotate(avg_rating=Avg("rating"), review_count=Count("id"))
		.order_by("-avg_rating", "-review_count", "-pro_id")
		.values_list("pro_id", flat=True)
	)
	top_rated_products = _ordered_products_from_ids(top_rated_ids, exclude_ids=used_ids)
	used_ids.update(p.id for p in top_rated_products)

	best_selling_ids = list(
		Order_Item.objects.filter(
			pro_id__is_active=True,
			pro_id__is_out_of_stock=False,
		)
		.exclude(order_id__status_id__status_name__in=["Cancelled", "Returned"])
		.values("pro_id")
		.annotate(total_qty=Sum("quantity"))
		.order_by("-total_qty", "-pro_id")
		.values_list("pro_id", flat=True)
	)
	best_selling_products = _ordered_products_from_ids(best_selling_ids, exclude_ids=used_ids)

	latest_products = _attach_offers_to_products(latest_products)
	featured_products = _attach_offers_to_products(featured_products)
	trending_products = _attach_offers_to_products(trending_products)
	top_rated_products = _attach_offers_to_products(top_rated_products)
	best_selling_products = _attach_offers_to_products(best_selling_products)

	today_offers = list(
		_active_offers_queryset(today)
		.select_related('pro_id', 'subcat_id', 'cat_id')
		.order_by('-discount_value', 'end_date')[:3]
	)
	def _offer_banner_from_offer(offer_obj, upcoming=False):
		product = offer_obj.pro_id
		if not product and offer_obj.subcat_id_id:
			product = Product.objects.filter(subcat_id=offer_obj.subcat_id, is_active=True).order_by('-id').first()
		if not product and offer_obj.cat_id_id:
			product = Product.objects.filter(subcat_id__cat_id=offer_obj.cat_id, is_active=True).order_by('-id').first()
		if not product:
			return None
		discount = _calculate_offer_discount(product.pro_price, 1, offer_obj)
		return {
			'offer': offer_obj,
			'product': product,
			'discounted_price': (Decimal(product.pro_price) - discount).quantize(Decimal('0.01')),
			'is_upcoming': upcoming,
		}

	offer_banners = [banner for banner in (_offer_banner_from_offer(o) for o in today_offers) if banner]

	upcoming_offers_raw = list(
		Offers.objects
		.filter(is_active=True, start_date__gt=today)
		.select_related('pro_id', 'subcat_id', 'cat_id')
		.order_by('start_date', '-discount_value')[:6]
	)
	upcoming_offers = [
		banner for banner in (_offer_banner_from_offer(o, upcoming=True) for o in upcoming_offers_raw) if banner
	]

	offer_highlight = offer_banners[0] if offer_banners else (upcoming_offers[0] if upcoming_offers else None)
	offer_slider_items = offer_banners[1:] if offer_banners else []
	offer_slider_items.extend(upcoming_offers if offer_highlight not in upcoming_offers else upcoming_offers[1:])
	offer_slides = offer_banners + upcoming_offers

	context = {
		'Products': base_products,
		'latest_products': latest_products,
		'featured_products': featured_products,
		'trending_products': trending_products,
		'top_rated_products': top_rated_products,
		'best_selling_products': best_selling_products,
		'offer_banners': offer_banners,
		'upcoming_offers': upcoming_offers,
		'offer_highlight': offer_highlight,
		'offer_slider_items': offer_slider_items,
		'offer_slides': offer_slides,
		'user_logged_in': 'user_id' in request.session,
		'user_name': request.session.get('user_name', ''),
	}
	return render(request, 'home.html', context)

def about(request):
	return render(request, 'about.html')

def faq(request):
	return render(request, 'faq.html')

def location(request):
	return render(request, 'location.html')

def _news_articles():
	return [
		{
			"slug": "store-temperature-sensitive-medicines",
			"category": "Medicine Safety",
			"title": "How to store temperature-sensitive medicines at home",
			"summary": "Simple rules to keep insulin, drops, and antibiotics effective in changing weather conditions.",
			"date": "12 Feb 2026",
			"details": [
				"Store medicines in a cool and dry place away from direct sunlight.",
				"Do not keep strips and syrups near stoves, windows, or inside parked vehicles.",
				"Use refrigerator storage only when the medicine label specifically requires it.",
				"Always check expiry and packaging condition before use."
			],
		},
		{
			"slug": "monsoon-wellness-checklist",
			"category": "Seasonal Care",
			"title": "Monsoon wellness checklist for families",
			"summary": "Protect your home with hygiene, hydration, and immunity essentials during high infection periods.",
			"date": "09 Feb 2026",
			"details": [
				"Keep ORS, thermometer, antiseptic, and basic fever medicine ready at home.",
				"Drink clean water and avoid uncovered street food in heavy rain periods.",
				"Use mosquito control measures and keep drainage areas clean.",
				"Consult your doctor quickly for persistent fever or dehydration signs."
			],
		},
		{
			"slug": "monthly-refills-bp-sugar",
			"category": "Chronic Care",
			"title": "Best way to plan monthly refills for BP and sugar medicines",
			"summary": "Set reminders, avoid missed doses, and reduce refill delays with a simple monthly routine.",
			"date": "06 Feb 2026",
			"details": [
				"Maintain a fixed refill date each month and order 5-7 days in advance.",
				"Use medicine boxes or phone reminders to track daily doses.",
				"Keep a small emergency backup for chronic medications.",
				"Review your monthly medicine list during every doctor follow-up."
			],
		},
		{
			"slug": "daily-supplements-guide",
			"category": "Nutrition",
			"title": "Daily supplements guide: what to take and when",
			"summary": "Understand common vitamins and minerals, plus the right timing for better absorption.",
			"date": "04 Feb 2026",
			"details": [
				"Take supplements only when recommended by your doctor.",
				"Some vitamins are better taken after meals to improve tolerance.",
				"Avoid combining supplements that may interact unless advised.",
				"Do periodic checks to avoid unnecessary long-term supplementation."
			],
		},
		{
			"slug": "essential-wellness-products-home",
			"category": "Women Health",
			"title": "Essential wellness products every home should keep",
			"summary": "A practical list of hygiene and preventive care products useful for routine health support.",
			"date": "31 Jan 2026",
			"details": [
				"Keep sanitary essentials, gentle hygiene products, and pain-relief basics stocked.",
				"Add iron, calcium, or vitamin support only with medical advice.",
				"Store products in clean, dry cabinets and monitor expiry dates.",
				"Use trusted brands and sealed packaging for better safety."
			],
		},
		{
			"slug": "generic-vs-branded-medicines",
			"category": "Pharmacy Guide",
			"title": "Generic vs branded medicines: what you should know",
			"summary": "Understand quality standards, pricing differences, and when alternatives can be considered.",
			"date": "28 Jan 2026",
			"details": [
				"Generics and branded products may have the same active ingredient.",
				"Pricing can differ based on branding and marketing costs.",
				"Switching should always be done with doctor or pharmacist guidance.",
				"Buy medicines only from licensed pharmacies."
			],
		},
	]

def news(request):
	query = request.GET.get("q", "").strip()
	articles = _news_articles()
	if query:
		q = query.lower()
		articles = [
			item for item in articles
			if q in item["title"].lower() or q in item["summary"].lower() or q in item["category"].lower()
		]
	return render(request, 'news.html', {
		'articles': articles,
		'search_query': query,
		'result_count': len(articles),
	})

def news_detail(request, slug):
	article = next((item for item in _news_articles() if item["slug"] == slug), None)
	if article is None:
		raise Http404("News article not found.")
	return render(request, 'news_detail.html', {'article': article})


def live_search(request):
	query = (request.GET.get('q') or '').strip()
	query = " ".join(query.split())
	if len(query) < 1:
		return JsonResponse({'results': []})

	products_qs = Product.objects.filter(
		is_active=True
	).filter(
		Q(pro_name__icontains=query)
		| Q(pro_code__icontains=query)
		| Q(pro_desc__icontains=query)
		| Q(subcat_id__subcat_name__icontains=query)
		| Q(subcat_id__cat_id__cat_name__icontains=query)
	).select_related('subcat_id', 'subcat_id__cat_id')[:30]

	q_lower = query.lower()
	products = sorted(
		products_qs,
		key=lambda p: (
			0 if p.pro_name.lower().startswith(q_lower) else 1,
			0 if p.pro_code.lower().startswith(q_lower) else 1,
			len(p.pro_name or ''),
			p.pro_name.lower(),
		)
	)[:8]

	results = []
	for item in products:
		results.append({
			'id': item.id,
			'name': item.pro_name,
			'sku': item.pro_code,
			'price': str(item.pro_price),
			'category': item.subcat_id.cat_id.cat_name if item.subcat_id and item.subcat_id.cat_id else '',
			'subcategory': item.subcat_id.subcat_name if item.subcat_id else '',
			'image': item.pro_image.url if item.pro_image else '',
			'url': reverse('product_detail', args=[item.id]),
		})

	return JsonResponse({'results': results})

def privacy_policy(request):
	return render(request, 'privacy_policy.html')

def terms_conditions(request):
	return render(request, 'terms_conditions.html')

def return_refund_policy(request):
	return render(request, 'return_refund_policy.html')

def social_page(request):
	return render(request, 'social_page.html')

def prescription(request):
	if 'user_id' not in request.session:
		messages.error(request, 'Please log in to upload prescription.')
		return redirect('login')

	customer_user = User.objects.filter(id=request.session.get('user_id')).first()
	if not customer_user:
		messages.error(request, 'User session is invalid. Please login again.')
		return redirect('login')

	if request.method == 'POST':
		notes = request.POST.get('notes', '').strip()
		prescription_file = request.FILES.get('prescription_file')

		if not prescription_file:
			messages.error(request, 'Please upload prescription file.')
			return render(request, 'Prescription.html', {
				'form_data': request.POST,
			})

		pending_order = (
			Order.objects
			.filter(u_id=customer_user, status_id__status_name="Waiting for Prescription")
			.exclude(prescriptions__isnull=False)
			.order_by('-order_date')
			.first()
		)
		Prescription.objects.create(
			user=customer_user,
			order=pending_order,
			notes=notes,
			prescription_file=prescription_file,
		)
		messages.success(request, 'Prescription uploaded successfully. Our team will review it soon.')
		return redirect('prescription')

	return render(request, 'Prescription.html')

def wishlist(request):
	wishlist_data = request.session.get('wishlist', {})
	items, subtotal = _build_wishlist_items(wishlist_data)
	return render(request, 'wishlist.html', {
		'wishlist_items': items,
		'wishlist_count': len(items),
		'wishlist_total': subtotal,
	})

def contact(request):
	if request.method == 'POST':
		name = request.POST.get('name', '').strip()
		email = request.POST.get('email', '').strip()
		subject = request.POST.get('subject', '').strip()
		message_text = request.POST.get('message', '').strip()

		if not name or not email or not message_text:
			messages.error(request, 'Please provide name, email and message.')
			return render(request, 'contact.html', {
				'name': name,
				'email': email,
				'subject': subject,
				'message': message_text,
			})

		# Save to Contact_Us table
		Contact_Us.objects.create(
			name=name,
			email=email,
			subject=subject,
			message=message_text
		)

		# Send email to admin
		admin_email = settings.EMAIL_HOST_USER
		admin_subject = f"New Contact Form Submission: {subject}"
		admin_message = f"""
		New contact form submission from Ananta Pharmacy website.

		Name: {name}
		Email: {email}
		Subject: {subject}
		Message: {message_text}

		Please respond to the customer at your earliest convenience.
		"""
		try:
			send_mail(
				subject=admin_subject,
				message=admin_message,
				from_email=settings.EMAIL_HOST_USER,
				recipient_list=[admin_email],
				fail_silently=False,
			)
		except Exception as e:
			print(f"Failed to send contact email to admin: {e}")

		messages.success(request, 'Thank you — your message has been received.')
		return redirect('contact')

	return render(request, 'contact.html')

def product(request):
	Products = Product.objects.filter(is_active=True).select_related('cat_id', 'subcat_id', 'subcat_id__cat_id')
	category_id = request.GET.get('category')
	subcategory_id = request.GET.get('subcategory')
	prescription_filter = (request.GET.get('prescription') or 'all').strip()
	stock_filter = (request.GET.get('stock') or 'any').strip()
	sort_key = (request.GET.get('sort') or 'featured').strip()
	offer_filter = (request.GET.get('offer') or 'all').strip()
	offer_code = (request.GET.get('offer_code') or '').strip()
	offer_id = (request.GET.get('offer_id') or '').strip()
	q = (request.GET.get('q') or request.GET.get('search') or '').strip()
	q = " ".join(q.split())
	selected_subcategory = None

	if subcategory_id:
		selected_subcategory = (
			SubCategory.objects
			.select_related('cat_id')
			.filter(id=subcategory_id, is_active=True)
			.first()
		)
		if selected_subcategory and not category_id:
			category_id = str(selected_subcategory.cat_id_id)

	# text search
	if q:
		search_tokens = q.split(" ")
		for token in search_tokens:
			Products = Products.filter(
				Q(pro_name__icontains=token)
				| Q(pro_desc__icontains=token)
				| Q(pro_code__icontains=token)
				| Q(brand_name__icontains=token)
				| Q(manufacturer_name__icontains=token)
				| Q(salt_composition__icontains=token)
				| Q(pack_size__icontains=token)
				| Q(country_of_origin__icontains=token)
				| Q(subcat_id__subcat_name__icontains=token)
				| Q(subcat_id__cat_id__cat_name__icontains=token)
			)
		Products = Products.distinct()

	if subcategory_id:
		Products = Products.filter(subcat_id_id=subcategory_id)
	elif category_id:
		Products = Products.filter(Q(cat_id_id=category_id) | Q(subcat_id__cat_id_id=category_id))

	if prescription_filter == 'required':
		Products = Products.filter(is_prescription_required=True)
	elif prescription_filter == 'not_required':
		Products = Products.filter(is_prescription_required=False)

	if stock_filter == 'in_stock':
		Products = Products.filter(is_out_of_stock=False, stock_quantity__gt=0)
	elif stock_filter == 'out_of_stock':
		Products = Products.filter(Q(is_out_of_stock=True) | Q(stock_quantity__lte=0))

	today = timezone.localdate()
	active_offer_qs = _active_offers_queryset(today).filter(
		Q(pro_id_id=OuterRef('pk'))
		| Q(subcat_id_id=OuterRef('subcat_id_id'))
		| Q(cat_id_id=OuterRef('subcat_id__cat_id_id'))
	)
	if offer_id:
		id_offer_qs = active_offer_qs.filter(id=offer_id)
		Products = Products.annotate(has_id_offer=Exists(id_offer_qs)).filter(has_id_offer=True)
		offer_filter = 'active'
	elif offer_code:
		code_offer_qs = active_offer_qs.filter(offer_code__iexact=offer_code)
		Products = Products.annotate(has_code_offer=Exists(code_offer_qs)).filter(has_code_offer=True)
		offer_filter = 'active'
	if offer_filter == 'active':
		Products = Products.annotate(has_active_offer=Exists(active_offer_qs)).filter(has_active_offer=True)

	if sort_key == 'price_asc':
		Products = Products.order_by('pro_price', 'pro_name')
	elif sort_key == 'price_desc':
		Products = Products.order_by('-pro_price', 'pro_name')
	elif sort_key == 'newest':
		Products = Products.order_by('-id')
	else:
		Products = Products.annotate(has_active_offer=Exists(active_offer_qs)).order_by('-has_active_offer', 'pro_name')

	result_count = Products.count()
	Products = _attach_offers_to_products(Products)
	catalog_subcategories = (
		SubCategory.objects
		.filter(is_active=True)
		.annotate(product_count=Count('product', filter=Q(product__is_active=True)))
		.order_by('subcat_name')
	)
	catalog_categories = (
		Category.objects
		.filter(is_active=True)
		.annotate(product_count=Count('products', filter=Q(products__is_active=True), distinct=True))
		.order_by('cat_name')
		.prefetch_related(Prefetch('subcategory_set', queryset=catalog_subcategories))
	)

	context = {
		'Products': Products,
		'catalog_categories': catalog_categories,
		'total_catalog_count': Product.objects.filter(is_active=True).count(),
		'selected_category': category_id,
		'selected_subcategory': subcategory_id,
		'selected_prescription': prescription_filter,
		'selected_stock': stock_filter,
		'selected_sort': sort_key,
		'selected_offer': offer_filter,
		'selected_offer_code': offer_code,
		'selected_offer_id': offer_id,
		'search_query': q,
		'result_count': result_count,
	}
	return render(request, 'product.html', context)


def _related_products_for(product, limit=6):
	base_queryset = (
		Product.objects
		.filter(is_active=True)
		.select_related('cat_id', 'subcat_id', 'subcat_id__cat_id')
		.exclude(id=product.id)
	)
	related_products = list(base_queryset.filter(subcat_id=product.subcat_id).order_by('-id')[:limit])
	used_ids = {item.id for item in related_products}
	if len(related_products) < limit and product.cat_id_id:
		category_matches = list(
			base_queryset
			.filter(cat_id_id=product.cat_id_id)
			.exclude(id__in=used_ids)
			.order_by('-id')[:limit - len(related_products)]
		)
		related_products.extend(category_matches)
		used_ids.update(item.id for item in category_matches)
	if len(related_products) < limit:
		fallback_matches = list(
			base_queryset
			.exclude(id__in=used_ids)
			.order_by('-id')[:limit - len(related_products)]
		)
		related_products.extend(fallback_matches)
	return related_products


def product_detail(request, product_id):
	product = get_object_or_404(
		Product.objects.select_related('subcat_id', 'subcat_id__cat_id'),
		id=product_id,
		is_active=True,
	)
	feedback_stats = (
		Feedback.objects
		.filter(pro_id=product, rating__isnull=False)
		.aggregate(avg_rating=Avg('rating'), review_count=Count('id'))
	)
	_attach_offers_to_products([product])
	active_offer = getattr(product, 'active_offer', None)
	discounted_price = getattr(product, 'discounted_price', None)
	feedback_list = (
		Feedback.objects
		.filter(pro_id=product)
		.select_related('u_id')
		.order_by('-feedback_date', '-id')[:5]
	)
	related_products = _related_products_for(product, limit=6)
	related_products = _attach_offers_to_products(related_products)
	return render(request, 'product-details.html', {
		'product': product,
		'avg_rating': feedback_stats.get('avg_rating'),
		'review_count': feedback_stats.get('review_count') or 0,
		'active_offer': active_offer,
		'discounted_price': discounted_price,
		'feedback_list': feedback_list,
		'related_products': related_products,
	})


def _build_cart_items(cart):
	items = []
	subtotal = Decimal('0.00')

	if isinstance(cart, dict) and cart:
		product_ids = list(cart.keys())
		products = Product.objects.filter(id__in=product_ids, is_active=True)
		product_map = {str(p.id): p for p in products}

		for product_id, qty in cart.items():
			product = product_map.get(str(product_id))
			if not product:
				continue
			try:
				quantity = int(qty)
			except (TypeError, ValueError):
				quantity = 0
			if quantity <= 0:
				continue
			max_allowed = _max_qty_for_product(product)
			if max_allowed <= 0:
				continue
			if quantity > max_allowed:
				quantity = max_allowed
			line_total = product.pro_price * quantity
			subtotal += line_total
			items.append({
				'product': product,
				'quantity': quantity,
				'max_allowed_qty': max_allowed,
				'line_subtotal': line_total,
				'line_total': line_total,
			})

	return items, subtotal


def _normalize_discount_type(discount_type):
	value = (discount_type or '').strip().lower()
	if value in {'percent', 'percentage', 'pct', '%'}:
		return 'percentage'
	return 'fixed'

def _active_offers_queryset(today=None):
	today = today or timezone.localdate()
	return Offers.objects.filter(
		is_active=True,
		start_date__lte=today,
		end_date__gte=today,
	)

def _pick_better_offer(existing, candidate):
	if existing is None:
		return candidate
	try:
		current_value = Decimal(existing.discount_value or '0')
	except Exception:
		current_value = Decimal('0')
	try:
		new_value = Decimal(candidate.discount_value or '0')
	except Exception:
		new_value = Decimal('0')
	if new_value > current_value:
		return candidate
	return existing

def _build_offer_maps(offers):
	offers_by_product = {}
	offers_by_subcat = {}
	offers_by_cat = {}
	for offer in offers:
		if offer.pro_id_id:
			offers_by_product[offer.pro_id_id] = _pick_better_offer(offers_by_product.get(offer.pro_id_id), offer)
		elif offer.subcat_id_id:
			offers_by_subcat[offer.subcat_id_id] = _pick_better_offer(offers_by_subcat.get(offer.subcat_id_id), offer)
		elif offer.cat_id_id:
			offers_by_cat[offer.cat_id_id] = _pick_better_offer(offers_by_cat.get(offer.cat_id_id), offer)
	return offers_by_product, offers_by_subcat, offers_by_cat

def _best_offer_for_product(product, offers_by_product, offers_by_subcat, offers_by_cat):
	if not product:
		return None
	offer = offers_by_product.get(product.id)
	if offer:
		return offer
	subcat_id = getattr(product, 'subcat_id_id', None)
	if subcat_id:
		offer = offers_by_subcat.get(subcat_id)
		if offer:
			return offer
	cat_id = getattr(getattr(product, 'subcat_id', None), 'cat_id_id', None)
	if cat_id:
		return offers_by_cat.get(cat_id)
	return None

def _attach_offers_to_products(products):
	product_list = list(products or [])
	if not product_list:
		return product_list
	product_ids = [p.id for p in product_list]
	subcat_ids = list({p.subcat_id_id for p in product_list if p.subcat_id_id})
	cat_ids = list({p.subcat_id.cat_id_id for p in product_list if p.subcat_id and p.subcat_id.cat_id_id})
	offers = _active_offers_queryset().filter(
		Q(pro_id_id__in=product_ids)
		| Q(subcat_id_id__in=subcat_ids)
		| Q(cat_id_id__in=cat_ids)
	).select_related('pro_id', 'subcat_id', 'cat_id')
	offers_by_product, offers_by_subcat, offers_by_cat = _build_offer_maps(offers)
	for product in product_list:
		offer = _best_offer_for_product(product, offers_by_product, offers_by_subcat, offers_by_cat)
		product.active_offer = offer
		if offer:
			discount = _calculate_offer_discount(product.pro_price, 1, offer)
			product.discounted_price = (Decimal(product.pro_price) - discount).quantize(Decimal('0.01'))
			discount_value = Decimal(offer.discount_value or '0')
			if _normalize_discount_type(offer.discount_type) == 'percentage':
				product.offer_label = f"{discount_value.normalize():g}% OFF"
			else:
				product.offer_label = f"\u20B9{discount_value.normalize():g} OFF"
		else:
			product.discounted_price = None
			product.offer_label = None
	return product_list


def _calculate_offer_discount(line_subtotal, quantity, offer):
	line_subtotal = Decimal(line_subtotal or '0')
	if line_subtotal <= 0 or not offer:
		return Decimal('0.00')
	discount_value = Decimal(offer.discount_value or '0')
	if discount_value <= 0:
		return Decimal('0.00')

	if _normalize_discount_type(offer.discount_type) == 'percentage':
		discount = (line_subtotal * discount_value) / Decimal('100')
	else:
		discount = discount_value * max(int(quantity or 0), 0)

	discount = discount.quantize(Decimal('0.01'))
	if discount > line_subtotal:
		discount = line_subtotal
	return discount


def _resolve_cart_offer(items, offer_code):
	code = (offer_code or '').strip().upper()
	if not items:
		return {'code': code, 'offers_by_product': {}, 'valid': False}

	product_ids = [item['product'].id for item in items]
	subcat_ids = list({item['product'].subcat_id_id for item in items if item['product'].subcat_id_id})
	cat_ids = list({item['product'].subcat_id.cat_id_id for item in items if item['product'].subcat_id and item['product'].subcat_id.cat_id_id})
	auto_offers_qs = _active_offers_queryset().filter(
		Q(pro_id_id__in=product_ids)
		| Q(subcat_id_id__in=subcat_ids)
		| Q(cat_id_id__in=cat_ids)
	).select_related('pro_id', 'subcat_id', 'cat_id')

	auto_by_product, auto_by_subcat, auto_by_cat = _build_offer_maps(auto_offers_qs)
	resolved = {}
	for item in items:
		product = item['product']
		offer = _best_offer_for_product(product, auto_by_product, auto_by_subcat, auto_by_cat)
		if offer:
			resolved[product.id] = offer

	code_valid = True
	if code:
		code_offers_qs = auto_offers_qs.filter(offer_code__iexact=code)
		code_by_product, code_by_subcat, code_by_cat = _build_offer_maps(code_offers_qs)
		code_valid = False
		for item in items:
			product = item['product']
			offer = _best_offer_for_product(product, code_by_product, code_by_subcat, code_by_cat)
			if offer:
				resolved[product.id] = offer
				code_valid = True

	return {
		'code': code,
		'offers_by_product': resolved,
		'valid': code_valid,
	}


def _price_cart(items, shipping, offer_code=''):
	offer_info = _resolve_cart_offer(items, offer_code)
	discount_total = Decimal('0.00')
	for item in items:
		line_subtotal = Decimal(item.get('line_subtotal', item.get('line_total', Decimal('0.00'))))
		offer = offer_info['offers_by_product'].get(item['product'].id)
		line_discount = _calculate_offer_discount(line_subtotal, item['quantity'], offer)
		item['applied_offer'] = offer
		item['line_discount'] = line_discount
		item['line_total_after_discount'] = line_subtotal - line_discount
		discount_total += line_discount

	subtotal = sum((Decimal(item.get('line_subtotal', '0.00')) for item in items), Decimal('0.00'))
	taxable_amount = subtotal - discount_total + shipping
	if taxable_amount < 0:
		taxable_amount = Decimal('0.00')
	gst_info = _calculate_gst_for_taxable_amount(taxable_amount)
	cgst_amount = gst_info['cgst_amount']
	sgst_amount = gst_info['sgst_amount']
	tax_amount = gst_info['tax_amount']
	total = subtotal + shipping + tax_amount - discount_total
	if total < 0:
		total = Decimal('0.00')

	return {
		'subtotal': subtotal,
		'shipping': shipping,
		'taxable_amount': taxable_amount,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
		'tax_amount': tax_amount,
		'discount_total': discount_total,
		'total': total,
		'gst_rate_total': GST_RATE_TOTAL,
		'gst_rate_cgst': GST_RATE_CGST,
		'gst_rate_sgst': GST_RATE_SGST,
		'applied_offer_code': offer_info['code'] if offer_info['valid'] else '',
		'offer_valid': offer_info['valid'],
	}


def _build_wishlist_items(wishlist_data):
	items = []
	subtotal = Decimal('0.00')

	if isinstance(wishlist_data, dict) and wishlist_data:
		product_ids = list(wishlist_data.keys())
		products = Product.objects.filter(id__in=product_ids, is_active=True)
		product_map = {str(p.id): p for p in products}

		for product_id, qty in wishlist_data.items():
			product = product_map.get(str(product_id))
			if not product:
				continue
			try:
				quantity = int(qty)
			except (TypeError, ValueError):
				quantity = 1
			if quantity <= 0:
				quantity = 1
			line_total = product.pro_price * quantity
			subtotal += line_total
			items.append({
				'product': product,
				'quantity': quantity,
				'line_total': line_total,
			})

	return items, subtotal


MAX_PRODUCT_QTY_PER_ORDER = 25

def _max_qty_for_product(product):
	"""Return the maximum allowed quantity for a product based on stock and platform limit."""
	if not product:
		return 0
	stock = product.stock_quantity if product.stock_quantity is not None else 0
	return max(0, min(MAX_PRODUCT_QTY_PER_ORDER, stock))


def sync_db_cart_to_session(request, user):
	"""Sync database cart items to the request session."""
	if not user:
		return
	try:
		cart, _ = Cart.objects.get_or_create(user=user)
		items = CartItem.objects.filter(cart=cart).select_related('product')
		
		session_cart = request.session.get('cart', {})
		modified = False
		
		for item in items:
			if item.product.is_active:
				pid = str(item.product.id)
				if pid not in session_cart or session_cart[pid] != item.quantity:
					session_cart[pid] = item.quantity
					modified = True
					
		if modified:
			request.session['cart'] = session_cart
			request.session.modified = True
	except Exception as e:
		print(f"Error syncing DB cart to session: {e}")


def sync_session_cart_to_db(user, session_cart):
	"""Sync session cart items to the database cart."""
	if not user or not isinstance(session_cart, dict):
		return
	try:
		cart, _ = Cart.objects.get_or_create(user=user)
		
		# Current session keys
		pids_in_session = set()
		for pid_str, qty in session_cart.items():
			try:
				product = Product.objects.get(id=pid_str, is_active=True)
				pids_in_session.add(product.id)
				CartItem.objects.update_or_create(
					cart=cart, 
					product=product,
					defaults={'quantity': int(qty)}
				)
			except (Product.DoesNotExist, ValueError):
				continue
				
		# Remove items no longer in session
		CartItem.objects.filter(cart=cart).exclude(product_id__in=pids_in_session).delete()
	except Exception as e:
		print(f"Error syncing session cart to DB: {e}")


def _checkout_items_from_mode(request):
	mode = (request.POST.get('checkout_mode') or request.GET.get('mode') or '').strip().lower()
	buy_now_cart = request.session.get('buy_now_cart', {})
	use_buy_now = mode == 'buy_now' and isinstance(buy_now_cart, dict) and bool(buy_now_cart)
	if use_buy_now:
		return buy_now_cart, 'buy_now'
	return request.session.get('cart', {}), 'cart'


def cart_view(request):
	if 'user_id' in request.session:
		user = User.objects.filter(id=request.session['user_id']).first()
		if user:
			sync_db_cart_to_session(request, user)
	cart, checkout_mode = _checkout_items_from_mode(request)
	items, subtotal = _build_cart_items(cart)
	shipping = Decimal('15.00') if subtotal > 0 else Decimal('0.00')
	if request.session.get('applied_offer_code'):
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
	session_offer_code = ''
	pricing = _price_cart(items, shipping, session_offer_code)
	if session_offer_code and not pricing['offer_valid']:
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
		pricing = _price_cart(items, shipping, '')

	context = {
		'cart_items': items,
		'cart_subtotal': pricing['subtotal'],
		'cart_shipping': pricing['shipping'],
		'cart_discount': pricing['discount_total'],
		'cart_taxable_amount': pricing['taxable_amount'],
		'cart_cgst': pricing['cgst_amount'],
		'cart_sgst': pricing['sgst_amount'],
		'cart_tax': pricing['tax_amount'],
		'cart_total': pricing['total'],
		'applied_offer_code': pricing['applied_offer_code'],
	}
	if 'user_id' in request.session:
		user = User.objects.filter(id=request.session['user_id']).first()
		if user:
			sync_session_cart_to_db(user, cart)
	return render(request, 'cart.html', context)


def _is_online_payment_method(method):
	return (method or '').strip().upper() == 'ONLINE'


def _get_razorpay_client():
	try:
		import razorpay
		key_id = getattr(settings, 'RAZORPAY_KEY_ID', '')
		key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '')
		if not key_id or not key_secret:
			return None, "Razorpay keys not configured in settings."
		client = razorpay.Client(auth=(key_id, key_secret))
		return client, None
	except ImportError:
		return None, "razorpay-python library not installed."
	except Exception as e:
		return None, str(e)


@transaction.atomic
def _create_order_from_checkout(request, items, pricing, has_rx_items):
	user_id = request.session.get('user_id')
	user = User.objects.get(id=user_id)
	
	payment_method = request.POST.get('payment_method', 'COD').strip().upper()
	if payment_method not in dict(Order.PAYMENT_METHOD_CHOICES):
		payment_method = 'COD'
		
	# 1. Create Order
	pending_status = Order_Status.objects.filter(status_name="Pending").first()
	
	order = Order.objects.create(
		u_id=user,
		status_id=pending_status,
		order_date=timezone.now(),
		customer_name=f"{request.POST.get('first_name', '')} {request.POST.get('last_name', '')}".strip(),
		customer_email=request.POST.get('email', '').strip(),
		amount=pricing['subtotal'],
		discount_amount=pricing['discount_total'],
		tax_amount=pricing['tax_amount'],
		delivery_fee=pricing['shipping'],
		final_amount=pricing['total'],
		delivery_address=request.POST.get('address1', '').strip(),
		delivery_contact_no=request.POST.get('phone', '').strip(),
		payment_method=payment_method,
		payment_status='PENDING',
		delivery_notes=request.POST.get('order_notes', '').strip(),
	)
	
	# 2. Create Order Items
	for item in items:
		product = item['product']
		Order_Item.objects.create(
			order_id=order,
			pro_id=product,
			unit_price=product.pro_price,
			quantity=item['quantity'],
			discount=item.get('line_discount', 0),
			amount=item.get('line_total_after_discount', item['line_total']),
		)
		# Update stock
		product.stock_quantity = max(0, product.stock_quantity - item['quantity'])
		product.save(update_fields=['stock_quantity', 'is_out_of_stock'])
		
	# 3. Create Address Snapshot
	OrderAddress.objects.create(
		order=order,
		full_name=order.customer_name,
		phone=order.delivery_contact_no,
		address_line1=request.POST.get('address1', '').strip(),
		address_line2=request.POST.get('address2', '').strip(),
		city=request.POST.get('city', '').strip(),
		state=request.POST.get('state', '').strip(),
		postal_code=request.POST.get('zip', '').strip(),
	)
	
	# 4. Create Payment record
	Payment.objects.create(
		order=order,
		payment_method=payment_method,
		payment_status='PENDING',
	)
	
	# 5. Handle Prescription if needed
	if has_rx_items and request.FILES.get('prescription_file'):
		Prescription.objects.create(
			user=user,
			order=order,
			prescription_file=request.FILES['prescription_file'],
			notes=request.POST.get(' doctor_name', ''),
		)
		
	add_tracking_entry(
		order=order,
		status='Pending',
		updated_by='System',
		notes='Order placed successfully.'
	)
	
	return order, _is_online_payment_method(payment_method)


def checkout(request):
	saved_addresses = []
	cart, checkout_mode = _checkout_items_from_mode(request)
	items, subtotal = _build_cart_items(cart)
	prefill = {
		'first_name': '',
		'last_name': '',
		'email': '',
		'phone': '',
		'address1': '',
		'address2': '',
		'city': '',
		'state': '',
		'zip': '',
	}
	if 'user_id' in request.session:
		checkout_user_obj = User.objects.filter(id=request.session['user_id']).first()
		if checkout_user_obj:
			sync_db_cart_to_session(request, checkout_user_obj)
			cart, checkout_mode = _checkout_items_from_mode(request)
			items, subtotal = _build_cart_items(cart)
			saved_addresses = CustomerAddress.objects.filter(user=checkout_user_obj, is_active=True)
			last_order = (
				Order.objects
				.filter(u_id=checkout_user_obj)
				.select_related('address_snapshot')
				.order_by('-order_date')
				.first()
			)
			address_source = None
			if last_order and getattr(last_order, 'address_snapshot', None):
				address_source = last_order.address_snapshot
			elif saved_addresses.exists():
				address_source = saved_addresses.first()

			full_name = (last_order.customer_name if last_order else '') or checkout_user_obj.u_name or ''
			name_parts = [part for part in full_name.split() if part]
			first_name = name_parts[0] if name_parts else ''
			last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ''

			prefill = {
				'first_name': first_name,
				'last_name': last_name,
				'email': (last_order.customer_email if last_order else '') or checkout_user_obj.email or '',
				'phone': (last_order.delivery_contact_no if last_order else '') or checkout_user_obj.contact_no or '',
				'address1': (getattr(address_source, 'address_line1', '') or checkout_user_obj.address or ''),
				'address2': getattr(address_source, 'address_line2', '') if address_source else '',
				'city': getattr(address_source, 'city', '') if address_source else '',
				'state': getattr(address_source, 'state', '') if address_source else '',
				'zip': getattr(address_source, 'postal_code', '') if address_source else '',
			}
	shipping = Decimal('15.00') if subtotal > 0 else Decimal('0.00')
	if request.session.get('applied_offer_code'):
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
	session_offer_code = ''
	pricing = _price_cart(items, shipping, session_offer_code)
	if session_offer_code and not pricing['offer_valid']:
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
		pricing = _price_cart(items, shipping, '')
	has_rx_items = any(getattr(item['product'], 'is_prescription_required', False) for item in items)

	if request.method == 'POST':
		if 'user_id' not in request.session:
			messages.error(request, 'Please log in to place an order.')
			qs = ''
			if request.POST.get('checkout_mode') == 'buy_now' or request.GET.get('mode') == 'buy_now':
				qs = '?mode=buy_now'
			login_url = f"{reverse('login')}?next={request.path}{qs}"
			return redirect(login_url)

		if not items:
			messages.error(request, 'Your cart is empty.')
			return redirect('cart')

		try:
			order, is_online = _create_order_from_checkout(request, items, pricing, has_rx_items)
		except ValueError as exc:
			messages.error(request, str(exc))
			form_data = {
				'first_name': request.POST.get('first_name', '').strip(),
				'last_name': request.POST.get('last_name', '').strip(),
				'email': request.POST.get('email', '').strip(),
				'phone': request.POST.get('phone', '').strip(),
				'address1': request.POST.get('address1', '').strip(),
				'address2': request.POST.get('address2', '').strip(),
				'city': request.POST.get('city', '').strip(),
				'state': request.POST.get('state', '').strip(),
				'zip': request.POST.get('zip', '').strip(),
				'order_notes': request.POST.get('order_notes', '').strip(),
				'doctor_name': request.POST.get('doctor_name', '').strip(),
				'prescription_option': request.POST.get('prescription_option', 'no'),
				'payment_method': request.POST.get('payment_method', 'COD'),
				'address_id': request.POST.get('address_id', ''),
			}
			return render(request, 'checkout.html', {
				'cart_items': items,
				'cart_subtotal': pricing['subtotal'],
				'cart_shipping': pricing['shipping'],
				'cart_discount': pricing['discount_total'],
				'cart_taxable_amount': pricing['taxable_amount'],
				'cart_cgst': pricing['cgst_amount'],
				'cart_sgst': pricing['sgst_amount'],
				'cart_tax': pricing['tax_amount'],
				'cart_total': pricing['total'],
				'is_logged_in': 'user_id' in request.session,
				'has_rx_items': has_rx_items,
				'applied_offer_code': pricing['applied_offer_code'],
					'checkout_user': User.objects.get(id=request.session['user_id']) if 'user_id' in request.session else None,
					'saved_addresses': saved_addresses,
					'prefill': prefill,
					'form_data': form_data,
					'checkout_mode': checkout_mode,
				})

			if not is_online:
				if checkout_mode == 'buy_now':
					request.session.pop('buy_now_cart', None)
				else:
					request.session['cart'] = {}
					if 'user_id' in request.session:
						user_obj = User.objects.filter(id=request.session['user_id']).first()
						if user_obj:
							from .models import CartItem
							CartItem.objects.filter(cart__user=user_obj).delete()
				request.session.pop('applied_offer_code', None)
				request.session.modified = True

		messages.success(request, 'Order placed successfully.')
		if is_online:
			return redirect('payment_page', order_id=order.id)
		return redirect('order_confirmation', order_uid=order.order_uid)

	context = {
		'cart_items': items,
		'cart_subtotal': pricing['subtotal'],
		'cart_shipping': pricing['shipping'],
		'cart_discount': pricing['discount_total'],
		'cart_taxable_amount': pricing['taxable_amount'],
		'cart_cgst': pricing['cgst_amount'],
		'cart_sgst': pricing['sgst_amount'],
		'cart_tax': pricing['tax_amount'],
		'cart_total': pricing['total'],
		'applied_offer_code': pricing['applied_offer_code'],
		'is_logged_in': 'user_id' in request.session,
		'has_rx_items': has_rx_items,
		'prefill': prefill,
		'form_data': {},
		'saved_addresses': saved_addresses,
		'checkout_user': {
			'email': '',
			'contact_no': '',
			'address': '',
		},
		'checkout_mode': checkout_mode,
	}

	if 'user_id' in request.session:
		user = User.objects.get(id=request.session['user_id'])
		context.update({
			'checkout_user': user,
			'saved_addresses': saved_addresses,
		})

	return render(request, 'checkout.html', context)


@customer_role_required
def order_confirmation(request, order_uid):
	if 'user_id' not in request.session:
		return redirect('login')
	order = get_object_or_404(
		Order.objects.select_related('status_id'),
		order_uid=order_uid,
		u_id_id=request.session['user_id'],
	)
	cgst_amount, sgst_amount = _gst_split_from_tax_amount(order.tax_amount)
	return render(request, 'order_confirmation.html', {
		'order': order,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
	})


@customer_role_required
def my_orders(request):
	if 'user_id' not in request.session:
		return redirect('login')
	user_id = request.session['user_id']
	orders = (
		Order.objects
		.filter(u_id_id=user_id)
		.select_related('status_id')
		.order_by('-order_date')
	)
	returns = (
		OrderReturnRequest.objects
		.filter(user_id=user_id)
		.order_by('-requested_at')
	)
	return_map = {}
	active_return_order_ids = set()
	for req in returns:
		if req.order_id not in return_map:
			return_map[req.order_id] = req
		if req.status != OrderReturnRequest.ReturnStatus.REJECTED:
			active_return_order_ids.add(req.order_id)

	now = timezone.now()
	for order in orders:
		delivered_at = order.delivered_at or order.status_updated_at or order.order_date
		return_deadline = delivered_at + timedelta(days=2) if delivered_at else None
		is_delivered = order.status_name in {'Delivered', 'Completed'}
		is_eligible = bool(is_delivered and return_deadline and now <= return_deadline)
		has_active_return = order.id in active_return_order_ids
		order.has_return_request = order.id in return_map
		order.return_request = return_map.get(order.id)
		order.return_deadline = return_deadline
		order.can_request_return = is_eligible and not has_active_return

	return render(request, 'my_orders.html', {'orders': orders})


@customer_role_required
def payment_page(request, order_id):
	if 'user_id' not in request.session:
		return redirect('login')

	order = get_object_or_404(
		Order.objects.select_related('status_id', 'u_id'),
		id=order_id,
		u_id_id=request.session['user_id'],
	)
	if (order.payment_method or '').strip().upper() != 'ONLINE':
		messages.info(request, 'This order uses cash on delivery.')
		return redirect('my_orders')
	if (order.payment_status or '').strip().upper() == 'VERIFIED':
		messages.info(request, 'Payment already verified.')
		return redirect('my_orders')
	_, razorpay_error = _get_razorpay_client()
	if razorpay_error:
		messages.error(request, razorpay_error)
		return redirect('my_orders')

	return render(request, 'payment_page.html', {
		'order': order,
		'razorpay_key_id': settings.RAZORPAY_KEY_ID,
	})


@require_POST
@customer_role_required
def create_razorpay_order(request):
	if 'user_id' not in request.session:
		return JsonResponse({'ok': False, 'message': 'Please log in to continue.'}, status=401)

	order_id = (request.POST.get('order_id') or '').strip()
	if order_id:
		order = get_object_or_404(
			Order.objects.select_related('u_id'),
			id=order_id,
			u_id_id=request.session['user_id'],
		)
		if (order.payment_method or '').strip().upper() != 'ONLINE':
			return JsonResponse({'ok': False, 'message': 'This order is not online payment.'}, status=400)
		payment, _ = Payment.objects.get_or_create(
			order=order,
			defaults={'payment_method': 'ONLINE', 'payment_status': 'PENDING'},
		)
		if (payment.payment_status or '').strip().upper() == 'VERIFIED':
			return JsonResponse({'ok': False, 'message': 'Payment already verified.'}, status=400)
	else:
		cart, checkout_mode = _checkout_items_from_mode(request)
		items, subtotal = _build_cart_items(cart)
		shipping = Decimal('15.00') if subtotal > 0 else Decimal('0.00')
		if request.session.get('applied_offer_code'):
			request.session.pop('applied_offer_code', None)
			request.session.modified = True
		session_offer_code = ''
		pricing = _price_cart(items, shipping, session_offer_code)
		if session_offer_code and not pricing['offer_valid']:
			request.session.pop('applied_offer_code', None)
			request.session.modified = True
			pricing = _price_cart(items, shipping, '')
		has_rx_items = any(getattr(item['product'], 'is_prescription_required', False) for item in items)

		if not items:
			return JsonResponse({'ok': False, 'message': 'No items found for checkout.'}, status=400)

		if not _is_online_payment_method(request.POST.get('payment_method')):
			return JsonResponse({'ok': False, 'message': 'Please select Online payment.'}, status=400)

		try:
			order, _ = _create_order_from_checkout(request, items, pricing, has_rx_items)
		except ValueError as exc:
			return JsonResponse({'ok': False, 'message': str(exc)}, status=400)

		if not _is_online_payment_method(request.POST.get('payment_method')):
			if checkout_mode == 'buy_now':
				request.session.pop('buy_now_cart', None)
			else:
				request.session['cart'] = {}
				if 'user_id' in request.session:
					user_obj = User.objects.filter(id=request.session['user_id']).first()
					if user_obj:
						from .models import CartItem
						CartItem.objects.filter(cart__user=user_obj).delete()
			request.session.pop('applied_offer_code', None)
			request.session.modified = True

		payment = Payment.objects.get(order=order)

	client, razorpay_error = _get_razorpay_client()
	if razorpay_error:
		return JsonResponse({'ok': False, 'message': razorpay_error}, status=503)

	try:
		amount_paise = int((Decimal(order.final_amount or order.amount) * Decimal('100')).quantize(Decimal('1')))
		razorpay_order = client.order.create({
			'amount': amount_paise,
			'currency': 'INR',
			'receipt': order.order_uid or f"ORDER{order.id}",
		})
	except Exception:
		return JsonResponse({'ok': False, 'message': 'Unable to start payment. Please try again.'}, status=500)

	payment.payment_method = 'ONLINE'
	payment.payment_status = 'PENDING'
	payment.razorpay_order_id = razorpay_order.get('id')
	payment.save(update_fields=['payment_method', 'payment_status', 'razorpay_order_id'])

	return JsonResponse({
		'ok': True,
		'key_id': settings.RAZORPAY_KEY_ID,
		'razorpay_order_id': payment.razorpay_order_id,
		'amount': amount_paise,
		'currency': razorpay_order.get('currency', 'INR'),
		'order_id': order.id,
		'order_uid': order.order_uid,
		'customer': {
			'name': order.customer_name or order.u_id.u_name,
			'email': order.customer_email or order.u_id.email or '',
			'contact': order.delivery_contact_no or order.u_id.contact_no or '',
		},
	})


@require_POST
@customer_role_required
def verify_razorpay_payment(request):
	if 'user_id' not in request.session:
		return JsonResponse({'ok': False, 'message': 'Please log in to continue.'}, status=401)

	razorpay_payment_id = (request.POST.get('razorpay_payment_id') or '').strip()
	razorpay_order_id = (request.POST.get('razorpay_order_id') or '').strip()
	razorpay_signature = (request.POST.get('razorpay_signature') or '').strip()
	if not (razorpay_payment_id and razorpay_order_id and razorpay_signature):
		return JsonResponse({'ok': False, 'message': 'Missing payment details.'}, status=400)

	payment = Payment.objects.select_related('order', 'order__u_id').filter(
		razorpay_order_id=razorpay_order_id
	).first()
	if not payment:
		return JsonResponse({'ok': False, 'message': 'Payment record not found.'}, status=404)
	if payment.order.u_id_id != request.session['user_id']:
		return JsonResponse({'ok': False, 'message': 'Unauthorized.'}, status=403)

	client, razorpay_error = _get_razorpay_client()
	if razorpay_error:
		return JsonResponse({'ok': False, 'message': razorpay_error}, status=503)
	try:
		client.utility.verify_payment_signature({
			'razorpay_payment_id': razorpay_payment_id,
			'razorpay_order_id': razorpay_order_id,
			'razorpay_signature': razorpay_signature,
		})
	except Exception:
		payment.payment_status = 'FAILED'
		payment.save(update_fields=['payment_status'])
		order = payment.order
		order.payment_status = 'FAILED'
		order.save(update_fields=['payment_status'])
		return JsonResponse({'ok': False, 'message': 'Payment verification failed.'}, status=400)

	payment.payment_status = 'VERIFIED'
	payment.razorpay_payment_id = razorpay_payment_id
	payment.razorpay_signature = razorpay_signature
	payment.save(update_fields=['payment_status', 'razorpay_payment_id', 'razorpay_signature'])

	order = payment.order
	confirmed_status = Order_Status.objects.filter(status_name="Confirmed").first()
	if confirmed_status:
		order.status_id = confirmed_status
		order.status_updated_at = timezone.now()
	order.payment_status = 'VERIFIED'
	order.save(update_fields=['payment_status', 'status_id', 'status_updated_at'])
	add_tracking_entry(
		order=order,
		status='Confirmed',
		updated_by='System',
		notes='Order auto-confirmed after Razorpay payment.',
	)

	# Payment successful: Clear the cart
	request.session['cart'] = {}
	request.session.pop('buy_now_cart', None)
	request.session.pop('applied_offer_code', None)
	request.session.modified = True
	from .models import CartItem
	user = User.objects.filter(id=request.session['user_id']).first()
	if user:
		CartItem.objects.filter(cart__user=user).delete()

	return JsonResponse({
		'ok': True,
		'redirect_url': reverse('order_confirmation', args=[order.order_uid]),
	})


@customer_role_required
def order_detail(request, order_uid):
	if 'user_id' not in request.session:
		return redirect('login')
	user_id = request.session['user_id']
	order = get_object_or_404(
		Order.objects.select_related('status_id', 'u_id'),
		order_uid=order_uid,
		u_id_id=user_id,
	)
	order_items = (
		Order_Item.objects
		.filter(order_id=order)
		.select_related('pro_id')
		.order_by('id')
	)
	payment = Payment.objects.filter(order=order).first()
	latest_return = (
		OrderReturnRequest.objects
		.filter(order=order, user_id=user_id)
		.order_by('-requested_at')
		.first()
	)
	active_return = bool(latest_return and latest_return.status != OrderReturnRequest.ReturnStatus.REJECTED)
	delivered_at = order.delivered_at or order.status_updated_at or order.order_date
	return_deadline = delivered_at + timedelta(days=2) if delivered_at else None
	is_delivered = order.status_name == 'Delivered'
	can_request_return = bool(is_delivered and return_deadline and timezone.now() <= return_deadline and not active_return)
	return_window_expired = bool(is_delivered and return_deadline and timezone.now() > return_deadline and not active_return)
	cgst_amount, sgst_amount = _gst_split_from_tax_amount(order.tax_amount)
	return render(request, 'order_detail.html', {
		'order': order,
		'order_items': order_items,
		'payment': payment,
		'return_request': latest_return,
		'return_deadline': return_deadline,
		'can_request_return': can_request_return,
		'return_window_expired': return_window_expired,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
	})


@customer_role_required
def track_order(request, order_uid):
	if 'user_id' not in request.session:
		return redirect('login')
	order = get_object_or_404(
		Order.objects.select_related('status_id'),
		order_uid=order_uid,
		u_id_id=request.session['user_id'],
	)
	tracking_entries = list(
		OrderTracking.objects.filter(order=order).order_by('updated_at')
	)
	completed_statuses = {entry.status for entry in tracking_entries}
	steps = _order_tracking_steps(order, completed_statuses=completed_statuses)
	current_step = next((step["name"] for step in steps if step.get("is_current")), order.status_name or "Order Placed")
	return render(request, 'order_tracking.html', {
		'order': order,
		'steps': steps,
		'current_step': current_step,
		'tracking_entries': tracking_entries,
	})


def order_invoice(request, order_uid):
	order_qs = Order.objects.select_related('status_id', 'u_id')
	order = get_object_or_404(order_qs, order_uid=order_uid)

	is_admin_user = bool(getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff)
	if not is_admin_user:
		if 'user_id' not in request.session or order.u_id_id != request.session['user_id']:
			return redirect('login')

	order_items = (
		Order_Item.objects
		.filter(order_id=order)
		.select_related('pro_id')
		.order_by('id')
	)
	if not order.invoice_number and order.status_name in {'Confirmed', 'Packed', 'Assigned', 'Out for Delivery', 'Delivered'}:
		order.generate_invoice_number()
		order.save(update_fields=['invoice_number'])
	cgst_amount, sgst_amount = _gst_split_from_tax_amount(order.tax_amount)
	return render(request, 'order_invoice.html', {
		'order': order,
		'order_items': order_items,
		'is_admin_user': is_admin_user,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
	})


@require_POST
@customer_role_required
def cancel_order(request, order_uid):
	if 'user_id' not in request.session:
		return redirect('login')
	order = get_object_or_404(
		Order.objects.select_related('status_id'),
		order_uid=order_uid,
		u_id_id=request.session['user_id'],
	)
	previous_status = order.status_name
	if not order.can_customer_cancel():
		messages.error(request, 'This order can no longer be cancelled.')
		return redirect('order_detail', order_uid=order_uid)

	cancelled_status = Order_Status.objects.filter(status_code='CANCELLED').first()
	if not cancelled_status:
		cancelled_status, _ = Order_Status.objects.get_or_create(status_name='Cancelled')
	order.status_id = cancelled_status
	order.status_updated_at = timezone.now()
	order.payment_status = 'Refund Pending' if order.payment_status.lower() in {'paid', 'verified'} else order.payment_status
	order.cancel_reason = request.POST.get('cancel_reason', '').strip() or 'Cancelled by customer'
	order._tracking_updated_by = order.u_id.u_name or 'Customer'
	order._tracking_notes = order.cancel_reason
	order.save(update_fields=['status_id', 'status_updated_at', 'payment_status', 'cancel_reason'])
	notify_order_status_changed(
		order=order,
		previous_status=previous_status,
		new_status=order.status_name,
		updated_by=order.u_id.u_name or 'Customer',
		notes=order.cancel_reason,
	)
	messages.success(request, 'Order cancelled successfully.')
	return redirect('my_orders')


def admin_orders_dashboard(request):
	_ensure_order_statuses()
	current_user = None
	role_code = None
	if request.user.is_authenticated and request.user.is_staff:
		role_code = ROLE_ADMIN
	else:
		current_user = get_delivery_session_user(request) or get_customer_session_user(request)
		role_code = get_role_code(current_user)
		if role_code not in {ROLE_ADMIN, ROLE_DELIVERY, ROLE_CUSTOMER}:
			messages.error(request, 'Please log in to continue.')
			return redirect('login')

	orders = (
		Order.objects
		.select_related('u_id', 'status_id', 'delivery_user')
		.order_by('-order_date')
		.exclude(order_uid__in=HIDDEN_ADMIN_ORDER_UIDS)
	)
	if role_code != ROLE_ADMIN:
		orders = scope_orders_for_user(orders, current_user)
	search = (request.GET.get('search') or '').strip()
	status = (request.GET.get('status') or '').strip()
	payment_method = (request.GET.get('payment_method') or '').strip()
	start_date = _safe_parse_date((request.GET.get('start_date') or '').strip())
	end_date = _safe_parse_date((request.GET.get('end_date') or '').strip())

	if search:
		orders = orders.filter(
			Q(order_uid__icontains=search)
			| Q(customer_name__icontains=search)
			| Q(customer_email__icontains=search)
		)
	if status:
		if status == 'Pending':
			orders = orders.filter(
				Q(status_id__status_name='Pending')
				| Q(status_id__isnull=True, payment_status='PENDING')
			)
		else:
			orders = orders.filter(status_id__status_name=status)
	if payment_method:
		orders = orders.filter(payment_method__iexact=payment_method)
	if start_date:
		orders = orders.filter(order_date__date__gte=start_date)
	if end_date:
		orders = orders.filter(order_date__date__lte=end_date)

	delivery_roles = User_Role.objects.filter(
		Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
	)
	delivery_people = (
		User.objects.filter(is_active=True, role_id__in=delivery_roles).order_by('u_name')
		if role_code == ROLE_ADMIN
		else User.objects.none()
	)
	low_stock_products = (
		Product.objects.filter(stock_quantity__lte=F('low_stock_threshold')).order_by('stock_quantity', 'pro_name')[:8]
		if role_code == ROLE_ADMIN
		else Product.objects.none()
	)
	dashboard_titles = {
		ROLE_ADMIN: 'Admin Order Management',
		ROLE_DELIVERY: 'Delivery Order Dashboard',
		ROLE_CUSTOMER: 'My Orders Dashboard',
	}
	dashboard_subtitles = {
		ROLE_ADMIN: 'Search, filter, assign delivery and manage manual orders.',
		ROLE_DELIVERY: 'View only your assigned orders and current delivery workload.',
		ROLE_CUSTOMER: 'Track and review only your own orders.',
	}
	locked_order_uids = {
		order.order_uid
		for order in orders
		if order.status_name == 'Cancelled'
	}
	return render(request, 'admin_orders/orders_dashboard.html', {
		'orders': orders,
		'delivery_people': delivery_people,
		'status_options': Order_Status.objects.order_by('status_name'),
		'search': search,
		'selected_status': status,
		'selected_payment_method': payment_method,
		'start_date': request.GET.get('start_date') or '',
		'end_date': request.GET.get('end_date') or '',
		'low_stock_products': low_stock_products,
		'dashboard_role': role_code,
		'can_manage_orders': role_code == ROLE_ADMIN,
		'can_assign_delivery': role_code == ROLE_ADMIN,
		'can_create_manual_order': role_code == ROLE_ADMIN,
		'can_open_reports': role_code == ROLE_ADMIN,
		'locked_order_uids': locked_order_uids,
		'dashboard_title': dashboard_titles.get(role_code, 'Orders Dashboard'),
		'dashboard_subtitle': dashboard_subtitles.get(role_code, 'Order overview'),
	})


@staff_member_required
@admin_role_required
def admin_order_detail(request, order_uid):
	_ensure_order_statuses()
	order = get_object_or_404(
		Order.objects.select_related('u_id', 'status_id', 'delivery_user'),
		order_uid=order_uid,
	)
	order_items = (
		Order_Item.objects
		.filter(order_id=order)
		.select_related('pro_id')
		.order_by('id')
	)
	delivery_roles = User_Role.objects.filter(
		Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
	)
	delivery_people = User.objects.filter(is_active=True, role_id__in=delivery_roles).order_by('u_name')
	tracking_entries = OrderTracking.objects.filter(order=order).order_by('updated_at')
	prescription = (
		Prescription.objects.filter(order=order).order_by('-created_at').first()
		or Prescription.objects.filter(user=order.u_id).order_by('-created_at').first()
	)
	is_status_locked = order.status_name == 'Cancelled'
	admin_manageable_statuses = {'Pending', 'Confirmed', 'Packed', 'Assigned', 'Cancelled'}
	status_flow = [
		status_name
		for status_name in _active_status_names()
		if status_name in admin_manageable_statuses and (status_name == order.status_name or order.can_transition_to(status_name))
	]
	if order.status_name and order.status_name in admin_manageable_statuses and order.status_name not in status_flow:
		status_flow.insert(0, order.status_name)
	cgst_amount, sgst_amount = _gst_split_from_tax_amount(order.tax_amount)
	return render(request, 'admin_orders/order_detail.html', {
		'order': order,
		'order_items': order_items,
		'delivery_people': delivery_people,
		'tracking_entries': tracking_entries,
		'prescription': prescription,
		'status_flow': status_flow,
		'packing_status_options': ['Pending', 'Packed'],
		'delivery_status_options': ['Pending', 'Assigned'],
		'is_status_locked': is_status_locked,
		'cgst_amount': cgst_amount,
		'sgst_amount': sgst_amount,
	})


@staff_member_required
@require_POST
@admin_role_required
def admin_update_order(request, order_uid):
	_ensure_order_statuses()
	order = get_object_or_404(
		Order.objects.select_related('status_id', 'delivery_user'),
		order_uid=order_uid,
	)
	if order.status_name == 'Cancelled':
		messages.info(request, 'Cancelled orders are locked. You can view details only.')
		return redirect('admin_order_detail', order_uid=order_uid)
	previous_status = order.status_name
	prev_payment_status = (order.payment_status or '').strip()

	status_name = (request.POST.get('status_name') or '').strip()
	notes = (request.POST.get('notes') or '').strip()
	courier_name = (request.POST.get('courier_name') or '').strip()
	tracking_number = (request.POST.get('tracking_number') or '').strip()
	estimated_delivery_date = (request.POST.get('estimated_delivery_date') or '').strip()
	delivery_user_id = (request.POST.get('delivery_person_id') or '').strip()
	valid_status_names = {'Pending', 'Confirmed', 'Packed', 'Assigned', 'Cancelled'}
	if status_name and status_name not in valid_status_names:
		messages.error(request, 'This status is managed by delivery panel.')
		return redirect('admin_order_detail', order_uid=order_uid)

	fields_to_update = []
	if delivery_user_id:
		delivery_roles = User_Role.objects.filter(
			Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
		)
		delivery_user = User.objects.filter(id=delivery_user_id, is_active=True, role_id__in=delivery_roles).first()
		if not delivery_user:
			messages.error(request, 'Selected delivery person is invalid.')
			return redirect('admin_order_detail', order_uid=order_uid)
		order.delivery_user = delivery_user
		fields_to_update.append('delivery_user')

	if status_name:
		if not order.can_transition_to(status_name):
			messages.error(request, f'Invalid transition from {order.status_name} to {status_name}.')
			return redirect('admin_order_detail', order_uid=order_uid)
		status_obj, _ = Order_Status.objects.get_or_create(status_name=status_name)
		order.status_id = status_obj
		order.status_updated_at = timezone.now()
		if status_name == 'Packed':
			order.packing_status = 'Packed'
			fields_to_update.append('packing_status')
		if status_name == 'Confirmed' and not order.invoice_number:
			order.generate_invoice_number()
			fields_to_update.append('invoice_number')
		fields_to_update.extend(['status_id', 'status_updated_at'])

	# Keep role-specific side-effect fields in sync so all panels show same state.
	fields_to_update.extend(order.sync_status_side_effects())

	shipping_update_requested = any([courier_name, tracking_number, estimated_delivery_date])
	is_shipping_status = status_name == 'Assigned' or (not status_name and order.status_name == 'Assigned')
	if status_name == 'Assigned' or (shipping_update_requested and is_shipping_status):
		if not courier_name or not tracking_number or not estimated_delivery_date:
			messages.error(request, 'Courier name, tracking number and estimated delivery date are required for assigned orders.')
			return redirect('admin_order_detail', order_uid=order_uid)
		try:
			parsed_estimated_date = date_cls.fromisoformat(estimated_delivery_date)
		except ValueError:
			messages.error(request, 'Please provide a valid estimated delivery date.')
			return redirect('admin_order_detail', order_uid=order_uid)
		order.courier_name = courier_name
		order.tracking_number = tracking_number
		order.estimated_delivery_date = parsed_estimated_date
		fields_to_update.extend(['courier_name', 'tracking_number', 'estimated_delivery_date'])

	if status_name == 'Cancelled' and notes:
		order.cancel_reason = notes
		fields_to_update.append('cancel_reason')

	if not fields_to_update:
		messages.info(request, 'No changes were submitted.')
		return redirect('admin_order_detail', order_uid=order_uid)

	order._tracking_updated_by = request.user.get_username() or 'Admin'
	order._tracking_notes = notes
	order.save(update_fields=list(set(fields_to_update)))

	if status_name and previous_status != order.status_name:
		notify_order_status_changed(
			order=order,
			previous_status=previous_status,
			new_status=order.status_name,
			updated_by=request.user.get_username() or 'Admin',
			notes=notes,
		)

	if prev_payment_status.lower() not in {'paid', 'verified'} and (order.payment_status or '').strip().lower() in {'paid', 'verified'}:
		Payment.objects.filter(order=order, payment_status__iexact='PENDING').update(
			payment_status='VERIFIED',
		)

	if delivery_user_id and not status_name:
		add_tracking_entry(
			order=order,
			status=order.status_name or 'Pending',
			updated_by=request.user.get_username() or 'Admin',
			notes=f"Delivery person assigned to {order.delivery_user.u_name}.",
		)

	messages.success(request, 'Order updated successfully.')
	return redirect('admin_order_detail', order_uid=order_uid)


@staff_member_required
@admin_role_required
def admin_create_order(request):
	_ensure_order_statuses()
	customer_role, _ = User_Role.objects.get_or_create(role_name='Customer')
	customers = User.objects.filter(role_id=customer_role, is_active=True).order_by('u_name')
	products = Product.objects.filter(is_active=True).order_by('pro_name')

	if request.method == 'POST':
		customer_id = (request.POST.get('customer_id') or '').strip()
		payment_method = (request.POST.get('payment_method') or 'COD').strip()
		delivery_address = (request.POST.get('delivery_address') or '').strip()
		delivery_contact_no = (request.POST.get('delivery_contact_no') or '').strip()
		discount_amount = _to_decimal(request.POST.get('discount_amount', '0'))
		delivery_fee = _to_decimal(request.POST.get('delivery_fee', '0'))

		product_ids = request.POST.getlist('product_id')
		quantities = request.POST.getlist('quantity')
		item_discounts = request.POST.getlist('item_discount')

		customer = User.objects.filter(id=customer_id, is_active=True).first()
		if not customer:
			messages.error(request, 'Please select a valid customer.')
			return redirect('admin_create_order')
		if not product_ids:
			messages.error(request, 'Please add at least one product.')
			return redirect('admin_create_order')

		with transaction.atomic():
			initial_status = Order_Status.objects.filter(status_code='PENDING').first() or Order_Status.objects.get(status_name='Pending')
			order_items_data = []
			subtotal = Decimal('0.00')
			has_rx = False

			for idx, product_id in enumerate(product_ids):
				if not product_id:
					continue
				qty_raw = quantities[idx] if idx < len(quantities) else '1'
				item_discount_raw = item_discounts[idx] if idx < len(item_discounts) else '0'
				try:
					qty = int(qty_raw)
				except (TypeError, ValueError):
					qty = 0
				if qty <= 0:
					continue

				product = Product.objects.select_for_update().filter(id=product_id, is_active=True).first()
				if not product:
					messages.error(request, 'One selected product is invalid.')
					return redirect('admin_create_order')
				if product.stock_quantity < qty:
					messages.error(request, f'Insufficient stock for {product.pro_name}.')
					return redirect('admin_create_order')

				item_discount = _to_decimal(item_discount_raw)
				line_total = (product.pro_price * qty) - item_discount
				if line_total < 0:
					line_total = Decimal('0.00')
				subtotal += line_total
				has_rx = has_rx or product.is_prescription_required
				order_items_data.append((product, qty, item_discount, line_total))

			if not order_items_data:
				messages.error(request, 'Please add valid order items.')
				return redirect('admin_create_order')

			status_obj = initial_status
			taxable_amount = subtotal - discount_amount
			if taxable_amount < 0:
				taxable_amount = Decimal('0.00')
			gst_info = _calculate_gst_for_taxable_amount(taxable_amount)
			tax_amount = gst_info['tax_amount']
			final_amount = subtotal - discount_amount + delivery_fee + tax_amount
			if final_amount < 0:
				final_amount = Decimal('0.00')

			order = Order.objects.create(
				u_id=customer,
				status_id=status_obj,
				order_date=timezone.now(),
				customer_name=customer.u_name,
				customer_email=customer.email,
				delivery_address=delivery_address or customer.address or '',
				delivery_contact_no=delivery_contact_no or customer.contact_no or '',
				amount=subtotal,
				discount_amount=discount_amount,
				tax_amount=tax_amount,
				delivery_fee=delivery_fee,
				final_amount=final_amount,
				order_source='Admin',
				payment_method=payment_method,
				payment_status='PENDING',
				packing_status='Pending',
				delivery_status='Pending',
				status_updated_at=timezone.now(),
			)

			for product, qty, item_discount, line_total in order_items_data:
				Order_Item.objects.create(
					order_id=order,
					pro_id=product,
					unit_price=product.pro_price,
					quantity=qty,
					discount=item_discount,
					amount=line_total,
				)
				product.stock_quantity = max(0, product.stock_quantity - qty)
				product.is_out_of_stock = product.stock_quantity <= 0
				product.save(update_fields=['stock_quantity', 'is_out_of_stock'])

			Payment.objects.create(
				order=order,
				payment_method=payment_method,
				payment_status='PENDING',
			)

			add_tracking_entry(order, status='Order Placed', updated_by='Admin', notes='Order manually created by admin.')
			if has_rx:
				add_tracking_entry(order, status='Pending', updated_by='System', notes='Prescription verification required.')

		messages.success(request, f'Manual order {order.order_uid} created successfully.')
		return redirect('admin_order_detail', order_uid=order.order_uid)

	return render(request, 'admin_orders/create_order.html', {
		'customers': customers,
		'products': products,
		'payment_methods': ['COD', 'Online'],
	})


def order_invoice_pdf(request, order_uid):
	order_qs = Order.objects.select_related('u_id', 'status_id')
	order = get_object_or_404(order_qs, order_uid=order_uid)
	is_admin_user = bool(getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff)
	if not is_admin_user:
		if 'user_id' not in request.session or order.u_id_id != request.session['user_id']:
			return redirect('login')
	order_items = Order_Item.objects.filter(order_id=order).select_related('pro_id').order_by('id')
	payment = Payment.objects.filter(order=order).first()

	if not order.invoice_number and order.status_name in {'Confirmed', 'Packed', 'Assigned', 'Out for Delivery', 'Delivered'}:
		order.generate_invoice_number()
		order.save(update_fields=['invoice_number'])

	try:
		from reportlab.lib.pagesizes import A4
		from reportlab.lib import colors
		from reportlab.pdfgen import canvas
	except ModuleNotFoundError:
		return HttpResponse(
			"Invoice PDF generation is unavailable because the 'reportlab' package is not installed.\n"
			"Install it with: pip install reportlab\n",
			status=503,
			content_type='text/plain; charset=utf-8',
		)

	buffer = BytesIO()
	p = canvas.Canvas(buffer, pagesize=A4)
	width, height = A4
	left = 34
	right = width - 34
	w = right - left
	theme = colors.HexColor("#0B8A67")

	company_name = "Ananta Pharmacy"
	company_site = "www.anantapharmacy.com"
	company_phone = "+91 99748 94244"
	company_email = "support@anantapharmacy.com"
	company_address = "416/418 Center Point, Vande Matram, Gota, Ahmedabad, Gujarat 380022"
	gstin = "24ABCDE1234F1Z5"
	dl_no = "AP-RETAIL-2026-001"

	def fmt_money(v):
		return f"INR {Decimal(v):,.2f}"

	def wrap(text, max_width, size=8.5, font="Helvetica"):
		words = str(text or "-").split()
		lines, cur = [], ""
		for word in words:
			test = f"{cur} {word}".strip()
			if p.stringWidth(test, font, size) <= max_width:
				cur = test
			else:
				if cur:
					lines.append(cur)
				cur = word
		if cur:
			lines.append(cur)
		return lines or ["-"]

	def draw_header(y_top):
		logo_path = os.path.join(settings.BASE_DIR, 'static', 'img', 'ananta-mark.svg')
		fallback_logo_path = os.path.join(settings.BASE_DIR, 'static', 'img', 'favicon.png')
		logo_x = left
		text_x = left + 82
		if os.path.exists(logo_path):
			try:
				p.setFillColor(colors.HexColor("#F2FBF7"))
				p.roundRect(logo_x, y_top - 46, 64, 64, 8, stroke=0, fill=1)
				p.drawImage(ImageReader(logo_path), logo_x + 6, y_top - 40, width=52, height=52, preserveAspectRatio=True, mask='auto')
			except Exception:
				if os.path.exists(fallback_logo_path):
					try:
						p.setFillColor(colors.HexColor("#F2FBF7"))
						p.roundRect(logo_x, y_top - 46, 64, 64, 8, stroke=0, fill=1)
						p.drawImage(ImageReader(fallback_logo_path), logo_x + 10, y_top - 36, width=44, height=44, preserveAspectRatio=True, mask='auto')
					except Exception:
						text_x = left
				else:
					text_x = left
		else:
			text_x = left

		p.setFont("Helvetica-Bold", 21)
		p.setFillColor(colors.black)
		p.drawString(text_x, y_top, company_name)

		right_col_w = 220
		right_col_x = right - right_col_w
		left_text_max_w = max(180, right_col_x - text_x - 14)

		p.setFont("Helvetica-Bold", 10)
		p.drawString(right_col_x, y_top + 10, "Name : Ananta Pharmacy")
		p.drawString(right_col_x, y_top - 8, f"Phone : {company_phone.replace(' ', '')}")
		email_lines = wrap(f"Email : {company_email}", right_col_w, 10, "Helvetica-Bold")
		p.drawString(right_col_x, y_top - 26, email_lines[0])
		if len(email_lines) > 1:
			p.drawString(right_col_x, y_top - 38, email_lines[1])

		p.setFont("Helvetica", 11)
		lines = wrap(company_address, left_text_max_w, 11)
		p.drawString(text_x, y_top - 26, lines[0] if lines else "")
		if len(lines) > 1:
			p.drawString(text_x, y_top - 44, lines[1])

		band_top = y_top - 66
		band_h = 28
		p.setStrokeColor(theme)
		p.setLineWidth(1.4)
		p.rect(left, band_top - band_h, w, band_h, stroke=1, fill=0)
		p.setFont("Helvetica-Bold", 13)
		p.setFillColor(theme)
		p.drawString(left + 6, band_top - 19, f"GSTIN : {gstin}")
		p.setFont("Helvetica-Bold", 23)
		p.drawCentredString((left + right) / 2, band_top - 21, "TAX INVOICE")
		p.setFont("Helvetica-Bold", 12)
		p.drawRightString(right - 8, band_top - 18, "ORIGINAL FOR RECIPIENT")
		return band_top - band_h

	def draw_party_and_invoice(y_top):
		box_h = 118
		mid = left + (w * 0.56)
		p.setStrokeColor(theme)
		p.setLineWidth(1.2)
		p.rect(left, y_top - box_h, w, box_h, stroke=1, fill=0)
		p.line(mid, y_top, mid, y_top - box_h)

		p.setFont("Helvetica-Bold", 11)
		p.setFillColor(colors.black)
		p.drawString(left + 6, y_top - 14, "Customer Detail")
		p.drawString(mid + 6, y_top - 14, "Invoice Detail")

		customer_lines = wrap(f"{order.customer_name or order.u_id.u_name}, {order.customer_email or order.u_id.email}", (mid - left) - 18, 9)
		address_lines = wrap(order.delivery_address or "-", (mid - left) - 18, 9)

		p.setFont("Helvetica-Bold", 10)
		p.drawString(left + 6, y_top - 34, "M/S")
		p.setFont("Helvetica", 9.5)
		yy = y_top - 34
		for ln in customer_lines[:2]:
			p.drawString(left + 68, yy, ln)
			yy -= 12
		p.setFont("Helvetica-Bold", 10)
		p.drawString(left + 6, y_top - 59, "Address")
		p.setFont("Helvetica", 9.5)
		yy = y_top - 59
		for ln in address_lines[:3]:
			p.drawString(left + 68, yy, ln)
			yy -= 12
		p.setFont("Helvetica-Bold", 10)
		p.drawString(left + 6, y_top - 95, "Place of Supply")
		p.setFont("Helvetica", 9.5)
		p.drawString(left + 95, y_top - 95, "Gujarat (24)")

		p.setFont("Helvetica-Bold", 10)
		p.drawString(mid + 6, y_top - 34, "Invoice No.")
		p.drawString(mid + 6, y_top - 52, "Invoice Date")
		p.drawString(mid + 6, y_top - 70, "Order UID")
		p.drawString(mid + 6, y_top - 88, "Payment")
		p.drawString(mid + 6, y_top - 106, "Payment Ref")
		p.setFont("Helvetica", 9.5)
		p.drawString(mid + 88, y_top - 34, str(order.invoice_number or order.order_uid))
		p.drawString(mid + 88, y_top - 52, order.order_date.strftime("%d-%b-%Y"))
		p.drawString(mid + 88, y_top - 70, order.order_uid)
		p.drawString(mid + 88, y_top - 88, f"{order.payment_method} / {order.payment_status}")
		p.drawString(mid + 88, y_top - 106, str(payment.razorpay_payment_id if payment and payment.razorpay_payment_id else "-")[:26])
		return y_top - box_h

	def draw_items_table(y_top):
		header_h = 24
		table_h = 240
		p.setStrokeColor(theme)
		p.setLineWidth(1.2)
		p.rect(left, y_top - table_h, w, table_h, stroke=1, fill=0)
		p.setFillColor(colors.HexColor("#EAF7F2"))
		p.rect(left, y_top - header_h, w, header_h, stroke=1, fill=1)

		# Columns
		col = [24, 248, 50, 70, 63, 72]
		x_edges = [left]
		x = left
		for c in col[:-1]:
			x += c
			x_edges.append(x)
			p.line(x, y_top, x, y_top - table_h)
		x_edges.append(right)

		p.setFont("Helvetica-Bold", 9.5)
		p.setFillColor(colors.black)
		p.drawCentredString((x_edges[0] + x_edges[1]) / 2, y_top - 16, "Sr.")
		p.drawCentredString((x_edges[1] + x_edges[2]) / 2, y_top - 16, "Name of Product / Service")
		p.drawCentredString((x_edges[2] + x_edges[3]) / 2, y_top - 16, "Qty")
		p.drawCentredString((x_edges[3] + x_edges[4]) / 2, y_top - 16, "Rate")
		p.drawCentredString((x_edges[4] + x_edges[5]) / 2, y_top - 16, "Discount")
		p.drawCentredString((x_edges[5] + x_edges[6]) / 2, y_top - 16, "Taxable Value")

		y = y_top - header_h - 14
		p.setFont("Helvetica", 9.2)
		for i, item in enumerate(order_items, start=1):
			if y < y_top - table_h + 30:
				break
			p.drawCentredString((x_edges[0] + x_edges[1]) / 2, y, str(i))
			p.drawString(x_edges[1] + 6, y, (item.pro_id.pro_name or "-")[:46])
			p.drawRightString(x_edges[3] - 6, y, str(item.quantity))
			p.drawRightString(x_edges[4] - 6, y, f"{Decimal(item.unit_price):,.2f}")
			p.drawRightString(x_edges[5] - 6, y, f"{Decimal(item.discount):,.2f}")
			p.drawRightString(x_edges[6] - 6, y, f"{Decimal(item.amount):,.2f}")
			y -= 16

		# Total row
		p.line(left, y_top - table_h + 22, right, y_top - table_h + 22)
		p.setFont("Helvetica-Bold", 10)
		p.drawRightString(x_edges[2] - 4, y_top - table_h + 7, "Total")
		total_qty = sum(i.quantity for i in order_items)
		p.drawRightString(x_edges[3] - 6, y_top - table_h + 7, str(total_qty))
		p.drawRightString(x_edges[6] - 6, y_top - table_h + 7, f"{Decimal(order.final_amount):,.2f}")
		return y_top - table_h

	def draw_amount_and_tax(y_top):
		# Total in words
		box_h = 36
		p.setStrokeColor(theme)
		p.rect(left, y_top - box_h, w, box_h, stroke=1, fill=0)
		p.setFont("Helvetica", 10)
		p.drawString(left + 8, y_top - 14, "Total in words")
		p.setFont("Helvetica-Bold", 10.5)
		p.drawString(left + 8, y_top - 29, "FOUR THOUSAND FIVE HUNDRED FIFTEEN RUPEES ONLY")

		# GST summary table
		y = y_top - box_h
		t_h = 76
		p.rect(left, y - t_h, w, t_h, stroke=1, fill=0)
		head_h = 20
		p.setFillColor(colors.HexColor("#EAF7F2"))
		p.rect(left, y - head_h, w, head_h, stroke=1, fill=1)

		parts = [104, 114, 104, 104, w - 426]
		edges = [left]
		x = left
		for part in parts[:-1]:
			x += part
			edges.append(x)
			p.line(x, y, x, y - t_h)
		edges.append(right)

		p.setFont("Helvetica-Bold", 9.2)
		p.setFillColor(colors.black)
		p.drawCentredString((edges[0] + edges[1]) / 2, y - 14, "HSN / SAC")
		p.drawCentredString((edges[1] + edges[2]) / 2, y - 14, "Taxable Value")
		p.drawCentredString((edges[2] + edges[3]) / 2, y - 14, "CGST Amount")
		p.drawCentredString((edges[3] + edges[4]) / 2, y - 14, "SGST Amount")
		p.drawCentredString((edges[4] + edges[5]) / 2, y - 14, "Total Tax")

		cgst, sgst = _gst_split_from_tax_amount(order.tax_amount)
		p.setFont("Helvetica", 9)
		p.drawString(edges[0] + 4, y - 34, str(order_items.first().pro_id.id if order_items.exists() else "-"))
		p.drawRightString(edges[2] - 4, y - 34, f"{Decimal(order.amount):,.2f}")
		p.drawRightString(edges[3] - 4, y - 34, f"{cgst:,.2f}")
		p.drawRightString(edges[4] - 4, y - 34, f"{sgst:,.2f}")
		p.drawRightString(edges[5] - 4, y - 34, f"{Decimal(order.tax_amount):,.2f}")
		p.setFont("Helvetica-Bold", 9.2)
		p.drawString(edges[0] + 4, y - 55, "Total")
		p.drawRightString(edges[2] - 4, y - 55, f"{Decimal(order.amount):,.2f}")
		p.drawRightString(edges[3] - 4, y - 55, f"{cgst:,.2f}")
		p.drawRightString(edges[4] - 4, y - 55, f"{sgst:,.2f}")
		p.drawRightString(edges[5] - 4, y - 55, f"{Decimal(order.tax_amount):,.2f}")
		return y - t_h

	def draw_terms_footer(y_top):
		h = 98
		left_w = w * 0.70
		p.setStrokeColor(theme)
		p.rect(left, y_top - h, w, h, stroke=1, fill=0)
		p.line(left + left_w, y_top, left + left_w, y_top - h)
		p.line(left + left_w, y_top - 40, right, y_top - 40)
		p.line(left + left_w, y_top - 80, right, y_top - 80)

		p.setFont("Helvetica-Bold", 9.5)
		p.drawCentredString(left + (left_w / 2), y_top - 14, "Terms and Conditions")
		p.setFont("Helvetica", 9)
		p.drawString(left + 6, y_top - 30, "Subject to Ahmedabad Jurisdiction.")
		p.drawString(left + 6, y_top - 44, "Our Responsibility ceases as soon as goods leaves our premises.")
		p.drawString(left + 6, y_top - 58, "Medicines once sold will not be taken back (if opened).")
		p.drawString(left + 6, y_top - 72, "Delivery Ex-Premises.")

		p.setFont("Helvetica-Bold", 7.2)
		cert_lines = wrap("Certified that the particulars given above are true and correct.", (w - left_w) - 8, 7.2, "Helvetica-Bold")
		p.drawCentredString(left + left_w + ((w - left_w) / 2), y_top - 12, cert_lines[0])
		if len(cert_lines) > 1:
			p.drawCentredString(left + left_w + ((w - left_w) / 2), y_top - 20, cert_lines[1])
		p.setFont("Helvetica-Bold", 12)
		p.drawCentredString(left + left_w + ((w - left_w) / 2), y_top - 58, f"For {company_name}")
		p.setFont("Helvetica-Bold", 8.5)
		p.drawCentredString(left + left_w + ((w - left_w) / 2), y_top - 93, "Authorised Signatory")
		return y_top - h

	def draw_bottom_footer(page_no):
		p.setFont("Helvetica", 8)
		p.setFillColor(colors.HexColor("#4D5D68"))
		p.drawString(left, 22, f"Generated: {timezone.localtime(timezone.now()).strftime('%d %b %Y %I:%M %p')}")
		p.drawCentredString((left + right) / 2, 22, f" {company_site}  |  {company_phone}  |  {company_email} ")
		p.drawRightString(right, 22, f"Page {page_no}")

	# Build full page
	page = 1
	y = height - 46
	y = draw_header(y)
	y -= 4
	y = draw_party_and_invoice(y)
	y -= 10
	y = draw_items_table(y)
	y -= 2
	y = draw_amount_and_tax(y)
	y -= 2
	draw_terms_footer(y)
	draw_bottom_footer(page)

	p.showPage()
	p.save()
	buffer.seek(0)

	response = HttpResponse(buffer.read(), content_type='application/pdf')
	response['Content-Disposition'] = f'attachment; filename=\"invoice_{order.order_uid}.pdf\"'
	return response


def order_payment_receipt(request, order_uid):
	order_qs = Order.objects.select_related('u_id', 'status_id')
	order = get_object_or_404(order_qs, order_uid=order_uid)
	is_admin_user = bool(getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff)
	if not is_admin_user:
		if 'user_id' not in request.session or order.u_id_id != request.session['user_id']:
			return redirect('login')
	if (order.payment_method or '').strip().upper() != 'ONLINE':
		messages.error(request, 'Payment receipt is available only for online payments.')
		return redirect('admin_order_detail' if is_admin_user else 'order_detail', order_uid=order_uid)

	payment = Payment.objects.filter(order=order).first()
	if not payment:
		messages.error(request, 'Payment record not found for this order.')
		return redirect('admin_order_detail' if is_admin_user else 'order_detail', order_uid=order_uid)

	raw_payment_status = (payment.payment_status or order.payment_status or 'PENDING').strip().upper()
	if raw_payment_status == 'VERIFIED':
		payment_status_label = 'SUCCESS'
		payment_status_class = 'status-success'
	elif raw_payment_status == 'FAILED':
		payment_status_label = 'FAILED'
		payment_status_class = 'status-failed'
	else:
		payment_status_label = 'PENDING'
		payment_status_class = 'status-pending'

	return render(request, 'payment_receipt.html', {
		'order': order,
		'payment': payment,
		'payment_status_label': payment_status_label,
		'payment_status_class': payment_status_class,
		'paid_amount': order.final_amount or order.amount or Decimal('0.00'),
		'payment_datetime': timezone.localtime(payment.created_at if payment.created_at else order.order_date),
		'payment_reference': payment.razorpay_payment_id or payment.razorpay_order_id or '-',
	})


def order_payment_receipt_pdf(request, order_uid):
	order_qs = Order.objects.select_related('u_id', 'status_id')
	order = get_object_or_404(order_qs, order_uid=order_uid)
	is_admin_user = bool(getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff)
	if not is_admin_user:
		if 'user_id' not in request.session or order.u_id_id != request.session['user_id']:
			return redirect('login')
	if (order.payment_method or '').strip().upper() != 'ONLINE':
		messages.error(request, 'Payment receipt is available only for online payments.')
		return redirect('admin_order_detail' if is_admin_user else 'order_detail', order_uid=order_uid)

	payment = Payment.objects.filter(order=order).first()
	if not payment:
		messages.error(request, 'Payment record not found for this order.')
		return redirect('admin_order_detail' if is_admin_user else 'order_detail', order_uid=order_uid)

	try:
		from reportlab.lib.pagesizes import A4
		from reportlab.lib import colors
		from reportlab.pdfgen import canvas
	except ModuleNotFoundError:
		return HttpResponse(
			"Payment receipt generation is unavailable because the 'reportlab' package is not installed.\n"
			"Install it with: pip install reportlab\n",
			status=503,
			content_type='text/plain; charset=utf-8',
		)

	buffer = BytesIO()
	p = canvas.Canvas(buffer, pagesize=A4)
	width, height = A4
	card_w = 540
	card_h = 700
	card_x = (width - card_w) / 2
	card_y = (height - card_h) / 2

	def _money(value):
		return f"INR {Decimal(value or '0.00'):,.2f}"

	raw_payment_status = (payment.payment_status or order.payment_status or 'PENDING').strip().upper()
	if raw_payment_status == 'VERIFIED':
		display_status = 'SUCCESS'
	elif raw_payment_status == 'FAILED':
		display_status = 'FAILED'
	else:
		display_status = 'PENDING'
	status_color = (
		colors.HexColor('#0E9F6E')
		if display_status == 'SUCCESS'
		else colors.HexColor('#C2410C')
		if display_status == 'FAILED'
		else colors.HexColor('#9A6700')
	)
	status_bg = (
		colors.HexColor('#E7F9F0')
		if display_status == 'SUCCESS'
		else colors.HexColor('#FEECEE')
		if display_status == 'FAILED'
		else colors.HexColor('#FFF6E6')
	)
	status_border = (
		colors.HexColor('#BDE9D0')
		if display_status == 'SUCCESS'
		else colors.HexColor('#F4C7CD')
		if display_status == 'FAILED'
		else colors.HexColor('#F3D8A4')
	)
	paid_amount = order.final_amount or order.amount or Decimal('0.00')
	payment_time = timezone.localtime(payment.created_at if payment.created_at else order.order_date)
	payment_ref = payment.razorpay_payment_id or payment.razorpay_order_id or '-'
	customer_name = order.customer_name or order.u_id.u_name or '-'
	customer_email = order.customer_email or order.u_id.email or '-'
	support_email = 'support@anantapharmacy.com'

	p.setFillColor(colors.HexColor('#EEF3F7'))
	p.rect(0, 0, width, height, stroke=0, fill=1)

	p.setFillColor(colors.white)
	p.setStrokeColor(colors.HexColor('#CFDDE8'))
	p.setLineWidth(1)
	p.roundRect(card_x, card_y, card_w, card_h, 18, stroke=1, fill=1)

	header_h = 96
	p.setFillColor(colors.HexColor('#EAF2F8'))
	p.setStrokeColor(colors.HexColor('#D3E2EE'))
	p.roundRect(card_x + 1, card_y + card_h - header_h - 1, card_w - 2, header_h, 16, stroke=1, fill=1)

	header_y = card_y + card_h - 34
	icon_x = card_x + 22
	icon_y = header_y - 35
	p.setFillColor(colors.HexColor('#DCE8F2'))
	p.setStrokeColor(colors.HexColor('#BDD0DE'))
	p.roundRect(icon_x, icon_y, 38, 38, 10, stroke=1, fill=1)
	p.setFillColor(colors.HexColor('#14A86A'))
	p.roundRect(icon_x + 10, icon_y + 10, 18, 18, 5, stroke=0, fill=1)
	p.setFillColor(colors.white)
	p.setFont("Helvetica-Bold", 14)
	p.drawCentredString(icon_x + 19, icon_y + 14.2, "+")

	p.setFillColor(colors.HexColor('#102F45'))
	p.setFont("Helvetica-Bold", 23)
	p.drawString(card_x + 72, header_y - 8, "Ananta Pharmacy")
	p.setFont("Helvetica-Bold", 14)
	p.setFillColor(colors.HexColor('#274D69'))
	p.drawString(card_x + 72, header_y - 33, "Payment Receipt")

	badge_w = 110
	badge_h = 30
	badge_x = card_x + card_w - badge_w - 22
	badge_y = header_y - 30
	p.setFillColor(status_bg)
	p.setStrokeColor(status_border)
	p.roundRect(badge_x, badge_y, badge_w, badge_h, 9, stroke=1, fill=1)
	p.setFillColor(status_color)
	p.setFont("Helvetica-Bold", 12)
	p.drawCentredString(badge_x + (badge_w / 2), badge_y + 10, display_status)

	content_top = card_y + card_h - header_h - 24
	p.setStrokeColor(colors.HexColor('#D8E5ED'))
	p.line(card_x + 18, content_top, card_x + card_w - 18, content_top)

	def fit_text(text, font_name="Helvetica-Bold", font_size=12, max_width=180):
		value = str(text or "-")
		if p.stringWidth(value, font_name, font_size) <= max_width:
			return value
		short = value
		while short and p.stringWidth(short + "...", font_name, font_size) > max_width:
			short = short[:-1]
		return (short + "...") if short else "..."

	def draw_section_box(title, box_top, box_h):
		p.setFillColor(colors.HexColor('#F5F9FC'))
		p.setStrokeColor(colors.HexColor('#D9E6EF'))
		p.roundRect(card_x + 22, box_top - box_h, card_w - 44, box_h, 11, stroke=1, fill=1)
		p.setFillColor(colors.HexColor('#102F45'))
		p.setFont("Helvetica-Bold", 13)
		p.drawString(card_x + 36, box_top - 21, title)

	def draw_pair_cell(x, top_y, w, h, label, value, value_color=colors.HexColor('#0F2F46'), emphasize=False):
		p.setFillColor(colors.white)
		p.setStrokeColor(colors.HexColor('#D2E1EC'))
		p.roundRect(x, top_y - h, w, h, 9, stroke=1, fill=1)
		p.setFillColor(colors.HexColor('#4E6C82'))
		p.setFont("Helvetica", 10.5)
		p.drawString(x + 11, top_y - 18, label)
		p.setFillColor(value_color)
		p.setFont("Helvetica-Bold", 15 if emphasize else 13.5)
		p.drawString(x + 11, top_y - 40, fit_text(value, "Helvetica-Bold", 15 if emphasize else 13.5, w - 22))

	section_gap = 14
	payment_h = 214
	order_h = 132
	customer_h = 132
	payment_top = content_top - 20
	order_top = payment_top - payment_h - section_gap
	customer_top = order_top - order_h - section_gap

	# Payment Information
	draw_section_box("Payment Information", payment_top, payment_h)
	cell_gap = 12
	cell_w = (card_w - 44 - 24 - cell_gap) / 2
	left_x = card_x + 36
	right_x = left_x + cell_w + cell_gap
	top_y = payment_top - 38
	cell_h = 74
	draw_pair_cell(left_x, top_y, cell_w, cell_h, "Payment ID", payment_ref, colors.HexColor('#0B5FA0'), True)
	draw_pair_cell(right_x, top_y, cell_w, cell_h, "Payment Method", "Razorpay (ONLINE)")
	draw_pair_cell(left_x, top_y - (cell_h + cell_gap), cell_w, cell_h, "Paid Amount", _money(paid_amount), colors.HexColor('#0A7A52'), True)
	draw_pair_cell(right_x, top_y - (cell_h + cell_gap), cell_w, cell_h, "Date & Time", payment_time.strftime('%d %b %Y, %I:%M %p'))

	# Order Information
	draw_section_box("Order Information", order_top, order_h)
	draw_pair_cell(card_x + 36, order_top - 38, card_w - 72, 74, "Order ID", order.order_uid, colors.HexColor('#102F45'), True)

	# Customer Details
	draw_section_box("Customer Details", customer_top, customer_h)
	top_y = customer_top - 38
	draw_pair_cell(left_x, top_y, cell_w, 74, "Customer Name", customer_name)
	draw_pair_cell(right_x, top_y, cell_w, 74, "Email", customer_email)

	p.setStrokeColor(colors.HexColor('#D6E4EE'))
	p.line(card_x + 24, card_y + 78, card_x + card_w - 24, card_y + 78)
	p.setFillColor(colors.HexColor('#4E6D82'))
	p.setFont("Helvetica-Oblique", 10.8)
	p.drawCentredString(card_x + (card_w / 2), card_y + 56, "Thank you for your payment. This is your official transaction receipt.")
	p.setFont("Helvetica", 10.3)
	p.drawCentredString(card_x + (card_w / 2), card_y + 38, f"For support, contact: {support_email}")

	p.showPage()
	p.save()
	buffer.seek(0)

	response = HttpResponse(buffer.read(), content_type='application/pdf')
	response['Content-Disposition'] = f'attachment; filename=\"payment_receipt_{order.order_uid}.pdf\"'
	return response


def _safe_parse_date(date_value):
	if not date_value:
		return None
	try:
		return date_cls.fromisoformat(date_value)
	except ValueError:
		return None


def _to_decimal(raw, default='0.00'):
	try:
		return Decimal(str(raw))
	except Exception:
		return Decimal(default)


def _report_filter_payload(request):
	return {
		'start_date': (request.GET.get('start_date') or '').strip(),
		'end_date': (request.GET.get('end_date') or '').strip(),
		'order_status': (request.GET.get('order_status') or '').strip(),
		'order_flag': (request.GET.get('order_flag') or '').strip(),
		'order_state': (request.GET.get('order_state') or '').strip(),
		'payment_status': (request.GET.get('payment_status') or '').strip(),
		'category_id': (request.GET.get('category_id') or '').strip(),
		'user_type': (request.GET.get('user_type') or '').strip(),
		'delivery_status': (request.GET.get('delivery_status') or '').strip(),
		'stock_level': (request.GET.get('stock_level') or '').strip(),
	}


def _build_report_querysets(filters):
	orders = Order.objects.select_related('u_id', 'status_id', 'delivery_user')
	payments = Payment.objects.select_related('order')
	products = Product.objects.select_related('subcat_id', 'subcat_id__cat_id')
	users = User.objects.select_related('role_id').exclude(email__in=HIDDEN_ADMIN_USER_EMAILS)
	orders = orders.exclude(order_uid__in=HIDDEN_ADMIN_ORDER_UIDS)
	payments = payments.exclude(order__order_uid__in=HIDDEN_ADMIN_ORDER_UIDS)

	start_date = _safe_parse_date(filters.get('start_date'))
	end_date = _safe_parse_date(filters.get('end_date'))
	order_status = filters.get('order_status')
	order_flag = filters.get('order_flag')
	order_state = filters.get('order_state')
	payment_status = filters.get('payment_status')
	category_id = filters.get('category_id')
	user_type = filters.get('user_type')
	delivery_status = filters.get('delivery_status')
	stock_level = filters.get('stock_level')
	effective_threshold = Greatest(F('low_stock_threshold'), Value(20))

	if start_date:
		orders = orders.filter(order_date__date__gte=start_date)
		payments = payments.filter(order__order_date__date__gte=start_date)
		users = users.filter(created_at__date__gte=start_date)
	if end_date:
		orders = orders.filter(order_date__date__lte=end_date)
		payments = payments.filter(order__order_date__date__lte=end_date)
		users = users.filter(created_at__date__lte=end_date)
	if order_status:
		orders = orders.filter(status_id__status_name=order_status)
		payments = payments.filter(order__status_id__status_name=order_status)
	if payment_status:
		orders = orders.filter(payment_status__iexact=payment_status)
		payments = payments.filter(order__payment_status__iexact=payment_status)
	if order_state and not order_flag and not delivery_status:
		if order_state in {'returned', 'failed'}:
			order_flag = order_state
		else:
			delivery_status = order_state
	if order_flag:
		if order_flag == 'returned':
			orders = orders.filter(status_id__status_name='Returned')
			payments = payments.filter(order__status_id__status_name='Returned')
		elif order_flag == 'failed':
			failed_q = Q(status_id__status_name__iexact='Delivery Failed') | Q(payment_status__iexact='FAILED')
			orders = orders.filter(failed_q)
			payments = payments.filter(Q(order__status_id__status_name__iexact='Delivery Failed') | Q(order__payment_status__iexact='FAILED'))
	if category_id:
		orders = orders.filter(order_item__pro_id__subcat_id__cat_id_id=category_id).distinct()
		payments = payments.filter(order__order_item__pro_id__subcat_id__cat_id_id=category_id).distinct()
		products = products.filter(subcat_id__cat_id_id=category_id)
	if user_type:
		orders = orders.filter(u_id__role_id__role_name=user_type)
		payments = payments.filter(order__u_id__role_id__role_name=user_type)
		users = users.filter(role_id__role_name=user_type)
	if delivery_status:
		orders = orders.filter(status_id__status_name=delivery_status)
		payments = payments.filter(order__status_id__status_name=delivery_status)
	if stock_level:
		products = products.annotate(effective_threshold=effective_threshold)
		if stock_level == 'low':
			products = products.filter(stock_quantity__gt=0, stock_quantity__lte=F('effective_threshold'))
		elif stock_level == 'out':
			products = products.filter(stock_quantity=0)
		elif stock_level == 'in':
			products = products.filter(stock_quantity__gt=F('effective_threshold'))

	return {
		'orders': orders,
		'payments': payments,
		'products': products,
		'users': users,
	}


def _monthly_points(queryset, date_field, sum_field=None):
	annotate_field = TruncMonth(date_field)
	if sum_field:
		rows = (
			queryset.annotate(point=annotate_field)
			.values('point')
			.annotate(total=Sum(sum_field))
			.order_by('point')
		)
	else:
		rows = (
			queryset.annotate(point=annotate_field)
			.values('point')
			.annotate(total=Count('id'))
			.order_by('point')
		)
	labels = [row['point'].strftime('%b %Y') for row in rows if row['point']]
	values = [float(row['total'] or 0) for row in rows]
	return labels, values


def _daily_points(queryset, date_field, sum_field=None):
	annotate_field = TruncDate(date_field)
	if sum_field:
		rows = (
			queryset.annotate(point=annotate_field)
			.values('point')
			.annotate(total=Sum(sum_field))
			.order_by('point')
		)
	else:
		rows = (
			queryset.annotate(point=annotate_field)
			.values('point')
			.annotate(total=Count('id'))
			.order_by('point')
		)
	labels = [row['point'].strftime('%d %b') for row in rows if row['point']]
	values = [float(row['total'] or 0) for row in rows]
	return labels, values


def _build_excel_response(report_name, dataframe):
	"""Return an Excel file response with timezone-unaware datetimes.

	Pandas raises ``ValueError: Excel does not support datetimes with timezones``
	if any column has a tz-aware dtype.  Strip the timezone information from
	all datetime columns before writing; the data itself (UTC) is preserved.
	"""
	try:
		import pandas as pd
	except ImportError:
		raise RuntimeError('pandas is not installed. Please run: pip install pandas openpyxl xlsxwriter')

	# operate on a copy so original queryset data remains untouched
	dataframe = dataframe.copy()

	# convert tz-aware datetimes to naive (UTC)
	for col in dataframe.columns:
		if pd.api.types.is_datetime64_any_dtype(dataframe[col]):
			# ``dt.tz`` is not None when series is tz-aware
			tz = getattr(dataframe[col].dt, 'tz', None)
			if tz is not None:
				dataframe[col] = dataframe[col].dt.tz_convert(None)

	output = BytesIO()
	with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
		dataframe.to_excel(writer, sheet_name='Report', index=False, startrow=2)
		workbook = writer.book
		worksheet = writer.sheets['Report']
		header_format = workbook.add_format({'bold': True, 'font_color': 'white', 'bg_color': '#1f4e78'})
		title_format = workbook.add_format({'bold': True, 'font_size': 14})
		meta_format = workbook.add_format({'italic': True, 'font_color': '#666666'})
		worksheet.write(0, 0, f'{report_name} - Pharmacy eCommerce', title_format)
		worksheet.write(1, 0, f"Generated at: {timezone.localtime(timezone.now()).strftime('%d %b %Y %I:%M %p')}", meta_format)
		for col_num, value in enumerate(dataframe.columns.values):
			worksheet.write(2, col_num, value, header_format)
			worksheet.set_column(col_num, col_num, max(16, len(str(value)) + 2))

	output.seek(0)
	filename = f"{report_name.lower().replace(' ', '_')}_{timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')}.xlsx"
	response = HttpResponse(output.read(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
	response['Content-Disposition'] = f'attachment; filename=\"{filename}\"'
	return response


def _build_csv_response(report_name, rows, headers):
	from io import StringIO
	output = StringIO()
	writer = csv.writer(output)
	writer.writerow(headers)
	for row in rows:
		writer.writerow(row)
	output.seek(0)
	filename = f"{report_name.lower().replace(' ', '_')}_{timezone.localtime(timezone.now()).strftime('%Y%m%d_%H%M')}.csv"
	response = HttpResponse(output.read(), content_type='text/csv')
	response['Content-Disposition'] = f'attachment; filename=\"{filename}\"'
	return response


@staff_member_required
@admin_role_required
def admin_reports_dashboard(request):
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	orders = querysets['orders']
	payments = querysets['payments']
	products = querysets['products']
	users = querysets['users']
	today = timezone.localdate()
	expiring_7_days = Product.objects.filter(
		expiry_date__gte=today,
		expiry_date__lte=today + timedelta(days=7),
	)
	expiring_30_days = Product.objects.filter(
		expiry_date__gt=today + timedelta(days=7),
		expiry_date__lte=today + timedelta(days=30),
	)
	expired_products = Product.objects.filter(expiry_date__lt=today)

	total_revenue = payments.aggregate(total=Sum('order__final_amount'))['total'] or Decimal('0.00')
	total_orders = orders.count()
	total_users = users.count()
	total_products = products.count()
	low_stock_products = products.filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold')).count()
	out_of_stock_products = products.filter(stock_quantity=0).count()
	average_order_value = orders.aggregate(avg=Avg('amount'))['avg'] or Decimal('0.00')
	active_users = users.filter(is_active=True).count()
	new_users_this_month = users.filter(created_at__year=timezone.now().year, created_at__month=timezone.now().month).count()

	sales_day_labels, sales_day_values = _daily_points(orders.exclude(status_id__status_name='Cancelled'), 'order_date', 'final_amount')
	sales_month_labels, sales_month_values = _monthly_points(orders.exclude(status_id__status_name='Cancelled'), 'order_date', 'final_amount')
	order_day_labels, order_day_values = _daily_points(orders, 'order_date')
	order_month_labels, order_month_values = _monthly_points(orders, 'order_date')
	user_month_labels, user_month_values = _monthly_points(users, 'created_at')

	order_status_rows = (
		orders.values('status_id__status_name')
		.annotate(total=Count('id'))
		.order_by('status_id__status_name')
	)
	order_status_labels = [row['status_id__status_name'] or 'Unknown' for row in order_status_rows]
	order_status_values = [row['total'] for row in order_status_rows]

	stock_distribution = {
		'In Stock': products.filter(stock_quantity__gt=F('low_stock_threshold')).count(),
		'Low Stock': low_stock_products,
		'Out of Stock': out_of_stock_products,
	}
	category_stock_rows = (
		products.values('subcat_id__cat_id__cat_name')
		.annotate(total_stock=Sum('stock_quantity'))
		.order_by('subcat_id__cat_id__cat_name')
	)
	category_stock_labels = [row['subcat_id__cat_id__cat_name'] or 'Uncategorized' for row in category_stock_rows]
	category_stock_values = [int(row['total_stock'] or 0) for row in category_stock_rows]

	top_product_rows = (
		Order_Item.objects
		.filter(order_id__in=orders)
		.values('pro_id__pro_name')
		.annotate(units_sold=Sum('quantity'), revenue_generated=Sum('amount'))
		.order_by('-units_sold')
	)
	top_products_table = list(top_product_rows[:25])
	top_products_chart = list(top_product_rows[:10])

	order_rows = list(
		orders.values(
			'order_uid',
			'customer_name',
			'order_date',
			'amount',
			'payment_method',
			'payment_status',
			'status_id__status_name',
		).order_by('-order_date')[:150]
	)
	stock_rows = list(
		products.values(
			'pro_name',
			'stock_quantity',
			'low_stock_threshold',
			'subcat_id__cat_id__cat_name',
			'is_out_of_stock',
		).order_by('pro_name')[:200]
	)
	user_rows = list(
		users.values(
			'u_name',
			'email',
			'created_at',
			'role_id__role_name',
		).order_by('-created_at')[:200]
	)

	context = {
		'filters': filters,
		'order_status_options': ['Pending', 'Confirmed', 'Packed', 'Assigned', 'Out for Delivery', 'Delivered', 'Cancelled'],
		'delivery_status_options': ['Out for Delivery', 'Delivered'],
		'category_options': Category.objects.filter(is_active=True).order_by('cat_name'),
		'user_type_options': User_Role.objects.order_by('role_name'),
		'cards': {
			'total_revenue': total_revenue,
			'total_orders': total_orders,
			'total_users': total_users,
			'total_products': total_products,
			'low_stock_products': low_stock_products,
		},
		'sales_summary': {
			'total_revenue': total_revenue,
			'total_orders': total_orders,
			'average_order_value': average_order_value,
		},
		'order_summary': {
			'total_orders': total_orders,
			'pending_orders': orders.filter(status_id__status_name='Pending').count(),
			'confirmed_orders': orders.filter(status_id__status_name='Confirmed').count(),
			'packed_orders': orders.filter(status_id__status_name='Packed').count(),
			'assigned_orders': orders.filter(status_id__status_name='Assigned').count(),
			'delivered_orders': orders.filter(status_id__status_name='Delivered').count(),
			'cancelled_orders': orders.filter(status_id__status_name='Cancelled').count(),
		},
		'stock_summary': {
			'total_products': total_products,
			'low_stock_products': low_stock_products,
			'out_of_stock_products': out_of_stock_products,
		},
		'user_summary': {
			'total_users': total_users,
			'new_users_this_month': new_users_this_month,
			'active_users': active_users,
		},
		'order_rows': order_rows,
		'stock_rows': stock_rows,
		'user_rows': user_rows,
		'top_products_table': top_products_table,
		'charts': {
			'sales_per_day': {'labels': sales_day_labels, 'values': sales_day_values},
			'sales_per_month': {'labels': sales_month_labels, 'values': sales_month_values},
			'orders_by_status': {'labels': order_status_labels, 'values': order_status_values},
			'orders_per_day': {'labels': order_day_labels, 'values': order_day_values},
			'orders_per_month': {'labels': order_month_labels, 'values': order_month_values},
			'stock_distribution': {'labels': list(stock_distribution.keys()), 'values': list(stock_distribution.values())},
			'category_wise_stock': {'labels': category_stock_labels, 'values': category_stock_values},
			'user_registrations_per_month': {'labels': user_month_labels, 'values': user_month_values},
			'user_growth_trend': {'labels': user_month_labels, 'values': user_month_values},
			'top_selling_products': {
				'labels': [row['pro_id__pro_name'] for row in top_products_chart],
				'values': [float(row['units_sold'] or 0) for row in top_products_chart],
			},
		},
		'charts_json': json.dumps({
			'sales_per_day': {'labels': sales_day_labels, 'values': sales_day_values},
			'sales_per_month': {'labels': sales_month_labels, 'values': sales_month_values},
			'orders_by_status': {'labels': order_status_labels, 'values': order_status_values},
			'orders_per_day': {'labels': order_day_labels, 'values': order_day_values},
			'orders_per_month': {'labels': order_month_labels, 'values': order_month_values},
			'stock_distribution': {'labels': list(stock_distribution.keys()), 'values': list(stock_distribution.values())},
			'category_wise_stock': {'labels': category_stock_labels, 'values': category_stock_values},
			'user_registrations_per_month': {'labels': user_month_labels, 'values': user_month_values},
			'user_growth_trend': {'labels': user_month_labels, 'values': user_month_values},
			'top_selling_products': {
				'labels': [row['pro_id__pro_name'] for row in top_products_chart],
				'values': [float(row['units_sold'] or 0) for row in top_products_chart],
			},
		}),
		'expiry_alerts': {
			'expiring_7_count': expiring_7_days.count(),
			'expiring_30_count': expiring_30_days.count(),
			'expired_count': expired_products.count(),
			'link_expiring_7': f"{reverse('admin:anantaapp_product_changelist')}?expiry_filter=7days",
			'link_expiring_30': f"{reverse('admin:anantaapp_product_changelist')}?expiry_filter=30days",
			'link_expired': reverse('admin:anantaapp_expiredproduct_changelist'),
		},
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/dashboard.html', context)


@staff_member_required
@admin_role_required
def admin_sales_report(request):
	"""Sales Report - Category wise with charts and tables"""
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	orders = querysets['orders'].exclude(status_id__status_name='Cancelled')
	payments = querysets['payments']
	all_orders = Order.objects.exclude(status_id__status_name='Cancelled')

	total_revenue = payments.aggregate(total=Sum('order__final_amount'))['total'] or Decimal('0.00')
	total_orders = orders.count()
	average_order_value = orders.aggregate(avg=Avg('amount'))['avg'] or Decimal('0.00')

	sales_day_labels, sales_day_values = _daily_points(orders, 'order_date', 'final_amount')
	sales_month_labels, sales_month_values = _monthly_points(orders, 'order_date', 'final_amount')

	# Category wise sales
	category_sales_rows = (
		Order_Item.objects
		.filter(order_id__in=orders)
		.values('pro_id__subcat_id__cat_id__cat_name')
		.annotate(total_revenue=Sum('amount'), units_sold=Sum('quantity'), orders_count=Count('order_id', distinct=True))
		.order_by('-total_revenue')
	)
	category_sales = list(category_sales_rows)
	
	order_rows = list(
		orders.values(
			'order_uid',
			'customer_name',
			'order_date',
			'amount',
			'final_amount',
			'payment_method',
			'payment_status',
			'status_id__status_name',
		).order_by('-order_date')[:100]
	)

	context = {
		'filters': filters,
		'category_options': Category.objects.filter(is_active=True).order_by('cat_name'),
		'user_type_options': User_Role.objects.order_by('role_name'),
		'record_counts': {
			'total': all_orders.count(),
			'filtered': total_orders,
		},
		'sales_summary': {
			'total_revenue': total_revenue,
			'total_orders': total_orders,
			'average_order_value': average_order_value,
		},
		'category_sales': category_sales,
		'order_rows': order_rows,
		'charts': {
			'sales_per_day': {'labels': sales_day_labels, 'values': sales_day_values},
			'sales_per_month': {'labels': sales_month_labels, 'values': sales_month_values},
		},
		'charts_json': json.dumps({
			'sales_per_day': {'labels': sales_day_labels, 'values': sales_day_values},
			'sales_per_month': {'labels': sales_month_labels, 'values': sales_month_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/sales_report.html', context)


@staff_member_required
@admin_role_required
def admin_orders_report(request):
	"""Orders Report - Category wise with status breakdown"""
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	orders = querysets['orders']
	all_orders = Order.objects.all()

	total_orders = orders.count()
	
	order_status_rows = (
		orders.values('status_id__status_name')
		.annotate(total=Count('id'))
		.order_by('status_id__status_name')
	)
	order_status_labels = [row['status_id__status_name'] or 'Unknown' for row in order_status_rows]
	order_status_values = [row['total'] for row in order_status_rows]

	order_day_labels, order_day_values = _daily_points(orders, 'order_date')
	order_month_labels, order_month_values = _monthly_points(orders, 'order_date')
	returned_day_labels, returned_day_values = _daily_points(
		orders.filter(status_id__status_name='Returned'),
		'order_date',
	)
	failed_day_labels, failed_day_values = _daily_points(
		orders.filter(Q(status_id__status_name__iexact='Delivery Failed') | Q(payment_status__iexact='FAILED')),
		'order_date',
	)

	# Category wise orders
	category_orders_rows = (
		Order_Item.objects
		.filter(order_id__in=orders)
		.values('pro_id__subcat_id__cat_id__cat_name')
		.annotate(
			total_orders=Count('order_id', distinct=True),
			total_items=Sum('quantity'),
			total_revenue=Sum('amount')
		)
		.order_by('-total_orders')
	)
	category_orders = list(category_orders_rows)

	order_rows = list(
		orders.values(
			'order_uid',
			'customer_name',
			'order_date',
			'amount',
			'final_amount',
			'payment_method',
			'payment_status',
			'status_id__status_name',
			'delivery_status',
			'order_source',
		).order_by('-order_date')[:100]
	)

	order_summary = {
		'total_orders': total_orders,
		'pending_orders': orders.filter(status_id__status_name='Pending').count(),
		'confirmed_orders': orders.filter(status_id__status_name='Confirmed').count(),
		'packed_orders': orders.filter(status_id__status_name='Packed').count(),
		'assigned_orders': orders.filter(status_id__status_name='Assigned').count(),
		'delivered_orders': orders.filter(status_id__status_name='Delivered').count(),
		'cancelled_orders': orders.filter(status_id__status_name='Cancelled').count(),
		'returned_orders': orders.filter(status_id__status_name='Returned').count(),
		'failed_orders': orders.filter(Q(status_id__status_name__iexact='Delivery Failed') | Q(payment_status__iexact='FAILED')).count(),
	}

	context = {
		'filters': filters,
		'order_status_options': ['Pending', 'Confirmed', 'Packed', 'Assigned', 'Out for Delivery', 'Delivered', 'Completed', 'Cancelled', 'Returned', 'Delivery Failed'],
		'payment_status_options': ['PENDING', 'VERIFIED', 'FAILED'],
		'delivery_status_options': list(
			Order.objects.values_list('delivery_status', flat=True).distinct().order_by('delivery_status')
		),
		'category_options': Category.objects.filter(is_active=True).order_by('cat_name'),
		'user_type_options': User_Role.objects.order_by('role_name'),
		'record_counts': {
			'total': all_orders.count(),
			'filtered': total_orders,
		},
		'order_summary': order_summary,
		'category_orders': category_orders,
		'order_rows': order_rows,
		'charts': {
			'orders_by_status': {'labels': order_status_labels, 'values': order_status_values},
			'orders_per_day': {'labels': order_day_labels, 'values': order_day_values},
			'orders_per_month': {'labels': order_month_labels, 'values': order_month_values},
			'returned_per_day': {'labels': returned_day_labels, 'values': returned_day_values},
			'failed_per_day': {'labels': failed_day_labels, 'values': failed_day_values},
		},
		'charts_json': json.dumps({
			'orders_by_status': {'labels': order_status_labels, 'values': order_status_values},
			'orders_per_day': {'labels': order_day_labels, 'values': order_day_values},
			'orders_per_month': {'labels': order_month_labels, 'values': order_month_values},
			'returned_per_day': {'labels': returned_day_labels, 'values': returned_day_values},
			'failed_per_day': {'labels': failed_day_labels, 'values': failed_day_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/orders_report.html', context)


@staff_member_required
@admin_role_required
def admin_stock_report(request):
	"""Stock Report - Category wise inventory management"""
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	products = querysets['products']
	all_products = Product.objects.all()

	effective_threshold = Greatest(F('low_stock_threshold'), Value(20))
	total_products = products.count()
	low_stock_products = products.filter(stock_quantity__gt=0, stock_quantity__lte=effective_threshold).count()
	out_of_stock_products = products.filter(stock_quantity=0).count()

	stock_distribution = {
		'In Stock': products.filter(stock_quantity__gt=effective_threshold).count(),
		'Low Stock': low_stock_products,
		'Out of Stock': out_of_stock_products,
	}

	# Category wise stock
	category_stock_rows = (
		products.values('subcat_id__cat_id__cat_name')
		.annotate(
			total_stock=Sum('stock_quantity'),
			total_products=Count('id'),
			low_stock_count=Count('id', filter=Q(stock_quantity__gt=0, stock_quantity__lte=effective_threshold)),
			out_of_stock_count=Count('id', filter=Q(stock_quantity=0))
		)
		.order_by('subcat_id__cat_id__cat_name')
	)
	category_stock = list(category_stock_rows)
	category_stock_labels = [row['subcat_id__cat_id__cat_name'] or 'Uncategorized' for row in category_stock_rows]
	category_stock_values = [int(row['total_stock'] or 0) for row in category_stock_rows]

	stock_rows = list(
		products.annotate(effective_threshold=effective_threshold).values(
			'pro_name',
			'pro_code',
			'stock_quantity',
			'low_stock_threshold',
			'effective_threshold',
			'subcat_id__cat_id__cat_name',
			'is_out_of_stock',
		).order_by('pro_name')[:150]
	)

	stock_summary = {
		'total_products': total_products,
		'low_stock_products': low_stock_products,
		'out_of_stock_products': out_of_stock_products,
	}

	context = {
		'filters': filters,
		'category_options': Category.objects.filter(is_active=True).order_by('cat_name'),
		'record_counts': {
			'total': all_products.count(),
			'filtered': total_products,
		},
		'stock_summary': stock_summary,
		'category_stock': category_stock,
		'stock_rows': stock_rows,
		'charts': {
			'stock_distribution': {'labels': list(stock_distribution.keys()), 'values': list(stock_distribution.values())},
			'category_wise_stock': {'labels': category_stock_labels, 'values': category_stock_values},
		},
		'charts_json': json.dumps({
			'stock_distribution': {'labels': list(stock_distribution.keys()), 'values': list(stock_distribution.values())},
			'category_wise_stock': {'labels': category_stock_labels, 'values': category_stock_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/stock_report.html', context)


@staff_member_required
@admin_role_required
def admin_users_report(request):
	"""Users Report - User analytics and growth"""
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	users = querysets['users']
	orders = querysets['orders']
	all_users = User.objects.exclude(email__in=HIDDEN_ADMIN_USER_EMAILS)

	total_users = users.count()
	active_users = users.filter(is_active=True).count()
	inactive_users = users.filter(is_active=False).count()
	new_users_this_month = users.filter(created_at__year=timezone.now().year, created_at__month=timezone.now().month).count()

	user_month_labels, user_month_values = _monthly_points(users, 'created_at')

	# User role distribution
	role_distribution_rows = (
		users.values('role_id__role_name')
		.annotate(count=Count('id'))
		.order_by('role_id__role_name')
	)
	role_dist_labels = [row['role_id__role_name'] or 'Unknown' for row in role_distribution_rows]
	role_dist_values = [row['count'] for row in role_distribution_rows]

	# Most active users
	active_user_rows = (
		Order.objects
		.values('u_id__u_name', 'u_id__email')
		.annotate(order_count=Count('id'), total_spent=Sum('final_amount'))
		.order_by('-order_count')[:20]
	)
	most_active_users = list(active_user_rows)

	user_rows = list(
		users.values(
			'u_name',
			'email',
			'contact_no',
			'created_at',
			'is_active',
			'role_id__role_name',
		).order_by('-created_at')[:100]
	)

	user_summary = {
		'total_users': total_users,
		'active_users': active_users,
		'inactive_users': inactive_users,
		'new_users_this_month': new_users_this_month,
	}

	context = {
		'filters': filters,
		'user_type_options': User_Role.objects.order_by('role_name'),
		'record_counts': {
			'total': all_users.count(),
			'filtered': total_users,
		},
		'user_summary': user_summary,
		'most_active_users': most_active_users,
		'user_rows': user_rows,
		'charts': {
			'user_registrations': {'labels': user_month_labels, 'values': user_month_values},
			'user_growth': {'labels': user_month_labels, 'values': user_month_values},
			'user_role_distribution': {'labels': role_dist_labels, 'values': role_dist_values},
		},
		'charts_json': json.dumps({
			'user_registrations': {'labels': user_month_labels, 'values': user_month_values},
			'user_growth': {'labels': user_month_labels, 'values': user_month_values},
			'user_role_distribution': {'labels': role_dist_labels, 'values': role_dist_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/users_report.html', context)


@staff_member_required
@admin_role_required
def admin_products_report(request):
	"""Products Report - Top selling products and performance"""
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	orders = querysets['orders']
	products = querysets['products']
	all_products = Product.objects.all()

	# Top selling products
	top_product_rows = (
		Order_Item.objects
		.filter(order_id__in=orders)
		.values('pro_id__pro_name', 'pro_id__id')
		.annotate(
			units_sold=Sum('quantity'),
			revenue_generated=Sum('amount'),
			orders_count=Count('order_id', distinct=True)
		)
		.order_by('-units_sold')
	)
	top_products = list(top_product_rows[:50])
	top_products_chart = list(top_product_rows[:10])

	# Category wise product performance
	category_product_rows = (
		Order_Item.objects
		.filter(order_id__in=orders)
		.values('pro_id__subcat_id__cat_id__id', 'pro_id__subcat_id__cat_id__cat_name')
		.annotate(
			total_units=Sum('quantity'),
			total_revenue=Sum('amount'),
			avg_price=Avg('unit_price')
		)
		.order_by('-total_revenue')
	)
	category_products = list(category_product_rows)

	top_products_labels = [row['pro_id__pro_name'] for row in top_products_chart]
	top_products_values = [float(row['units_sold'] or 0) for row in top_products_chart]

	context = {
		'filters': filters,
		'category_options': Category.objects.filter(is_active=True).order_by('cat_name'),
		'record_counts': {
			'total': all_products.count(),
			'filtered': products.count(),
		},
		'top_products': top_products,
		'category_products': category_products,
		'charts': {
			'top_selling_products': {'labels': top_products_labels, 'values': top_products_values},
		},
		'charts_json': json.dumps({
			'top_selling_products': {'labels': top_products_labels, 'values': top_products_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/products_report.html', context)


@staff_member_required
@admin_role_required
def admin_product_expiry_report(request):
	manufacture_start = _safe_parse_date((request.GET.get('mfg_start') or '').strip())
	manufacture_end = _safe_parse_date((request.GET.get('mfg_end') or '').strip())
	expiry_start = _safe_parse_date((request.GET.get('exp_start') or '').strip())
	expiry_end = _safe_parse_date((request.GET.get('exp_end') or '').strip())

	products = Product.objects.select_related('subcat_id', 'subcat_id__cat_id')
	all_products = Product.objects.all()
	if manufacture_start:
		products = products.filter(manufacture_date__gte=manufacture_start)
	if manufacture_end:
		products = products.filter(manufacture_date__lte=manufacture_end)
	if expiry_start:
		products = products.filter(expiry_date__gte=expiry_start)
	if expiry_end:
		products = products.filter(expiry_date__lte=expiry_end)

	today = timezone.localdate()
	expired_count = products.filter(expiry_date__lt=today).count()
	active_count = products.exclude(expiry_date__lt=today).count()
	exp_30_end = today + timedelta(days=30)
	exp_90_end = today + timedelta(days=90)
	exp_180_end = today + timedelta(days=180)
	expiring_30 = products.filter(expiry_date__gte=today, expiry_date__lte=exp_30_end).count()
	expiring_90 = products.filter(expiry_date__gt=exp_30_end, expiry_date__lte=exp_90_end).count()
	expiring_180 = products.filter(expiry_date__gt=exp_90_end, expiry_date__lte=exp_180_end).count()
	expiring_later = products.filter(expiry_date__gt=exp_180_end).count()
	rows = []
	for product in products.order_by('pro_name'):
		status = 'Expired' if product.expiry_date and product.expiry_date < today else 'Active'
		rows.append({
			'product': product,
			'category': product.subcat_id.cat_id.cat_name if product.subcat_id and product.subcat_id.cat_id else '',
			'status': status,
		})

	context = {
		'rows': rows,
		'record_counts': {
			'total': all_products.count(),
			'filtered': products.count(),
		},
		'filters': {
			'mfg_start': manufacture_start.isoformat() if manufacture_start else '',
			'mfg_end': manufacture_end.isoformat() if manufacture_end else '',
			'exp_start': expiry_start.isoformat() if expiry_start else '',
			'exp_end': expiry_end.isoformat() if expiry_end else '',
		},
		'charts_json': json.dumps({
			'product_status': {'labels': ['Active', 'Expired'], 'values': [active_count, expired_count]},
			'expiry_buckets': {
				'labels': ['Expired', '0-30 days', '31-90 days', '91-180 days', '181+ days'],
				'values': [expired_count, expiring_30, expiring_90, expiring_180, expiring_later],
			},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/product_expiry_report.html', context)


@staff_member_required
@admin_role_required
def admin_expired_products_report(request):
	expired_start = _safe_parse_date((request.GET.get('expired_start') or '').strip())
	expired_end = _safe_parse_date((request.GET.get('expired_end') or '').strip())

	expired_products = ExpiredProduct.objects.all()
	all_expired = ExpiredProduct.objects.all()
	if expired_start:
		expired_products = expired_products.filter(expired_on__date__gte=expired_start)
	if expired_end:
		expired_products = expired_products.filter(expired_on__date__lte=expired_end)

	expired_category_rows = (
		expired_products.values('category')
		.annotate(total=Count('id'))
		.order_by('-total')
	)
	expired_category_labels = [row['category'] or 'Uncategorized' for row in expired_category_rows]
	expired_category_values = [row['total'] for row in expired_category_rows]

	expired_month_rows = (
		expired_products
		.annotate(month=TruncMonth('expired_on'))
		.values('month')
		.annotate(total=Count('id'))
		.order_by('month')
	)
	expired_month_labels = [
		row['month'].strftime('%b %Y') if row['month'] else 'Unknown'
		for row in expired_month_rows
	]
	expired_month_values = [row['total'] for row in expired_month_rows]

	context = {
		'rows': expired_products.order_by('-expired_on'),
		'record_counts': {
			'total': all_expired.count(),
			'filtered': expired_products.count(),
		},
		'filters': {
			'expired_start': expired_start.isoformat() if expired_start else '',
			'expired_end': expired_end.isoformat() if expired_end else '',
		},
		'charts_json': json.dumps({
			'expired_by_category': {'labels': expired_category_labels, 'values': expired_category_values},
			'expired_per_month': {'labels': expired_month_labels, 'values': expired_month_values},
		}),
		'query_string': request.GET.urlencode(),
	}
	return render(request, 'admin_reports/expired_products_report.html', context)


@staff_member_required
@admin_role_required
def admin_report_export(request, report_type):
	filters = _report_filter_payload(request)
	querysets = _build_report_querysets(filters)
	orders = querysets['orders']
	payments = querysets['payments']
	products = querysets['products']
	users = querysets['users']

	if report_type == 'sales':
		if (request.GET.get('format') or '').lower() == 'csv':
			rows = list(
				orders.values(
					'order_uid',
					'order_date',
					'amount',
					'payment_method',
					'payment_status',
					'status_id__status_name',
				).order_by('-order_date')
			)
			headers = ['order_uid', 'order_date', 'amount', 'payment_method', 'payment_status', 'status']
			rows = [
				[
					row.get('order_uid'),
					row.get('order_date'),
					row.get('amount'),
					row.get('payment_method'),
					row.get('payment_status'),
					row.get('status_id__status_name'),
				]
				for row in rows
			]
			return _build_csv_response('Sales Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(list(
			orders.values('order_uid', 'order_date', 'amount', 'payment_method', 'payment_status', 'status_id__status_name')
			.order_by('-order_date')
		))
		return _build_excel_response('Sales Report', dataframe)
	if report_type == 'orders':
		if (request.GET.get('format') or '').lower() == 'csv':
			rows = list(
				orders.values(
					'order_uid',
					'customer_name',
					'customer_email',
					'order_date',
					'amount',
					'status_id__status_name',
				).order_by('-order_date')
			)
			headers = ['order_uid', 'customer_name', 'customer_email', 'order_date', 'amount', 'status']
			rows = [
				[
					row.get('order_uid'),
					row.get('customer_name'),
					row.get('customer_email'),
					row.get('order_date'),
					row.get('amount'),
					row.get('status_id__status_name'),
				]
				for row in rows
			]
			return _build_csv_response('Order Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(list(
			orders.values('order_uid', 'customer_name', 'customer_email', 'order_date', 'amount', 'status_id__status_name')
			.order_by('-order_date')
		))
		return _build_excel_response('Order Report', dataframe)
	if report_type == 'stock':
		if (request.GET.get('format') or '').lower() == 'csv':
			rows = list(
				products.values(
					'pro_name',
					'pro_code',
					'stock_quantity',
					'is_out_of_stock',
					'subcat_id__cat_id__cat_name',
				).order_by('pro_name')
			)
			headers = ['product_name', 'product_code', 'stock_quantity', 'is_out_of_stock', 'category']
			rows = [
				[
					row.get('pro_name'),
					row.get('pro_code'),
					row.get('stock_quantity'),
					row.get('is_out_of_stock'),
					row.get('subcat_id__cat_id__cat_name'),
				]
				for row in rows
			]
			return _build_csv_response('Stock Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(list(
			products.values('pro_name', 'pro_code', 'stock_quantity', 'is_out_of_stock', 'subcat_id__cat_id__cat_name')
			.order_by('pro_name')
		))
		return _build_excel_response('Stock Report', dataframe)
	if report_type == 'users':
		if (request.GET.get('format') or '').lower() == 'csv':
			rows = list(
				users.values(
					'u_name',
					'email',
					'contact_no',
					'created_at',
					'is_active',
					'role_id__role_name',
				).order_by('-created_at')
			)
			headers = ['name', 'email', 'contact_no', 'created_at', 'is_active', 'role']
			rows = [
				[
					row.get('u_name'),
					row.get('email'),
					row.get('contact_no'),
					row.get('created_at'),
					row.get('is_active'),
					row.get('role_id__role_name'),
				]
				for row in rows
			]
			return _build_csv_response('User Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(list(
			users.values('u_name', 'email', 'contact_no', 'created_at', 'is_active', 'role_id__role_name')
			.order_by('-created_at')
		))
		return _build_excel_response('User Report', dataframe)
	if report_type == 'top-products':
		if (request.GET.get('format') or '').lower() == 'csv':
			top_rows = (
				Order_Item.objects
				.filter(order_id__in=orders)
				.values('pro_id__pro_name')
				.annotate(units_sold=Sum('quantity'), revenue_generated=Sum('amount'))
				.order_by('-units_sold')
			)
			rows = [
				[
					row.get('pro_id__pro_name'),
					row.get('units_sold'),
					row.get('revenue_generated'),
				]
				for row in top_rows
			]
			headers = ['product_name', 'units_sold', 'revenue_generated']
			return _build_csv_response('Top Products Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		top_rows = (
			Order_Item.objects
			.filter(order_id__in=orders)
			.values('pro_id__pro_name')
			.annotate(units_sold=Sum('quantity'), revenue_generated=Sum('amount'))
			.order_by('-units_sold')
		)
		dataframe = pd.DataFrame(list(top_rows))
		return _build_excel_response('Top Products Report', dataframe)
	if report_type == 'product-expiry':
		manufacture_start = _safe_parse_date((request.GET.get('mfg_start') or '').strip())
		manufacture_end = _safe_parse_date((request.GET.get('mfg_end') or '').strip())
		expiry_start = _safe_parse_date((request.GET.get('exp_start') or '').strip())
		expiry_end = _safe_parse_date((request.GET.get('exp_end') or '').strip())

		products = Product.objects.select_related('subcat_id', 'subcat_id__cat_id')
		if manufacture_start:
			products = products.filter(manufacture_date__gte=manufacture_start)
		if manufacture_end:
			products = products.filter(manufacture_date__lte=manufacture_end)
		if expiry_start:
			products = products.filter(expiry_date__gte=expiry_start)
		if expiry_end:
			products = products.filter(expiry_date__lte=expiry_end)

		today = timezone.localdate()
		rows = []
		for product in products.order_by('pro_name'):
			status = 'Expired' if product.expiry_date and product.expiry_date < today else 'Active'
			category = product.subcat_id.cat_id.cat_name if product.subcat_id and product.subcat_id.cat_id else ''
			rows.append([
				product.pro_name,
				category,
				product.stock_quantity,
				product.manufacture_date,
				product.expiry_date,
				product.pro_price,
				status,
			])
		headers = ['product_name', 'category', 'stock', 'manufacture_date', 'expiry_date', 'price', 'status']
		if (request.GET.get('format') or '').lower() == 'csv':
			return _build_csv_response('Product Expiry Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(rows, columns=headers)
		return _build_excel_response('Product Expiry Report', dataframe)
	if report_type == 'expired-products':
		expired_start = _safe_parse_date((request.GET.get('expired_start') or '').strip())
		expired_end = _safe_parse_date((request.GET.get('expired_end') or '').strip())

		expired_products = ExpiredProduct.objects.all()
		if expired_start:
			expired_products = expired_products.filter(expired_on__date__gte=expired_start)
		if expired_end:
			expired_products = expired_products.filter(expired_on__date__lte=expired_end)

		rows = []
		for item in expired_products.order_by('-expired_on'):
			rows.append([
				item.product_name,
				item.category,
				item.stock,
				item.manufacture_date,
				item.expiry_date,
				item.price,
				'Expired',
				item.expired_on,
			])
		headers = ['product_name', 'category', 'stock', 'manufacture_date', 'expiry_date', 'price', 'status', 'expired_on']
		if (request.GET.get('format') or '').lower() == 'csv':
			return _build_csv_response('Expired Products Report', rows, headers)
		try:
			import pandas as pd
		except ImportError:
			messages.error(request, 'Excel export requires pandas, openpyxl and xlsxwriter.')
			return redirect('admin_reports_dashboard')
		dataframe = pd.DataFrame(rows, columns=headers)
		return _build_excel_response('Expired Products Report', dataframe)

	messages.error(request, 'Invalid report type selected.')
	return redirect('admin_reports_dashboard')


def _user_can_review_product(user, product):
	if not user or not product:
		return False
	return Order_Item.objects.filter(
		pro_id=product,
		order_id__u_id=user,
		order_id__status_id__status_name__in=['Delivered', 'Completed'],
	).exists()


def feedback_view(request, product_id):
	product = get_object_or_404(Product, id=product_id, is_active=True)
	feedback_list = (
		Feedback.objects
		.filter(pro_id=product)
		.select_related('u_id')
		.order_by('-feedback_date')
	)
	feedback_stats = (
		Feedback.objects
		.filter(pro_id=product, rating__isnull=False)
		.aggregate(avg_rating=Avg('rating'), review_count=Count('id'))
	)
	current_user = None
	user_feedback = None
	can_submit_feedback = False
	if 'user_id' in request.session:
		current_user = User.objects.filter(id=request.session['user_id']).first()
		can_submit_feedback = _user_can_review_product(current_user, product)
		if current_user:
			user_feedback = Feedback.objects.filter(u_id=current_user, pro_id=product).first()

	if request.method == 'POST':
		if 'user_id' not in request.session:
			messages.error(request, 'Please log in to submit feedback.')
			return redirect('login')
		user = User.objects.get(id=request.session['user_id'])
		if not _user_can_review_product(user, product):
			messages.error(request, 'You can submit feedback only after purchasing and receiving this product.')
			return redirect('feedback', product_id=product.id)

		try:
			rating = int(request.POST.get('rating', 0))
		except (TypeError, ValueError):
			rating = 0
		if rating < 1 or rating > 5:
			rating = None

		feedback_detail = request.POST.get('feedback_detail', '').strip()
		if not feedback_detail or len(feedback_detail) < 10:
			messages.error(request, 'Please enter feedback with at least 10 characters.')
			return redirect('feedback', product_id=product.id)
		if len(feedback_detail) > 500:
			feedback_detail = feedback_detail[:500]

		_, created = Feedback.objects.update_or_create(
			u_id=user,
			pro_id=product,
			defaults={
				'rating': rating,
				'feedback_detail': feedback_detail,
				'feedback_date': timezone.now().date(),
			}
		)
		messages.success(request, 'Thank you for your feedback.' if created else 'Your feedback has been updated.')
		return redirect('feedback', product_id=product.id)

	return render(request, 'feedback.html', {
		'product': product,
		'feedback_list': feedback_list,
		'avg_rating': feedback_stats.get('avg_rating'),
		'review_count': feedback_stats.get('review_count') or 0,
		'can_submit_feedback': can_submit_feedback,
		'user_feedback': user_feedback,
	})


@require_POST
def add_to_cart(request, product_id):
	product = get_object_or_404(Product, id=product_id, is_active=True)
	max_allowed = _max_qty_for_product(product)
	try:
		quantity = int(request.POST.get('quantity', 1))
	except (TypeError, ValueError):
		quantity = 1
	if quantity < 1:
		quantity = 1
	if max_allowed <= 0:
		messages.error(request, f"{product.pro_name} is currently unavailable.")
		next_url = _safe_next_url(request, reverse('product_detail', args=[product.id]))
		return redirect(next_url)
	if quantity > max_allowed:
		quantity = max_allowed

	key = str(product.id)
	buy_now_only = (request.POST.get('buy_now') or '').strip() == '1'
	if buy_now_only:
		request.session['buy_now_cart'] = {key: quantity}
		request.session.modified = True
		messages.success(request, f"{product.pro_name} ready for checkout.")
		return redirect(f"{reverse('checkout')}?mode=buy_now")

	cart = request.session.get('cart', {})
	if not isinstance(cart, dict):
		cart = {}

	existing_qty = int(cart.get(key, 0) or 0)
	if existing_qty < 0:
		existing_qty = 0
	if existing_qty > max_allowed:
		existing_qty = max_allowed
	updated_qty = existing_qty + quantity
	if updated_qty > max_allowed:
		updated_qty = max_allowed
	cart[key] = updated_qty
	request.session['cart'] = cart
	request.session.pop('buy_now_cart', None)
	request.session.modified = True
	if 'user_id' in request.session:
		user = User.objects.filter(id=request.session['user_id']).first()
		if user:
			sync_session_cart_to_db(user, cart)

	if updated_qty >= max_allowed:
		messages.warning(request, f"Maximum {max_allowed} quantity allowed for this product (stock limit).")
	else:
		messages.success(request, f"{product.pro_name} added to your cart.")
	next_url = (request.POST.get('next') or '').strip()
	next_is_safe = bool(next_url) and url_has_allowed_host_and_scheme(
		next_url,
		allowed_hosts={request.get_host()},
		require_https=request.is_secure(),
	)
	next_path = ''
	if next_is_safe:
		try:
			from urllib.parse import urlparse

			next_path = urlparse(next_url).path or ''
		except Exception:
			next_path = ''

	checkout_path = reverse('checkout')
	force_cart = (request.POST.get('force_cart') or '').strip() == '1'
	if force_cart and next_path != checkout_path:
		return redirect('cart')
	if next_is_safe:
		return redirect(next_url)
	return redirect('cart')


@require_POST
def add_to_wishlist(request, product_id):
	product = get_object_or_404(Product, id=product_id, is_active=True)
	try:
		quantity = int(request.POST.get('quantity', 1))
	except (TypeError, ValueError):
		quantity = 1
	if quantity < 1:
		quantity = 1

	wishlist_data = request.session.get('wishlist', {})
	if not isinstance(wishlist_data, dict):
		wishlist_data = {}

	key = str(product.id)
	mode = (request.POST.get('mode') or 'toggle').lower()
	if mode == 'remove' or (mode == 'toggle' and key in wishlist_data):
		wishlist_data.pop(key, None)
		in_wishlist = False
		action = 'removed'
	else:
		wishlist_data[key] = quantity
		in_wishlist = True
		action = 'added'

	request.session['wishlist'] = wishlist_data
	request.session.modified = True

	is_ajax = (
		request.headers.get('x-requested-with') == 'XMLHttpRequest'
		or 'application/json' in request.headers.get('Accept', '')
	)
	if is_ajax:
		return JsonResponse({
			'success': True,
			'action': action,
			'in_wishlist': in_wishlist,
			'product_id': product.id,
			'wishlist_count': len(wishlist_data),
			'message': (
				f"{product.pro_name} added to your wishlist."
				if action == 'added'
				else f"{product.pro_name} removed from your wishlist."
			),
		})

	if action == 'added':
		messages.success(request, f"{product.pro_name} added to your wishlist.")
	else:
		messages.success(request, f"{product.pro_name} removed from your wishlist.")

	next_url = (request.POST.get('next') or '').strip()
	next_is_safe = bool(next_url) and url_has_allowed_host_and_scheme(
		next_url,
		allowed_hosts={request.get_host()},
		require_https=request.is_secure(),
	)
	if next_is_safe:
		return redirect(next_url)
	return redirect('wishlist')


@require_POST
def remove_from_wishlist(request, product_id):
	wishlist_data = request.session.get('wishlist', {})
	if isinstance(wishlist_data, dict):
		wishlist_data.pop(str(product_id), None)
	request.session['wishlist'] = wishlist_data
	request.session.modified = True
	is_ajax = (
		request.headers.get('x-requested-with') == 'XMLHttpRequest'
		or 'application/json' in request.headers.get('Accept', '')
	)
	if is_ajax:
		return JsonResponse({
			'success': True,
			'action': 'removed',
			'in_wishlist': False,
			'product_id': product_id,
			'wishlist_count': len(wishlist_data),
			'message': "Item removed from wishlist.",
		})
	messages.success(request, "Item removed from wishlist.")

	next_url = (request.POST.get('next') or '').strip()
	next_is_safe = bool(next_url) and url_has_allowed_host_and_scheme(
		next_url,
		allowed_hosts={request.get_host()},
		require_https=request.is_secure(),
	)
	if next_is_safe:
		return redirect(next_url)
	return redirect('wishlist')


@require_POST
def update_cart(request):
	cart = request.session.get('cart', {})
	if not isinstance(cart, dict):
		cart = {}

	product_ids = []
	for key in request.POST.keys():
		if key.startswith('qty_'):
			product_ids.append(key.split('_', 1)[1])
	products = Product.objects.filter(id__in=product_ids, is_active=True)
	product_map = {str(p.id): p for p in products}

	for key, value in request.POST.items():
		if not key.startswith('qty_'):
			continue
		product_id = key.split('_', 1)[1]
		product = product_map.get(product_id)
		if not product:
			cart.pop(product_id, None)
			continue
		max_allowed = _max_qty_for_product(product)
		if max_allowed <= 0:
			cart.pop(product_id, None)
			continue
		try:
			quantity = int(value)
		except (TypeError, ValueError):
			continue
		if quantity <= 0:
			quantity = 1
		if quantity > max_allowed:
			quantity = max_allowed
		cart[product_id] = quantity

	request.session['cart'] = cart
	request.session.modified = True
	if 'user_id' in request.session:
		user = User.objects.filter(id=request.session['user_id']).first()
		if user:
			sync_session_cart_to_db(user, cart)
	messages.success(request, f"Cart updated. Quantity is limited to {MAX_PRODUCT_QTY_PER_ORDER} or available stock.")
	return redirect('cart')


@require_POST
def apply_offer_code(request):
	code = (request.POST.get('offer_code') or '').strip().upper()
	next_url = request.POST.get('next') or 'cart'
	if request.session.get('applied_offer_code'):
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
	messages.info(request, 'Active offers are applied automatically. No offer code is needed.')
	return redirect(next_url)

	cart = request.session.get('cart', {})
	items, subtotal = _build_cart_items(cart)
	shipping = Decimal('15.00') if subtotal > 0 else Decimal('0.00')
	pricing = _price_cart(items, shipping, code)
	if not pricing['offer_valid']:
		request.session.pop('applied_offer_code', None)
		request.session.modified = True
		messages.info(request, 'Offer code not applicable. Active offers (if any) are still applied automatically.')
		return redirect(next_url)

	request.session['applied_offer_code'] = pricing['applied_offer_code']
	request.session.modified = True
	messages.success(request, f"Offer code '{pricing['applied_offer_code']}' applied.")
	return redirect(next_url)


@require_POST
def remove_offer_code(request):
	next_url = request.POST.get('next') or 'cart'
	request.session.pop('applied_offer_code', None)
	request.session.modified = True
	messages.success(request, 'Offer code removed.')
	return redirect(next_url)


@require_POST
def remove_from_cart(request, product_id):
	cart = request.session.get('cart', {})
	if isinstance(cart, dict):
		cart.pop(str(product_id), None)
	request.session['cart'] = cart
	request.session.modified = True
	if 'user_id' in request.session:
		user = User.objects.filter(id=request.session['user_id']).first()
		if user:
			sync_session_cart_to_db(user, cart)
	messages.success(request, "Item removed from cart.")
	return redirect('cart')


def _is_delivery_role(user):
	role_name = (getattr(getattr(user, 'role_id', None), 'role_name', '') or '').strip().lower()
	return role_name in {'delivery', 'delivery person', 'delivery_partner', 'deliverypartner'}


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


def user_login(request):
	if request.method == 'POST':
		email = (request.POST.get('email') or '').strip()
		password = request.POST.get('password') or ''
		selected_role = (request.POST.get('role') or 'customer').strip().lower()
		next_url = request.POST.get('next') or request.GET.get('next')

		# Check custom user (admin/customer)
		try:
			user = User.objects.get(email__iexact=email)
			password_ok = _password_matches(password, user.password)

			# Backward compatibility for old plain-text passwords.
			if password_ok and user.password == password:
				user.password = make_password(password)
				try:
					user.save(update_fields=['password'])
				except OperationalError:
					# If DB write fails, still allow login with legacy plain password.
					pass

			if password_ok:
				if user.is_staff:
					auth_user = auth.authenticate(request, username=user.email, password=password)
					if auth_user is not None:
						auth.login(request, auth_user)
						messages.success(request, 'Admin login successful!')
						return redirect(next_url or '/admin/')

				if selected_role == 'delivery' and not _is_delivery_role(user):
					messages.error(request, 'This account is not registered as Delivery Partner.')
					return render(request, 'login.html')
				if selected_role != 'delivery' and _is_delivery_role(user):
					messages.error(request, 'Please select Delivery Partner to login with this account.')
					return render(request, 'login.html')

				if not user.email_verified:
					# Legacy compatibility: older modal registrations created unverified users
					# without any registration OTP workflow. Auto-verify those accounts.
					if EmailOTP.objects.filter(user=user, otp_type='registration').exists():
						messages.error(request, 'Please verify your email before logging in.')
						return render(request, 'login.html')
					try:
						user.email_verified = True
						user.save(update_fields=['email_verified'])
					except OperationalError:
						pass

				if selected_role == 'delivery':
					request.session['delivery_user_id'] = user.id
					request.session['delivery_user_name'] = user.u_name
					request.session['delivery_user_email'] = user.email
					request.session['login_success_popup'] = f'Welcome back, {user.u_name}!'
					messages.success(request, f'Welcome back, {user.u_name}!')
					return redirect(next_url or reverse('delivery_dashboard'))

				request.session['user_id'] = user.id
				request.session['user_name'] = user.u_name
				request.session['user_email'] = user.email
				request.session['login_success_popup'] = f'Welcome back, {user.u_name}!'
				messages.success(request, f'Welcome back, {user.u_name}!')
				return redirect(next_url or 'home')
			else:
				messages.error(request, 'Invalid password.')
		except User.DoesNotExist:
			messages.error(request, 'User not found.')

	return render(request, 'login.html')


def user_register(request):
	if request.method == 'POST':
		role = request.POST.get('role', 'customer')

		if role == 'customer':
			# Customer registration fields
			u_name = request.POST.get('u_name')
			email = request.POST.get('email')
			password = request.POST.get('password')
			contact_no = request.POST.get('contact_no')
			address = request.POST.get('address')
			country = request.POST.get('country')
			city = request.POST.get('city')

			# Basic validation
			if not all([u_name, email, password, contact_no, address, country, city]):
				messages.error(request, 'All fields are required.')
				return render(request, 'register.html')

			if User.objects.filter(email=email).exists():
				messages.error(request, 'Email already exists.')
				return render(request, 'register.html')

			if User.objects.filter(contact_no=contact_no).exists():
				messages.error(request, 'Contact number already exists.')
				return render(request, 'register.html')

			# Store registration data in session
			request.session['registration_data'] = {
				'u_name': u_name,
				'email': email,
				'password': password,
				'contact_no': contact_no,
				'address': address,
				'country': country,
				'city': city,
				'role': 'customer',
			}

		else:  # delivery partner
			# Delivery partner registration fields
			u_name = request.POST.get('u_name_delivery')
			email = request.POST.get('email_delivery')
			password = request.POST.get('password_delivery')
			contact_no = request.POST.get('contact_no_delivery')
			vehicle_type = request.POST.get('vehicle_type')
			license_number = request.POST.get('license_number')
			identity_proof_type = (request.POST.get('identity_proof_type') or '').strip().lower()
			identity_proof_file = request.FILES.get('identity_proof_file')

			# Basic validation
			if not all([u_name, email, password, contact_no, vehicle_type, license_number, identity_proof_type, identity_proof_file]):
				messages.error(request, 'All fields are required.')
				return render(request, 'register.html')

			if identity_proof_type not in ALLOWED_IDENTITY_PROOF_TYPES:
				messages.error(request, 'Please select a valid identity proof type.')
				return render(request, 'register.html')

			if identity_proof_file:
				if identity_proof_file.size > MAX_IDENTITY_PROOF_SIZE_MB * 1024 * 1024:
					messages.error(request, f'Identity proof must be under {MAX_IDENTITY_PROOF_SIZE_MB}MB.')
					return render(request, 'register.html')
				if identity_proof_file.content_type not in ALLOWED_IDENTITY_PROOF_MIME_TYPES:
					messages.error(request, 'Identity proof must be a JPG, PNG, or PDF file.')
					return render(request, 'register.html')

			if User.objects.filter(email=email).exists():
				messages.error(request, 'Email already exists.')
				return render(request, 'register.html')

			if User.objects.filter(contact_no=contact_no).exists():
				messages.error(request, 'Contact number already exists.')
				return render(request, 'register.html')

			temp_proof_path = None
			if identity_proof_file:
				original_name = identity_proof_file.name or 'identity_proof'
				safe_name = f"{uuid.uuid4().hex}_{original_name}"
				temp_proof_path = default_storage.save(
					f"temp_identity_proofs/{safe_name}",
					identity_proof_file,
				)

			# Store registration data in session
			request.session['registration_data'] = {
				'u_name': u_name,
				'email': email,
				'password': password,
				'contact_no': contact_no,
				'vehicle_type': vehicle_type,
				'license_number': license_number,
				'identity_proof_type': identity_proof_type,
				'identity_proof_temp_path': temp_proof_path,
				'role': 'delivery',
			}

		# Generate OTP and send email (don't create user yet)
		otp = generate_otp()
		is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
		masked_email = email.replace(email[email.find('@')-2:email.find('@')], '**') if email and '@' in email else email
		
		if send_otp_email(email, otp, 'registration'):
			request.session['registration_otp'] = otp
			request.session['otp_user_email'] = email
			request.session['otp_purpose'] = 'registration'
			
			if is_ajax:
				return JsonResponse({'ok': True, 'masked_email': masked_email, 'message': 'OTP sent successfully'})
				
			messages.success(request, 'OTP sent to your email. Please verify to complete registration.')
			return redirect('verify_otp')
		else:
			if settings.DEBUG:
				request.session['registration_otp'] = otp
				request.session['otp_user_email'] = email
				request.session['otp_purpose'] = 'registration'
				
				if is_ajax:
					return JsonResponse({'ok': True, 'masked_email': masked_email, 'message': f'Debug: Use OTP {otp}'})
					
				messages.warning(request, f'Email failed. Use OTP {otp} to verify (debug mode).')
				return redirect('verify_otp')
				
			reg_data = request.session.get('registration_data') or {}
			temp_path = reg_data.get('identity_proof_temp_path')
			if temp_path:
				try:
					default_storage.delete(temp_path)
				except Exception:
					pass
			# Clear session data if email fails
			request.session.pop('registration_data', None)
			
			if is_ajax:
				return JsonResponse({'ok': False, 'message': 'Failed to send OTP. Please try again.'})
				
			messages.error(request, 'Failed to send OTP. Please try again.')
			return render(request, 'register.html')

	return render(request, 'register.html')


@require_POST
def auth_modal_login(request):
	identifier = (request.POST.get('identifier') or '').strip()
	password = request.POST.get('password') or ''

	if not identifier or not password:
		return JsonResponse({
			'ok': False,
			'message': 'Please enter email/mobile and password.',
			'field_errors': {
				'identifier': 'Email or mobile is required.' if not identifier else '',
				'password': 'Password is required.' if not password else '',
			}
		}, status=400)

	user = User.objects.filter(email__iexact=identifier).first()
	if user is None:
		user = User.objects.filter(contact_no=identifier).first()

	if user is None:
		return JsonResponse({
			'ok': False,
			'code': 'user_not_found',
			'message': 'User not found. Please register first.',
			'register_url': reverse('register'),
		}, status=404)

	if _is_delivery_role(user):
		return JsonResponse({
			'ok': False,
			'code': 'delivery_role',
			'message': 'Please login as Delivery Partner from the delivery login page.',
			'redirect_url': reverse('delivery_login'),
		}, status=400)

	password_ok = _password_matches(password, user.password)
	if password_ok and user.password == password:
		password_ok = True
		user.password = make_password(password)
		try:
			user.save(update_fields=['password'])
		except OperationalError:
			pass

	if not password_ok:
		return JsonResponse({
			'ok': False,
			'code': 'invalid_password',
			'message': 'Invalid password.',
			'field_errors': {'password': 'Password is incorrect.'},
		}, status=400)

	if not user.email_verified:
		if EmailOTP.objects.filter(user=user, otp_type='registration').exists():
			return JsonResponse({
				'ok': False,
				'code': 'email_not_verified',
				'message': 'Please verify your email before logging in.',
			}, status=400)
		try:
			user.email_verified = True
			user.save(update_fields=['email_verified'])
		except OperationalError:
			pass

	request.session['user_id'] = user.id
	request.session['user_name'] = user.u_name
	request.session['user_email'] = user.email
	request.session['login_success_popup'] = f'Welcome back, {user.u_name}!'

	return JsonResponse({
		'ok': True,
		'message': f'Welcome back, {user.u_name}!',
		'user_name': user.u_name,
		'redirect_url': reverse('home'),
	})

@require_POST
def auth_modal_register(request):
	full_name = (request.POST.get('full_name') or '').strip()
	email = (request.POST.get('email') or '').strip()
	mobile = (request.POST.get('mobile') or '').strip()
	password = (request.POST.get('password') or '').strip()
	confirm_password = (request.POST.get('confirm_password') or '').strip()

	field_errors = {}

	if not full_name:
		field_errors['full_name'] = 'Full Name is required.'

	if not email:
		field_errors['email'] = 'Email is required.'
	else:
		try:
			validate_email(email)
		except ValidationError:
			field_errors['email'] = 'Please enter a valid email address.'

	if not mobile:
		field_errors['mobile'] = 'Mobile number is required.'
	elif not re.fullmatch(r'\d{10}', mobile):
		field_errors['mobile'] = 'Mobile number must be exactly 10 digits.'

	if not password:
		field_errors['password'] = 'Password is required.'
	else:
		if len(password) < 8:
			field_errors['password'] = 'Password must be at least 8 characters.'
		elif not re.search(r'[A-Z]', password):
			field_errors['password'] = 'Password must include one uppercase letter.'
		elif not re.search(r'\d', password):
			field_errors['password'] = 'Password must include one number.'

	if not confirm_password:
		field_errors['confirm_password'] = 'Please confirm your password.'
	elif confirm_password != password:
		field_errors['confirm_password'] = 'Confirm password must match password.'

	if email and User.objects.filter(email__iexact=email).exists():
		field_errors['email'] = 'Email already registered.'

	if mobile and User.objects.filter(contact_no=mobile).exists():
		field_errors['mobile'] = 'Mobile number already registered.'

	if field_errors:
		return JsonResponse({
			'ok': False,
			'message': 'Please correct the highlighted fields.',
			'field_errors': field_errors,
		}, status=400)

	role, _ = User_Role.objects.get_or_create(role_name='Customer')
	User.objects.create(
		role_id=role,
		u_name=full_name,
		email=email,
		password=make_password(password),
		contact_no=mobile,
		address='',
		email_verified=True,
	)

	return JsonResponse({
		'ok': True,
		'message': 'Registration Successfully Done!',
		'login_url': reverse('login'),
	})


def _get_account_user(request):
	user_id = request.session.get('user_id')
	if not user_id:
		return None
	return User.objects.filter(id=user_id).first()


def _account_dashboard_metrics(current_user):
	try:
		order_qs = (
			Order.objects
			.filter(u_id=current_user)
			.select_related('status_id')
			.prefetch_related('order_item_set__pro_id')
			.order_by('-order_date')
		)
		prescription_qs = (
			Prescription.objects
			.filter(user=current_user)
			.select_related('order')
			.order_by('-created_at')
		)
		return {
			'total_orders': order_qs.count(),
			'pending_orders': order_qs.filter(
				status_id__status_name__in=['Pending', 'Confirmed', 'Packed', 'Assigned', 'Out for Delivery']
			).count(),
			'total_prescriptions': prescription_qs.count(),
			'pending_prescriptions': prescription_qs.filter(status=Prescription.RequestStatus.PENDING).count(),
			'notification_count': CustomerNotification.objects.filter(user=current_user).count(),
			'unread_notification_count': CustomerNotification.objects.filter(user=current_user, is_read=False).count(),
			'recent_notifications': CustomerNotification.objects.filter(user=current_user).order_by('-created_at')[:5],
			'recent_orders': order_qs[:5],
			'recent_prescriptions': prescription_qs[:5],
		}
	except OperationalError:
		return {
			'total_orders': 0,
			'pending_orders': 0,
			'total_prescriptions': 0,
			'pending_prescriptions': 0,
			'notification_count': 0,
			'unread_notification_count': 0,
			'recent_notifications': [],
			'recent_orders': [],
			'recent_prescriptions': [],
		}


def _account_context(request, user, active_tab, extra=None):
	title_map = {
		'dashboard': 'Dashboard',
		'profile': 'Profile Details',
		'address': 'Address',
		'security': 'Security',
		'orders': 'My Orders',
		'prescriptions': 'My Prescriptions',
		'notifications': 'Notifications',
	}
	context = {
		'account_user': user,
		'active_tab': active_tab,
		'panel_title': title_map.get(active_tab, 'Customer Panel'),
	}
	context.update(_account_dashboard_metrics(user))
	if extra:
		context.update(extra)
	return context


@customer_role_required
def user_account(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')
	return render(request, 'account/dashboard.html', _account_context(request, user, 'dashboard'))


@customer_role_required
def account_profile(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')

	if request.method == 'POST':
		u_name = request.POST.get('u_name', '').strip()
		contact_no = request.POST.get('contact_no', '').strip()
		country = request.POST.get('country', '').strip()
		city = request.POST.get('city', '').strip()

		if contact_no and User.objects.exclude(id=user.id).filter(contact_no=contact_no).exists():
			messages.error(request, 'Contact number already exists.')
			return render(request, 'account/profile.html', _account_context(request, user, 'profile'))

		if not u_name:
			messages.error(request, 'Full name is required.')
			return render(request, 'account/profile.html', _account_context(request, user, 'profile'))

		user.u_name = u_name
		user.contact_no = contact_no
		user.country = country
		user.city = city
		user.save()

		request.session['user_name'] = user.u_name
		messages.success(request, 'Profile details updated successfully.')
		return redirect('account_profile')

	return render(request, 'account/profile.html', _account_context(request, user, 'profile'))


@customer_role_required
def account_address(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')

	if request.method == 'POST':
		address = request.POST.get('address', '').strip()
		if not address:
			messages.error(request, 'Address is required.')
			return render(request, 'account/address.html', _account_context(request, user, 'address'))
		user.address = address
		user.save(update_fields=['address'])
		messages.success(request, 'Address updated successfully.')
		return redirect('account_address')

	return render(request, 'account/address.html', _account_context(request, user, 'address'))


@customer_role_required
def account_security(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')

	if request.method == 'POST':
		current_password = (request.POST.get('current_password') or '').strip()
		new_password = (request.POST.get('new_password') or '').strip()
		confirm_password = (request.POST.get('confirm_password') or '').strip()

		password_ok = check_password(current_password, user.password)
		if not password_ok and user.password == current_password:
			password_ok = True

		is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
		
		if not password_ok:
			if is_ajax:
				return JsonResponse({'ok': False, 'errors': {'current_password': 'Current password is incorrect.'}})
			ctx = _account_context(request, user, 'security')
			ctx['form_errors'] = {'current_password': 'Current password is incorrect.'}
			return render(request, 'account/security.html', ctx)
		if len(new_password) < 6:
			if is_ajax:
				return JsonResponse({'ok': False, 'errors': {'new_password': 'New password must be at least 6 characters.'}})
			ctx = _account_context(request, user, 'security')
			ctx['form_errors'] = {'new_password': 'New password must be at least 6 characters.'}
			return render(request, 'account/security.html', ctx)
		if new_password != confirm_password:
			if is_ajax:
				return JsonResponse({'ok': False, 'errors': {'confirm_password': 'New password and confirm password must match.'}})
			ctx = _account_context(request, user, 'security')
			ctx['form_errors'] = {'confirm_password': 'New password and confirm password must match.'}
			return render(request, 'account/security.html', ctx)

		user.password = make_password(new_password)
		user.save(update_fields=['password'])
		
		if is_ajax:
			return JsonResponse({'ok': True, 'message': 'Password changed successfully.'})
			
		messages.success(request, 'Password changed successfully.')
		return redirect('account_security')

	return render(request, 'account/security.html', _account_context(request, user, 'security'))


@customer_role_required
def account_orders(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')
	orders = (
		Order.objects
		.filter(u_id=user)
		.select_related('status_id')
		.prefetch_related('order_item_set__pro_id')
		.order_by('-order_date')
	)
	return render(request, 'account/orders.html', _account_context(request, user, 'orders', {'orders': orders}))


@customer_role_required
def account_prescriptions(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')
	prescriptions = (
		Prescription.objects
		.filter(user=user)
		.select_related('order')
		.order_by('-created_at')
	)
	return render(
		request,
		'account/prescriptions.html',
		_account_context(request, user, 'prescriptions', {'prescriptions': prescriptions}),
	)


@customer_role_required
def account_notifications(request):
	user = _get_account_user(request)
	if not user:
		messages.error(request, 'Please log in to view your account.')
		return redirect('login')

	notifications = (
		CustomerNotification.objects
		.filter(user=user)
		.order_by('-created_at')
	)
	unread_ids = list(notifications.filter(is_read=False).values_list('id', flat=True))
	if unread_ids:
		now = timezone.now()
		CustomerNotification.objects.filter(id__in=unread_ids).update(is_read=True, read_at=now)

	return render(
		request,
		'account/notifications.html',
		_account_context(request, user, 'notifications', {'notifications': notifications}),
	)


def forgot_password(request):
	requested_role = (request.POST.get('login_role') or request.GET.get('role') or request.session.get('forgot_password_login_role') or 'customer').strip().lower()
	if requested_role not in {'customer', 'delivery'}:
		requested_role = 'customer'
	request.session['forgot_password_login_role'] = requested_role
	login_url = reverse('delivery_login') if requested_role == 'delivery' else reverse('login')

	is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

	if request.method == 'POST':
		email = request.POST.get('email', '').strip()
		if not email:
			if is_ajax:
				return JsonResponse({'ok': False, 'error': 'Please enter your email.'}, status=400)
			messages.error(request, 'Please enter your email.')
			return render(request, 'forgot-password.html', {
				'login_url': login_url,
				'login_role': requested_role,
			})

		try:
			user = User.objects.get(email=email)
		except User.DoesNotExist:
			if is_ajax:
				return JsonResponse({'ok': False, 'error': 'No account found with that email address.'}, status=404)
			messages.error(request, 'No account found with that email.')
			return render(request, 'forgot-password.html', {
				'login_url': login_url,
				'login_role': requested_role,
			})

		# Create and send OTP
		email_otp = create_or_update_otp(user, 'forgot_password')
		if send_otp_email(email, email_otp.otp, 'forgot_password'):
			request.session['otp_user_email'] = email
			request.session['otp_purpose'] = 'forgot_password'
			masked_email = email.replace(email[email.find('@')-2:email.find('@')], '**') if '@' in email else email
			if is_ajax:
				return JsonResponse({
					'ok': True, 
					'message': 'OTP sent to your email.',
					'masked_email': masked_email,
					'purpose': 'forgot_password'
				})
			messages.success(request, 'OTP sent to your email. Please verify to reset your password.')
			return redirect('verify_otp')
		else:
			if is_ajax:
				return JsonResponse({'ok': False, 'error': 'Failed to send OTP. Please try again.'}, status=500)
			messages.error(request, 'Failed to send OTP. Please try again.')
			return render(request, 'forgot-password.html', {
				'login_url': login_url,
				'login_role': requested_role,
			})

	return render(request, 'forgot-password.html', {
		'login_url': login_url,
		'login_role': requested_role,
	})


def change_password(request):
	reset_email = request.session.get('reset_email')
	logged_in_user_id = request.session.get('user_id')
	login_role = (request.session.get('forgot_password_login_role') or 'customer').strip().lower()
	if login_role not in {'customer', 'delivery'}:
		login_role = 'customer'
	login_url = reverse('delivery_login') if login_role == 'delivery' else reverse('login')
	target_user = None
	requires_old_password = False

	if reset_email:
		target_user = User.objects.filter(email=reset_email).first()
	elif logged_in_user_id:
		target_user = User.objects.filter(id=logged_in_user_id, is_active=True).first()
		requires_old_password = True

	if request.method == 'POST':
		old_password = request.POST.get('old_password', '')
		password = request.POST.get('password', '')
		confirm_password = request.POST.get('confirm_password', '')
		if not target_user:
			messages.error(request, 'Session expired. Please request a new password reset.')
			return redirect('forgotpassword')

		if password != confirm_password or len(password) < 6:
			messages.error(request, 'Passwords must match and be at least 6 characters.')
			return render(request, 'change-password.html', {
				'requires_old_password': requires_old_password,
				'is_reset_flow': bool(reset_email),
				'login_url': login_url,
			})

		if requires_old_password:
			if not old_password:
				messages.error(request, 'Old password is required.')
				return render(request, 'change-password.html', {
					'requires_old_password': requires_old_password,
					'is_reset_flow': bool(reset_email),
					'login_url': login_url,
				})
			password_ok = check_password(old_password, target_user.password)
			if not password_ok and target_user.password == old_password:
				password_ok = True
			if not password_ok:
				messages.error(request, 'Old password is incorrect.')
				return render(request, 'change-password.html', {
					'requires_old_password': requires_old_password,
					'is_reset_flow': bool(reset_email),
					'login_url': login_url,
				})
		elif old_password:
			password_ok = check_password(old_password, target_user.password)
			if not password_ok and target_user.password == old_password:
				password_ok = True
			if not password_ok:
				messages.error(request, 'Old password is incorrect.')
				return render(request, 'change-password.html', {
					'requires_old_password': requires_old_password,
					'is_reset_flow': bool(reset_email),
					'login_url': login_url,
				})

		target_user.password = make_password(password)
		target_user.save(update_fields=['password'])

		request.session.pop('reset_email', None)
		request.session.pop('forgot_password_login_role', None)
		if requires_old_password:
			messages.success(request, 'Password updated successfully.')
			return redirect('account_security')
		messages.success(request, 'Password updated. Please log in.')
		return redirect(login_url)

	if not target_user:
		messages.error(request, 'Session expired. Please request a new password reset.')
		return redirect('forgotpassword')

	return render(request, 'change-password.html', {
		'requires_old_password': requires_old_password,
		'is_reset_flow': bool(reset_email),
		'login_url': login_url,
	})


def verify_otp(request):
	email = request.session.get('otp_user_email')
	purpose = request.session.get('otp_purpose')
	reg_data = request.session.get('registration_data') or {}
	registration_role = (reg_data.get('role') or 'customer').strip().lower()
	forgot_login_role = (request.session.get('forgot_password_login_role') or 'customer').strip().lower()
	if forgot_login_role not in {'customer', 'delivery'}:
		forgot_login_role = 'customer'
	if purpose == 'registration' and registration_role == 'delivery':
		login_url = reverse('delivery_login')
	elif purpose == 'forgot_password' and forgot_login_role == 'delivery':
		login_url = reverse('delivery_login')
	else:
		login_url = reverse('login')
	
	if not email or not purpose:
		messages.error(request, 'Session expired. Please try again.')
		return redirect('login')
	
	# Mask email for display
	masked_email = email.replace(email[email.find('@')-2:email.find('@')], '**')
	
	is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
	
	if request.method == 'POST':
		action = request.POST.get('action')
		otp = request.POST.get('otp', '').strip()
		
		if action == 'verify':
			if not otp:
				messages.error(request, 'Please enter the OTP.')
				return render(request, 'verify-otp.html', {'masked_email': masked_email, 'purpose': purpose, 'login_url': login_url})
			
			# Check OTP based on purpose
			if purpose == 'registration':
				stored_otp = request.session.get('registration_otp')
				if stored_otp and stored_otp == otp:
					# Complete registration
					if reg_data:
						user_role = reg_data.get('role', 'customer')
						
						if user_role == 'customer':
							# Create customer user
							role, created = User_Role.objects.get_or_create(role_name='Customer')
							user = User(
								role_id=role,
								u_name=reg_data['u_name'],
								email=reg_data['email'],
								password=make_password(reg_data['password']),
								contact_no=reg_data['contact_no'],
								address=reg_data['address'],
								country=reg_data.get('country'),
								city=reg_data.get('city'),
								email_verified=True,
								is_active=True
							)
						else:  # delivery partner
							# Create delivery partner user
							role, created = User_Role.objects.get_or_create(role_name='Delivery Person')
							identity_proof_type = reg_data.get('identity_proof_type')
							temp_proof_path = reg_data.get('identity_proof_temp_path')
							final_proof_path = None
							if temp_proof_path:
								try:
									filename = os.path.basename(temp_proof_path)
									with default_storage.open(temp_proof_path, 'rb') as temp_file:
										final_proof_path = default_storage.save(
											f"identity_proofs/{filename}",
											File(temp_file),
										)
									default_storage.delete(temp_proof_path)
								except Exception:
									final_proof_path = None
							user = User(
								role_id=role,
								u_name=reg_data['u_name'],
								email=reg_data['email'],
								password=make_password(reg_data['password']),
								contact_no=reg_data['contact_no'],
								vehicle_type=reg_data.get('vehicle_type'),
								license_number=reg_data.get('license_number'),
								identity_proof_type=identity_proof_type,
								identity_proof_file=final_proof_path,
								email_verified=True,
								is_active=True
							)
						
						user.save()
						
						# Clear session
						request.session.pop('registration_data', None)
						request.session.pop('otp_user_email', None)
						request.session.pop('otp_purpose', None)
						request.session.pop('registration_otp', None)
						
						if is_ajax:
							return JsonResponse({'ok': True, 'redirect_url': login_url, 'message': 'Registration successful! Please log in.'})

						if user_role == 'delivery':
							request.session['delivery_user_id'] = user.id
							request.session['delivery_user_name'] = user.u_name
							request.session['delivery_user_email'] = user.email
							return render(request, 'delivery_panel/auth_success.html', {
								'message': 'Delivery registration completed successfully.',
								'panel_url': reverse('delivery_dashboard'),
								'continue_url': reverse('home'),
							})

						messages.success(request, 'Registration successful! Please log in.')
						return redirect('login')
					else:
						messages.error(request, 'Registration data not found.')
						return redirect('delivery_register' if registration_role == 'delivery' else 'register')
				else:
					messages.error(request, 'Invalid OTP.')
					return render(request, 'verify-otp.html', {'masked_email': masked_email, 'purpose': purpose, 'login_url': login_url})
					
			elif purpose == 'forgot_password':
				try:
					user = User.objects.get(email=email)
					email_otp = EmailOTP.objects.filter(
						user=user, 
						otp_type='forgot_password',
						expires_at__gt=timezone.now()
					).first()
					
					if email_otp and email_otp.otp == otp:
						request.session['reset_email'] = email
						request.session.pop('otp_user_email', None)
						request.session.pop('otp_purpose', None)
						email_otp.delete()  # Clean up used OTP
						if is_ajax:
							return JsonResponse({'ok': True, 'redirect_url': reverse('reset_password')})
						return redirect('reset_password')
					else:
						if is_ajax:
							return JsonResponse({'ok': False, 'error': 'Invalid or expired OTP.'}, status=400)
						messages.error(request, 'Invalid or expired OTP.')
						return render(request, 'verify-otp.html', {'masked_email': masked_email, 'purpose': purpose, 'login_url': login_url})
						
				except User.DoesNotExist:
					messages.error(request, 'User not found.')
					return redirect('login')
				
		elif action == 'resend':
			if purpose == 'registration':
				if reg_data:
					otp = generate_otp()
					if send_otp_email(email, otp, 'registration'):
						request.session['registration_otp'] = otp
						messages.success(request, 'OTP resent successfully.')
					else:
						messages.error(request, 'Failed to resend OTP.')
			elif purpose == 'forgot_password':
				try:
					user = User.objects.get(email=email)
					email_otp = create_or_update_otp(user, 'forgot_password')
					if send_otp_email(email, email_otp.otp, 'forgot_password'):
						messages.success(request, 'OTP resent successfully.')
					else:
						messages.error(request, 'Failed to resend OTP.')
				except User.DoesNotExist:
					messages.error(request, 'User not found.')
					return redirect('login')
	
	return render(request, 'verify-otp.html', {'masked_email': masked_email, 'purpose': purpose, 'login_url': login_url})


def user_logout(request):
	# Customer panel logout only: keep admin/delivery sessions untouched.
	request.session.pop('user_id', None)
	request.session.pop('user_name', None)
	request.session.pop('user_email', None)
	request.session['logout_success_popup'] = 'You have been logged out successfully.'
	messages.success(request, 'You have been logged out successfully.')
	return redirect('home')
