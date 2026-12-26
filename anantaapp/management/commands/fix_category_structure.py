from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count, F

from anantaapp.catalog_refactor import (
    CATEGORY_SUBCATEGORY_MAP,
    SUBCATEGORY_TO_CATEGORIES,
    _norm,
    auto_assign_category,
    get_or_create_category,
    get_or_create_subcategory,
    normalize_subcategory_name,
    preferred_category_for_subcategory,
    resolve_subcategory_label,
)
from anantaapp.models import Category, SubCategory, Product


DEPRECATED_SUBCATEGORIES = [
    "Hospital",
    "Vessel",
    "Emergency",
]


class Command(BaseCommand):
    help = "Analyze and safely fix Category/SubCategory/Product relationships."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", default=False, help="Apply changes.")
        parser.add_argument("--limit", type=int, default=None, help="Limit number of products processed.")
        parser.add_argument(
            "--delete-unused",
            action="store_true",
            default=False,
            help="Delete unused subcategories (only those with zero products).",
        )

    def _report_snapshot(self):
        category_count = Category.objects.count()
        subcategory_count = SubCategory.objects.count()
        product_count = Product.objects.count()

        unused_categories = list(
            Category.objects.annotate(sub_count=Count("subcategory")).filter(sub_count=0).values_list("cat_name", flat=True)
        )
        unused_subcategories = list(
            SubCategory.objects.annotate(prod_count=Count("product")).filter(prod_count=0).values_list("subcat_name", flat=True)
        )

        wrong_mappings = []
        for subcat in SubCategory.objects.select_related("cat_id"):
            allowed = SUBCATEGORY_TO_CATEGORIES.get(normalize_subcategory_name(subcat.subcat_name))
            if allowed and _norm(subcat.cat_id.cat_name) not in {_norm(name) for name in allowed}:
                wrong_mappings.append({
                    "subcategory": subcat.subcat_name,
                    "current_category": subcat.cat_id.cat_name,
                    "expected_category": ", ".join(allowed),
                })

        orphan_products = list(Product.objects.filter(subcat_id__isnull=True).values_list("id", "pro_name"))
        mismatched_products = list(
            Product.objects.select_related("subcat_id__cat_id", "cat_id")
            .filter(cat_id__isnull=False)
            .exclude(subcat_id__cat_id=F("cat_id"))
            .values_list("id", "pro_name")
        )

        return {
            "category_count": category_count,
            "subcategory_count": subcategory_count,
            "product_count": product_count,
            "unused_categories": unused_categories,
            "unused_subcategories": unused_subcategories,
            "wrong_mappings": wrong_mappings,
            "orphan_products": orphan_products,
            "mismatched_products": mismatched_products,
        }

    def _fix_subcategory_mapping(self, apply_changes: bool):
        updates = 0
        created = 0
        skipped_ambiguous = 0

        for category_name, subcategories in CATEGORY_SUBCATEGORY_MAP.items():
            category = get_or_create_category(category_name)
            for sub_name in subcategories:
                sub_qs = SubCategory.objects.filter(subcat_name__iexact=sub_name)
                if not sub_qs.exists():
                    if apply_changes:
                        get_or_create_subcategory(category, sub_name)
                        created += 1
                    continue
                for subcat in sub_qs.select_related("cat_id"):
                    normalized_name = normalize_subcategory_name(subcat.subcat_name)
                    preferred = preferred_category_for_subcategory(subcat.subcat_name)
                    if preferred:
                        target = get_or_create_category(preferred)
                        if _norm(subcat.cat_id.cat_name) != _norm(target.cat_name):
                            updates += 1
                            if apply_changes:
                                subcat.cat_id = target
                                subcat.save(update_fields=["cat_id"])
                        continue
                    allowed = SUBCATEGORY_TO_CATEGORIES.get(normalized_name) or [category.cat_name]
                    if _norm(subcat.cat_id.cat_name) in {_norm(name) for name in allowed}:
                        continue
                    if len(allowed) > 1:
                        skipped_ambiguous += 1
                        continue
                    updates += 1
                    if apply_changes:
                        subcat.cat_id = category
                        subcat.save(update_fields=["cat_id"])

        return {
            "subcat_mapping_updates": updates,
            "subcat_created": created,
            "subcat_skipped_ambiguous": skipped_ambiguous,
        }

    def _sync_product_category(self, apply_changes: bool):
        qs = Product.objects.select_related("subcat_id__cat_id").filter(subcat_id__isnull=False)
        count = 0
        for product in qs:
            subcat_category_id = product.subcat_id.cat_id_id if product.subcat_id else None
            if subcat_category_id and product.cat_id_id != subcat_category_id:
                count += 1
                if apply_changes:
                    product.cat_id_id = subcat_category_id
                    product.save(update_fields=["cat_id"])
        return count

    def _auto_assign_products(self, apply_changes: bool, limit: int | None):
        qs = Product.objects.select_related("cat_id", "subcat_id", "subcat_id__cat_id").order_by("id")
        if limit:
            qs = qs[:limit]
        updated = 0
        skipped = 0
        fallback_general = 0
        for product in qs:
            result = auto_assign_category(product, commit=apply_changes, create_missing=apply_changes)
            if result.updated:
                updated += 1
            if result.reason == "no-subcategory-match" and result.category:
                general = get_or_create_subcategory(result.category, "General")
                if apply_changes:
                    product.subcat_id = general
                    product.cat_id = result.category
                    product.save(update_fields=["subcat_id", "cat_id"])
                fallback_general += 1
            elif not result.updated:
                skipped += 1
        return {"auto_updated": updated, "auto_skipped": skipped, "auto_fallback_general": fallback_general}

    def _cleanup_duplicates(self, apply_changes: bool):
        duplicates = 0
        reassigned = 0
        deleted = 0

        grouped = defaultdict(list)
        for subcat in SubCategory.objects.all():
            key = (subcat.cat_id_id, _norm(subcat.subcat_name))
            grouped[key].append(subcat)

        for (_, _), group in grouped.items():
            if len(group) <= 1:
                continue
            group = sorted(group, key=lambda s: s.id)
            canonical = group[0]
            for duplicate in group[1:]:
                duplicates += 1
                qs = Product.objects.filter(subcat_id=duplicate)
                count = qs.count()
                if apply_changes and count:
                    qs.update(subcat_id=canonical, cat_id=canonical.cat_id)
                reassigned += count
                if apply_changes and Product.objects.filter(subcat_id=duplicate).count() == 0:
                    duplicate.delete()
                    deleted += 1
                elif not apply_changes:
                    deleted += 1

        return {
            "duplicate_subcats": duplicates,
            "duplicate_products_reassigned": reassigned,
            "duplicate_subcats_deleted": deleted,
        }

    def _apply_preferred_subcategory_mapping(self, apply_changes: bool):
        moved_products = 0
        moved_subcategories = 0
        deleted_subcategories = 0

        for subcat in SubCategory.objects.select_related("cat_id"):
            preferred = preferred_category_for_subcategory(subcat.subcat_name)
            if not preferred:
                continue
            if _norm(subcat.cat_id.cat_name) == _norm(preferred):
                continue
            target_category = get_or_create_category(preferred)
            target_label = resolve_subcategory_label(target_category.cat_name, subcat.subcat_name)
            target_subcat = get_or_create_subcategory(target_category, target_label)

            products_qs = Product.objects.filter(subcat_id=subcat)
            count = products_qs.count()
            if count:
                moved_products += count
                if apply_changes:
                    products_qs.update(subcat_id=target_subcat, cat_id=target_category)
            moved_subcategories += 1
            if apply_changes and Product.objects.filter(subcat_id=subcat).count() == 0:
                subcat.delete()
                deleted_subcategories += 1

        return {
            "preferred_products_moved": moved_products,
            "preferred_subcategories_moved": moved_subcategories,
            "preferred_subcategories_deleted": deleted_subcategories,
        }

    def _cleanup_deprecated(self, apply_changes: bool):
        reassigned = 0
        deleted = 0
        skipped = 0
        fallback_general = 0

        for name in DEPRECATED_SUBCATEGORIES:
            subcats = SubCategory.objects.filter(subcat_name__iexact=name)
            for subcat in subcats:
                products = Product.objects.filter(subcat_id=subcat).select_related("cat_id", "subcat_id")
                for product in products:
                    result = auto_assign_category(product, commit=apply_changes, create_missing=apply_changes)
                    if result.updated:
                        reassigned += 1
                        continue

                    preferred = preferred_category_for_subcategory(subcat.subcat_name)
                    if preferred:
                        target_category = get_or_create_category(preferred)
                        general = get_or_create_subcategory(target_category, "General")
                        if apply_changes:
                            product.subcat_id = general
                            product.cat_id = target_category
                            product.save(update_fields=["subcat_id", "cat_id"])
                        fallback_general += 1
                        continue

                    if result.reason == "no-subcategory-match" and result.category:
                        general = get_or_create_subcategory(result.category, "General")
                        if apply_changes:
                            product.subcat_id = general
                            product.cat_id = result.category
                            product.save(update_fields=["subcat_id", "cat_id"])
                        fallback_general += 1
                    else:
                        skipped += 1

                remaining = Product.objects.filter(subcat_id=subcat).count()
                if remaining == 0:
                    if apply_changes:
                        subcat.delete()
                    deleted += 1

        return {
            "deprecated_products_reassigned": reassigned,
            "deprecated_products_skipped": skipped,
            "deprecated_subcats_deleted": deleted,
            "deprecated_products_fallback_general": fallback_general,
        }

    def _delete_unused(self, apply_changes: bool):
        qs = SubCategory.objects.annotate(prod_count=Count("product")).filter(prod_count=0)
        count = qs.count()
        if apply_changes and count:
            qs.delete()
        return count

    @transaction.atomic
    def handle(self, *args, **options):
        apply_changes = options["apply"]
        limit = options["limit"]
        delete_unused = options["delete_unused"]

        before = self._report_snapshot()
        mapping_stats = self._fix_subcategory_mapping(apply_changes)
        sync_count = self._sync_product_category(apply_changes)
        preferred_stats = self._apply_preferred_subcategory_mapping(apply_changes)
        auto_stats = self._auto_assign_products(apply_changes, limit)
        duplicate_stats = self._cleanup_duplicates(apply_changes)
        deprecated_stats = self._cleanup_deprecated(apply_changes)
        unused_deleted = self._delete_unused(apply_changes) if delete_unused else 0
        after = self._report_snapshot()

        self.stdout.write("Fix Category Structure Report")
        self.stdout.write(f"Apply changes: {apply_changes}")
        if limit:
            self.stdout.write(f"Product limit: {limit}")
        self.stdout.write("")
        self.stdout.write(f"Before: categories={before['category_count']} subcategories={before['subcategory_count']} products={before['product_count']}")
        self.stdout.write(f"After:  categories={after['category_count']} subcategories={after['subcategory_count']} products={after['product_count']}")
        self.stdout.write("")
        self.stdout.write(f"SubCategory mapping updates: {mapping_stats['subcat_mapping_updates']}")
        self.stdout.write(f"SubCategories created: {mapping_stats['subcat_created']}")
        self.stdout.write(f"Ambiguous mappings skipped: {mapping_stats['subcat_skipped_ambiguous']}")
        self.stdout.write(f"Product category sync updates: {sync_count}")
        self.stdout.write(f"Preferred subcategories moved: {preferred_stats['preferred_subcategories_moved']}")
        self.stdout.write(f"Preferred products moved: {preferred_stats['preferred_products_moved']}")
        self.stdout.write(f"Preferred subcategories deleted: {preferred_stats['preferred_subcategories_deleted']}")
        self.stdout.write(f"Auto-assign updated: {auto_stats['auto_updated']}")
        self.stdout.write(f"Auto-assign skipped: {auto_stats['auto_skipped']}")
        self.stdout.write(f"Auto-assign fallback -> General: {auto_stats['auto_fallback_general']}")
        self.stdout.write(f"Duplicate subcategories: {duplicate_stats['duplicate_subcats']}")
        self.stdout.write(f"Duplicate products reassigned: {duplicate_stats['duplicate_products_reassigned']}")
        self.stdout.write(f"Duplicate subcategories deleted: {duplicate_stats['duplicate_subcats_deleted']}")
        self.stdout.write(f"Deprecated products reassigned: {deprecated_stats['deprecated_products_reassigned']}")
        self.stdout.write(f"Deprecated products skipped: {deprecated_stats['deprecated_products_skipped']}")
        self.stdout.write(f"Deprecated products fallback -> General: {deprecated_stats['deprecated_products_fallback_general']}")
        self.stdout.write(f"Deprecated subcategories deleted: {deprecated_stats['deprecated_subcats_deleted']}")
        if delete_unused:
            self.stdout.write(f"Unused subcategories deleted: {unused_deleted}")
        self.stdout.write("")
        self.stdout.write(f"Orphan products (missing subcategory): {len(after['orphan_products'])}")
        self.stdout.write(f"Products with category/subcategory mismatch: {len(after['mismatched_products'])}")
        self.stdout.write(f"Unused subcategories (no products): {len(after['unused_subcategories'])}")
        if not apply_changes:
            self.stdout.write("")
            self.stdout.write("Dry-run: no changes saved. Use --apply to commit.")
