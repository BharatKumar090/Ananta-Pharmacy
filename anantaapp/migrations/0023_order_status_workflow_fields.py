from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def seed_order_status_metadata(apps, schema_editor):
    OrderStatus = apps.get_model("anantaapp", "Order_Status")

    defaults = [
        ("Pending", "PENDING", 1, False, "Order received and awaiting processing."),
        ("Waiting for Prescription", "RX_WAIT", 2, False, "Prescription required before fulfillment."),
        ("Confirmed", "CONFIRMED", 3, False, "Order confirmed and validated."),
        ("Processing", "PROCESSING", 4, False, "Items are being prepared."),
        ("Shipped", "SHIPPED", 5, False, "Order handed over to courier."),
        ("Out for Delivery", "OUT_DELIVERY", 6, False, "Delivery partner is on the way."),
        ("Delivered", "DELIVERED", 7, True, "Order delivered successfully."),
        ("Cancelled", "CANCELLED", 8, True, "Order was cancelled."),
        ("Returned", "RETURNED", 9, True, "Order was returned."),
        ("Completed", "COMPLETED", 10, True, "Order cycle completed."),
    ]
    by_name = {name: (code, seq, is_final, desc) for name, code, seq, is_final, desc in defaults}

    existing = OrderStatus.objects.all().order_by("id")
    for row in existing:
        code, seq, is_final, desc = by_name.get(
            row.status_name,
            (f"STATUS_{row.id}", row.id or 1, False, row.status_desc or ""),
        )
        updates = {}
        if not getattr(row, "status_code", None):
            updates["status_code"] = code
        if getattr(row, "sequence", None) in (None, 0):
            updates["sequence"] = seq
        updates["is_final"] = is_final
        updates["is_active"] = True
        if not getattr(row, "status_desc", None):
            updates["status_desc"] = desc
        if updates:
            for key, value in updates.items():
                setattr(row, key, value)
            row.save(update_fields=list(updates.keys()))

    # Ensure required statuses exist
    for name, code, seq, is_final, desc in defaults:
        obj, created = OrderStatus.objects.get_or_create(
            status_name=name,
            defaults={
                "status_code": code,
                "status_desc": desc,
                "sequence": seq,
                "is_active": True,
                "is_final": is_final,
                "created_at": django.utils.timezone.now(),
            },
        )
        if not created:
            changed = []
            if not obj.status_code:
                obj.status_code = code
                changed.append("status_code")
            if obj.sequence != seq:
                obj.sequence = seq
                changed.append("sequence")
            if obj.is_active is not True:
                obj.is_active = True
                changed.append("is_active")
            if obj.is_final != is_final:
                obj.is_final = is_final
                changed.append("is_final")
            if not obj.status_desc:
                obj.status_desc = desc
                changed.append("status_desc")
            if changed:
                obj.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0022_remove_category_home_icon_remove_category_menu_icon"),
    ]

    operations = [
        migrations.AddField(
            model_name="order_status",
            name="status_code",
            field=models.CharField(blank=True, max_length=30, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="order_status",
            name="sequence",
            field=models.IntegerField(default=1),
        ),
        migrations.AddField(
            model_name="order_status",
            name="is_active",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="order_status",
            name="created_at",
            field=models.DateTimeField(default=django.utils.timezone.now, editable=False),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="order_status",
            name="icon",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name="order_status",
            name="color",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="order_status",
            name="is_final",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="order_status",
            name="status_desc",
            field=models.TextField(blank=True),
        ),
        migrations.AlterField(
            model_name="order",
            name="status_id",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="anantaapp.order_status"),
        ),
        migrations.RunPython(seed_order_status_metadata, migrations.RunPython.noop),
    ]
