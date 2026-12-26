from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0017_order_delivery_fee_order_delivery_status_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="icon_class",
            field=models.CharField(blank=True, default="fas fa-pills", max_length=60),
        ),
    ]

