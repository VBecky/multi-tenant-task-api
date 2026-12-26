from .models import AuditLog

SENSITIVE_KEYS = {"password", "token", "raw_token", "refresh", "access", "secret", "authorization"}


def sanitize(values):
    if isinstance(values, dict):
        return {
            k: sanitize(v)
            for k, v in values.items()
            if k.lower() not in SENSITIVE_KEYS
            and "token" not in k.lower()
            and "password" not in k.lower()
            and "secret" not in k.lower()
        }
    if isinstance(values, (list, tuple)):
        return [sanitize(v) for v in values]
    return values


def record_audit(
    *,
    action,
    resource_type,
    resource_id=None,
    organization=None,
    actor_user=None,
    actor_membership=None,
    old_values=None,
    new_values=None,
    metadata=None,
    request=None,
):
    return AuditLog.objects.create(
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        organization=organization,
        actor_user=actor_user,
        actor_membership=actor_membership,
        old_values=sanitize(old_values or {}),
        new_values=sanitize(new_values or {}),
        metadata=sanitize(
            {
                **(metadata or {}),
                "user_agent": (request.META.get("HTTP_USER_AGENT", "")[:300] if request else ""),
                "actor_type": "platform_admin"
                if actor_user is not None and getattr(actor_user, "is_platform_admin", False)
                else ("user" if actor_user is not None else "system"),
            }
        ),
        request_id=getattr(request, "request_id", "") if request else "",
        ip_address=request.META.get("REMOTE_ADDR") if request else None,
    )


def record_auth_audit(*, action, actor_user=None, request=None, metadata=None):
    """Audit auth/platform events with no tenant payload.

    Briefly uses the system RLS context for the insert, then restores the
    caller's user context so the rest of the request stays tenant-bound.
    """
    from apps.common.db_context import set_db_context, set_user_context

    set_db_context(system=True)
    try:
        return record_audit(
            action=action,
            resource_type="user",
            resource_id=getattr(actor_user, "id", None),
            actor_user=actor_user,
            metadata=metadata or {},
            request=request,
        )
    finally:
        if actor_user is not None:
            set_user_context(actor_user)
        else:
            set_db_context()
