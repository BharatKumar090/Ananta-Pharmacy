from datetime import date, timedelta
from decimal import Decimal

from django.db import migrations


FORM_PROFILES = {
    "tablet": {
        "pack_size": "1 strip of 10 tablets",
        "highlight": "Tablet dosage form that is easy to store and compare in the catalog.",
        "usage": [
            "Use only in the amount advised by your doctor or mentioned on the label.",
            "Swallow with water unless the pack specifically says otherwise.",
            "Do not exceed the suggested quantity or frequency.",
        ],
        "safety": [
            "Read the label carefully before use.",
            "Consult a healthcare professional before prolonged use or if symptoms continue.",
            "Keep out of reach of children.",
        ],
        "side_effects": [
            "Side effects can vary depending on the exact formulation and person.",
            "Stop use and seek medical advice if you notice allergy, unusual discomfort, or worsening symptoms.",
        ],
        "storage": [
            "Store in a cool, dry place away from moisture and direct sunlight.",
            "Keep the strip sealed until use.",
        ],
    },
    "capsule": {
        "pack_size": "1 strip of 10 capsules",
        "highlight": "Capsule format packed for routine pharmacy dispensing and easy shelf organization.",
        "usage": [
            "Take only as directed on the label or by your doctor.",
            "Swallow the capsule whole unless specifically instructed otherwise.",
            "Follow the recommended timing for best routine use.",
        ],
        "safety": [
            "Check suitability before use if you are pregnant, nursing, or under treatment.",
            "Do not use more than the advised amount.",
            "Keep out of reach of children.",
        ],
        "side_effects": [
            "Tolerance can differ from person to person.",
            "Discontinue and contact a doctor if you notice any unusual reaction.",
        ],
        "storage": [
            "Store in a cool, dry cabinet away from heat and humidity.",
            "Keep the blister pack intact until needed.",
        ],
    },
    "syrup": {
        "pack_size": "1 bottle of 100 ml",
        "highlight": "Liquid oral formulation designed for easy measuring and daily pharmacy use.",
        "usage": [
            "Shake well before each use unless the label says otherwise.",
            "Measure the dose with a clean cup, spoon, or dropper.",
            "Use only in the quantity advised by a healthcare professional or the pack instructions.",
        ],
        "safety": [
            "Do not share the bottle between users without proper hygiene.",
            "Use a clean measuring device for each dose.",
            "Keep out of reach of children.",
        ],
        "side_effects": [
            "Response may differ according to the formulation and individual sensitivity.",
            "Seek medical advice if you notice allergy, stomach upset, or any unusual symptoms.",
        ],
        "storage": [
            "Close the cap tightly after every use.",
            "Store in a cool place away from direct sunlight.",
        ],
    },
    "drops": {
        "pack_size": "1 bottle of 10 ml",
        "highlight": "Drop-based format suited for precise use in compact, easy-to-carry packaging.",
        "usage": [
            "Wash hands before and after use.",
            "Use the advised number of drops only.",
            "Avoid touching the dropper tip directly to skin, eye, ear, or any surface.",
        ],
        "safety": [
            "Use the bottle only for the intended purpose mentioned on the label.",
            "Do not use if the seal is broken.",
            "Keep out of reach of children.",
        ],
        "side_effects": [
            "Temporary irritation or discomfort may occur depending on the formulation.",
            "Stop use and seek medical help if symptoms worsen or an allergic reaction appears.",
        ],
        "storage": [
            "Store upright in a clean, dry place away from direct heat.",
            "Close the cap tightly after use.",
        ],
    },
    "injection": {
        "pack_size": "1 ampoule / vial",
        "highlight": "Injection format listed for clinically supervised use and fast category discovery.",
        "usage": [
            "Use only under medical supervision unless clearly instructed otherwise by a clinician.",
            "Confirm the dose, route, and schedule before administration.",
            "Use sterile handling practices at all times.",
        ],
        "safety": [
            "This type of product should be handled by trained healthcare personnel.",
            "Check the label, expiry, and seal before use.",
            "Do not self-administer unless your doctor has advised and trained you to do so.",
        ],
        "side_effects": [
            "Injection-related effects depend on the formulation and patient condition.",
            "Monitor for pain, swelling, allergy, or unusual symptoms after administration.",
        ],
        "storage": [
            "Store exactly as directed on the product label.",
            "Protect from extreme heat and direct sunlight.",
        ],
    },
    "topical": {
        "pack_size": "1 tube of 20 gm",
        "highlight": "Topical format packed for convenient application and easy catalog browsing.",
        "usage": [
            "Clean and dry the area before application unless advised otherwise.",
            "Apply a thin layer as directed on the label or by your doctor.",
            "Wash hands after use unless the hands are the treatment area.",
        ],
        "safety": [
            "Avoid contact with eyes, mouth, and other sensitive areas unless the pack indicates otherwise.",
            "Do not apply on broken skin unless directed by a healthcare professional.",
            "Keep out of reach of children.",
        ],
        "side_effects": [
            "Mild irritation, dryness, or sensitivity can occur depending on the formulation.",
            "Stop use if irritation becomes severe or you notice an allergic reaction.",
        ],
        "storage": [
            "Store with the cap tightly closed in a cool, dry place.",
            "Keep the tube away from direct sunlight and excess heat.",
        ],
    },
    "device": {
        "pack_size": "1 device / unit",
        "highlight": "Healthcare support item listed with clear category mapping for home and clinic use.",
        "usage": [
            "Use according to the product manual or the advice of a healthcare professional.",
            "Check the item before use to ensure it is clean, functional, and suitable for the task.",
            "Follow hygiene and handling instructions carefully.",
        ],
        "safety": [
            "Keep the item clean and use it only for its intended purpose.",
            "Replace or stop using the item if damaged or contaminated.",
            "Keep out of reach of children when not in use.",
        ],
        "side_effects": [
            "Medicinal side effects do not usually apply to this product type.",
            "Stop use if the material causes irritation or discomfort.",
        ],
        "storage": [
            "Store in a clean, dry place away from dust and contamination.",
            "Protect sterile or sealed items until the time of use.",
        ],
    },
}


CATEGORY_USE_HINTS = {
    "Tablets": "routine tablet-based pharmacy support",
    "Capsules": "routine capsule-based pharmacy support",
    "Medicines": "day-to-day pharmacy care",
    "Syrups": "liquid oral care",
    "Drops": "targeted drop-based care",
    "Injections": "clinically supervised treatment support",
    "Creame & Ointments": "topical care support",
    "Surgical Items": "sterile and procedure support",
    "Medical Supplies": "home and clinic support use",
}


SUBCATEGORY_USE_HINTS = {
    "Cold": "common cold and seasonal symptom care",
    "Pain Relief": "pain and inflammation support",
    "Diabetes": "blood sugar management plans",
    "General": "general wellness and routine pharmacy support",
    "Antibiotics": "doctor-guided antibacterial treatment support",
    "Heart & BP": "blood pressure and heart-care treatment plans",
    "Vitamins": "nutritional supplementation support",
    "Allergic": "allergy and seasonal discomfort support",
    "Allergic syp": "liquid allergy and cough-care support",
    "Liver Tonic": "liver-supportive tonic care",
    "Digestive": "digestive comfort support",
    "Kids Syp": "pediatric syrup care",
    "Ayurvedic and Herbal": "herbal wellness support",
    "General Syp": "general syrup-based symptom support",
    "Multivitamins": "daily nutritional tonic support",
    "Eye": "eye-care support",
    "Ear": "ear-care support",
    "Nasal": "nasal congestion and nasal-care support",
    "Vitamins Drop": "vitamin supplementation in drop format",
    "Kids Drop": "pediatric drop-based support",
    "Antibiotics inj": "doctor-supervised antibacterial care",
    "Pain Killer Inj": "clinically managed pain-relief support",
    "Vitamins Inj": "supervised injectable nutrition support",
    "Insulin Inj": "insulin-based diabetes care",
    "Vaccine": "preventive immunization support",
    "Iv Fludes": "fluid and hydration support",
    "Normal Inj": "general supervised injectable treatment support",
    "Emergency Inj": "urgent care and emergency-use support",
    "Fungal Infection": "topical fungal-care support",
    "Pain Killer Tube": "topical pain-relief support",
    "Antibiotic Tube": "topical antibacterial support",
    "Skin & Derma": "skin-care and dermal support",
    "Gloves & Mask": "basic sterile barrier support",
    "Syringe & Needles": "sterile injection accessory support",
    "Suture": "procedure and wound-closure support",
    "Ortho All Belts": "orthopedic support use",
    "Surgical Blades": "sterile cutting instrument support",
    "Stitchless": "non-suture wound support",
    "Surgical": "general surgical-use support",
    "BP Monitor": "blood pressure monitoring",
    "Devices": "home health monitoring and support",
    "Face Mask": "barrier protection use",
    "Bandages & Tapes": "wound covering and support",
    "Cannula": "intravenous access support",
    "Cotton & Gauze": "cleaning and dressing support",
    "Gloves": "protective handling use",
    "IV Set": "intravenous administration support",
    "Protection": "protective healthcare use",
    "First Aid": "first-aid support",
    "First Aid Kit": "basic emergency readiness",
}


COMPOSITION_OVERRIDES = {
    "paracetamol 650mg tablet": "Paracetamol 650 mg",
    "brufen 400 tablet": "Ibuprofen 400 mg",
    "combiflam tablet": "Ibuprofen + Paracetamol",
    "becosules z capsule with vitamin b complex, vitamin c & zinc": "Vitamin B complex + Vitamin C + Zinc",
    "becosules capsule": "Vitamin B complex supplement",
    "huminsulin 30/70 injection": "Human insulin biphasic suspension",
    "lantus injection": "Insulin glargine",
    "soframycin skin cream": "Framycetin sulfate",
    "candid antifungal cream": "Clotrimazole",
    "ciplox eye drops": "Ciprofloxacin eye formulation",
    "refresh tears eye drops": "Lubricating eye solution",
    "bcg vaccine injection": "BCG vaccine",
    "vaxirab n 2.5iu injection": "Rabies vaccine",
    "zincovit tablet": "Multivitamins + Zinc",
    "amlodipine tablet": "Amlodipine",
    "telmisartan tablet": "Telmisartan",
    "metformin tablet": "Metformin",
    "glimepiride tablet": "Glimepiride",
    "cetirizine tablet": "Cetirizine",
    "crocin advance tablet": "Paracetamol formulation",
    "amoxicillin capsule": "Amoxicillin",
    "sinarest tablet": "Cold relief combination",
    "vitamin d3 oral drops": "Vitamin D3",
    "cetrizine syrup": "Cetirizine syrup formulation",
    "adrenaline injection": "Adrenaline",
    "insulin injection": "Insulin formulation",
    "oxymetazoline nasal drops": "Oxymetazoline",
    "otek ear drops": "Ear-care drop formulation",
    "ceftriaxone injection": "Ceftriaxone",
    "mupirocin antibiotic ointment": "Mupirocin",
    "pain relief gel": "Topical pain-relief formulation",
    "multivitamin oral drops": "Multivitamin drops",
    "multivitamin tonic syrup": "Multivitamin tonic formulation",
    "livcare liver syrup": "Liver-supportive syrup formulation",
    "diclofenac injection": "Diclofenac",
    "neurobion forte injection": "Vitamin B complex injectable formulation",
    "azithral 500 tablet": "Azithromycin 500 mg",
    "losartan 50 tablet": "Losartan 50 mg",
    "vitamin b12 supplement tablet": "Vitamin B12 supplement",
    "aceclofenac tablet": "Aceclofenac",
    "glycomet gp tablet": "Antidiabetic combination",
    "omega 3 softgel capsule": "Omega 3 fatty acids",
}


PACK_SIZE_OVERRIDES = {
    "blood pressure monitor": "1 monitor kit",
    "digital thermometer": "1 thermometer",
    "glucometer machine": "1 monitor kit",
    "iv cannula": "1 sterile piece",
    "iv infusion set": "1 sterile set",
    "first aid kit": "1 kit",
    "disposable surgical mask": "1 pack of masks",
    "surgical face mask pro": "1 pack of masks",
    "elastic medical bandage": "1 roll",
    "sterile surgical blade": "1 sterile piece",
    "medical oxygen cylinder": "1 unit",
    "sterile cotton roll": "1 roll",
    "latex examination gloves": "1 box",
    "steri strip skin closure": "1 sterile pack",
    "surgical blade no.10": "1 sterile piece",
    "pulse oximeter": "1 device",
    "surgical forceps": "1 sterile piece",
    "ppe kit": "1 kit",
    "antiseptic liquid": "1 bottle",
    "sterile syringe 5ml": "1 sterile pack",
    "orthopedic knee support belt": "1 belt",
    "surgical blade pack": "1 sterile pack",
    "adhesive skin closure strip": "1 sterile pack",
}


NEW_PRODUCTS = [
    {
        "pro_code": "TAB-CLD-101",
        "pro_name": "Montelukast Cold Tablet",
        "category": "Tablets",
        "subcategory": "Cold",
        "price": Decimal("118.00"),
        "unit": "1 strip",
        "stock_quantity": 60,
    },
    {
        "pro_code": "TAB-PAIN-102",
        "pro_name": "Aceclofenac Tablet",
        "category": "Tablets",
        "subcategory": "Pain Relief",
        "price": Decimal("92.00"),
        "unit": "1 strip",
        "stock_quantity": 58,
    },
    {
        "pro_code": "TAB-DIA-103",
        "pro_name": "Glycomet GP Tablet",
        "category": "Tablets",
        "subcategory": "Diabetes",
        "price": Decimal("156.00"),
        "unit": "1 strip",
        "stock_quantity": 44,
        "is_prescription_required": True,
    },
    {
        "pro_code": "CAP-GEN-104",
        "pro_name": "Omega 3 Softgel Capsule",
        "category": "Capsules",
        "subcategory": "General",
        "price": Decimal("249.00"),
        "unit": "1 strip",
        "stock_quantity": 52,
    },
    {
        "pro_code": "MED-AB-105",
        "pro_name": "Azithral 500 Tablet",
        "category": "Medicines",
        "subcategory": "Antibiotics",
        "price": Decimal("109.00"),
        "unit": "1 strip",
        "stock_quantity": 48,
        "is_prescription_required": True,
        "pro_image": "images/Azithral 500 Tablet.png",
    },
    {
        "pro_code": "MED-HBP-106",
        "pro_name": "Losartan 50 Tablet",
        "category": "Medicines",
        "subcategory": "Heart & BP",
        "price": Decimal("86.00"),
        "unit": "1 strip",
        "stock_quantity": 54,
        "is_prescription_required": True,
    },
    {
        "pro_code": "MED-VIT-107",
        "pro_name": "Vitamin B12 Supplement Tablet",
        "category": "Medicines",
        "subcategory": "Vitamins",
        "price": Decimal("145.00"),
        "unit": "1 strip",
        "stock_quantity": 67,
    },
    {
        "pro_code": "INJ-PAIN-108",
        "pro_name": "Diclofenac Injection",
        "category": "Injections",
        "subcategory": "Pain Killer Inj",
        "price": Decimal("68.00"),
        "unit": "1 ampoule",
        "stock_quantity": 40,
        "is_prescription_required": True,
    },
    {
        "pro_code": "INJ-VIT-109",
        "pro_name": "Neurobion Forte Injection",
        "category": "Injections",
        "subcategory": "Vitamins Inj",
        "price": Decimal("94.00"),
        "unit": "1 ampoule",
        "stock_quantity": 36,
        "is_prescription_required": True,
    },
    {
        "pro_code": "DRP-VIT-110",
        "pro_name": "Multivitamin Oral Drops",
        "category": "Drops",
        "subcategory": "Vitamins Drop",
        "price": Decimal("92.00"),
        "unit": "1 bottle",
        "stock_quantity": 42,
        "pro_image": "images/Vitamin_D3_Oral_Drops.jpg",
    },
    {
        "pro_code": "SYP-LIV-111",
        "pro_name": "Livcare Liver Syrup",
        "category": "Syrups",
        "subcategory": "Liver Tonic",
        "price": Decimal("144.00"),
        "unit": "1 bottle",
        "stock_quantity": 39,
    },
    {
        "pro_code": "SYP-MV-112",
        "pro_name": "Multivitamin Tonic Syrup",
        "category": "Syrups",
        "subcategory": "Multivitamins",
        "price": Decimal("128.00"),
        "unit": "1 bottle",
        "stock_quantity": 47,
    },
    {
        "pro_code": "CRM-AB-113",
        "pro_name": "Mupirocin Antibiotic Ointment",
        "category": "Creame & Ointments",
        "subcategory": "Antibiotic Tube",
        "price": Decimal("118.00"),
        "unit": "1 tube",
        "stock_quantity": 41,
        "is_prescription_required": True,
    },
    {
        "pro_code": "CRM-PAIN-114",
        "pro_name": "Pain Relief Gel",
        "category": "Creame & Ointments",
        "subcategory": "Pain Killer Tube",
        "price": Decimal("135.00"),
        "unit": "1 tube",
        "stock_quantity": 46,
    },
    {
        "pro_code": "SUR-MSK-115",
        "pro_name": "Surgical Face Mask Pro",
        "category": "Surgical Items",
        "subcategory": "Gloves & Mask",
        "price": Decimal("90.00"),
        "unit": "1 box",
        "stock_quantity": 75,
        "pro_image": "images/Surgical_Face_Mask.jpg",
    },
    {
        "pro_code": "SUR-SYR-116",
        "pro_name": "Sterile Syringe 5ml",
        "category": "Surgical Items",
        "subcategory": "Syringe & Needles",
        "price": Decimal("22.00"),
        "unit": "1 pack",
        "stock_quantity": 88,
    },
    {
        "pro_code": "SUR-ORT-117",
        "pro_name": "Orthopedic Knee Support Belt",
        "category": "Surgical Items",
        "subcategory": "Ortho All Belts",
        "price": Decimal("399.00"),
        "unit": "1 piece",
        "stock_quantity": 18,
    },
    {
        "pro_code": "SUR-BLD-118",
        "pro_name": "Surgical Blade Pack",
        "category": "Surgical Items",
        "subcategory": "Surgical Blades",
        "price": Decimal("48.00"),
        "unit": "1 pack",
        "stock_quantity": 63,
    },
    {
        "pro_code": "SUR-STL-119",
        "pro_name": "Adhesive Skin Closure Strip",
        "category": "Surgical Items",
        "subcategory": "Stitchless",
        "price": Decimal("82.00"),
        "unit": "1 pack",
        "stock_quantity": 33,
    },
]


def _normalize(value):
    return (value or "").strip().lower()


def _join_lines(lines):
    cleaned = []
    seen = set()
    for line in lines:
        if not line:
            continue
        text = str(line).strip()
        if not text or text in seen:
            continue
        cleaned.append(text)
        seen.add(text)
    return "\n".join(cleaned)


def _detect_form(product_name, category_name):
    name = _normalize(product_name)
    if "tablet" in name:
        return "tablet"
    if "capsule" in name or "softgel" in name:
        return "capsule"
    if "syrup" in name:
        return "syrup"
    if "drop" in name:
        return "drops"
    if "inject" in name or category_name == "Injections":
        return "injection"
    if any(token in name for token in ("cream", "ointment", "gel")) or category_name == "Creame & Ointments":
        return "topical"
    return "device"


def _infer_brand_name(product_name):
    tokens = [token for token in product_name.replace(",", " ").split() if token]
    if not tokens:
        return ""
    generic_starters = {"blood", "digital", "medical", "first", "sterile", "disposable", "latex", "normal", "human"}
    if _normalize(tokens[0]) in generic_starters:
        return ""
    if len(tokens) >= 2 and _normalize(tokens[1]) in {"b12", "d3", "3", "500", "650mg", "5ml"}:
        return " ".join(tokens[:2])
    return tokens[0]


def _default_pack_size(product_name, category_name):
    override = PACK_SIZE_OVERRIDES.get(_normalize(product_name))
    if override:
        return override
    form = _detect_form(product_name, category_name)
    return FORM_PROFILES[form]["pack_size"]


def _category_hint(category_name, subcategory_name):
    return SUBCATEGORY_USE_HINTS.get(subcategory_name) or CATEGORY_USE_HINTS.get(category_name) or "general healthcare support"


def _build_content(product_name, category_name, subcategory_name, pack_size, is_prescription_required):
    form = _detect_form(product_name, category_name)
    form_profile = FORM_PROFILES[form]
    use_hint = _category_hint(category_name, subcategory_name)
    highlights = [
        form_profile["highlight"],
        f"Listed under {category_name} / {subcategory_name} for quicker comparison and discovery.",
        f"Pack size: {pack_size}.",
        "Prescription status is clearly marked on the product page." if is_prescription_required else "Suitable for OTC catalog display when the label allows.",
    ]
    uses = [
        f"Used for {use_hint} as advised by a qualified healthcare professional or product label.",
        "Check the product label and match the selection to the intended use before purchase.",
        "Review the pack information carefully if you are buying for regular or repeated use.",
    ]
    benefits = [
        f"Helps shoppers quickly compare options in the {subcategory_name} segment.",
        f"Presented in a {pack_size.lower()} format for simple pharmacy browsing.",
        "Detailed guidance, safety, and storage sections are available on the product page.",
    ]
    safety = list(form_profile["safety"])
    if is_prescription_required:
        safety.insert(0, "Use only against a valid prescription or a doctor's direct advice.")
    return {
        "brand_name": _infer_brand_name(product_name),
        "manufacturer_name": "",
        "salt_composition": COMPOSITION_OVERRIDES.get(_normalize(product_name), ""),
        "pack_size": pack_size,
        "country_of_origin": "Check product label",
        "product_highlights": _join_lines(highlights),
        "uses": _join_lines(uses),
        "key_benefits": _join_lines(benefits),
        "how_to_use": _join_lines(form_profile["usage"]),
        "safety_advice": _join_lines(safety),
        "side_effects": _join_lines(form_profile["side_effects"]),
        "storage_info": _join_lines(form_profile["storage"]),
    }


def _get_category(categories, category_name):
    return categories.get(_normalize(category_name))


def _get_subcategory(subcategories, category_id, subcategory_name):
    return subcategories.get((category_id, _normalize(subcategory_name)))


def _fill_product_fields(product, values):
    update_fields = []
    for field_name, field_value in values.items():
        if getattr(product, field_name, ""):
            continue
        if not field_value:
            continue
        setattr(product, field_name, field_value)
        update_fields.append(field_name)
    if update_fields:
        product.save(update_fields=update_fields)


def seed_catalog_details(apps, schema_editor):
    Category = apps.get_model("anantaapp", "Category")
    SubCategory = apps.get_model("anantaapp", "SubCategory")
    Product = apps.get_model("anantaapp", "Product")

    categories = {_normalize(item.cat_name): item for item in Category.objects.all()}
    subcategories = {
        (item.cat_id_id, _normalize(item.subcat_name)): item
        for item in SubCategory.objects.all()
    }

    for product in Product.objects.select_related("cat_id", "subcat_id"):
        category = product.cat_id
        if not category and product.subcat_id_id:
            category = categories.get(_normalize(product.subcat_id.cat_id.cat_name))
        if not category or not product.subcat_id_id:
            continue
        category_name = category.cat_name
        subcategory_name = product.subcat_id.subcat_name
        pack_size = product.pack_size or _default_pack_size(product.pro_name, category_name)
        content = _build_content(
            product.pro_name,
            category_name,
            subcategory_name,
            pack_size,
            bool(product.is_prescription_required),
        )
        _fill_product_fields(product, content)

    manufacture_date = date(2026, 3, 1)
    expiry_date = manufacture_date + timedelta(days=730)

    for entry in NEW_PRODUCTS:
        category = _get_category(categories, entry["category"])
        if not category:
            continue
        subcategory = _get_subcategory(subcategories, category.id, entry["subcategory"])
        if not subcategory:
            continue
        pack_size = entry.get("pack_size") or _default_pack_size(entry["pro_name"], category.cat_name)
        product_defaults = {
            "cat_id": category,
            "subcat_id": subcategory,
            "pro_name": entry["pro_name"],
            "pro_desc": entry.get("pro_desc") or f"{entry['pro_name']} from the {category.cat_name} / {subcategory.subcat_name} section.",
            "pro_price": entry["price"],
            "pro_unit": entry["unit"],
            "pro_image": entry.get("pro_image", ""),
            "stock_quantity": entry.get("stock_quantity", 50),
            "low_stock_threshold": entry.get("low_stock_threshold", 10),
            "is_out_of_stock": False,
            "is_prescription_required": entry.get("is_prescription_required", False),
            "is_active": True,
            "manufacture_date": manufacture_date,
            "expiry_date": expiry_date,
        }
        product, created = Product.objects.get_or_create(
            pro_code=entry["pro_code"],
            defaults=product_defaults,
        )
        if not created:
            base_updates = {}
            for field_name, field_value in product_defaults.items():
                current_value = getattr(product, field_name, "")
                if current_value in ("", None):
                    base_updates[field_name] = field_value
            if base_updates:
                for field_name, field_value in base_updates.items():
                    setattr(product, field_name, field_value)
                product.save(update_fields=list(base_updates.keys()))

        content = _build_content(
            entry["pro_name"],
            category.cat_name,
            subcategory.subcat_name,
            pack_size,
            bool(entry.get("is_prescription_required", False)),
        )
        _fill_product_fields(product, content)


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0041_product_brand_name_product_country_of_origin_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_catalog_details, migrations.RunPython.noop),
    ]
