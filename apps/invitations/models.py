import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Invitation(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"
        SUPERSEDED = "superseded", "Superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.RESTRICT, related_name="invitations"
    )
    email = models.EmailField(max_length=254)
    intended_role = models.CharField(max_length=16, choices=Role.choices, default=Role.MEMBER)
    token_hash = models.CharField(max_length=128, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    invited_by = models.ForeignKey(
        "memberships.Membership", on_delete=models.RESTRICT, related_name="sent_invitations"
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="accepted_invitations",
    )
    accepted_membership = models.ForeignKey(
        "memberships.Membership",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="accepted_invitations",
    )
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "invitations"
        constraints = [
            models.UniqueConstraint(fields=["organization", "id"], name="invitation_org_id_unique"),
            models.UniqueConstraint(
                Lower("email"),
                "organization",
                condition=models.Q(status="pending"),
                name="invitation_pending_email_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(intended_role__in=["admin", "member"])
                & models.Q(
                    status__in=[
                        "pending",
                        "accepted",
                        "rejected",
                        "cancelled",
                        "expired",
                        "superseded",
                    ]
                ),
                name="invitation_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status", "created_at"], name="invitation_org_status_idx"
            ),
            models.Index(fields=["status", "expires_at"], name="invitation_status_expiry_idx"),
        ]
