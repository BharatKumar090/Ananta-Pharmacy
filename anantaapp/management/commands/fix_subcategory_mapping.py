from django.core.management.base import BaseCommand
from django.db import transaction

from anantaapp.catalog_refactor import (
    CATEGORY_SUBCATEGORY_MAP,
    SUBCATEGORY_TO_CATEGORIES,
    get_or_create_category,
    get_or_create_subcategory,
    _norm,
    normalize_subcategory_name,
    preferred_category_for_subcategory,
)
from anantaapp.models import SubCategory


class Command(BaseCommand):
    help = "Fix SubCategory -> Category mapping using the approved map."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", default=False, help="Show changes without saving.")

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        updates = 0
        missing = []
        skipped_ambiguous = 0
        created = 0

        for category_name, subcategories in CATEGORY_SUBCATEGORY_MAP.items():
            category = get_or_create_category(category_name)
            for sub_name in subcategories:
                sub_qs = SubCategory.objects.filter(subcat_name__iexact=sub_name)
                if not sub_qs.exists():
                    missing.append(sub_name)
                    if not dry_run:
                        get_or_create_subcategory(category, sub_name)
                        created += 1
                    continue
                for subcat in sub_qs.select_related('cat_id'):
                    preferred = preferred_category_for_subcategory(subcat.subcat_name)
                    if preferred:
                        target = get_or_create_category(preferred)
                        if _norm(subcat.cat_id.cat_name) != _norm(target.cat_name):
                            updates += 1
                            if not dry_run:
                                subcat.cat_id = target
                                subcat.save(update_fields=['cat_id'])
                        continue
                    allowed = SUBCATEGORY_TO_CATEGORIES.get(normalize_subcategory_name(subcat.subcat_name)) or [category.cat_name]
                    if _norm(subcat.cat_id.cat_name) in {_norm(name) for name in allowed}:
                        continue
                    if len(allowed) > 1:
                        skipped_ambiguous += 1
                        continue
                    updates += 1
                    if not dry_run:
                        subcat.cat_id = category
                        subcat.save(update_fields=['cat_id'])

        self.stdout.write(f"SubCategory mappings updated: {updates}")
        self.stdout.write(f"SubCategories created: {created}")
        if skipped_ambiguous:
            self.stdout.write(f"Ambiguous mappings skipped: {skipped_ambiguous}")
        if missing and dry_run:
            self.stdout.write(f"SubCategories missing (would be created): {len(set(missing))}")
            for name in sorted(set(missing)):
                self.stdout.write(f" - {name}")
        if dry_run:
            self.stdout.write("Dry-run enabled: no changes saved.")
