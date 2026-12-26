from django.test import TestCase
from decimal import Decimal

from django.test import TestCase

from anantaapp.models import Category, Product, SubCategory
from anantaapp.views import _related_products_for


class ProductCatalogTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(cat_name="Medicines", is_active=True)
        self.subcategory = SubCategory.objects.create(
            cat_id=self.category,
            subcat_name="General",
            is_active=True,
        )
        self.alt_subcategory = SubCategory.objects.create(
            cat_id=self.category,
            subcat_name="Vitamins",
            is_active=True,
        )
        self.other_category = Category.objects.create(cat_name="Drops", is_active=True)
        self.other_subcategory = SubCategory.objects.create(
            cat_id=self.other_category,
            subcat_name="Eye",
            is_active=True,
        )

    def _create_product(self, code, name, subcategory, category=None):
        category = category or subcategory.cat_id
        return Product.objects.create(
            cat_id=category,
            subcat_id=subcategory,
            pro_code=code,
            pro_name=name,
            pro_desc="Sample description",
            pro_price=Decimal("99.00"),
            pro_unit="1 strip",
            stock_quantity=20,
            is_active=True,
        )

    def test_product_detail_helper_properties(self):
        product = self._create_product("MED-001", "Sample Tablet", self.subcategory)
        product.product_highlights = "Fast lookup\nEasy pack"
        product.uses = "Routine support\nDaily use"
        product.key_benefits = "Benefit one\nBenefit two"
        product.how_to_use = "Step one\nStep two"
        product.safety_advice = "Advice one\nAdvice two"
        product.side_effects = "Effect one\nEffect two"
        product.storage_info = "Store cool\nKeep dry"
        product.save()

        self.assertEqual(product.display_pack_size, "1 strip")
        self.assertEqual(product.highlights_list, ["Fast lookup", "Easy pack"])
        self.assertEqual(product.uses_list, ["Routine support", "Daily use"])
        self.assertEqual(product.benefits_list, ["Benefit one", "Benefit two"])
        self.assertEqual(product.usage_steps, ["Step one", "Step two"])
        self.assertEqual(product.safety_points, ["Advice one", "Advice two"])
        self.assertEqual(product.side_effect_points, ["Effect one", "Effect two"])
        self.assertEqual(product.storage_points, ["Store cool", "Keep dry"])

    def test_related_products_prioritize_same_subcategory_then_same_category(self):
        target = self._create_product("MED-010", "Target Tablet", self.subcategory)
        same_sub = self._create_product("MED-011", "Same Sub Tablet", self.subcategory)
        same_cat = self._create_product("MED-012", "Same Category Tablet", self.alt_subcategory)
        other_cat = self._create_product(
            "DRP-013",
            "Other Category Drops",
            self.other_subcategory,
            category=self.other_category,
        )

        related = _related_products_for(target, limit=3)

        self.assertEqual(related[0].id, same_sub.id)
        self.assertEqual(related[1].id, same_cat.id)
        self.assertEqual(related[2].id, other_cat.id)
