from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _set_sqlite_pragmas(sender, connection, **kwargs):
    if connection.vendor != "sqlite":
        return
    try:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=OFF;")
        cursor.execute("PRAGMA synchronous=OFF;")
        cursor.execute("PRAGMA temp_store=MEMORY;")
    except Exception:
        # Keep app boot resilient even if pragma cannot be applied.
        pass


class AnantaappConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'anantaapp'

    def ready(self):
        connection_created.connect(_set_sqlite_pragmas, weak=False)
        # Register model signal handlers for additive features.
        from . import signals  # noqa: F401
