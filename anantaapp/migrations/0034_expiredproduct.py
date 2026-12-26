from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0033_product_manufacture_expiry_dates"),
    ]

    operations = [
        migrations.CreateModel(
            name="ExpiredProduct",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("product_name", models.CharField(max_length=150)),
                ("product_code", models.CharField(max_length=30)),
                ("category", models.CharField(blank=True, max_length=120)),
                ("price", models.DecimalField(decimal_places=2, max_digits=8)),
                ("stock", models.PositiveIntegerField(default=0)),
                ("manufacture_date", models.DateField(blank=True, null=True)),
                ("expiry_date", models.DateField(blank=True, null=True)),
                ("expired_on", models.DateTimeField(auto_now_add=True)),
                ("original_product_id", models.PositiveIntegerField()),
            ],
            options={
                "verbose_name": "Expired Product",
                "verbose_name_plural": "Expired Products",
                "ordering": ("-expired_on",),
            },
        ),
    ]
