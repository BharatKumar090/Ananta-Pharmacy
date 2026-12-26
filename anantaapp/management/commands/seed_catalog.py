from django.core.management import call_command
from django.core.management.base import BaseCommand

from anantaapp.models import Product


class Command(BaseCommand):
    help = "Load the safe catalog fixture when the product table is empty."

    def handle(self, *args, **options):
        if Product.objects.exists():
            self.stdout.write(self.style.SUCCESS("Catalog already exists; skipping fixture load."))
            return

        call_command("loaddata", "catalog_seed", verbosity=0)
        self.stdout.write(self.style.SUCCESS("Catalog fixture loaded."))
