import uuid

from django.db import models
from django.utils import timezone


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = "todo", "Todo"
        IN_PROGRESS = "in_progress", "In progress"
        IN_REVIEW = "in_review", "In review"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.RESTRICT, related_name="tasks"
    )
    creator = models.ForeignKey(
        "memberships.Membership", on_delete=models.RESTRICT, related_name="created_tasks"
    )
    assignee = models.ForeignKey(
        "memberships.Membership",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="assigned_tasks",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.MEDIUM)
    due_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        "memberships.Membership",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="completed_tasks",
    )
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        "memberships.Membership",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="deleted_tasks",
    )
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tasks"
        constraints = [
            models.UniqueConstraint(fields=["organization", "id"], name="task_org_id_unique"),
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="task_version_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["todo", "in_progress", "in_review", "completed", "cancelled"]
                ),
                name="task_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(priority__in=["low", "medium", "high", "urgent"]),
                name="task_priority_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status", "due_at"], name="task_org_status_due_idx"
            ),
            models.Index(
                fields=["organization", "assignee", "status"], name="task_org_assignee_idx"
            ),
            models.Index(
                fields=["organization", "priority", "status"], name="task_org_priority_idx"
            ),
            models.Index(fields=["organization", "created_at"], name="task_org_created_idx"),
        ]

    @property
    def is_overdue(self):
        return bool(
            self.due_at
            and self.due_at < timezone.now()
            and self.status not in {self.Status.COMPLETED, self.Status.CANCELLED}
            and not self.deleted_at
        )
