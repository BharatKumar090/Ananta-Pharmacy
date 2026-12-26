from django.db import migrations, models
from django.utils import timezone


def normalize_payment_values(apps, schema_editor):
    Order = apps.get_model('anantaapp', 'Order')
    for order in Order.objects.all().only('id', 'payment_method', 'payment_status'):
        method = (order.payment_method or '').strip().upper()
        if method in {'ONLINE', 'ONLINE PAYMENT', 'CARD', 'UPI', 'RAZORPAY'}:
            order.payment_method = 'ONLINE'
        else:
            order.payment_method = 'COD'

        status = (order.payment_status or '').strip().upper()
        if status in {'PAID', 'VERIFIED'}:
            order.payment_status = 'VERIFIED'
        elif status in {'FAILED', 'REFUND FAILED'}:
            order.payment_status = 'FAILED'
        else:
            order.payment_status = 'PENDING'
        order.save(update_fields=['payment_method', 'payment_status'])


class Migration(migrations.Migration):

    dependencies = [
        ('anantaapp', '0026_remove_prescription_customer_name_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='created_at',
            field=models.DateTimeField(default=timezone.now, auto_now_add=True),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='order',
            name='payment_screenshot',
            field=models.ImageField(blank=True, null=True, upload_to='payment_screenshots/'),
        ),
        migrations.AlterField(
            model_name='order',
            name='payment_method',
            field=models.CharField(choices=[('COD', 'COD'), ('ONLINE', 'ONLINE')], default='COD', max_length=20),
        ),
        migrations.AlterField(
            model_name='order',
            name='payment_status',
            field=models.CharField(choices=[('PENDING', 'PENDING'), ('VERIFIED', 'VERIFIED'), ('FAILED', 'FAILED')], default='PENDING', max_length=20),
        ),
        migrations.RunPython(normalize_payment_values, migrations.RunPython.noop),
    ]
