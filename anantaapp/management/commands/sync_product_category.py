from django.core.management.base import BaseCommand
from django.db import transaction

from anantaapp.models import Product


class Command(BaseCommand):
    help = "Sync Product.cat_id to match Product.subcat_id.cat_id when mismatched."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", default=False, help="Show changes without saving.")

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        qs = Product.objects.select_related('cat_id', 'subcat_id', 'subcat_id__cat_id')
        mismatches = 0
        for product in qs:
            if not product.subcat_id_id:
                continue
            target_cat = product.subcat_id.cat_id
            if product.cat_id_id != target_cat.id:
                mismatches += 1
                if not dry_run:
                    product.cat_id = target_cat
                    product.save(update_fields=['cat_id'])

        self.stdout.write(f"Products synced: {mismatches}")
        if dry_run:
            self.stdout.write("Dry-run enabled: no changes saved.")
