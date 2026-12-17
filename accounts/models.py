from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

from core.models import TimeStampedModel

phone_validator = RegexValidator(r"^\+?[0-9\- ]{7,15}$", "Enter a valid phone number.")


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        PROVIDER = "PROVIDER", "Food Provider"
        NGO = "NGO", "NGO"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.PROVIDER)
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_provider(self):
        return self.role == self.Role.PROVIDER

    @property
    def is_ngo(self):
        return self.role == self.Role.NGO

    def __str__(self):
        return self.get_full_name() or self.username


class ProviderProfile(TimeStampedModel):
    class OrgType(models.TextChoices):
        CANTEEN = "CANTEEN", "College canteen"
        HOSTEL = "HOSTEL", "Hostel mess"
        RESTAURANT = "RESTAURANT", "Restaurant"
        HOTEL = "HOTEL", "Hotel"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="provider_profile")
    org_name = models.CharField(max_length=150)
    org_type = models.CharField(max_length=12, choices=OrgType.choices, default=OrgType.CANTEEN)
    address = models.TextField()

    def __str__(self):
        return self.org_name


class NGOProfile(TimeStampedModel):
    class Approval(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="ngo_profile")
    org_name = models.CharField(max_length=150)
    registration_no = models.CharField(max_length=60, unique=True)
    address = models.TextField()
    approval_status = models.CharField(
        max_length=10, choices=Approval.choices, default=Approval.PENDING, db_index=True
    )
    approved_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="ngo_approvals"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_approved(self):
        return self.approval_status == self.Approval.APPROVED

    def __str__(self):
        return self.org_name
