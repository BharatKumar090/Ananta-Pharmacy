from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0023_order_status_workflow_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="picked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="out_for_delivery_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="delivered_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_photo",
            field=models.ImageField(blank=True, null=True, upload_to="delivery_proofs/"),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_otp",
            field=models.CharField(blank=True, max_length=6),
        ),
        migrations.AddField(
            model_name="order",
            name="otp_verified",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_attempts",
            field=models.PositiveIntegerField(default=0),
        ),
    ]
