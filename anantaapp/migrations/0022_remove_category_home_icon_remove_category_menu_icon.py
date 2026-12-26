from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("anantaapp", "0021_remove_category_icon_class_remove_category_icon_image"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="category",
            name="home_icon",
        ),
        migrations.RemoveField(
            model_name="category",
            name="menu_icon",
        ),
    ]

