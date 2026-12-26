from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def health(request):
    return JsonResponse({"status": "ok", "request_id": getattr(request, "request_id", None)})


@require_GET
def readiness(request):
    checks = {"database": "ok", "redis": "skipped"}
    status_code = 200
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        checks["database"] = "error"
        status_code = 503
    redis_url = getattr(settings, "REDIS_URL", "")
    if redis_url:
        try:
            import redis

            client = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
            client.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"
            status_code = 503
    return JsonResponse(
        {
            "status": "ok" if status_code == 200 else "error",
            "checks": checks,
            "request_id": getattr(request, "request_id", None),
        },
        status=status_code,
    )
