from django.db import migrations, models
import django.db.models.deletion


def normalize_payment_status(apps, schema_editor):
    Payment = apps.get_model('anantaapp', 'Payment')
    for payment in Payment.objects.all():
        status = (payment.payment_status or '').strip().upper()
        if status in {'PAID', 'SUCCESS', 'COMPLETED'}:
            status = 'VERIFIED'
        elif status in {'FAILED', 'ERROR'}:
            status = 'FAILED'
        elif status not in {'PENDING', 'VERIFIED', 'FAILED'}:
            status = 'PENDING'
        if payment.payment_status != status:
            payment.payment_status = status
            payment.save(update_fields=['payment_status'])


def dedupe_payments(apps, schema_editor):
    Payment = apps.get_model('anantaapp', 'Payment')
    seen_orders = set()
    for payment in Payment.objects.order_by('-pay_date', '-id'):
        order_id = payment.order_id_id
        if order_id in seen_orders:
            payment.delete()
        else:
            seen_orders.add(order_id)


class Migration(migrations.Migration):

    dependencies = [
        ('anantaapp', '0032_remove_order_payment_screenshot'),
    ]

    operations = [
        migrations.RunPython(dedupe_payments, migrations.RunPython.noop),
        migrations.RenameField(
            model_name='payment',
            old_name='pay_date',
            new_name='created_at',
        ),
        migrations.RenameField(
            model_name='payment',
            old_name='order_id',
            new_name='order',
        ),
        migrations.AlterField(
            model_name='payment',
            name='order',
            field=models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to='anantaapp.order'),
        ),
        migrations.AlterField(
            model_name='payment',
            name='payment_status',
            field=models.CharField(choices=[('PENDING', 'Pending'), ('VERIFIED', 'Verified'), ('FAILED', 'Failed')], default='PENDING', max_length=20),
        ),
        migrations.AddField(
            model_name='payment',
            name='razorpay_order_id',
            field=models.CharField(blank=True, max_length=200, null=True),
        ),
        migrations.AddField(
            model_name='payment',
            name='razorpay_payment_id',
            field=models.CharField(blank=True, max_length=200, null=True),
        ),
        migrations.AddField(
            model_name='payment',
            name='razorpay_signature',
            field=models.CharField(blank=True, max_length=500, null=True),
        ),
        migrations.AlterField(
            model_name='payment',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True),
        ),
        migrations.RemoveField(
            model_name='payment',
            name='total_payment',
        ),
        migrations.RemoveField(
            model_name='payment',
            name='payment_screenshot',
        ),
        migrations.RunPython(normalize_payment_status, migrations.RunPython.noop),
    ]
