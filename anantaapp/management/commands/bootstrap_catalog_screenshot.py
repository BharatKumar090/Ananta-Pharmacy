from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from django.core.management.base import BaseCommand
from django.db import transaction

from anantaapp.models import Category, Product, SubCategory


def _norm(value: str) -> str:
    return (value or "").strip().lower()


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(value: str) -> List[str]:
    return _TOKEN_RE.findall(_norm(value))


SCREENSHOT_CATEGORY_SUBCATEGORY_MAP: Dict[str, List[str]] = {
    "Creame & Ointments": [
        "Fungal Infection",
        "Pain Killer Tube",
        "Antibiotic Tube",
        "Skin & Derma",
    ],
    "Surgical Items": [
        "Gloves & Mask",
        "Syringe & Needles",
        "Suture",
        "Ortho All Belts",
    ],
    "Injections": [
        "Antibiotics inj",
        "Pain Killer Inj",
        "Vitamins Inj",
        "Insulin Inj",
        "Vaccine",
        "Iv Fludes",
        "Normal Inj",
        "Emergency Inj",
    ],
    "Drops": [
        "Eye",
        "Ear",
        "Nasal",
        "Vitamins Drop",
        "Kids Drop",
    ],
    "Syrups": [
        "Liver Tonic",
        "Digestive",
        "Kids Syp",
        "Ayurvedic and Herbal",
        "General Syp",
        "Multivitamins",
        "Allergic syp",
    ],
    "Medicines": [
        "Antibiotics",
        "Allergic",
        "Diabetes",
        "Heart & BP",
        "Vitamins",
        "General",
    ],
}


CATEGORY_RENAMES: Dict[str, str] = {
    "Ointments": "Creame & Ointments",
}


SUBCATEGORY_RENAMES_BY_CATEGORY: Dict[str, Dict[str, str]] = {
    "Creame & Ointments": {
        "Antifungal": "Fungal Infection",
        "Skin Cream": "Skin & Derma",
    },
    "Injections": {
        "Fluids": "Iv Fludes",
        "Injection": "Normal Inj",
    },
    "Drops": {
        "Pediatric": "Kids Drop",
        "General": "Nasal",
    },
    "Syrups": {
        "General": "General Syp",
        "Pediatric Syrup": "Kids Syp",
    },
}


TABLETS_CAPSULES_TO_MEDICINES_SUBCATEGORY: Dict[str, str] = {
    "diabetes": "Diabetes",
    "cold": "Allergic",
    "pain relief": "General",
    "general": "General",
}


@dataclass(frozen=True)
class _SubcatTarget:
    category_name: str
    subcategory_name: str


def _get_category_by_name(name: str) -> Optional[Category]:
    return Category.objects.filter(cat_name__iexact=name).first()


def _get_subcategory_by_name(category: Category, name: str) -> Optional[SubCategory]:
    return SubCategory.objects.filter(cat_id=category, subcat_name__iexact=name).first()


def _choose_medicines_subcategory_name(product_name: str) -> str:
    name = _norm(product_name)
    if "diabet" in name:
        return "Diabetes"
    if any(token in name for token in ("bp", "pressure", "heart")):
        return "Heart & BP"
    if any(token in name for token in ("vit", "vitamin")):
        return "Vitamins"
    if any(token in name for token in ("allerg", "cold", "cetriz", "cetiriz")):
        return "Allergic"
    if any(token in name for token in ("antibi", "cef")):
        return "Antibiotics"
    return "General"


def _effective_category_name(raw_category_name: str) -> str:
    if not raw_category_name:
        return raw_category_name
    for old_name, new_name in CATEGORY_RENAMES.items():
        if _norm(raw_category_name) == _norm(old_name):
            return new_name
    return raw_category_name


def _choose_screenshot_subcategory(product: Product, *, force_category: Optional[str] = None) -> Optional[_SubcatTarget]:
    name = _norm(product.pro_name)
    name_tokens = _tokens(name)
    current_cat = getattr(getattr(product, "subcat_id", None), "cat_id", None) or product.cat_id
    if not current_cat and not force_category:
        return None

    cat_name = force_category or _effective_category_name(current_cat.cat_name if current_cat else "")

    if _norm(cat_name) == _norm("Creame & Ointments"):
        if any(token in name for token in ("antifungal", "fungal")):
            return _SubcatTarget("Creame & Ointments", "Fungal Infection")
        if any(token in name for token in ("pain", "analgesic")):
            return _SubcatTarget("Creame & Ointments", "Pain Killer Tube")
        if "antibi" in name:
            return _SubcatTarget("Creame & Ointments", "Antibiotic Tube")
        return _SubcatTarget("Creame & Ointments", "Skin & Derma")

    if _norm(cat_name) == _norm("Injections"):
        if any(token in name for token in ("huminsulin", "lantus", "insulin")):
            return _SubcatTarget("Injections", "Insulin Inj")
        if any(token in name for token in ("vaccine", "bcg", "vaxirab")):
            return _SubcatTarget("Injections", "Vaccine")
        if any(token in name for token in ("saline", "iv fluid")) or " iv " in f" {name} ":
            return _SubcatTarget("Injections", "Iv Fludes")
        if any(token in name for token in ("cef", "triaxone", "antibiotic")):
            return _SubcatTarget("Injections", "Antibiotics inj")
        if any(token in name for token in ("adrenaline", "atropine")):
            return _SubcatTarget("Injections", "Emergency Inj")
        if any(token in name for token in ("vit", "vitamin")):
            return _SubcatTarget("Injections", "Vitamins Inj")
        return _SubcatTarget("Injections", "Normal Inj")

    if _norm(cat_name) == _norm("Drops"):
        if any(token in name_tokens for token in ("nasal", "nose")):
            return _SubcatTarget("Drops", "Nasal")
        if "ear" in name_tokens:
            return _SubcatTarget("Drops", "Ear")
        if "eye" in name_tokens:
            return _SubcatTarget("Drops", "Eye")
        if any(token in name_tokens for token in ("infant", "kid", "kids", "pediatric")):
            return _SubcatTarget("Drops", "Kids Drop")
        if any(token in name for token in ("vit", "vitamin")):
            return _SubcatTarget("Drops", "Vitamins Drop")
        return _SubcatTarget("Drops", "Eye")

    if _norm(cat_name) == _norm("Syrups"):
        if "liver" in name:
            return _SubcatTarget("Syrups", "Liver Tonic")
        if any(token in name for token in ("digest", "zyme")):
            return _SubcatTarget("Syrups", "Digestive")
        if any(token in name for token in ("pediatric", "kid", "kids")):
            return _SubcatTarget("Syrups", "Kids Syp")
        if any(token in name for token in ("ayur", "herbal", "dabur")):
            return _SubcatTarget("Syrups", "Ayurvedic and Herbal")
        if any(token in name for token in ("multi", "vit")):
            return _SubcatTarget("Syrups", "Multivitamins")
        if any(token in name for token in ("allerg", "cetriz", "benadryl")):
            return _SubcatTarget("Syrups", "Allergic syp")
        return _SubcatTarget("Syrups", "General Syp")

    if _norm(cat_name) == _norm("Surgical Items"):
        if any(token in name for token in ("glove", "mask", "ppe")):
            return _SubcatTarget("Surgical Items", "Gloves & Mask")
        if any(token in name for token in ("syringe", "needle", "cannula", "infusion")):
            return _SubcatTarget("Surgical Items", "Syringe & Needles")
        if any(token in name for token in ("suture", "blade", "forceps", "bandage", "cotton", "antiseptic")):
            return _SubcatTarget("Surgical Items", "Suture")
        if any(token in name for token in ("belt", "ortho")):
            return _SubcatTarget("Surgical Items", "Ortho All Belts")
        return _SubcatTarget("Surgical Items", "Suture")

    if _norm(cat_name) == _norm("Medicines"):
        return _SubcatTarget("Medicines", _choose_medicines_subcategory_name(product.pro_name))

    return None


class Command(BaseCommand):
    help = "Bootstrap Category/SubCategory taxonomy shown in the screenshots and (optionally) reassign Products safely."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", default=False, help="Apply changes (default is dry-run).")
        parser.add_argument(
            "--reassign-products",
            action="store_true",
            default=False,
            help="Reassign products to the screenshot subcategories based on product name.",
        )
        parser.add_argument(
            "--move-tablets-capsules",
            action="store_true",
            default=False,
            help="Move Tablet/Capsule products under Medicines (subcategory inferred from name).",
        )
        parser.add_argument(
            "--deactivate-empty",
            action="store_true",
            default=False,
            help="Deactivate categories/subcategories that end up with zero products.",
        )
        parser.add_argument("--limit", type=int, default=None, help="Limit number of products processed when reassigning.")

    @transaction.atomic
    def handle(self, *args, **options):
        apply_changes: bool = options["apply"]
        reassign_products: bool = options["reassign_products"]
        move_tablets_capsules: bool = options["move_tablets_capsules"]
        deactivate_empty: bool = options["deactivate_empty"]
        limit: Optional[int] = options["limit"]

        screenshot_category_norms = {_norm(name) for name in SCREENSHOT_CATEGORY_SUBCATEGORY_MAP.keys()}

        category_renamed = 0
        subcategory_renamed = 0
        categories_created = 0
        subcategories_created = 0
        products_updated = 0
        products_cat_synced = 0
        categories_deactivated = 0
        subcategories_deactivated = 0

        planned_category_aliases: Dict[str, Category] = {}

        # 1) Rename categories to screenshot labels (only when safe).
        for old_name, new_name in CATEGORY_RENAMES.items():
            old = _get_category_by_name(old_name)
            new = _get_category_by_name(new_name)
            if old and not new:
                category_renamed += 1
                planned_category_aliases[_norm(new_name)] = old
                self.stdout.write(f"[PLAN] Rename Category: {old.cat_name} -> {new_name}")
                if apply_changes:
                    old.cat_name = new_name
                    old.save(update_fields=["cat_name"])

        # 2) Ensure categories exist (taking planned renames into account in dry-run).
        for category_name in SCREENSHOT_CATEGORY_SUBCATEGORY_MAP.keys():
            cat = _get_category_by_name(category_name)
            if not cat and _norm(category_name) not in planned_category_aliases:
                categories_created += 1
                self.stdout.write(f"[PLAN] Create Category: {category_name}")
                if apply_changes:
                    Category.objects.create(cat_name=category_name, is_active=True)

        # Refresh category lookup after potential writes (and apply planned aliases in dry-run).
        categories: Dict[str, Category] = {_norm(c.cat_name): c for c in Category.objects.all()}
        for norm_new_name, old_category in planned_category_aliases.items():
            categories.setdefault(norm_new_name, old_category)

        planned_subcategory_aliases: Dict[Tuple[int, str], SubCategory] = {}

        # 3) Rename/move/create subcategories to match screenshot taxonomy.
        for category_name, desired_subcats in SCREENSHOT_CATEGORY_SUBCATEGORY_MAP.items():
            category = categories.get(_norm(category_name))
            if not category:
                continue

            rename_map = SUBCATEGORY_RENAMES_BY_CATEGORY.get(category_name, {})
            for old_sub_name, new_sub_name in rename_map.items():
                old_sub = _get_subcategory_by_name(category, old_sub_name)
                target_exists = _get_subcategory_by_name(category, new_sub_name)
                if old_sub and not target_exists:
                    subcategory_renamed += 1
                    planned_subcategory_aliases[(category.id, _norm(new_sub_name))] = old_sub
                    self.stdout.write(
                        f"[PLAN] Rename SubCategory in {category_name}: {old_sub.subcat_name} -> {new_sub_name}"
                    )
                    if apply_changes:
                        old_sub.subcat_name = new_sub_name
                        old_sub.save(update_fields=["subcat_name"])

            for sub_name in desired_subcats:
                if (category.id, _norm(sub_name)) in planned_subcategory_aliases:
                    continue
                existing = _get_subcategory_by_name(category, sub_name)
                if existing:
                    continue

                subcategories_created += 1
                self.stdout.write(f"[PLAN] Create SubCategory in {category_name}: {sub_name}")
                if apply_changes:
                    SubCategory.objects.create(cat_id=category, subcat_name=sub_name, is_active=True)

        # 4) Optional: reassign products to screenshot subcategories.
        if reassign_products:
            # Reload after taxonomy changes.
            categories = {_norm(c.cat_name): c for c in Category.objects.all()}
            for norm_new_name, old_category in planned_category_aliases.items():
                categories.setdefault(norm_new_name, old_category)

            subcategories: Dict[Tuple[str, str], SubCategory] = {}
            for sub in SubCategory.objects.select_related("cat_id").all():
                subcategories[(_norm(sub.cat_id.cat_name), _norm(sub.subcat_name))] = sub

            rename_maps_by_category_norm: Dict[str, Dict[str, str]] = {}
            for cat_name, rename_map in SUBCATEGORY_RENAMES_BY_CATEGORY.items():
                rename_maps_by_category_norm[_norm(cat_name)] = { _norm(k): v for k, v in rename_map.items() }

            qs = Product.objects.select_related("cat_id", "subcat_id", "subcat_id__cat_id").order_by("id")
            if limit:
                qs = qs[:limit]

            for product in qs:
                current_cat = getattr(getattr(product, "subcat_id", None), "cat_id", None) or product.cat_id
                if not current_cat:
                    continue

                effective_cat_name = _effective_category_name(current_cat.cat_name)
                effective_cat_norm = _norm(effective_cat_name)

                if effective_cat_norm not in screenshot_category_norms:
                    if not move_tablets_capsules:
                        continue
                    if _norm(current_cat.cat_name) not in {_norm("Tablets"), _norm("Capsules")}:
                        continue
                    current_sub_name = product.subcat_id.subcat_name if product.subcat_id else ""
                    mapped = TABLETS_CAPSULES_TO_MEDICINES_SUBCATEGORY.get(_norm(current_sub_name))
                    inferred = _choose_medicines_subcategory_name(product.pro_name)
                    if mapped in {None, "General"} and inferred != "General":
                        mapped = inferred
                    target = _SubcatTarget("Medicines", mapped or "General")
                else:
                    target = _choose_screenshot_subcategory(product, force_category=effective_cat_name)

                if not target:
                    continue

                current_sub_name = product.subcat_id.subcat_name if product.subcat_id else ""
                rename_map = rename_maps_by_category_norm.get(effective_cat_norm, {})
                effective_sub_name = rename_map.get(_norm(current_sub_name), current_sub_name)

                already_target = (
                    _norm(effective_cat_name) == _norm(target.category_name)
                    and _norm(effective_sub_name) == _norm(target.subcategory_name)
                    and product.cat_id_id == (categories.get(_norm(target.category_name)).id if categories.get(_norm(target.category_name)) else None)
                )
                if already_target:
                    continue

                products_updated += 1
                self.stdout.write(
                    f"[PLAN] Product {product.id}: {product.pro_name} -> {target.category_name} / {target.subcategory_name}"
                )
                if apply_changes:
                    target_cat = categories.get(_norm(target.category_name))
                    target_sub = subcategories.get((_norm(target.category_name), _norm(target.subcategory_name)))
                    if not target_cat or not target_sub:
                        continue
                    product.subcat_id = target_sub
                    product.cat_id = target_cat
                    product.save(update_fields=["subcat_id", "cat_id"])

        # 5) Always sync Product.cat_id to match Product.subcat_id.cat_id for consistency.
        for product in Product.objects.select_related("cat_id", "subcat_id__cat_id").all():
            if not product.subcat_id_id:
                continue
            target_cat = product.subcat_id.cat_id
            if product.cat_id_id != target_cat.id:
                products_cat_synced += 1
                self.stdout.write(
                    f"[PLAN] Sync Product.cat_id {product.id}: {product.cat_id.cat_name if product.cat_id else '-'} -> {target_cat.cat_name}"
                )
                if apply_changes:
                    product.cat_id = target_cat
                    product.save(update_fields=["cat_id"])

        # 6) Optional: deactivate empty categories/subcategories to avoid showing dead navigation links.
        if deactivate_empty:
            screenshot_subcats_by_cat_norm = {
                _norm(cat): {_norm(sub) for sub in subs}
                for cat, subs in SCREENSHOT_CATEGORY_SUBCATEGORY_MAP.items()
            }
            for category in Category.objects.all():
                if _norm(category.cat_name) in screenshot_category_norms:
                    continue
                has_products = Product.objects.filter(subcat_id__cat_id=category).exists()
                if not has_products and category.is_active:
                    categories_deactivated += 1
                    self.stdout.write(f"[PLAN] Deactivate Category (empty): {category.cat_name}")
                    if apply_changes:
                        category.is_active = False
                        category.save(update_fields=["is_active"])

            for subcategory in SubCategory.objects.select_related("cat_id").all():
                cat_norm = _norm(subcategory.cat_id.cat_name) if subcategory.cat_id_id else ""
                sub_norm = _norm(subcategory.subcat_name)
                if cat_norm in screenshot_category_norms and sub_norm in screenshot_subcats_by_cat_norm.get(cat_norm, set()):
                    continue
                has_products = Product.objects.filter(subcat_id=subcategory).exists()
                if not has_products and subcategory.is_active:
                    subcategories_deactivated += 1
                    self.stdout.write(
                        f"[PLAN] Deactivate SubCategory (empty): {subcategory.cat_id.cat_name} / {subcategory.subcat_name}"
                    )
                    if apply_changes:
                        subcategory.is_active = False
                        subcategory.save(update_fields=["is_active"])

        self.stdout.write("")
        self.stdout.write("Bootstrap Screenshot Catalog Summary")
        self.stdout.write(f"Apply changes: {apply_changes}")
        self.stdout.write(f"Categories renamed: {category_renamed}")
        self.stdout.write(f"Categories created: {categories_created}")
        self.stdout.write(f"SubCategories renamed: {subcategory_renamed}")
        self.stdout.write(f"SubCategories created: {subcategories_created}")
        if reassign_products:
            self.stdout.write(f"Products reassigned: {products_updated}")
        self.stdout.write(f"Products category synced: {products_cat_synced}")
        if deactivate_empty:
            self.stdout.write(f"Categories deactivated (empty): {categories_deactivated}")
            self.stdout.write(f"SubCategories deactivated (empty): {subcategories_deactivated}")
        if not apply_changes:
            self.stdout.write("")
            self.stdout.write("Dry-run: no changes saved. Re-run with --apply to commit.")
