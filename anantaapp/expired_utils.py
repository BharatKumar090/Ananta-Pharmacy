from django.db import transaction
from django.utils import timezone

from anantaapp.models import Product, ExpiredProduct


def check_expired_products():
    today = timezone.localdate()
    expired_qs = (
        Product.objects
        .filter(expiry_date__lt=today)
        .select_related('subcat_id', 'subcat_id__cat_id')
    )
    expired_products = list(expired_qs)
    if not expired_products:
        return 0

    existing_ids = set(
        ExpiredProduct.objects
        .filter(original_product_id__in=[p.id for p in expired_products])
        .values_list('original_product_id', flat=True)
    )

    expired_records = []
    to_deactivate = []

    for product in expired_products:
        if product.id not in existing_ids:
            category_name = ''
            if product.subcat_id and product.subcat_id.cat_id:
                category_name = product.subcat_id.cat_id.cat_name
            expired_records.append(
                ExpiredProduct(
                    product_name=product.pro_name,
                    product_code=product.pro_code,
                    category=category_name,
                    price=product.pro_price,
                    stock=product.stock_quantity,
                    manufacture_date=product.manufacture_date,
                    expiry_date=product.expiry_date,
                    original_product_id=product.id,
                )
            )
        if product.is_active:
            product.is_active = False
            to_deactivate.append(product)

    with transaction.atomic():
        if expired_records:
            ExpiredProduct.objects.bulk_create(expired_records)
        if to_deactivate:
            Product.objects.bulk_update(to_deactivate, ['is_active'])

    return len(expired_records)
