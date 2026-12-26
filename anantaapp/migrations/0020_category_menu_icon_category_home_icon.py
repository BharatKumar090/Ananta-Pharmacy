from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0019_category_icon_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="home_icon",
            field=models.ImageField(blank=True, null=True, upload_to="category_icons/home/"),
        ),
        migrations.AddField(
            model_name="category",
            name="menu_icon",
            field=models.ImageField(blank=True, null=True, upload_to="category_icons/menu/"),
        ),
    ]

