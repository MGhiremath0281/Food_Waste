"""Donation state machine.

Status flow:  AVAILABLE -> REQUESTED -> ACCEPTED -> COLLECTED   (or EXPIRED from any active state)

Race safety: every transition is a single conditional UPDATE ("compare and swap") such as
    UPDATE donation SET status='REQUESTED', claimed_by=? WHERE id=? AND status='AVAILABLE' AND safe_until > now
The database serialises these, so when two NGOs click at once exactly one UPDATE matches a row;
the other sees 0 rows affected and is rejected. No application-level lock is needed.
"""
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Donation, DonationRequest

S = Donation.Status
R = DonationRequest.Status


class DonationError(Exception):
    pass


class AlreadyClaimed(DonationError):
    pass


class DonationExpired(DonationError):
    pass


class NotAllowed(DonationError):
    pass


def visible_to_ngos(now=None):
    """Only food that is still available and still safe to eat. Expired food is never listed."""
    now = now or timezone.now()
    return Donation.objects.filter(status=S.AVAILABLE, safe_until__gt=now)


def expire_stale(now=None):
    """Mark every lapsed active donation EXPIRED and cancel its open requests. Returns count."""
    now = now or timezone.now()
    with transaction.atomic():
        ids = list(
            Donation.objects.filter(status__in=Donation.ACTIVE, safe_until__lte=now).values_list("pk", flat=True)
        )
        if not ids:
            return 0
        DonationRequest.objects.filter(
            donation_id__in=ids, status__in=[R.PENDING, R.ACCEPTED]
        ).update(status=R.CANCELLED, responded_at=now)
        return Donation.objects.filter(pk__in=ids, status__in=Donation.ACTIVE).update(
            status=S.EXPIRED, updated_at=now
        )


def claim_donation(donation_id, ngo, message=""):
    """An approved NGO requests a donation. Raises AlreadyClaimed / DonationExpired / NotAllowed."""
    if ngo.approval_status != "APPROVED":
        raise NotAllowed("Only approved NGOs can request food.")
    now = timezone.now()
    with transaction.atomic():
        updated = Donation.objects.filter(pk=donation_id, status=S.AVAILABLE, safe_until__gt=now).update(
            status=S.REQUESTED, claimed_by=ngo, version=F("version") + 1, updated_at=now
        )
        if updated:
            return DonationRequest.objects.create(donation_id=donation_id, ngo=ngo, message=message[:300])
    # Lost the race (or food lapsed). Diagnose outside the transaction so the expiry sticks.
    current = Donation.objects.filter(pk=donation_id).first()
    if current is None:
        raise DonationError("This donation does not exist.")
    if current.safe_until <= now or current.status == S.EXPIRED:
        expire_stale(now)
        raise DonationExpired("This food is no longer safe to eat and has expired.")
    raise AlreadyClaimed("Another NGO has already requested this food.")


def cancel_request(donation_id, ngo):
    """The requesting NGO withdraws before the provider accepts; food returns to AVAILABLE."""
    now = timezone.now()
    with transaction.atomic():
        updated = Donation.objects.filter(pk=donation_id, status=S.REQUESTED, claimed_by=ngo).update(
            status=S.AVAILABLE, claimed_by=None, updated_at=now
        )
        if not updated:
            raise NotAllowed("This request can no longer be cancelled.")
        DonationRequest.objects.filter(donation_id=donation_id, ngo=ngo, status=R.PENDING).update(
            status=R.CANCELLED, responded_at=now
        )


def respond(donation_id, provider, accept):
    """Provider accepts or rejects the pending request."""
    now = timezone.now()
    with transaction.atomic():
        if accept:
            updated = Donation.objects.filter(
                pk=donation_id, provider=provider, status=S.REQUESTED, safe_until__gt=now
            ).update(status=S.ACCEPTED, updated_at=now)
            new_request_status = R.ACCEPTED
        else:
            updated = Donation.objects.filter(
                pk=donation_id, provider=provider, status=S.REQUESTED
            ).update(status=S.AVAILABLE, claimed_by=None, updated_at=now)
            new_request_status = R.REJECTED
        if not updated:
            raise NotAllowed("There is no pending request to respond to (it may have expired).")
        DonationRequest.objects.filter(donation_id=donation_id, status=R.PENDING).update(
            status=new_request_status, responded_at=now
        )


def mark_collected(donation_id, provider):
    now = timezone.now()
    updated = Donation.objects.filter(
        pk=donation_id, provider=provider, status=S.ACCEPTED, safe_until__gt=now
    ).update(status=S.COLLECTED, updated_at=now)
    if not updated:
        raise NotAllowed("Only an accepted, still-valid donation can be marked as collected.")
