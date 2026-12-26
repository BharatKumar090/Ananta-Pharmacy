from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def populate_product_dates(apps, schema_editor):
    Product = apps.get_model("anantaapp", "Product")
    today = timezone.localdate()

    for product in Product.objects.all():
        changed = False
        manufacture_date = product.manufacture_date
        expiry_date = product.expiry_date

        if manufacture_date is None:
            manufacture_date = today
            product.manufacture_date = manufacture_date
            changed = True

        if expiry_date is None and manufacture_date is not None:
            product.expiry_date = manufacture_date + timedelta(days=730)
            changed = True

        if changed:
            product.save(update_fields=["manufacture_date", "expiry_date"])


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0032_alter_offers_pro_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="manufacture_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="expiry_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.RunPython(populate_product_dates, migrations.RunPython.noop),
    ]
