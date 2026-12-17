from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db import transaction

from core.forms import BootstrapFormMixin

from .models import NGOProfile, ProviderProfile, User


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    pass


class _BaseRegistrationForm(BootstrapFormMixin, UserCreationForm):
    role = None

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class ProviderRegistrationForm(_BaseRegistrationForm):
    role = User.Role.PROVIDER
    org_name = forms.CharField(max_length=150, label="Organisation name")
    org_type = forms.ChoiceField(choices=ProviderProfile.OrgType.choices, label="Organisation type")
    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.role
        user.save()
        ProviderProfile.objects.create(
            user=user,
            org_name=self.cleaned_data["org_name"],
            org_type=self.cleaned_data["org_type"],
            address=self.cleaned_data["address"],
        )
        return user


class NGORegistrationForm(_BaseRegistrationForm):
    role = User.Role.NGO
    org_name = forms.CharField(max_length=150, label="NGO name")
    registration_no = forms.CharField(max_length=60, label="Registration number")
    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))

    def clean_registration_no(self):
        value = self.cleaned_data["registration_no"].strip()
        if NGOProfile.objects.filter(registration_no__iexact=value).exists():
            raise forms.ValidationError("This registration number is already registered.")
        return value

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.role
        user.save()
        NGOProfile.objects.create(
            user=user,
            org_name=self.cleaned_data["org_name"],
            registration_no=self.cleaned_data["registration_no"],
            address=self.cleaned_data["address"],
        )
        return user
