from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import LowStockAlert, Product


@receiver(post_save, sender=Product)
def sync_low_stock_alert(sender, instance, **kwargs):
    # Enforce a minimum global low-stock threshold of 20.
    threshold = max(20, int(instance.low_stock_threshold or 0))
    stock = int(instance.stock_quantity or 0)

    if stock <= threshold:
        has_open = LowStockAlert.objects.filter(product=instance, is_resolved=False).exists()
        if not has_open:
            LowStockAlert.objects.create(
                product=instance,
                stock_quantity=stock,
                threshold=threshold,
                is_resolved=False,
            )
        return

    updated = LowStockAlert.objects.filter(product=instance, is_resolved=False).update(
        is_resolved=True,
        resolved_at=timezone.now(),
    )
    if updated:
        LowStockAlert.objects.create(
            product=instance,
            stock_quantity=stock,
            threshold=threshold,
            is_resolved=True,
            resolved_at=timezone.now(),
        )
