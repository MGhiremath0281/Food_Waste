from django.core.management.base import BaseCommand

from donation.services import expire_stale


class Command(BaseCommand):
    help = "Mark lapsed donations as EXPIRED (they are also hidden at query time)."

    def handle(self, *args, **options):
        count = expire_stale()
        self.stdout.write(f"Expired {count} donation(s).")
