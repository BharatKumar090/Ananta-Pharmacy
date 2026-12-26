import uuid
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.utils import timezone
from django.core.exceptions import ValidationError


# Create your models here.

HIDDEN_ADMIN_USER_EMAILS = {
    'admin@example.com',
    'test123@yopmail.com',
    'tmp_checkout_mode@example.com',
    'tmp_customer_login_check@example.com',
    'mittal99@gmail.com',
    'zeel99@gmail.com',
    'dhruv12@gmail.com',
    'bharatk90@gmail.com',
}

HIDDEN_ADMIN_ORDER_UIDS = {
    'ORD-A2FC3D489E',
    'ORD-3C21EE83FD',
    'ORD-1BD0B6EBFD',
    'ORD-115AD988FD',
    'ORD-D2A50E6503',
    'ORD-2592883AE8',
    'ORD-ECDD34A3AA',
    'ORD-C78EB0FA62',
    'ORD-89CF1AAE76',
    'ORD-F7D4D40B92',
    'ORD-204850397C',
    'ORD-A429354120',
    'ORD-6B0F0D46ED',
}

class User_Role(models.Model):
    role_name = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.role_name

    class Meta:
        verbose_name = 'User Role'
        verbose_name_plural = 'User Roles'


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')

        email = self.normalize_email(email)

        if not extra_fields.get('role_id'):
            role, _ = User_Role.objects.get_or_create(role_name='Customer')
            extra_fields['role_id'] = role

        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        role, _ = User_Role.objects.get_or_create(role_name='Admin')
        extra_fields['role_id'] = role
        extra_fields.setdefault('u_name', 'Admin')
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('email_verified', True)
        return self.create_user(email=email, password=password, **extra_fields)


class User(AbstractBaseUser):
    ROLE_ADMIN = "ADMIN"
    ROLE_DELIVERY = "DELIVERY"
    ROLE_CUSTOMER = "CUSTOMER"
    ROLE_UNKNOWN = "UNKNOWN"
    ROLE_NAME_ALIASES = {
        "admin": ROLE_ADMIN,
        "administrator": ROLE_ADMIN,
        "superuser": ROLE_ADMIN,
        "staff": ROLE_ADMIN,
        "delivery": ROLE_DELIVERY,
        "delivery person": ROLE_DELIVERY,
        "delivery partner": ROLE_DELIVERY,
        "delivery_partner": ROLE_DELIVERY,
        "deliverypartner": ROLE_DELIVERY,
        "customer": ROLE_CUSTOMER,
        "user": ROLE_CUSTOMER,
    }

    IDENTITY_PROOF_CHOICES = [
        ('aadhaar', 'Aadhaar Card'),
        ('pan', 'PAN Card'),
        ('driving_licence', 'Driving Licence'),
    ]
    role_id = models.ForeignKey(User_Role, on_delete=models.CASCADE)
    u_name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)
    contact_no = models.CharField(max_length=15, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    country = models.CharField(max_length=50, null=True, blank=True)
    city = models.CharField(max_length=50, null=True, blank=True)
    vehicle_type = models.CharField(max_length=20, null=True, blank=True, choices=[
        ('bike', 'Motorcycle/Bike'),
        ('scooter', 'Scooter'),
        ('car', 'Car'),
        ('van', 'Van')
    ])
    license_number = models.CharField(max_length=20, null=True, blank=True)
    identity_proof_type = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        choices=IDENTITY_PROOF_CHOICES,
    )
    identity_proof_file = models.FileField(upload_to='identity_proofs/', null=True, blank=True)
    is_active = models.BooleanField(default=True)
    email_verified = models.BooleanField(default=False)
    last_login = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['u_name']
    objects = UserManager()

    def __str__(self):
        return self.u_name

    def _normalized_role(self):
        role = getattr(self, 'role_id', None)
        role_name = getattr(role, 'role_name', '') if role else ''
        return str(role_name).strip().lower()

    @property
    def role_code(self):
        return self.ROLE_NAME_ALIASES.get(self._normalized_role(), self.ROLE_UNKNOWN)

    @property
    def is_admin(self):
        return self.role_code == self.ROLE_ADMIN

    @property
    def is_delivery(self):
        return self.role_code == self.ROLE_DELIVERY

    @property
    def is_customer(self):
        return self.role_code == self.ROLE_CUSTOMER

    def has_role(self, *role_codes):
        return self.role_code in set(role_codes or [])

    @property
    def is_staff(self):
        return self.is_admin

    @property
    def is_superuser(self):
        return self.is_admin

    def has_perm(self, perm, obj=None):
        return self.is_superuser

    def has_module_perms(self, app_label):
        return self.is_superuser

    def get_user_permissions(self, obj=None):
        return set()

    def get_group_permissions(self, obj=None):
        return set()

    def get_all_permissions(self, obj=None):
        if not self.is_superuser:
            return set()
        from django.contrib.auth.models import Permission
        return {
            f"{app_label}.{codename}"
            for app_label, codename in Permission.objects.select_related('content_type').values_list(
                'content_type__app_label',
                'codename',
            ).order_by()
        }

    def has_perms(self, perm_list, obj=None):
        return self.is_superuser

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'


class EmailOTP(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    otp = models.CharField(max_length=6)
    otp_type = models.CharField(max_length=20, choices=[
        ('registration', 'Registration'),
        ('forgot_password', 'Forgot Password')
    ], default='registration')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=None, null=True)

    def __str__(self):
        return f"{self.user.email} - {self.otp_type}"

    def is_expired(self):
        from django.utils import timezone
        return self.expires_at and timezone.now() > self.expires_at


class Category(models.Model):
    cat_name = models.CharField(max_length=50)
    cat_image = models.ImageField(upload_to='category/', null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.cat_name

    @property
    def sub(self):
        """Return the subcategories related to this category."""
        return ", ".join([sub.subcat_name for sub in self.subcategory_set.all()])

    @property
    def sub_count(self):
        """Return the count of subcategories."""
        return self.subcategory_set.count()

    class Meta:
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'

class SubCategory(models.Model):
    cat_id = models.ForeignKey(Category, on_delete=models.CASCADE)
    subcat_name = models.CharField(max_length=50)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.subcat_name

    @property
    def category(self):
        return self.cat_id

    def clean(self):
        if not self.cat_id_id:
            raise ValidationError("SubCategory must belong to a Category.")

    class Meta:
        verbose_name = 'SubCategory'
        verbose_name_plural = 'SubCategories'

class Product(models.Model):
    cat_id = models.ForeignKey(Category, on_delete=models.PROTECT, null=True, blank=True, related_name='products')
    subcat_id = models.ForeignKey(SubCategory, on_delete=models.CASCADE)
    pro_code = models.CharField(max_length=30, unique=True)
    pro_name = models.CharField(max_length=150)
    pro_desc = models.TextField(null=True, blank=True)
    pro_price = models.DecimalField(max_digits=8, decimal_places=2)
    pro_unit = models.CharField(max_length=20)
    pro_image = models.ImageField(upload_to='images/', null=True, blank=True)
    brand_name = models.CharField(max_length=120, blank=True)
    manufacturer_name = models.CharField(max_length=150, blank=True)
    salt_composition = models.CharField(max_length=255, blank=True)
    pack_size = models.CharField(max_length=120, blank=True)
    country_of_origin = models.CharField(max_length=80, blank=True)
    product_highlights = models.TextField(blank=True)
    uses = models.TextField(blank=True)
    key_benefits = models.TextField(blank=True)
    how_to_use = models.TextField(blank=True)
    safety_advice = models.TextField(blank=True)
    side_effects = models.TextField(blank=True)
    storage_info = models.TextField(blank=True)
    stock_quantity = models.PositiveIntegerField(default=100)
    low_stock_threshold = models.PositiveIntegerField(default=10)
    is_out_of_stock = models.BooleanField(default=False)
    is_prescription_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.pro_name

    class Meta:
        verbose_name = 'Product'
        verbose_name_plural = 'Products'

    @staticmethod
    def _split_multiline_text(value):
        return [line.strip(" -*\t") for line in (value or "").splitlines() if line.strip()]

    @property
    def display_pack_size(self):
        return self.pack_size or self.pro_unit

    @property
    def highlights_list(self):
        return self._split_multiline_text(self.product_highlights)

    @property
    def uses_list(self):
        return self._split_multiline_text(self.uses)

    @property
    def benefits_list(self):
        return self._split_multiline_text(self.key_benefits)

    @property
    def usage_steps(self):
        return self._split_multiline_text(self.how_to_use)

    @property
    def safety_points(self):
        return self._split_multiline_text(self.safety_advice)

    @property
    def side_effect_points(self):
        return self._split_multiline_text(self.side_effects)

    @property
    def storage_points(self):
        return self._split_multiline_text(self.storage_info)

    def clean(self):
        if self.subcat_id_id and self.cat_id_id and self.subcat_id.cat_id_id != self.cat_id_id:
            raise ValidationError("Product subcategory category must match Product category.")

    def save(self, *args, **kwargs):
        if self.subcat_id_id and not self.cat_id_id:
            self.cat_id = self.subcat_id.cat_id
        self.is_out_of_stock = self.stock_quantity <= 0
        if not self.manufacture_date:
            self.manufacture_date = timezone.localdate()
        if self.manufacture_date and not self.expiry_date:
            self.expiry_date = self.manufacture_date + timedelta(days=730)
        super().save(*args, **kwargs)

class Offers(models.Model):
    cat_id = models.ForeignKey(Category, on_delete=models.CASCADE, null=True, blank=True)
    subcat_id = models.ForeignKey(SubCategory, on_delete=models.CASCADE, null=True, blank=True)
    pro_id = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True)
    offer_code = models.CharField(max_length=50)
    offer_name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, null=True, blank=True)
    discount_type = models.CharField(max_length=20)
    discount_value = models.DecimalField(max_digits=5, decimal_places=2)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.offer_name

    def clean(self):
        from django.core.exceptions import ValidationError
        targets = [self.cat_id, self.subcat_id, self.pro_id]
        if sum(1 for t in targets if t) != 1:
            raise ValidationError('Select exactly one: Category, SubCategory, or Product.')

    class Meta:
        verbose_name = 'Offer'
        verbose_name_plural = 'Offers'

class ExpiredProduct(models.Model):
    product_name = models.CharField(max_length=150)
    product_code = models.CharField(max_length=30)
    category = models.CharField(max_length=120, blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    expired_on = models.DateTimeField(auto_now_add=True)
    original_product_id = models.PositiveIntegerField()

    class Meta:
        verbose_name = 'Expired Product'
        verbose_name_plural = 'Expired Products'
        ordering = ('-expired_on',)

    def __str__(self):
        return self.product_name

class Order_Status(models.Model):
    status_name = models.CharField(max_length=50)
    status_code = models.CharField(max_length=30, unique=True, null=True, blank=True)
    status_desc = models.TextField(blank=True)
    sequence = models.IntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    icon = models.CharField(max_length=50, blank=True)
    color = models.CharField(max_length=20, blank=True)
    is_final = models.BooleanField(default=False)

    def __str__(self):
        return self.status_name

    class Meta:
        verbose_name = 'Order Status'
        verbose_name_plural = 'Order Statuses'
        ordering = ('sequence', 'status_name')

class Order(models.Model):
    PAYMENT_METHOD_CHOICES = [
        ("COD", "COD"),
        ("ONLINE", "ONLINE"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("PENDING", "PENDING"),
        ("VERIFIED", "VERIFIED"),
        ("FAILED", "FAILED"),
    ]
    STATUS_FLOW = [
        "Pending",
        "Confirmed",
        "Packed",
        "Assigned",
        "Out for Delivery",
        "Delivered",
    ]
    STATUS_ALIASES = {
        "PENDING": {"Pending", "Waiting for Prescription"},
        "CONFIRMED": {"Confirmed"},
        "PACKED": {"Packed", "Processing"},
        "ASSIGNED": {"Assigned", "Picked Up", "Shipped"},
        "OUT_FOR_DELIVERY": {"Out for Delivery"},
        "DELIVERED": {"Delivered", "Completed"},
    }
    ALLOWED_NEXT_STATUS_CODES = {
        "PENDING": {"CONFIRMED"},
        "CONFIRMED": {"PACKED"},
        "PACKED": {"ASSIGNED"},
        "ASSIGNED": {"OUT_FOR_DELIVERY"},
        "OUT_FOR_DELIVERY": {"DELIVERED"},
        "DELIVERED": set(),
    }
    FINAL_STATUSES = {"Delivered", "Completed", "Cancelled", "Returned"}

    u_id = models.ForeignKey(User, on_delete=models.CASCADE)
    status_id = models.ForeignKey(Order_Status, on_delete=models.SET_NULL, null=True, blank=True)
    delivery_user = models.ForeignKey(
        'anantaapp.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_delivery_orders',
        limit_choices_to={'role_id__role_name': 'Delivery Person'},
    )
    order_date = models.DateTimeField()
    order_uid = models.CharField(max_length=24, unique=True, blank=True, null=True)
    customer_name = models.CharField(max_length=120, blank=True)
    customer_email = models.EmailField(blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    invoice_number = models.CharField(max_length=40, blank=True)
    order_source = models.CharField(max_length=20, default='Customer')
    packing_status = models.CharField(max_length=20, default='Pending')
    delivery_status = models.CharField(max_length=30, default='Pending')
    delivery_address = models.TextField(null=True, blank=True)
    delivery_contact_no = models.CharField(max_length=15, null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    picked_at = models.DateTimeField(null=True, blank=True)
    out_for_delivery_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    delivery_photo = models.ImageField(upload_to='delivery_proofs/', null=True, blank=True)
    delivery_notes = models.TextField(blank=True)
    delivery_otp = models.CharField(max_length=6, blank=True)
    delivery_otp_created_at = models.DateTimeField(null=True, blank=True)
    otp_verified = models.BooleanField(default=False)
    delivery_attempts = models.PositiveIntegerField(default=0)
    estimated_delivery_date = models.DateField(null=True, blank=True)
    tracking_number = models.CharField(max_length=64, blank=True)
    courier_name = models.CharField(max_length=80, blank=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='COD')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='PENDING')
    cancel_reason = models.TextField(null=True, blank=True)
    status_updated_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.order_uid or f'Order {self.id}'} by {self.u_id.u_name}"

    @property
    def is_low_stock_alert(self):
        return any(
            item.pro_id.stock_quantity <= item.pro_id.low_stock_threshold
            for item in self.order_item_set.select_related('pro_id').all()
        )

    def generate_invoice_number(self):
        if self.invoice_number:
            return self.invoice_number
        date_chunk = timezone.localdate().strftime('%Y%m%d')
        self.invoice_number = f"INV-{date_chunk}-{self.id:05d}"
        return self.invoice_number

    def save(self, *args, **kwargs):
        previous_status_name = None
        is_new = self.pk is None
        if not is_new:
            previous = Order.objects.filter(pk=self.pk).select_related('status_id').first()
            if previous and previous.status_id:
                previous_status_name = previous.status_id.status_name

        if not self.order_uid:
            self.order_uid = f"ORD-{uuid.uuid4().hex[:10].upper()}"
        super().save(*args, **kwargs)

        current_status_name = self.status_name
        if not is_new and previous_status_name != current_status_name and current_status_name:
            updated_by = getattr(self, "_tracking_updated_by", "System")
            notes = getattr(self, "_tracking_notes", "") or ""
            OrderTracking.objects.create(
                order=self,
                status=current_status_name,
                updated_by=updated_by,
                notes=notes,
            )

    @property
    def status_name(self):
        return self.status_id.status_name if self.status_id else ""

    @property
    def status(self):
        return self.status_id

    @status.setter
    def status(self, value):
        self.status_id = value

    def can_customer_cancel(self):
        return self.status_name in {"Pending", "Confirmed"}

    def can_transition_to(self, next_status_name):
        current = self.status_name
        if not current:
            return True
        if next_status_name == current:
            return True
        if current in self.FINAL_STATUSES:
            return False
        if next_status_name in {"Cancelled", "Returned", "Completed", "Delivery Failed"}:
            return True
        current_code = self._status_to_code(current)
        next_code = self._status_to_code(next_status_name)
        if not current_code or not next_code:
            return False
        if current_code == next_code:
            return True
        return next_code in self.ALLOWED_NEXT_STATUS_CODES.get(current_code, set())

    @classmethod
    def _status_to_code(cls, status_name):
        status = (status_name or "").strip()
        for code, labels in cls.STATUS_ALIASES.items():
            if status in labels:
                return code
        return None

    def sync_status_side_effects(self):
        """
        Keep delivery/pacing/payment fields consistent with the canonical order status.
        Returns a list of model field names that were changed.
        """
        changed = set()
        status = (self.status_name or "").strip()

        def _set(field_name, value):
            if getattr(self, field_name) != value:
                setattr(self, field_name, value)
                changed.add(field_name)

        if status in {"Pending", "Waiting for Prescription", "Confirmed"}:
            _set("packing_status", "Pending")
            _set("delivery_status", "Assigned" if self.delivery_user else "Pending")
        elif status in {"Processing", "Packed"}:
            _set("packing_status", "Packed")
            _set("delivery_status", "Assigned" if self.delivery_user else "Pending")
        elif status in {"Picked Up", "Shipped", "Assigned"}:
            _set("packing_status", "Dispatched")
            _set("delivery_status", "Assigned" if self.delivery_user else "Pending")
            if not self.picked_at:
                _set("picked_at", timezone.now())
        elif status == "Out for Delivery":
            _set("packing_status", "Dispatched")
            _set("delivery_status", "Out for Delivery")
            if not self.out_for_delivery_at:
                _set("out_for_delivery_at", timezone.now())
        elif status in {"Delivered", "Completed"}:
            _set("packing_status", "Dispatched")
            _set("delivery_status", "Delivered")
            if not self.delivery_date:
                _set("delivery_date", timezone.localdate())
            if not self.delivered_at:
                _set("delivered_at", timezone.now())
            if (self.payment_method or "").strip().upper() == "COD" and (self.payment_status or "").strip().upper() in {"PENDING", "UNPAID"}:
                _set("payment_status", "VERIFIED")
        elif status == "Delivery Failed":
            _set("delivery_status", "Failed")
            _set("delivery_attempts", max(1, self.delivery_attempts + 1))
        elif status in {"Cancelled", "Returned"}:
            _set("delivery_status", status)

        if not self.delivery_user and (self.delivery_status or "").strip() == "Assigned":
            _set("delivery_status", "Pending")

        return list(changed)

    class Meta:
        verbose_name = 'Order'
        verbose_name_plural = 'Orders'
        ordering = ('-order_date',)

class Order_Item(models.Model):
    order_id = models.ForeignKey(Order, on_delete=models.CASCADE)
    pro_id = models.ForeignKey(Product, on_delete=models.CASCADE)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.IntegerField()
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.quantity} x {self.pro_id.pro_name}"

    class Meta:
        verbose_name = 'Order Item'
        verbose_name_plural = 'Order Items'

class Payment(models.Model):
    PAYMENT_STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("VERIFIED", "Verified"),
        ("FAILED", "Failed"),
    ]
    order = models.OneToOneField(Order, on_delete=models.CASCADE)
    payment_method = models.CharField(max_length=20)
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default="PENDING",
    )
    razorpay_order_id = models.CharField(max_length=200, blank=True, null=True)
    razorpay_payment_id = models.CharField(max_length=200, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=500, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        order_id = self.order.order_uid or self.order_id
        return f"Payment for {order_id}"

    class Meta:
        verbose_name = 'Payment'
        verbose_name_plural = 'Payments'

class Feedback(models.Model):
    u_id = models.ForeignKey(User, on_delete=models.CASCADE)
    pro_id = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True)
    rating = models.IntegerField(null=True, blank=True)
    feedback_detail = models.CharField(max_length=500)
    feedback_date = models.DateField()

    def __str__(self):
        return f"Feedback by {self.u_id.u_name} on {self.pro_id.pro_name}"

    class Meta:
        verbose_name = 'Feedback'
        verbose_name_plural = 'Feedbacks'

class Contact_Us(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(max_length=150)
    message = models.TextField()
    admin_reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    contact_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.subject

    class Meta:
        verbose_name = 'Contact Us'
        verbose_name_plural = 'Contact Us'


class Prescription(models.Model):
    class RequestStatus(models.TextChoices):
        PENDING = "pending", "Pending Review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
        null=True,
        blank=True,
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
        null=True,
        blank=True,
    )
    notes = models.TextField(blank=True)
    prescription_file = models.FileField(upload_to="prescriptions/")
    status = models.CharField(
        max_length=20,
        choices=RequestStatus.choices,
        default=RequestStatus.PENDING,
    )
    admin_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "Prescription"
        verbose_name_plural = "Prescription"
        db_table = "prescription"

    def __str__(self):
        if self.user:
            return f"PR-{self.id} {self.user.u_name}"
        return f"PR-{self.id}"


class OrderTracking(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='tracking_entries')
    status = models.CharField(max_length=50)
    updated_by = models.CharField(max_length=120)
    updated_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ('updated_at',)
        verbose_name = 'Order Tracking'
        verbose_name_plural = 'Order Tracking'

    def __str__(self):
        return f"{self.order.order_uid or self.order_id} - {self.status}"


class OrderReturnRequest(models.Model):
    class ReturnStatus(models.TextChoices):
        REQUESTED = 'REQUESTED', 'Requested'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        COMPLETED = 'COMPLETED', 'Completed'

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='return_requests')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='return_requests')
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=ReturnStatus.choices, default=ReturnStatus.REQUESTED)
    admin_note = models.CharField(max_length=255, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Order Return Request'
        verbose_name_plural = 'Order Return Requests'
        ordering = ('-requested_at',)

    def __str__(self):
        return f"Return<{self.order.order_uid or self.order_id}>"


class CustomerNotification(models.Model):
    class NotificationType(models.TextChoices):
        RETURN = 'RETURN', 'Return Request'
        CONTACT = 'CONTACT', 'Contact Reply'
        SYSTEM = 'SYSTEM', 'System'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=140)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=20,
        choices=NotificationType.choices,
        default=NotificationType.SYSTEM,
    )
    reference_type = models.CharField(max_length=60, blank=True)
    reference_id = models.PositiveIntegerField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Customer Notification'
        verbose_name_plural = 'Customer Notifications'
        ordering = ('-created_at',)

    def __str__(self):
        return f"Notification<{self.user_id}:{self.title}>"

    def mark_read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])


class CustomerAddress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='customer_addresses')
    label = models.CharField(max_length=40, default='Home')
    full_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=15, blank=True)
    address_line1 = models.CharField(max_length=255)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=80, default="India", blank=True)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.u_name} - {self.label}"

    class Meta:
        verbose_name = 'Customer Address'
        verbose_name_plural = 'Customer Addresses'
        ordering = ('-is_default', '-updated_at')

class OrderAddress(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='address_snapshot')
    source_address = models.ForeignKey(CustomerAddress, on_delete=models.SET_NULL, null=True, blank=True)
    full_name = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=15, blank=True)
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=80, default="India", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Address Snapshot for Order {self.order.order_uid or self.order.id}"

    class Meta:
        verbose_name = 'Order Address Snapshot'
        verbose_name_plural = 'Order Address Snapshots'

class Cart(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='cart')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart of {self.user.u_name}"

    class Meta:
        verbose_name = 'Cart'
        verbose_name_plural = 'Carts'

class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='cart_items')
    quantity = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Cart Item'
        verbose_name_plural = 'Cart Items'
        unique_together = ('cart', 'product')

    def __str__(self):
        return f"{self.quantity} x {self.product.pro_name}"


class LowStockAlert(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='low_stock_alerts')
    stock_quantity = models.PositiveIntegerField()
    threshold = models.PositiveIntegerField()
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Low Stock Alert'
        verbose_name_plural = 'Low Stock Alerts'
        ordering = ('-created_at',)

    def __str__(self):
        return f"{self.product.pro_name} low stock ({self.stock_quantity})"
