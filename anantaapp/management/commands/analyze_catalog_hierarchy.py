from django.core.management.base import BaseCommand
from django.db.models import Count, F
from django.db.utils import OperationalError

from anantaapp.catalog_refactor import SUBCATEGORY_TO_CATEGORIES, _norm, normalize_subcategory_name, preferred_category_for_subcategory
from anantaapp.models import Category, SubCategory, Product


class Command(BaseCommand):
    help = "Analyze Category -> SubCategory -> Product hierarchy without modifying data."

    def handle(self, *args, **options):
        category_count = Category.objects.count()
        subcategory_count = SubCategory.objects.count()
        product_count = Product.objects.count()

        unused_categories = list(
            Category.objects.annotate(sub_count=Count('subcategory')).filter(sub_count=0).values_list('cat_name', flat=True)
        )
        unused_subcategories = list(
            SubCategory.objects.annotate(prod_count=Count('product')).filter(prod_count=0).values_list('subcat_name', flat=True)
        )

        wrong_mappings = []
        for subcat in SubCategory.objects.select_related('cat_id'):
            preferred = preferred_category_for_subcategory(subcat.subcat_name)
            if preferred and _norm(subcat.cat_id.cat_name) != _norm(preferred):
                wrong_mappings.append({
                    "subcategory": subcat.subcat_name,
                    "current_category": subcat.cat_id.cat_name,
                    "expected_category": preferred,
                })
                continue
            allowed = SUBCATEGORY_TO_CATEGORIES.get(normalize_subcategory_name(subcat.subcat_name))
            if allowed and _norm(subcat.cat_id.cat_name) not in {_norm(name) for name in allowed}:
                wrong_mappings.append({
                    "subcategory": subcat.subcat_name,
                    "current_category": subcat.cat_id.cat_name,
                    "expected_category": ", ".join(allowed),
                })

        mapped_names = {name for name in SUBCATEGORY_TO_CATEGORIES.keys()}
        unmapped_subcategories = [
            subcat.subcat_name
            for subcat in SubCategory.objects.all()
            if normalize_subcategory_name(subcat.subcat_name) not in mapped_names
        ]

        orphan_products = list(Product.objects.filter(subcat_id__isnull=True).values_list('id', 'pro_name'))

        mismatched_products = []
        try:
            mismatched_products = list(
                Product.objects.select_related('subcat_id__cat_id', 'cat_id')
                .filter(cat_id__isnull=False)
                .exclude(subcat_id__cat_id=F('cat_id'))
                .values_list('id', 'pro_name')
            )
        except OperationalError:
            mismatched_products = []

        self.stdout.write("Catalog Analysis Report")
        self.stdout.write(f"Categories: {category_count}")
        self.stdout.write(f"SubCategories: {subcategory_count}")
        self.stdout.write(f"Products: {product_count}")
        self.stdout.write("")
        self.stdout.write(f"Unused Categories (no subcategories): {len(unused_categories)}")
        for name in sorted(set(unused_categories)):
            self.stdout.write(f" - {name}")
        self.stdout.write("")
        self.stdout.write(f"Unused SubCategories (no products): {len(unused_subcategories)}")
        for name in sorted(set(unused_subcategories)):
            self.stdout.write(f" - {name}")
        self.stdout.write("")
        self.stdout.write(f"Wrong SubCategory -> Category mappings: {len(wrong_mappings)}")
        for row in wrong_mappings[:50]:
            self.stdout.write(
                f" - {row['subcategory']} | current: {row['current_category']} | expected: {row['expected_category']}"
            )
        if len(wrong_mappings) > 50:
            self.stdout.write(f" ... and {len(wrong_mappings) - 50} more")
        self.stdout.write("")
        self.stdout.write(f"Unmapped SubCategories (not in provided map): {len(unmapped_subcategories)}")
        for name in sorted(set(unmapped_subcategories))[:50]:
            self.stdout.write(f" - {name}")
        if len(unmapped_subcategories) > 50:
            self.stdout.write(f" ... and {len(unmapped_subcategories) - 50} more")
        self.stdout.write("")
        self.stdout.write(f"Orphan Products (missing subcategory): {len(orphan_products)}")
        self.stdout.write(f"Products with category/subcategory mismatch: {len(mismatched_products)}")
        if mismatched_products:
            for pid, pname in mismatched_products[:50]:
                self.stdout.write(f" - {pid}: {pname}")
            if len(mismatched_products) > 50:
                self.stdout.write(f" ... and {len(mismatched_products) - 50} more")

        self.stdout.write("")
        self.stdout.write("Refactor Plan Summary")
        self.stdout.write("1) Back up database and export products.")
        self.stdout.write("2) Fix subcategory -> category mapping using the approved map.")
        self.stdout.write("3) Backfill Product.cat_id from SubCategory.cat_id.")
        self.stdout.write("4) Auto-assign category/subcategory for ambiguous products.")
        self.stdout.write("5) Clean unused/deprecated subcategories (only if zero products).")
