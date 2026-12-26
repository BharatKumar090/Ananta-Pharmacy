from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0018_category_icon_class"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="icon_image",
            field=models.ImageField(blank=True, null=True, upload_to="category_icons/"),
        ),
    ]

