from django.core.management.base import BaseCommand
from django.db import transaction

from anantaapp.catalog_refactor import auto_assign_category
from anantaapp.models import SubCategory, Product


DEPRECATED_SUBCATEGORIES = [
    "Vessel",
    "Hospital",
    "Generic Surgical",
    "Emergency",
]


class Command(BaseCommand):
    help = "Safely clean deprecated or duplicate subcategories."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", default=False, help="Apply changes and deletions.")

    @transaction.atomic
    def handle(self, *args, **options):
        apply_changes = options["apply"]

        total_reassigned = 0
        total_deleted = 0

        for name in DEPRECATED_SUBCATEGORIES:
            subcats = SubCategory.objects.filter(subcat_name__iexact=name)
            for subcat in subcats:
                products = Product.objects.filter(subcat_id=subcat).select_related('cat_id', 'subcat_id')
                for product in products:
                    result = auto_assign_category(product, commit=apply_changes, create_missing=True)
                    if result.updated:
                        total_reassigned += 1

                remaining = Product.objects.filter(subcat_id=subcat).count()
                if remaining == 0:
                    if apply_changes:
                        subcat.delete()
                    total_deleted += 1

        self.stdout.write(f"Products reassigned: {total_reassigned}")
        self.stdout.write(f"SubCategories deleted (zero products): {total_deleted}")
        if not apply_changes:
            self.stdout.write("Dry-run: no changes saved. Use --apply to commit.")
