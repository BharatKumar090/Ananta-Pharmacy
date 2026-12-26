from django.core.management.base import BaseCommand
from django.db import transaction

from anantaapp.catalog_refactor import auto_assign_category
from anantaapp.models import Product


class Command(BaseCommand):
    help = "Auto-assign Product.category and Product.subcategory based on product name."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", default=False, help="Show changes without saving.")
        parser.add_argument("--limit", type=int, default=None, help="Limit number of products processed.")

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        limit = options["limit"]

        qs = Product.objects.select_related('cat_id', 'subcat_id', 'subcat_id__cat_id').order_by('id')
        if limit:
            qs = qs[:limit]

        updated = 0
        skipped = 0
        for product in qs:
            result = auto_assign_category(product, commit=not dry_run, create_missing=True)
            if result.updated and result.reason in {"updated", "pending"}:
                updated += 1
            else:
                skipped += 1

        self.stdout.write(f"Products updated: {updated}")
        self.stdout.write(f"Products skipped: {skipped}")
        if dry_run:
            self.stdout.write("Dry-run enabled: no changes saved.")
