import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from django.db import transaction

from .models import Category, SubCategory, Product


def _norm(value: str) -> str:
    return (value or "").strip().lower()


SUBCATEGORY_ALIASES: Dict[str, str] = {
    "anti allergy": "allergy",
    "vitamin": "vitamins",
    "antibiotic": "antibiotics",
}


def normalize_subcategory_name(value: str) -> str:
    key = _norm(value)
    return SUBCATEGORY_ALIASES.get(key, key)


CATEGORY_SUBCATEGORY_MAP: Dict[str, List[str]] = {
    "Medical Supplies": [
        "Devices",
        "Protection",
        "First Aid",
        "BP Monitor",
        "Bandages & Tapes",
        "Cotton & Gauze",
        "Face Mask",
        "Gloves",
        "Cannula",
        "IV Set",
        "First Aid Kit",
        "Hospital",
    ],
    "Surgical Items": [
        "Surgical Blades",
        "Stitchless",
        "Surgical",
    ],
    "Medicines": [
        "Vitamins",
        "Heart & BP",
        "Diabetes",
        "Allergy",
        "General",
        "Antibiotics",
        "Ayurvedic",
        "Pain Relief",
    ],
    "Drops": [
        "Ear",
        "Eye",
        "Pediatric",
    ],
    "Injections": [
        "Hormonal Injection",
        "Fluids",
        "Vaccines",
        "Pain Killing",
        "Antibiotic",
        "Injection",
    ],
    "Syrups": [
        "Allergy",
        "Ayurvedic/Herbal",
        "Pediatric Syrup",
        "Liver Tonic",
        "Digestive",
        "Multi-Vitamins",
        "General",
    ],
    "Tablets": [
        "Cold",
        "Antibiotics",
        "BP",
        "Diabetes",
        "Pain Relief",
    ],
    "Capsules": [
    ],
    "Ointments": [
        "Skin Cream",
        "Antifungal",
    ],
}


SUBCATEGORY_PREFERRED_CATEGORY: Dict[str, str] = {
    "pain relief": "Tablets",
    "vitamins": "Medicines",
    "vitamin": "Medicines",
    "allergy": "Medicines",
    "anti allergy": "Medicines",
    "antibiotics": "Medicines",
    "antibiotic": "Medicines",
    "hospital": "Medical Supplies",
    "surgical": "Surgical Items",
    "injection": "Injections",
    "vessel": "Drops",
    "emergency": "Injections",
}

SUBCATEGORY_TO_CATEGORIES: Dict[str, List[str]] = {}
for category_name, subcats in CATEGORY_SUBCATEGORY_MAP.items():
    for subcat in subcats:
        key = normalize_subcategory_name(subcat)
        SUBCATEGORY_TO_CATEGORIES.setdefault(key, [])
        if category_name not in SUBCATEGORY_TO_CATEGORIES[key]:
            SUBCATEGORY_TO_CATEGORIES[key].append(category_name)

for alias, canonical in SUBCATEGORY_ALIASES.items():
    canonical_categories = SUBCATEGORY_TO_CATEGORIES.get(canonical, [])
    if canonical_categories:
        SUBCATEGORY_TO_CATEGORIES.setdefault(alias, [])
        for category_name in canonical_categories:
            if category_name not in SUBCATEGORY_TO_CATEGORIES[alias]:
                SUBCATEGORY_TO_CATEGORIES[alias].append(category_name)

# Backwards-compatible single mapping (first category only)
SUBCATEGORY_TO_CATEGORY: Dict[str, str] = {
    key: values[0] for key, values in SUBCATEGORY_TO_CATEGORIES.items()
}


CATEGORY_RULES: List[Tuple[str, str]] = [
    ("vitamin", "Medicines"),
    ("antibiotic", "Medicines"),
    ("allergy", "Medicines"),
    ("pain relief", "Tablets"),
    ("injection", "Injections"),
    ("drops", "Drops"),
    ("syrup", "Syrups"),
    ("tablet", "Tablets"),
    ("capsule", "Capsules"),
    ("cream", "Ointments"),
    ("ointment", "Ointments"),
    ("gloves", "Medical Supplies"),
    ("mask", "Medical Supplies"),
    ("surgical", "Surgical Items"),
]


def infer_category_from_name(product_name: str) -> Optional[str]:
    name = _norm(product_name)
    if not name:
        return None
    for keyword, category in CATEGORY_RULES:
        if keyword in name:
            return category
    return None


def _contains_label(name: str, label: str) -> bool:
    name = _norm(name)
    label = _norm(label)
    if not name or not label:
        return False
    if "/" in label:
        tokens = [t for t in re.split(r"[\s/&-]+", label) if t]
        return any(_token_in_name(name, token) for token in tokens)
    tokens = [t for t in re.split(r"[\s/&-]+", label) if t]
    return all(_token_in_name(name, token) for token in tokens)


def _token_in_name(name: str, token: str) -> bool:
    if token in name:
        return True
    if token.endswith("s") and token[:-1] in name:
        return True
    return False


def infer_subcategory_from_name(category_name: str, product_name: str) -> Optional[str]:
    subs = CATEGORY_SUBCATEGORY_MAP.get(category_name, [])
    if not subs:
        return None
    matches = [sub for sub in subs if _contains_label(product_name, sub)]
    if matches:
        return sorted(matches, key=len, reverse=True)[0]
    if "General" in subs:
        return "General"
    return None


@dataclass
class AutoAssignResult:
    updated: bool
    reason: str
    category: Optional[Category] = None
    subcategory: Optional[SubCategory] = None


def get_or_create_category(name: str) -> Category:
    category = Category.objects.filter(cat_name__iexact=name).first()
    if category:
        return category
    return Category.objects.create(cat_name=name, is_active=True)


def get_or_create_subcategory(category: Category, name: str) -> SubCategory:
    subcategory = SubCategory.objects.filter(
        subcat_name__iexact=name,
        cat_id=category,
    ).first()
    if subcategory:
        return subcategory
    return SubCategory.objects.create(cat_id=category, subcat_name=name, is_active=True)


def preferred_category_for_subcategory(subcat_name: str) -> Optional[str]:
    return SUBCATEGORY_PREFERRED_CATEGORY.get(normalize_subcategory_name(subcat_name))


def resolve_subcategory_label(category_name: str, subcat_name: str) -> str:
    normalized = normalize_subcategory_name(subcat_name)
    for label in CATEGORY_SUBCATEGORY_MAP.get(category_name, []):
        if normalize_subcategory_name(label) == normalized:
            return label
    return subcat_name


@transaction.atomic
def auto_assign_category(product: Product, commit: bool = True, create_missing: bool = True) -> AutoAssignResult:
    category_name = infer_category_from_name(product.pro_name)
    if not category_name:
        return AutoAssignResult(updated=False, reason="no-category-match")

    category = get_or_create_category(category_name)
    subcategory_name = infer_subcategory_from_name(category_name, product.pro_name)
    subcategory = None
    if subcategory_name:
        subcategory = get_or_create_subcategory(category, subcategory_name) if create_missing else SubCategory.objects.filter(
            cat_id=category, subcat_name__iexact=subcategory_name
        ).first()
    elif product.subcat_id_id and product.subcat_id.cat_id_id == category.id:
        subcategory = product.subcat_id
    elif product.subcat_id_id and product.subcat_id.cat_id_id != category.id:
        return AutoAssignResult(updated=False, reason="no-subcategory-match", category=category, subcategory=None)

    updates = {}
    if product.cat_id_id != category.id:
        updates["cat_id"] = category
    if subcategory and product.subcat_id_id != subcategory.id:
        updates["subcat_id"] = subcategory

    if updates and commit:
        for field, value in updates.items():
            setattr(product, field, value)
        product.save(update_fields=list(updates.keys()))
        return AutoAssignResult(updated=True, reason="updated", category=category, subcategory=subcategory)

    if updates:
        return AutoAssignResult(updated=True, reason="pending", category=category, subcategory=subcategory)

    return AutoAssignResult(updated=False, reason="already-correct", category=category, subcategory=subcategory)
