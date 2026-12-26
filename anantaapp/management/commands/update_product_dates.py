import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from anantaapp.models import Product


class Command(BaseCommand):
    help = "Update manufacture_date and expiry_date for all products with realistic values."

    def handle(self, *args, **options):
        products = Product.objects.all().order_by("id")
        if not products.exists():
            self.stdout.write(self.style.WARNING("No products found."))
            return

        today = timezone.localdate()
        manu_start = date(2024, 1, 1)
        manu_end = date(2025, 12, 31)
        manu_days_range = (manu_end - manu_start).days
        expiry_intervals = [
            timedelta(days=7),    # 1 week
            timedelta(days=30),   # 1 month
            timedelta(days=180),  # 6 months
            timedelta(days=365),  # 1 year
            timedelta(days=730),  # 2 years
        ]

        self.stdout.write(self.style.SUCCESS("Updating product dates..."))
        for product in products:
            offset = random.randint(0, manu_days_range)
            manufacture_date = manu_start + timedelta(days=offset)
            expiry_date = manufacture_date + random.choice(expiry_intervals)

            # Push expiry into 2026/2027 range if still too early.
            while expiry_date.year < 2026:
                expiry_date += timedelta(days=365)
            if expiry_date <= manufacture_date:
                expiry_date = manufacture_date + timedelta(days=30)

            product.manufacture_date = manufacture_date
            product.expiry_date = expiry_date
            product.save(update_fields=["manufacture_date", "expiry_date"])

            self.stdout.write(
                f"Product: {product.pro_name}\n"
                f"Manufacture Date: {manufacture_date}\n"
                f"Expiry Date: {expiry_date}\n"
            )

        self.stdout.write(self.style.SUCCESS("All products updated."))
