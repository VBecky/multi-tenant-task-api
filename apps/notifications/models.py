import uuid

from django.conf import settings
from django.db import models


class EmailDelivery(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="email_deliveries",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="email_deliveries",
    )
    recipient_email = models.EmailField()
    template = models.CharField(max_length=80)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    provider_message_id = models.CharField(max_length=200, blank=True, default="")
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "email_deliveries"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["queued", "sent", "failed"]),
                name="email_delivery_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "created_at"], name="email_org_created_idx"),
            models.Index(fields=["status", "created_at"], name="email_status_created_idx"),
        ]


class ReminderDelivery(models.Model):
    class Kind(models.TextChoices):
        BEFORE_DUE = "before_due", "Before due"
        OVERDUE = "overdue", "Overdue"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.RESTRICT, related_name="reminder_deliveries"
    )
    task = models.ForeignKey(
        "tasks.Task", on_delete=models.RESTRICT, related_name="reminder_deliveries"
    )
    recipient_membership = models.ForeignKey(
        "memberships.Membership", on_delete=models.RESTRICT, related_name="reminder_deliveries"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    due_at_snapshot = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "reminder_deliveries"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=["before_due", "overdue"]),
                name="reminder_kind_valid",
            ),
            models.UniqueConstraint(
                fields=["task", "recipient_membership", "kind", "due_at_snapshot"],
                name="reminder_unique_delivery",
            ),
        ]
