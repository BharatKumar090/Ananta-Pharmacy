import csv
import json
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from anantaapp.models import Product


class Command(BaseCommand):
    help = "Export all products with category/subcategory data to JSON or CSV."

    def add_arguments(self, parser):
        parser.add_argument("--format", choices=["json", "csv"], default="json")
        parser.add_argument("--out", type=str, default=None, help="Output file path.")

    def handle(self, *args, **options):
        fmt = options["format"]
        out_path = options["out"]

        timestamp = timezone.localtime().strftime("%Y%m%d_%H%M%S")
        default_name = f"products_export_{timestamp}.{fmt}"
        output = Path(out_path) if out_path else Path(default_name)

        products = Product.objects.select_related('cat_id', 'subcat_id', 'subcat_id__cat_id').order_by('id')

        rows = []
        for product in products:
            category = product.cat_id or (product.subcat_id.cat_id if product.subcat_id else None)
            rows.append({
                "id": product.id,
                "code": product.pro_code,
                "name": product.pro_name,
                "price": str(product.pro_price),
                "unit": product.pro_unit,
                "category_id": category.id if category else None,
                "category_name": category.cat_name if category else None,
                "subcategory_id": product.subcat_id_id,
                "subcategory_name": product.subcat_id.subcat_name if product.subcat_id else None,
                "is_active": product.is_active,
                "stock_quantity": product.stock_quantity,
            })

        if fmt == "json":
            output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        else:
            with output.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=rows[0].keys() if rows else [])
                writer.writeheader()
                writer.writerows(rows)

        self.stdout.write(f"Exported {len(rows)} products to {output}")
