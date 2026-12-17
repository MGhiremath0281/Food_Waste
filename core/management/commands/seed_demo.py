"""Idempotent demo seeding: safe to run on every container start (never duplicates data)."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import NGOProfile, ProviderProfile, User
from donation.models import Donation, DonationRequest
from inventory.models import FoodItem, Ingredient
from prediction.ml import synthetic
from prediction.ml.predictor import artifact_path
from prediction.ml.train import TrainingError, train_model
from prediction.models import ConsumptionRecord, ModelRun, Prediction, PredictionSetting
from prediction.services import backfill_predictions

DEMO_USERS = [
    # username, password, role, extra
    ("admin", "Admin@123", "ADMIN"),
    ("provider_demo", "Provider@123", "PROVIDER"),
    ("ngo_demo", "Ngo@123", "NGO"),
    ("ngo_helpinghands", "Ngo@123", "NGO"),
    ("ngo_pending", "Ngo@123", "NGO"),
]


class Command(BaseCommand):
    help = "Create demo logins, SYNTHETIC history, a trained model and sample donations (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--force-retrain", action="store_true")

    def handle(self, *args, **opts):
        users = self.users()
        provider = self.provider(users["provider_demo"])
        self.ngos(users)
        self.ingredients(provider)
        self.history(provider)
        self.model(opts["force_retrain"])
        self.predictions(provider)
        self.donations(provider, users)
        self.stdout.write(self.style.SUCCESS("Demo seed complete."))

    # ------------------------------------------------------------------ users
    def users(self):
        out = {}
        for username, password, role in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"role": role, "email": f"{username}@example.com", "is_active": True},
            )
            if created:
                user.set_password(password)
                if role == "ADMIN":
                    user.is_staff = user.is_superuser = True
                user.first_name = username.replace("_", " ").title()
                user.save()
                self.stdout.write(f"  created user {username}")
            out[username] = user
        return out

    def provider(self, user):
        profile, _ = ProviderProfile.objects.get_or_create(
            user=user,
            defaults={"org_name": "Sunrise College Canteen", "org_type": "CANTEEN",
                      "address": "Main Campus, Block B, Hubballi, Karnataka 580031"},
        )
        PredictionSetting.for_provider(profile)
        synthetic.ensure_menu(profile)
        return profile

    def ngos(self, users):
        specs = [
            ("ngo_demo", "Annapurna Food Bank", "NGO-2019-0042", "APPROVED"),
            ("ngo_helpinghands", "Helping Hands Trust", "NGO-2020-0117", "APPROVED"),
            ("ngo_pending", "Green Leaf Foundation", "NGO-2024-0311", "PENDING"),
        ]
        for username, name, reg, status in specs:
            obj, created = NGOProfile.objects.get_or_create(
                user=users[username],
                defaults={"org_name": name, "registration_no": reg, "approval_status": status,
                          "address": "12 Service Road, Hubballi, Karnataka"},
            )
            if created and status == "APPROVED":
                obj.approved_by = users["admin"]
                obj.approved_at = timezone.now()
                obj.save()

    # -------------------------------------------------------------- inventory
    def ingredients(self, provider):
        today = timezone.localdate()
        d = lambda n: today + timedelta(days=n)  # noqa: E731
        rows = [
            # name, qty, unit, cost, bought, expires, low threshold
            ("Basmati Rice", "120", "kg", "78", -15, 240, "30"),
            ("Toor Dal", "45", "kg", "135", -20, 180, "15"),
            ("Wheat Flour (Atta)", "60", "kg", "42", -10, 90, "20"),
            ("Cooking Oil", "8", "l", "145", -5, 150, "10"),
            ("Milk", "30", "l", "56", -1, 1, "10"),
            ("Paneer", "9", "kg", "340", -2, 2, "3"),
            ("Tomatoes", "22", "kg", "35", -2, 3, "8"),
            ("Bread", "40", "pcs", "28", 0, 2, "15"),
            ("Curd", "14", "l", "62", -2, 4, "5"),
            ("Spinach", "6", "kg", "40", -4, -1, "2"),
            ("Onions", "5", "kg", "30", -6, 25, "10"),
            ("Green Peas (Frozen)", "18", "kg", "110", -30, 60, "5"),
        ]
        for name, qty, unit, cost, bought, exp, low in rows:
            Ingredient.objects.get_or_create(
                provider=provider, name=name,
                defaults=dict(quantity=Decimal(qty), unit=unit, cost_per_unit=Decimal(cost),
                              purchase_date=d(bought), expiry_date=d(exp), low_stock_threshold=Decimal(low)),
            )

    # ------------------------------------------------------- history + model
    def history(self, provider):
        if ConsumptionRecord.objects.filter(provider=provider, is_synthetic=True).exists():
            return
        n = synthetic.generate(provider, days=365)
        self.stdout.write(f"  generated {n} SYNTHETIC consumption rows (12 months)")

    def model(self, force):
        if force or not artifact_path().exists() or not ModelRun.objects.exists():
            try:
                run = train_model()
                self.stdout.write(
                    f"  trained model: RF MAE {run.rf_mae:.2f} / RMSE {run.rf_rmse:.2f} / R2 {run.rf_r2:.3f}"
                    f" vs 7-day MA MAE {run.base_mae:.2f} / RMSE {run.base_rmse:.2f} / R2 {run.base_r2:.3f}"
                )
            except TrainingError as exc:
                self.stdout.write(self.style.WARNING(f"  model not trained: {exc}"))

    def predictions(self, provider):
        if not Prediction.objects.filter(provider=provider).exists():
            n = backfill_predictions(provider, days=14)
            self.stdout.write(f"  backfilled {n} predictions with actuals")

    # -------------------------------------------------------------- donations
    @transaction.atomic
    def donations(self, provider, users):
        now = timezone.now()
        ngo = users["ngo_demo"].ngo_profile
        other = users["ngo_helpinghands"].ngo_profile
        items = {i.name: i for i in FoodItem.objects.filter(provider=provider)}
        specs = [
            ("Surplus Veg Curry", "Mixed Veg Curry", "12", "kg", 48, "90", 12, "AVAILABLE", None),
            ("Cooked Rice", "Rice", "15", "kg", 60, "55", 30, "AVAILABLE", None),
            ("Dal Tadka", "Dal", "8", "kg", 40, "110", 8, "REQUESTED", ngo),
            ("Chapati Packs", "Chapati", "120", "pcs", 60, "6", 6, "ACCEPTED", other),
            ("Idli Batch", "Idli", "90", "pcs", 30, "8", -1, "COLLECTED", ngo),
            ("Poha (lapsed)", "Poha", "6", "kg", 18, "70", -3, "EXPIRED", None),
        ]
        for title, item, qty, unit, meals, cost, hours, status, claimant in specs:
            donation, created = Donation.objects.get_or_create(
                provider=provider, item_name=title,
                defaults=dict(
                    food_item=items.get(item), quantity=Decimal(qty), unit=unit, estimated_meals=meals,
                    unit_cost=Decimal(cost), pickup_address=provider.address,
                    safe_until=now + timedelta(hours=hours) if hours > 0 else now - timedelta(hours=abs(hours)),
                    status=status, claimed_by=claimant,
                ),
            )
            if created and claimant:
                req_status = {"REQUESTED": "PENDING", "ACCEPTED": "ACCEPTED", "COLLECTED": "ACCEPTED"}[status]
                DonationRequest.objects.create(
                    donation=donation, ngo=claimant, status=req_status, message="We can collect within the hour.",
                )
