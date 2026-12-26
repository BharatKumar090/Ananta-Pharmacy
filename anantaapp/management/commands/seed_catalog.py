from pathlib import Path

from django.apps import apps
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from anantaapp.models import Product


class Command(BaseCommand):
    help = "Load the safe catalog fixture when the product table is empty."

    def handle(self, *args, **options):
        if Product.objects.exists():
            self.stdout.write(self.style.SUCCESS("Catalog already exists; skipping fixture load."))
            return

        fixture_path = Path(apps.get_app_config("anantaapp").path) / "fixtures" / "catalog_seed.json"
        if not fixture_path.exists():
            raise CommandError(f"Catalog fixture not found: {fixture_path}")

        raw = fixture_path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # The original Windows-exported fixture contains Windows-1252
            # punctuation (for example byte 0x92 for a right single quote).
            # Decode it explicitly so Render's Linux build does not fail.
            text = raw.decode("cp1252")

        try:
            objects = list(serializers.deserialize("json", text))
        except Exception as exc:
            raise CommandError(f"Could not parse catalog fixture: {exc}") from exc

        with transaction.atomic():
            for obj in objects:
                obj.save()

        self.stdout.write(self.style.SUCCESS(f"Catalog fixture loaded ({len(objects)} objects)."))
