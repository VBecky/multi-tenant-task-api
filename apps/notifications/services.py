from django.conf import settings
from django.db import transaction

from .crypto import encrypt_payload
from .models import EmailDelivery


def send_email(*, recipient_email, subject, body, template, organization=None, recipient=None):
    delivery = EmailDelivery.objects.create(
        organization=organization,
        recipient=recipient,
        recipient_email=recipient_email,
        template=template,
    )
    ciphertext = encrypt_payload(
        {
            "delivery_id": str(delivery.id),
            "to": recipient_email,
            "subject": subject,
            "body": body,
        }
    )

    def _enqueue():
        from .tasks import deliver_email

        if getattr(settings, "EMAIL_SEND_IMMEDIATELY", False):
            deliver_email.apply(args=[ciphertext])
        else:
            deliver_email.delay(ciphertext)

    if getattr(settings, "EMAIL_SEND_IMMEDIATELY", False):
        _enqueue()
    else:
        transaction.on_commit(_enqueue)
    return delivery
