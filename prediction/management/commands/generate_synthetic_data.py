from django.core.management.base import BaseCommand, CommandError

from accounts.models import ProviderProfile
from prediction.ml import synthetic


class Command(BaseCommand):
    help = "Generate 12 months of SYNTHETIC consumption/waste data for a provider (for demos)."

    def add_arguments(self, parser):
        parser.add_argument("--provider", default="provider_demo", help="provider username")
        parser.add_argument("--days", type=int, default=365)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--reset", action="store_true", help="delete existing synthetic rows first")

    def handle(self, *args, **opts):
        try:
            provider = ProviderProfile.objects.get(user__username=opts["provider"])
        except ProviderProfile.DoesNotExist:
            raise CommandError(f"No provider with username '{opts['provider']}'.")
        n = synthetic.generate(provider, days=opts["days"], seed=opts["seed"], reset=opts["reset"])
        self.stdout.write(self.style.SUCCESS(
            f"Created {n} SYNTHETIC consumption rows for {provider.org_name}. Now run: manage.py train_model"
        ))
