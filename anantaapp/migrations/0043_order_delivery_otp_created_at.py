from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0042_seed_catalog_product_details"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="delivery_otp_created_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
