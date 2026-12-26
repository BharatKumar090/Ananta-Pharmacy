from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def link_delivery_person_with_auth_user(apps, schema_editor):
    DeliveryPerson = apps.get_model('anantaapp', 'Delivery_Person')
    app_label, model_name = settings.AUTH_USER_MODEL.split('.')
    User = apps.get_model(app_label, model_name)

    for dp in DeliveryPerson.objects.all():
        user = User.objects.filter(email__iexact=dp.email).first()
        if user:
            dp.auth_user_id = user.id
            dp.save(update_fields=['auth_user'])


class Migration(migrations.Migration):
    dependencies = [
        ('anantaapp', '0006_order_delivery_fields'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='delivery_person',
            name='auth_user',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='delivery_person', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(link_delivery_person_with_auth_user, migrations.RunPython.noop),
    ]
