import hashlib
import json
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .models import IdempotencyKey


def payload_hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def replay_if_seen(request, scope):
    """Return stored Response, 409 Response, or None. Also purges expired keys."""
    key = request.headers.get("Idempotency-Key")
    if not key:
        return None
    IdempotencyKey.objects.filter(expires_at__lt=timezone.now()).delete()
    existing = IdempotencyKey.objects.filter(actor=request.user, scope=scope, key=key).first()
    if existing is None:
        return None
    if existing.request_hash != payload_hash(request.data):
        return Response(
            {
                "code": "idempotency_conflict",
                "message": "Idempotency key reused with different payload.",
                "fields": {},
                "request_id": getattr(request, "request_id", None),
            },
            status=status.HTTP_409_CONFLICT,
        )
    return Response(existing.response_body, status=existing.response_status or 200)


def store_response(request, scope, response_status, body, organization=None, resource_id=None):
    key = request.headers.get("Idempotency-Key")
    if not key:
        return
    IdempotencyKey.objects.update_or_create(
        actor=request.user,
        scope=scope,
        key=key,
        defaults={
            "organization": organization,
            "request_hash": payload_hash(request.data),
            "response_status": response_status,
            "response_body": json.loads(json.dumps(body, default=str)),
            "resource_id": resource_id,
            "expires_at": timezone.now() + timedelta(hours=24),
        },
    )
