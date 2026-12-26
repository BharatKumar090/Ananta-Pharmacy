from django.core.management.base import BaseCommand

from anantaapp.expired_utils import check_expired_products


class Command(BaseCommand):
    help = "Move expired products to ExpiredProduct table."

    def handle(self, *args, **options):
        moved = check_expired_products()
        self.stdout.write(self.style.SUCCESS(f"Moved {moved} expired product(s)."))
