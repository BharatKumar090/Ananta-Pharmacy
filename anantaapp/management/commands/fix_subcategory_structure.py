from django.core.management.base import BaseCommand

from anantaapp.management.commands.fix_category_structure import Command as FixCategoryStructureCommand


class Command(BaseCommand):
    help = "Analyze and safely fix Category/SubCategory/Product relationships (alias of fix_category_structure)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", default=False, help="Apply changes.")
        parser.add_argument("--limit", type=int, default=None, help="Limit number of products processed.")
        parser.add_argument(
            "--delete-unused",
            action="store_true",
            default=False,
            help="Delete unused subcategories (only those with zero products).",
        )

    def handle(self, *args, **options):
        return FixCategoryStructureCommand().handle(*args, **options)
