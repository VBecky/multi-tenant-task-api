from datetime import timedelta

from celery import shared_task
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.common.db_context import set_db_context
from apps.tasks.models import Task

from .models import ReminderDelivery
from .services import send_email


@shared_task
@transaction.atomic
def send_deadline_reminders():
    set_db_context(system=True)
    now = timezone.now()
    created = 0
    tasks = (
        Task.objects.select_related("organization", "assignee", "assignee__user")
        .filter(
            deleted_at__isnull=True,
            assignee__isnull=False,
            assignee__status="active",
            assignee__user__is_active=True,
            organization__status="active",
            due_at__isnull=False,
            due_at__lte=now + timedelta(hours=24),
        )
        .exclude(status__in=[Task.Status.COMPLETED, Task.Status.CANCELLED])[:500]
    )
    for task in tasks:
        kind = None
        if task.due_at <= now:
            kind = ReminderDelivery.Kind.OVERDUE
        elif task.due_at <= now + timedelta(hours=24):
            kind = ReminderDelivery.Kind.BEFORE_DUE
        if not kind:
            continue
        reminder, was_created = ReminderDelivery.objects.get_or_create(
            task=task,
            recipient_membership=task.assignee,
            kind=kind,
            due_at_snapshot=task.due_at,
            defaults={"organization": task.organization},
        )
        if was_created:
            created += 1
            send_email(
                recipient_email=task.assignee.user.email,
                recipient=task.assignee.user,
                organization=task.organization,
                template=f"task_reminder_{kind}",
                subject=f"Task reminder: {task.title}",
                body=(
                    f"Task '{task.title}' is due at {task.due_at.isoformat()} "
                    f"({task.organization.timezone})."
                ),
            )
            reminder.sent_at = timezone.now()
            reminder.save(update_fields=["sent_at"])
    return created


@shared_task(bind=True, max_retries=5)
def deliver_email(self, ciphertext):
    """Decrypt and send one email; retry with exponential backoff on failure."""
    from .crypto import decrypt_payload
    from .models import EmailDelivery

    payload = decrypt_payload(ciphertext)
    delivery = EmailDelivery.objects.filter(id=payload["delivery_id"]).first()
    try:
        send_mail(payload["subject"], payload["body"], None, [payload["to"]], fail_silently=False)
    except Exception as exc:
        if delivery is not None:
            delivery.status = EmailDelivery.Status.FAILED
            delivery.error = str(exc)[:1000]
            delivery.save(update_fields=["status", "error"])
        raise self.retry(exc=exc, countdown=min(60 * (2**self.request.retries), 3600)) from exc
    if delivery is not None:
        delivery.status = EmailDelivery.Status.SENT
        delivery.sent_at = timezone.now()
        delivery.error = ""
        delivery.save(update_fields=["status", "sent_at", "error"])
    return True
