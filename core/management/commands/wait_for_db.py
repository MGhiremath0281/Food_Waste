import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.utils import OperationalError


class Command(BaseCommand):
    help = "Block until the default database accepts connections."

    def add_arguments(self, parser):
        parser.add_argument("--timeout", type=int, default=120)

    def handle(self, *args, **options):
        deadline = time.time() + options["timeout"]
        while True:
            try:
                connections["default"].ensure_connection()
                self.stdout.write(self.style.SUCCESS("Database is ready."))
                return
            except OperationalError as exc:
                if time.time() > deadline:
                    raise CommandError(f"Database not reachable: {exc}")
                self.stdout.write("Database unavailable, retrying in 2s...")
                time.sleep(2)
