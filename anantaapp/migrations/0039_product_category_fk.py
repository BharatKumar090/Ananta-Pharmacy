from django.db import migrations, models
import django.db.models.deletion


def backfill_product_category(apps, schema_editor):
    Product = apps.get_model('anantaapp', 'Product')
    for product in Product.objects.select_related('subcat_id__cat_id').filter(cat_id__isnull=True):
        subcat = getattr(product, 'subcat_id', None)
        cat = getattr(subcat, 'cat_id', None) if subcat else None
        if cat:
            product.cat_id = cat
            product.save(update_fields=['cat_id'])


class Migration(migrations.Migration):

    dependencies = [
        ('anantaapp', '0038_restore_cart_models'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='cat_id',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='products',
                to='anantaapp.category',
            ),
        ),
        migrations.RunPython(backfill_product_category, migrations.RunPython.noop),
    ]
