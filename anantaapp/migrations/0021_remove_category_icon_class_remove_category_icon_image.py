from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0020_category_menu_icon_category_home_icon"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="category",
            name="icon_class",
        ),
        migrations.RemoveField(
            model_name="category",
            name="icon_image",
        ),
    ]

