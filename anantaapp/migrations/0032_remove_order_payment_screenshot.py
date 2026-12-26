from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('anantaapp', '0031_offers_cat_id_offers_subcat_id'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='order',
            name='payment_screenshot',
        ),
    ]
