import uuid

from django.conf import settings
from django.db import models


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"
        LEFT = "left", "Left"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.RESTRICT, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="memberships"
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.MEMBER)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    joined_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "memberships"
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"], name="membership_org_user_unique"
            ),
            models.UniqueConstraint(fields=["organization", "id"], name="membership_org_id_unique"),
            models.UniqueConstraint(
                fields=["organization"],
                condition=models.Q(role="owner", status="active"),
                name="membership_one_active_owner",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=["owner", "admin", "member"])
                & models.Q(status__in=["active", "removed", "left"]),
                name="membership_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status", "role"], name="membership_org_status_role_idx"
            ),
            models.Index(fields=["user", "status"], name="membership_user_status_idx"),
        ]
