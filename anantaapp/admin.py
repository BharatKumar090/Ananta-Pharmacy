from django.contrib import admin
from django import forms
from datetime import timedelta
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.db.utils import OperationalError
from django.urls import reverse, path
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.http import urlencode
from django.utils import timezone
from django.contrib import messages
from django.shortcuts import redirect
from django.http import JsonResponse
from django.db.models import Count, Prefetch, Q
from .models import (
	User_Role, User, Category, SubCategory, Product, Offers, ExpiredProduct,
	Order_Status, Order, Order_Item,
	Payment, Feedback, Contact_Us, Prescription, OrderTracking,
	OrderReturnRequest, LowStockAlert, CustomerNotification,
	HIDDEN_ADMIN_USER_EMAILS, HIDDEN_ADMIN_ORDER_UIDS,
)
from django.contrib.auth.models import Group, User as AuthUser
from delivery_panel.models import UserProfile
from anantaapp.expired_utils import check_expired_products
from anantaapp.notifications import send_customer_email, create_customer_notification

ADMIN_EDITABLE_ORDER_FIELDS = {
	'status_id',
	'delivery_user',
	'courier_name',
	'tracking_number',
	'estimated_delivery_date',
	'packing_status',
	'cancel_reason',
}
ADMIN_ALLOWED_ORDER_STATUS_NAMES = {'Pending', 'Confirmed', 'Packed', 'Assigned', 'Cancelled'}


class ReadOnlyAdminMixin:
	"""View-only admin mixin."""

	def has_add_permission(self, request):
		return True

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False

	def has_view_permission(self, request, obj=None):
		return True

# Admin site texts
admin.site.site_header = "Ananta Pharmacy Admin"
admin.site.site_title = "Ananta Pharmacy Admin Portal"
admin.site.index_title = "Welcome to Ananta Pharmacy Admin Portal"

# Unregister default auth models we don't want
try:
	admin.site.unregister(Group)
except Exception:
	pass
try:
	admin.site.unregister(AuthUser)
except Exception:
	pass


class UserProfileInline(admin.StackedInline):
	model = UserProfile
	can_delete = False
	extra = 0
	verbose_name_plural = 'Role Profile'


if not AuthUser._meta.swapped:
	class AuthUserAdmin(DjangoUserAdmin):
		inlines = [UserProfileInline]
		list_display = ('username', 'email', 'first_name', 'last_name', 'role_name', 'is_staff', 'is_active')
		list_filter = ('is_staff', 'is_active', 'profile__role')
		search_fields = ('username', 'email', 'first_name', 'last_name')
		actions = ('mark_as_delivery',)

		def get_queryset(self, request):
			return super().get_queryset(request).select_related('profile')

		@admin.display(description='Role')
		def role_name(self, obj):
			profile = getattr(obj, 'profile', None)
			return profile.role if profile else '-'

		@admin.action(description='Mark selected users as DELIVERY')
		def mark_as_delivery(self, request, queryset):
			updated = 0
			for user in queryset:
				profile, _ = UserProfile.objects.get_or_create(user=user)
				if profile.role != UserProfile.Role.DELIVERY:
					profile.role = UserProfile.Role.DELIVERY
					profile.save(update_fields=['role', 'updated_at'])
					updated += 1
			self.message_user(request, f'{updated} user(s) updated to DELIVERY role.')

	admin.site.register(AuthUser, AuthUserAdmin)


# Custom ModelAdmin classes for better list views and search
class UserRoleAdmin(admin.ModelAdmin):
	list_display = ('role_name',)

	def get_queryset(self, request):
		"""Hide Delivery Persons role from the admin table"""
		queryset = super().get_queryset(request)
		return queryset.exclude(role_name__iexact='Delivery Persons')

	def has_add_permission(self, request):
		return True

	def has_change_permission(self, request, obj=None):
		return True

	def has_delete_permission(self, request, obj=None):
		return True

	def get_actions(self, request):
		actions = super().get_actions(request) or {}
		if 'delete_selected' in actions:
			del actions['delete_selected']
		return actions


class UserAdmin(admin.ModelAdmin):
	list_display = ('u_name', 'email', 'role_id', 'is_active', 'created_at')
	search_fields = ('u_name', 'email')
	list_filter = ('role_id', 'is_active')

	def get_queryset(self, request):
		queryset = super().get_queryset(request)
		return queryset.exclude(email__in=HIDDEN_ADMIN_USER_EMAILS)

	def has_delete_permission(self, request, obj=None):
		return False


class CategoryAdmin(admin.ModelAdmin):
	list_display = ('cat_name', 'cat_image_thumb', 'is_active', 'subcategories_list', 'subcategory_count')
	search_fields = ('cat_name',)
	list_filter = ('is_active',)
	fields = ('cat_name', 'cat_image', 'cat_image_preview', 'is_active')
	readonly_fields = ('cat_image_preview',)

	def get_queryset(self, request):
		active_subcats = SubCategory.objects.filter(is_active=True).only('id', 'subcat_name', 'cat_id').order_by('subcat_name')
		return (
			super()
			.get_queryset(request)
			.annotate(_sub_count=Count('subcategory', filter=Q(subcategory__is_active=True)))
			.prefetch_related(Prefetch('subcategory_set', queryset=active_subcats))
		)

	@admin.display(description='Subcategories')
	def subcategories_list(self, obj):
		sub_names = [sub.subcat_name for sub in obj.subcategory_set.all()]
		return ", ".join(sub_names) if sub_names else "-"

	@admin.display(description='Subcategory Count')
	def subcategory_count(self, obj):
		annotated = getattr(obj, '_sub_count', None)
		if annotated is None:
			return obj.subcategory_set.filter(is_active=True).count()
		return annotated

	@admin.display(description='Image')
	def cat_image_thumb(self, obj):
		if getattr(obj, 'cat_image', None):
			return format_html(
				'<img src="{}" style="height:40px;width:40px;object-fit:cover;border-radius:10px;" alt="{}" />',
				obj.cat_image.url,
				obj.cat_name,
			)
		return "-"

	@admin.display(description='Preview')
	def cat_image_preview(self, obj):
		if obj and getattr(obj, 'cat_image', None):
			return format_html(
				'<img src="{}" style="max-height:140px;width:auto;border-radius:16px;border:1px solid rgba(148,163,184,0.4);" alt="{}" />',
				obj.cat_image.url,
				obj.cat_name,
			)
		return "Upload an image to preview here."

	def has_delete_permission(self, request, obj=None):
		return False


class SubCategoryAdmin(admin.ModelAdmin):
	list_display = ('subcat_name', 'cat_id', 'product_count', 'is_active')
	search_fields = ('subcat_name', 'cat_id__cat_name')
	list_filter = ('cat_id',)

	def get_queryset(self, request):
		return super().get_queryset(request).annotate(_product_count=Count('product'))

	@admin.display(description='Products')
	def product_count(self, obj):
		return getattr(obj, '_product_count', obj.product_set.count())

	def has_delete_permission(self, request, obj=None):
		return False


class ProductAdmin(admin.ModelAdmin):
	class ProductAdminForm(forms.ModelForm):
		class SubCategorySelect(forms.Select):
			def __init__(self, *args, **kwargs):
				self.subcat_to_cat = kwargs.pop("subcat_to_cat", {})
				super().__init__(*args, **kwargs)

			def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
				option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
				try:
					if hasattr(value, "value"):
						subcat_id = int(value.value)
					else:
						subcat_id = int(value)
				except (TypeError, ValueError):
					return option
				cat_id = self.subcat_to_cat.get(subcat_id)
				if cat_id:
					option["attrs"]["data-cat"] = str(cat_id)
				return option

		class Meta:
			model = Product
			fields = "__all__"

		def __init__(self, *args, **kwargs):
			super().__init__(*args, **kwargs)
			subcat_map = dict(SubCategory.objects.values_list("id", "cat_id_id"))
			self.fields["subcat_id"].queryset = SubCategory.objects.order_by("subcat_name")
			self.fields["subcat_id"].widget = self.SubCategorySelect(subcat_to_cat=subcat_map)
			self.fields["subcat_id"].widget.choices = self.fields["subcat_id"].choices
			cat_id = None
			if self.data.get('cat_id'):
				cat_id = self.data.get('cat_id')
			elif self.instance and self.instance.cat_id_id:
				cat_id = self.instance.cat_id_id
			elif self.instance and self.instance.subcat_id_id:
				cat_id = self.instance.subcat_id.cat_id_id
			if cat_id:
				self.fields['subcat_id'].queryset = SubCategory.objects.filter(cat_id_id=cat_id).order_by('subcat_name')
				self.fields["subcat_id"].widget.choices = self.fields["subcat_id"].choices
			for field_name in (
				'product_highlights',
				'uses',
				'key_benefits',
				'how_to_use',
				'safety_advice',
				'side_effects',
				'storage_info',
				'pro_desc',
			):
				self.fields[field_name].widget = forms.Textarea(attrs={'rows': 4})
			for field_name in (
				'product_highlights',
				'uses',
				'key_benefits',
				'how_to_use',
				'safety_advice',
				'side_effects',
				'storage_info',
			):
				self.fields[field_name].help_text = 'Add one point per line for cleaner product sections on the website.'

		def clean(self):
			cleaned = super().clean()
			subcat = cleaned.get('subcat_id')
			cat = cleaned.get('cat_id')
			if subcat and not cat:
				cleaned['cat_id'] = subcat.cat_id
				self.instance.cat_id = subcat.cat_id
			if subcat and cat and subcat.cat_id_id != cat.id:
				self.add_error('subcat_id', 'SubCategory does not belong to the selected Category.')
			return cleaned

	form = ProductAdminForm
	class Media:
		js = ("admin/subcategory_filter.js",)

	class ManufactureDateFilter(admin.SimpleListFilter):
		title = 'Manufacture Date'
		parameter_name = 'manufacture_window'

		def lookups(self, request, model_admin):
			return [
				('today', 'Manufactured Today'),
				('week', 'Manufactured This Week'),
				('month', 'Manufactured This Month'),
				('year', 'Manufactured This Year'),
				('older', 'Older than 1 Year'),
			]

		def queryset(self, request, queryset):
			from django.utils import timezone
			today = timezone.localdate()
			if self.value() == 'today':
				return queryset.filter(manufacture_date=today)
			if self.value() == 'week':
				return queryset.filter(manufacture_date__gte=today - timedelta(days=7))
			if self.value() == 'month':
				return queryset.filter(manufacture_date__year=today.year, manufacture_date__month=today.month)
			if self.value() == 'year':
				return queryset.filter(manufacture_date__year=today.year)
			if self.value() == 'older':
				return queryset.filter(manufacture_date__lt=today - timedelta(days=365))
			return queryset

	class ExpiryDateFilter(admin.SimpleListFilter):
		title = 'Expiry Date'
		parameter_name = 'expiry_window'

		def lookups(self, request, model_admin):
			return [
				('expired', 'Expired Products'),
				('7days', 'Expiring in 7 Days'),
				('30days', 'Expiring in 30 Days (8-30 days)'),
				('7d', 'Expiring in 7 Days (Legacy)'),
				('30d', 'Expiring in 30 Days (Legacy)'),
				('90d', 'Expiring in 3 Months'),
				('180d', 'Expiring in 6 Months'),
				('365d', 'Expiring in 1 Year'),
				('safe', 'Safe Products ( > 1 year )'),
			]

		def queryset(self, request, queryset):
			from django.utils import timezone
			today = timezone.localdate()
			if self.value() == 'expired':
				return queryset.filter(expiry_date__lt=today)
			if self.value() in {'7d', '7days'}:
				return queryset.filter(expiry_date__range=(today, today + timedelta(days=7)))
			if self.value() in {'30d', '30days'}:
				return queryset.filter(expiry_date__gt=today + timedelta(days=7), expiry_date__lte=today + timedelta(days=30))
			if self.value() == '90d':
				return queryset.filter(expiry_date__range=(today, today + timedelta(days=90)))
			if self.value() == '180d':
				return queryset.filter(expiry_date__range=(today, today + timedelta(days=180)))
			if self.value() == '365d':
				return queryset.filter(expiry_date__range=(today, today + timedelta(days=365)))
			if self.value() == 'safe':
				return queryset.filter(expiry_date__gt=today + timedelta(days=365))
			return queryset

	def get_queryset(self, request):
		return super().get_queryset(request).select_related('cat_id', 'subcat_id', 'subcat_id__cat_id')

	def changelist_view(self, request, extra_context=None):
		expiry_filter = (request.GET.get('expiry_filter') or '').strip().lower()
		expiry_window = (request.GET.get('expiry_window') or '').strip().lower()
		if expiry_filter in {'7days', '30days'} and not expiry_window:
			query = request.GET.copy()
			query['expiry_window'] = expiry_filter
			query.pop('expiry_filter', None)
			return redirect(f"{request.path}?{query.urlencode()}")
		return super().changelist_view(request, extra_context=extra_context)

	list_display = (
		'pro_name',
		'pro_code',
		'brand_display',
		'category_name',
		'subcategory_name',
		'pro_price',
		'stock_quantity',
		'manufacture_date',
		'expiry_date',
		'expiry_status',
		'is_active',
	)
	search_fields = (
		'pro_name',
		'pro_code',
		'pro_unit',
		'brand_name',
		'manufacturer_name',
		'salt_composition',
		'subcat_id__subcat_name',
		'subcat_id__cat_id__cat_name',
		'cat_id__cat_name',
	)
	list_filter = (
		'is_active',
		'is_out_of_stock',
		'cat_id',
		'subcat_id',
		'subcat_id__cat_id',
		ManufactureDateFilter,
		ExpiryDateFilter,
	)
	list_select_related = ('cat_id', 'subcat_id', 'subcat_id__cat_id')
	readonly_fields = ('pro_image_preview',)
	fieldsets = (
		('Catalog Mapping', {
			'fields': ('cat_id', 'subcat_id', 'is_active', 'is_prescription_required'),
		}),
		('Basic Product Details', {
			'fields': (
				'pro_code',
				'pro_name',
				'brand_name',
				'manufacturer_name',
				'pro_desc',
				'pro_image',
				'pro_image_preview',
			),
		}),
		('Pricing and Inventory', {
			'fields': ('pro_price', 'pro_unit', 'pack_size', 'stock_quantity', 'low_stock_threshold'),
		}),
		('Medicine and Product Content', {
			'fields': (
				'salt_composition',
				'product_highlights',
				'uses',
				'key_benefits',
				'how_to_use',
				'safety_advice',
				'side_effects',
				'storage_info',
			),
		}),
		('Manufacturing Information', {
			'fields': ('country_of_origin', 'manufacture_date', 'expiry_date'),
		}),
	)

	def formfield_for_foreignkey(self, db_field, request, **kwargs):
		if db_field.name == "subcat_id":
			category_id = (
				request.POST.get("cat_id")
				or request.GET.get("cat_id")
				or request.POST.get("category")
				or request.GET.get("category")
			)
			if category_id:
				kwargs["queryset"] = SubCategory.objects.filter(cat_id_id=category_id).order_by('subcat_name')
		return super().formfield_for_foreignkey(db_field, request, **kwargs)

	def get_urls(self):
		from django.urls import path
		return [
			path(
				"subcategories/",
				self.admin_site.admin_view(self.subcategory_lookup),
				name="anantaapp_product_subcategory_lookup",
			),
		] + super().get_urls()

	def subcategory_lookup(self, request):
		from django.http import JsonResponse
		category_id = request.GET.get("category_id")
		if not category_id:
			return JsonResponse({"results": []})
		subcats = SubCategory.objects.filter(cat_id_id=category_id).order_by("subcat_name")
		return JsonResponse({
			"results": [{"id": s.id, "text": s.subcat_name} for s in subcats]
		})

	@admin.display(description='Category')
	def category_name(self, obj):
		if obj.cat_id:
			return obj.cat_id.cat_name
		if obj.subcat_id and obj.subcat_id.cat_id:
			return obj.subcat_id.cat_id.cat_name
		return '-'

	@admin.display(description='Brand')
	def brand_display(self, obj):
		return obj.brand_name or '-'

	@admin.display(description='SubCategory')
	def subcategory_name(self, obj):
		return obj.subcat_id.subcat_name if obj.subcat_id else '-'

	@admin.display(description='Image Preview')
	def pro_image_preview(self, obj):
		if obj and getattr(obj, 'pro_image', None):
			return format_html(
				'<img src="{}" style="max-height:160px;width:auto;border-radius:16px;border:1px solid rgba(148,163,184,0.4);" alt="{}" />',
				obj.pro_image.url,
				obj.pro_name,
			)
		return "Upload an image to preview here."

	@admin.display(description='Expiry Status')
	def expiry_status(self, obj):
		from django.utils import timezone
		today = timezone.localdate()
		if not obj.expiry_date:
			return format_html('<span style="color:#6b7280;">{}</span>', '-')
		if obj.expiry_date < today:
			return format_html('<span style="color:#dc2626;font-weight:700;">{}</span>', 'Expired')
		if obj.expiry_date <= today + timedelta(days=30):
			return format_html('<span style="color:#f97316;font-weight:700;">{}</span>', 'Expiring Soon')
		return format_html('<span style="color:#16a34a;font-weight:700;">{}</span>', 'Safe')

	def has_delete_permission(self, request, obj=None):
		return False


class ExpiredProductAdmin(admin.ModelAdmin):
	list_display = ('product_link', 'expiry_date', 'expired_on')
	list_display_links = ('product_link',)
	search_fields = ('product_name', 'product_code', 'category')
	list_filter = ('expired_on', 'expiry_date', 'manufacture_date')

	@admin.display(description='Product name')
	def product_link(self, obj):
		url = reverse('admin:anantaapp_product_change', args=[obj.original_product_id])
		return format_html('<a href="{}">{}</a>', url, obj.product_name)

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


class OffersAdmin(admin.ModelAdmin):
	list_display = ('offer_name', 'offer_target', 'discount_type', 'discount_value', 'is_active')
	list_filter = ('is_active', 'discount_type')
	fields = ('offer_name', 'offer_code', 'description', 'discount_type', 'discount_value', 'cat_id', 'subcat_id', 'pro_id', 'start_date', 'end_date', 'is_active')

	@admin.display(description='Target')
	def offer_target(self, obj):
		if obj.pro_id_id:
			return f"Product: {obj.pro_id.pro_name}"
		if obj.subcat_id_id:
			return f"SubCategory: {obj.subcat_id.subcat_name}"
		if obj.cat_id_id:
			return f"Category: {obj.cat_id.cat_name}"
		return '-'

	def has_delete_permission(self, request, obj=None):
		return True


class OrderStatusAdmin(admin.ModelAdmin):
	list_display = ('status_name', 'status_code', 'sequence', 'is_active', 'is_final', 'order_count', 'order_ids', 'view_orders')
	list_filter = ('is_active', 'is_final', 'status_code')
	search_fields = ('status_name', 'status_code')
	ordering = ('sequence', 'status_name')
	readonly_fields = ('created_at',)

	@admin.display(description='Orders')
	def order_count(self, obj):
		return obj.order_set.count()

	@admin.display(description='Order IDs')
	def order_ids(self, obj):
		orders = obj.order_set.order_by('-id').values_list('id', flat=True)[:3]
		if not orders:
			return '-'
		ids = ", ".join(f"#{order_id}" for order_id in orders)
		query = urlencode({'status_id__id__exact': obj.id})
		url = f"{reverse('admin:anantaapp_order_changelist')}?{query}"
		return format_html('<a href="{}">{}</a>', url, ids)

	@admin.display(description='View Orders')
	def view_orders(self, obj):
		query = urlencode({'status_id__id__exact': obj.id})
		url = f"{reverse('admin:anantaapp_order_changelist')}?{query}"
		return format_html('<a class="button" href="{}">View {} Orders</a>', url, obj.status_name)

	def has_delete_permission(self, request, obj=None):
		return True


class OrderAdmin(admin.ModelAdmin):
	list_display = (
		'order_uid_display',
		'customer_name_display',
		'order_date',
		'amount',
		'discount_amount',
		'tax_amount',
		'delivery_fee',
		'final_amount',
		'invoice_number',
		'order_source',
		'payment_method',
		'payment_status',
		'status_id',
		'delivery_user',
		'row_actions',
	)
	list_filter = ('status_id', 'delivery_user', 'payment_method')
	search_fields = ('order_uid', 'customer_name', 'customer_email', 'u_id__u_name', 'u_id__email')
	autocomplete_fields = ('delivery_user',)
	list_select_related = ('u_id', 'status_id', 'delivery_user')
	list_editable = ('status_id', 'delivery_user')
	ordering = ('-order_date',)
	date_hierarchy = 'order_date'
	list_per_page = 25
	readonly_fields = ('created_at', 'payment_status')
	fields = (
		'u_id', 'status_id', 'delivery_user', 'order_uid', 'order_date', 'created_at',
		'customer_name', 'customer_email', 'amount', 'discount_amount', 'tax_amount', 'delivery_fee', 'final_amount',
		'payment_method', 'payment_status',
		'delivery_address', 'delivery_contact_no', 'delivery_status', 'packing_status',
		'courier_name', 'tracking_number', 'estimated_delivery_date',
		'invoice_number', 'order_source', 'cancel_reason', 'status_updated_at'
	)

	class Media:
		js = ('admin/order_row_save.js',)

	LOCKED_ORDER_STATUS_NAMES = {'Cancelled', 'Delivered'}

	def _is_locked_order(self, obj):
		return bool(obj and (obj.status_name or '').strip() in self.LOCKED_ORDER_STATUS_NAMES)

	def get_queryset(self, request):
		queryset = super().get_queryset(request)
		return queryset.exclude(order_uid__in=HIDDEN_ADMIN_ORDER_UIDS)

	@admin.display(description='Order UID')
	def order_uid_display(self, obj):
		return obj.order_uid or f'Order {obj.id}'

	@admin.display(description='Customer')
	def customer_name_display(self, obj):
		return obj.customer_name or obj.u_id.u_name

	@admin.display(description='Actions')
	def row_actions(self, obj):
		if self._is_locked_order(obj):
			return format_html('<span style="color:#6b7280;font-weight:600;">Order {}</span>', obj.status_name)
		update_url = reverse('admin:anantaapp_order_change', args=[obj.pk])
		save_url = reverse('admin:anantaapp_order_quick_save', args=[obj.pk])
		return format_html(
			'<a class="button" href="{}">Update</a> '
			'<button type="button" class="button order-row-save" data-save-url="{}">Save</button>',
			update_url,
			save_url,
		)

	def get_urls(self):
		from django.urls import path
		custom_urls = [
			path(
				'<int:order_id>/quick-save/',
				self.admin_site.admin_view(self.quick_save_view),
				name='anantaapp_order_quick_save',
			),
		]
		return custom_urls + super().get_urls()

	def has_add_permission(self, request):
		return False

	def get_readonly_fields(self, request, obj=None):
		if not obj:
			return self.readonly_fields
		all_fields = set(self.fields)
		if self._is_locked_order(obj):
			return tuple(sorted(all_fields))
		readonly_dynamic = sorted(all_fields - ADMIN_EDITABLE_ORDER_FIELDS)
		return tuple(sorted(set(self.readonly_fields).union(readonly_dynamic)))

	def get_changelist_formset(self, request, **kwargs):
		formset_class = super().get_changelist_formset(request, **kwargs)
		order_admin = self

		class LockedCancelledOrdersFormSet(formset_class):
			def add_fields(self, form, index):
				super().add_fields(form, index)
				instance = getattr(form, 'instance', None)
				if not instance or not instance.pk:
					return
				if 'status_id' in form.fields:
					# Keep current row status visible even if it is not normally editable.
					allowed_qs = form.fields['status_id'].queryset
					if instance.status_id_id:
						form.fields['status_id'].queryset = (
							Order_Status.objects.filter(id=instance.status_id_id) | allowed_qs
						).distinct().order_by('sequence', 'status_name')
				if not order_admin._is_locked_order(instance):
					return
				if 'status_id' in form.fields:
					form.fields['status_id'].disabled = True
				if 'delivery_user' in form.fields:
					form.fields['delivery_user'].disabled = True

		return LockedCancelledOrdersFormSet

	def formfield_for_foreignkey(self, db_field, request, **kwargs):
		if db_field.name == 'status_id':
			kwargs['queryset'] = Order_Status.objects.filter(
				status_name__in=ADMIN_ALLOWED_ORDER_STATUS_NAMES,
				is_active=True,
			).order_by('sequence', 'status_name')
		if db_field.name == 'delivery_user':
			delivery_role = User_Role.objects.filter(
				Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
			).first()
			if delivery_role:
				kwargs['queryset'] = User.objects.filter(is_active=True, role_id=delivery_role).order_by('u_name')
			else:
				kwargs['queryset'] = User.objects.none()
		return super().formfield_for_foreignkey(db_field, request, **kwargs)

	def quick_save_view(self, request, order_id):
		if request.method != 'POST':
			return JsonResponse({'ok': False, 'error': 'Method not allowed.'}, status=405)
		if not self.has_change_permission(request):
			return JsonResponse({'ok': False, 'error': 'Permission denied.'}, status=403)

		order = self.get_object(request, order_id)
		if not order:
			return JsonResponse({'ok': False, 'error': 'Order not found.'}, status=404)
		if self._is_locked_order(order):
			return JsonResponse({'ok': False, 'error': f'{order.status_name} orders are locked and view-only.'}, status=400)

		status_id = (request.POST.get('status_id') or '').strip()
		delivery_user_id = (request.POST.get('delivery_user_id') or '').strip()
		update_fields = []

		if status_id:
			try:
				new_status = Order_Status.objects.get(pk=status_id)
			except Order_Status.DoesNotExist:
				return JsonResponse({'ok': False, 'error': 'Invalid status selected.'}, status=400)
			if (new_status.status_name or '').strip() not in ADMIN_ALLOWED_ORDER_STATUS_NAMES:
				return JsonResponse({'ok': False, 'error': 'This status can only be updated from delivery panel.'}, status=400)
			if not order.can_transition_to(new_status.status_name):
				return JsonResponse(
					{'ok': False, 'error': f'Invalid transition from {order.status_name} to {new_status.status_name}.'},
					status=400,
				)
			if order.status_id_id != new_status.id:
				order.status_id = new_status
				order.status_updated_at = timezone.now()
				update_fields.extend(['status_id', 'status_updated_at'])

		if delivery_user_id:
			delivery_roles = User_Role.objects.filter(
				Q(role_name__iexact='Delivery Person') | Q(role_name__iexact='Delivery')
			)
			new_delivery_user = User.objects.filter(
				pk=delivery_user_id,
				is_active=True,
				role_id__in=delivery_roles,
			).first()
			if not new_delivery_user:
				return JsonResponse({'ok': False, 'error': 'Invalid delivery user selected.'}, status=400)
			if order.delivery_user_id != new_delivery_user.id:
				order.delivery_user = new_delivery_user
				update_fields.append('delivery_user')
		else:
			if order.delivery_user_id is not None:
				order.delivery_user = None
				update_fields.append('delivery_user')

		if update_fields:
			update_fields.extend(order.sync_status_side_effects())
			order.save(update_fields=update_fields)
			return JsonResponse({'ok': True, 'message': 'Order updated successfully.'})

		return JsonResponse({'ok': True, 'message': 'No changes to save.'})

	def change_view(self, request, object_id, form_url='', extra_context=None):
		extra_context = extra_context or {}
		order = self.get_object(request, object_id)
		if self._is_locked_order(order):
			extra_context.update({
				'show_save': False,
				'show_save_and_continue': False,
				'show_save_and_add_another': False,
			})
		return super().change_view(request, object_id, form_url, extra_context=extra_context)

	def has_delete_permission(self, request, obj=None):
		return False


class OrderItemAdmin(admin.ModelAdmin):
	list_display = ('order_id', 'pro_id', 'unit_price', 'quantity', 'discount', 'amount')

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


class PaymentAdmin(admin.ModelAdmin):
	list_display = ('created_at', 'order_link', 'payment_method', 'payment_status', 'razorpay_order_id')
	readonly_fields = ('created_at', 'razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature')
	fields = ('order', 'payment_method', 'payment_status', 'created_at', 'razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature')

	@admin.display(description='Order')
	def order_link(self, obj):
		if not obj.order_id:
			return '-'
		query = urlencode({'id__exact': obj.order_id})
		url = f"{reverse('admin:anantaapp_order_changelist')}?{query}"
		label = obj.order.order_uid or f"Order #{obj.order_id}"
		return format_html('<a href="{}">{}</a>', url, label)

	def has_delete_permission(self, request, obj=None):
		return True

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False


class FeedbackAdmin(admin.ModelAdmin):
	list_display = ('u_id', 'pro_id', 'rating_stars', 'feedback_date')
	list_filter = ('rating', 'pro_id')

	@admin.display(description='Rating')
	def rating_stars(self, obj):
		rating = int(obj.rating or 0)
		if rating <= 0:
			return '-'
		filled = '<i class="fas fa-star" style="color:#f5b301;"></i>' * rating
		empty = '<i class="far fa-star" style="color:#cad5dc;"></i>' * (5 - rating)
		return format_html('{} {}', mark_safe(filled), mark_safe(empty))

	def has_delete_permission(self, request, obj=None):
		return False

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False


class ContactAdmin(admin.ModelAdmin):
	list_display = ('name', 'email', 'subject', 'contact_date', 'replied_at')
	search_fields = ('name', 'email', 'subject')
	list_filter = ('contact_date',)
	readonly_fields = ('name', 'email', 'subject', 'message', 'contact_date', 'replied_at')
	fields = ('name', 'email', 'subject', 'message', 'admin_reply', 'replied_at', 'contact_date')
	
	
	
	class Media:
		css = {
			'all': ('admin/contact_admin.css',)
		}
		js = ('admin/contact_admin.js',)

	def has_delete_permission(self, request, obj=None):
		return False

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return True

	def save_model(self, request, obj, form, change):
		previous_reply = ''
		if change and obj.pk:
			previous = Contact_Us.objects.filter(pk=obj.pk).values('admin_reply').first() or {}
			previous_reply = (previous.get('admin_reply') or '').strip()

		super().save_model(request, obj, form, change)

		current_reply = (obj.admin_reply or '').strip()
		reply_changed = change and (current_reply != previous_reply)
		if not current_reply or not reply_changed:
			return

		if not obj.replied_at:
			obj.replied_at = timezone.now()
			obj.save(update_fields=['replied_at'])

		subject = f"Ananta Pharmacy - Reply to your contact request: {obj.subject}"
		message = (
			f"Hello {obj.name or 'Customer'},\n\n"
			"We have reviewed your message.\n\n"
			f"Your Subject: {obj.subject}\n"
			f"Your Message: {obj.message}\n\n"
			f"Admin Reply: {current_reply}\n\n"
			"Thank you,\nAnanta Pharmacy"
		)
		send_customer_email(subject, message, obj.email)

		linked_user = User.objects.filter(email__iexact=obj.email).first()
		if linked_user:
			create_customer_notification(
				user=linked_user,
				title='Reply from support team',
				message=f"{current_reply}\n\nSubject: {obj.subject}",
				notification_type=CustomerNotification.NotificationType.CONTACT,
				reference_type='Contact_Us',
				reference_id=obj.pk,
			)


class PrescriptionAdmin(admin.ModelAdmin):
	list_display = (
		'id', 'user', 'order', 'prescription_preview', 'status', 'created_at', 'row_actions'
	)
	list_editable = ('status',)
	list_filter = ('status', 'created_at')
	search_fields = ('user__u_name', 'user__email', 'order__order_uid', 'notes')
	readonly_fields = ('prescription_preview_large', 'prescription_file_link', 'created_at', 'updated_at')
	list_select_related = ('user', 'order')
	fields = (
		'user',
		'order',
		'status',
		'notes',
		'admin_note',
		'prescription_preview_large',
		'prescription_file_link',
		'created_at',
		'updated_at',
	)

	class Media:
		js = ('admin/prescription_row_save.js',)

	@admin.display(description='Prescription')
	def prescription_preview(self, obj):
		file_field = getattr(obj, 'prescription_file', None)
		if not file_field:
			return '-'
		try:
			file_url = file_field.url
		except Exception:
			return '-'
		file_name = (str(file_field.name) or '').lower()
		is_image = file_name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'))
		if is_image:
			return format_html(
				'<a href="{}" target="_blank" rel="noopener noreferrer">'
				'<img src="{}" alt="Prescription" style="height:44px;width:44px;object-fit:cover;border-radius:8px;border:1px solid #d9e4ec;" />'
				'</a>',
				file_url,
				file_url,
			)
		return format_html(
			'<a href="{}" target="_blank" rel="noopener noreferrer">View File</a>',
			file_url,
		)

	@admin.display(description='Prescription Preview')
	def prescription_preview_large(self, obj):
		file_field = getattr(obj, 'prescription_file', None)
		if not file_field:
			return 'No prescription uploaded.'
		try:
			file_url = file_field.url
		except Exception:
			return 'Prescription file is not available.'
		file_name = (str(file_field.name) or '').lower()
		is_image = file_name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'))
		if is_image:
			return format_html(
				'<a href="{}" target="_blank" rel="noopener noreferrer">'
				'<img src="{}" alt="Prescription" style="max-width:420px;max-height:280px;border-radius:12px;border:1px solid #d9e4ec;object-fit:contain;background:#fff;" />'
				'</a>',
				file_url,
				file_url,
			)
		return format_html(
			'Preview not available for this file type. '
			'<a href="{}" target="_blank" rel="noopener noreferrer">Open File</a>',
			file_url,
		)

	@admin.display(description='Prescription File')
	def prescription_file_link(self, obj):
		file_field = getattr(obj, 'prescription_file', None)
		if not file_field:
			return '-'
		try:
			return format_html(
				'<a href="{}" target="_blank" rel="noopener noreferrer">Open Prescription</a>',
				file_field.url,
			)
		except Exception:
			return '-'

	@admin.display(description='Actions')
	def row_actions(self, obj):
		save_url = reverse('admin:anantaapp_prescription_quick_save', args=[obj.pk])
		return format_html(
			'<button type="button" class="button prescription-row-save" data-save-url="{}">Update</button>',
			save_url,
		)

	def get_queryset(self, request):
		try:
			return super().get_queryset(request)
		except OperationalError:
			return self.model.objects.none()

	def get_urls(self):
		custom_urls = [
			path(
				'<int:prescription_id>/quick-save/',
				self.admin_site.admin_view(self.quick_save_view),
				name='anantaapp_prescription_quick_save',
			),
		]
		return custom_urls + super().get_urls()

	def formfield_for_choice_field(self, db_field, request, **kwargs):
		if db_field.name == 'status':
			kwargs['choices'] = [
				(Prescription.RequestStatus.PENDING, 'Pending Review'),
				(Prescription.RequestStatus.APPROVED, 'Approved'),
				(Prescription.RequestStatus.REJECTED, 'Rejected'),
			]
		return super().formfield_for_choice_field(db_field, request, **kwargs)

	def quick_save_view(self, request, prescription_id):
		if request.method != 'POST':
			return JsonResponse({'ok': False, 'error': 'Method not allowed.'}, status=405)
		if not self.has_change_permission(request):
			return JsonResponse({'ok': False, 'error': 'Permission denied.'}, status=403)

		prescription = self.get_object(request, prescription_id)
		if not prescription:
			return JsonResponse({'ok': False, 'error': 'Prescription not found.'}, status=404)

		status_value = (request.POST.get('status') or '').strip()
		allowed_statuses = {
			Prescription.RequestStatus.PENDING,
			Prescription.RequestStatus.APPROVED,
			Prescription.RequestStatus.REJECTED,
		}
		if not status_value:
			status_value = Prescription.RequestStatus.PENDING
		if status_value not in allowed_statuses:
			return JsonResponse({'ok': False, 'error': 'Invalid status selected.'}, status=400)

		if prescription.status == status_value:
			return JsonResponse({'ok': True, 'message': 'No changes to save.'})

		prescription.status = status_value
		prescription.save(update_fields=['status', 'updated_at'])
		return JsonResponse({'ok': True, 'message': 'Prescription updated successfully.'})

	actions = ['mark_as_approved', 'mark_as_rejected']

	@admin.action(description='Mark selected prescriptions as Approved')
	def mark_as_approved(self, request, queryset):
		updated = queryset.update(status=Prescription.RequestStatus.APPROVED)
		self.message_user(request, f"{updated} prescription(s) updated to Approved.")

	@admin.action(description='Mark selected prescriptions as Rejected')
	def mark_as_rejected(self, request, queryset):
		updated = queryset.update(status=Prescription.RequestStatus.REJECTED)
		self.message_user(request, f"{updated} prescription(s) updated to Rejected.")

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return True

	def has_delete_permission(self, request, obj=None):
		return False


class OrderTrackingAdmin(admin.ModelAdmin):
	list_display = ('order', 'status', 'updated_by', 'updated_at')
	list_filter = ('status', 'updated_at')
	search_fields = ('order__order_uid', 'updated_by', 'notes')
	list_select_related = ('order',)

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


class OrderReturnRequestAdmin(admin.ModelAdmin):
	list_display = ('order', 'user', 'status', 'reason', 'admin_note', 'requested_at', 'updated_at')
	list_filter = ('status', 'requested_at', 'updated_at')
	search_fields = ('order__order_uid', 'user__u_name', 'user__email', 'reason', 'admin_note')
	list_select_related = ('order', 'user')
	readonly_fields = ('requested_at', 'updated_at')
	fields = ('order', 'user', 'reason', 'status', 'admin_note', 'requested_at', 'updated_at')

	def has_delete_permission(self, request, obj=None):
		return False

	def has_add_permission(self, request):
		return False

	def get_readonly_fields(self, request, obj=None):
		return ('order', 'user', 'reason', 'requested_at', 'updated_at')

	def save_model(self, request, obj, form, change):
		old_status = None
		old_admin_note = ''
		if change and obj.pk:
			previous = (
				OrderReturnRequest.objects
				.filter(pk=obj.pk)
				.values('status', 'admin_note')
				.first()
			) or {}
			old_status = previous.get('status')
			old_admin_note = (previous.get('admin_note') or '').strip()

		super().save_model(request, obj, form, change)

		if not change:
			return

		status_changed = obj.status != old_status
		note_changed = (obj.admin_note or '').strip() != old_admin_note
		if not (status_changed or note_changed):
			return

		order_uid = obj.order.order_uid or f"#{obj.order_id}"
		subject = f"Ananta Pharmacy - Return request update for order {order_uid}"
		status_label = obj.get_status_display()
		note_line = (obj.admin_note or '').strip() or 'No note from admin.'
		email_message = (
			f"Hello {obj.user.u_name or 'Customer'},\n\n"
			f"Your return request for order {order_uid} has been updated.\n"
			f"Current Status: {status_label}\n"
			f"Admin Note: {note_line}\n\n"
			"Thank you,\nAnanta Pharmacy"
		)
		send_customer_email(subject, email_message, obj.user.email)

		create_customer_notification(
			user=obj.user,
			title=f"Return request {status_label}",
			message=f"Order: {order_uid}\nAdmin Note: {note_line}",
			notification_type=CustomerNotification.NotificationType.RETURN,
			reference_type='OrderReturnRequest',
			reference_id=obj.pk,
		)


class CustomerNotificationAdmin(admin.ModelAdmin):
	list_display = ('user', 'title', 'notification_type', 'is_read', 'created_at')
	list_filter = ('notification_type', 'is_read', 'created_at')
	search_fields = ('user__u_name', 'user__email', 'title', 'message')
	readonly_fields = ('user', 'title', 'message', 'notification_type', 'reference_type', 'reference_id', 'created_at', 'read_at')

	def has_add_permission(self, request):
		return False

	def has_module_permission(self, request):
		# Keep model registered for internal use, but hide it from admin menu/index.
		return False

	def get_model_perms(self, request):
		# Returning empty perms removes this model from app list rendering.
		return {}


class LowStockAlertAdmin(admin.ModelAdmin):
	list_display = ('product', 'stock_quantity', 'threshold', 'is_resolved', 'created_at', 'resolved_at')
	list_filter = ('is_resolved', 'created_at')
	search_fields = ('product__pro_name', 'product__pro_code')
	readonly_fields = ('product', 'stock_quantity', 'threshold', 'is_resolved', 'created_at', 'resolved_at')

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False


# Register models in the requested order with their ModelAdmin
admin.site.register(User_Role, UserRoleAdmin)
admin.site.register(User, UserAdmin)
admin.site.register(Category, CategoryAdmin)
admin.site.register(SubCategory, SubCategoryAdmin)
admin.site.register(Product, ProductAdmin)
admin.site.register(ExpiredProduct, ExpiredProductAdmin)
admin.site.register(Offers, OffersAdmin)
admin.site.register(Order, OrderAdmin)
admin.site.register(Order_Item, OrderItemAdmin)
admin.site.register(Order_Status, OrderStatusAdmin)
admin.site.register(Payment, PaymentAdmin)
admin.site.register(Feedback, FeedbackAdmin)
admin.site.register(Contact_Us, ContactAdmin)
admin.site.register(Prescription, PrescriptionAdmin)
admin.site.register(OrderTracking, OrderTrackingAdmin)
admin.site.register(OrderReturnRequest, OrderReturnRequestAdmin)
admin.site.register(LowStockAlert, LowStockAlertAdmin)
admin.site.register(CustomerNotification, CustomerNotificationAdmin)


# Custom ordering for models in admin index + sidebar (flow-wise)
_original_each_context = admin.site.each_context
_original_get_app_list = admin.site.get_app_list

def _expiry_each_context(request):
	context = _original_each_context(request)
	try:
		today = timezone.localdate()
		expiring_7 = Product.objects.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=7)).count()
		expiring_30 = Product.objects.filter(expiry_date__gt=today + timedelta(days=7), expiry_date__lte=today + timedelta(days=30)).count()
		expired_count = Product.objects.filter(expiry_date__lt=today).count()
		show_once = False
		try:
			if request.path.rstrip('/') == reverse('admin:index').rstrip('/'):
				if not request.session.get('expiry_notifications_shown'):
					show_once = True
					request.session['expiry_notifications_shown'] = True
		except Exception:
			show_once = False
		context['expiry_alerts'] = {
			'expiring_7_count': expiring_7,
			'expiring_30_count': expiring_30,
			'expired_count': expired_count,
			'link_expiring_7': f"{reverse('admin:anantaapp_product_changelist')}?expiry_window=7days",
			'link_expiring_30': f"{reverse('admin:anantaapp_product_changelist')}?expiry_window=30days",
			'link_expired': reverse('admin:anantaapp_expiredproduct_changelist'),
			'show_once': show_once,
		}
	except Exception:
		context['expiry_alerts'] = {
			'expiring_7_count': 0,
			'expiring_30_count': 0,
			'expired_count': 0,
			'link_expiring_7': '',
			'link_expiring_30': '',
			'link_expired': '',
			'show_once': False,
		}
	return context

def _sorted_get_app_list(request, app_label=None):
	try:
		check_expired_products()
	except Exception:
		pass
	try:
		admin_index_url = reverse('admin:index')
		already_notified = getattr(request, '_expiry_admin_messages_added', False)
		if request.path.rstrip('/') == admin_index_url.rstrip('/') and not already_notified:
			today = timezone.localdate()
			expiring_7 = Product.objects.filter(expiry_date__gte=today, expiry_date__lte=today + timedelta(days=7)).count()
			expiring_30 = Product.objects.filter(expiry_date__gt=today + timedelta(days=7), expiry_date__lte=today + timedelta(days=30)).count()
			expired_count = Product.objects.filter(expiry_date__lt=today).count()
			if expiring_7:
				link = f"{reverse('admin:anantaapp_product_changelist')}?expiry_window=7days"
				messages.warning(
					request,
					format_html(
						'WARNING: {} medicines will expire within 7 days. <a href="{}">View Products -></a>',
						expiring_7,
						link,
					),
				)
			if expiring_30:
				link = f"{reverse('admin:anantaapp_product_changelist')}?expiry_window=30days"
				messages.info(
					request,
					format_html(
						'NOTICE: {} medicines will expire within 30 days. <a href="{}">View Products -></a>',
						expiring_30,
						link,
					),
				)
			if expired_count:
				link = reverse('admin:anantaapp_expiredproduct_changelist')
				messages.error(
					request,
					format_html(
						'ALERT: {} medicines are already expired. <a href="{}">View Expired Products -></a>',
						expired_count,
						link,
					),
				)
			request._expiry_admin_messages_added = True
	except Exception:
		pass
	app_list = _original_get_app_list(request, app_label)
	desired_order = [
		'category',
		'subcategory',
		'product',
		'offers',
		'prescription',
		'order',
		'order_item',
		'ordertracking',
		'order_status',
		'payment',
		'feedback',
		'contact_us',
		'user',
		'user_role',
	]
	order_map = {name: idx for idx, name in enumerate(desired_order)}

	for app in app_list:
		if app.get('app_label') != 'anantaapp':
			continue

		def _key(model_dict):
			object_name = (model_dict.get('object_name') or '').lower()
			model_obj = model_dict.get('model')
			model_name = ''
			if model_obj is not None:
				try:
					model_name = model_obj._meta.model_name
				except Exception:
					model_name = str(model_obj).split('.')[-1].lower()
			display_name = (model_dict.get('name') or '').lower().replace(' ', '_')
			return order_map.get(
				object_name,
				order_map.get(model_name, order_map.get(display_name, 999)),
			)

		app['models'].sort(key=_key)

	return app_list

admin.site.each_context = _expiry_each_context
admin.site.get_app_list = _sorted_get_app_list
