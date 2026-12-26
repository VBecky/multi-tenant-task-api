import os

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "test-only-secret-key-with-at-least-32-bytes"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
if os.environ.get("DATABASE_URL"):
    # PostgreSQL CI/local verification: run the suite against real PostgreSQL.
    DATABASES["default"]["TEST"] = {  # noqa: F405
        "NAME": os.environ.get("TEST_DB_NAME", "test_task_api")
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
            "ATOMIC_REQUESTS": True,
        }
    }
CELERY_TASK_ALWAYS_EAGER = True
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
REDIS_URL = ""
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
EMAIL_SEND_IMMEDIATELY = True

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
