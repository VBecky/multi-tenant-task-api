"""Transaction-local PostgreSQL RLS context.

Context is set with set_config(..., true) so it dies with the transaction
(ATOMIC_REQUESTS wraps each request) and can never leak through connection
pooling to another tenant. No-op on non-PostgreSQL databases.
"""

from django.db import connection


def set_db_context(*, user_id=None, organization_id=None, email=None, platform=False, system=False):
    if connection.vendor != "postgresql":
        return
    values = {
        "app.current_user_id": str(user_id or ""),
        "app.current_organization_id": str(organization_id or ""),
        "app.current_user_email": (email or "").lower(),
        "app.platform_admin": "true" if platform else "false",
        "app.system_job": "true" if system else "false",
    }
    with connection.cursor() as cursor:
        for key, value in values.items():
            cursor.execute("SELECT set_config(%s, %s, true)", [key, value])


def set_user_context(user):
    if user is not None and getattr(user, "is_authenticated", False):
        set_db_context(
            user_id=user.id,
            email=getattr(user, "email", ""),
            platform=bool(getattr(user, "is_platform_admin", False)),
        )
