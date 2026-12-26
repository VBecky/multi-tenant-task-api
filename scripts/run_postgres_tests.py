"""Local PostgreSQL verification without Docker.

Requires the optional `pgserver` package (pip install pgserver). Starts an
embedded PostgreSQL, migrates as the migration/superuser, creates a restricted
app login in task_api_app, then runs the full pytest suite as that app login
against the migrated database. In CI, the PostgreSQL service + DATABASE_URL
achieve the same thing.
"""

import os
import subprocess
import sys
from urllib.parse import parse_qs, urlparse

import pgserver
import psycopg


def main():
    srv = pgserver.get_server("/tmp/pgdata-taskapi")
    uri = srv.get_uri()
    host = parse_qs(urlparse(uri).query)["host"][0]

    def url(user, password=""):
        auth = user + (f":{password}" if password else "")
        return f"postgresql://{auth}@/task_api_test?host={host}"

    conn = psycopg.connect(uri, autocommit=True)
    conn.execute("DROP DATABASE IF EXISTS task_api_test")
    conn.execute("CREATE DATABASE task_api_test")
    env = {
        **os.environ,
        "DATABASE_URL": url("postgres"),
        "DJANGO_SETTINGS_MODULE": "config.settings.dev",
        "DJANGO_SECRET_KEY": "x" * 40,
        "DJANGO_DEBUG": "true",
    }
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], env=env, check=True)
    admin = psycopg.connect(url("postgres"), autocommit=True)
    admin.execute("DROP ROLE IF EXISTS app_login")
    admin.execute("CREATE ROLE app_login LOGIN PASSWORD 'app-pass' NOSUPERUSER NOBYPASSRLS")
    admin.execute("GRANT task_api_app TO app_login")
    test_env = {
        **os.environ,
        "DATABASE_URL": url("app_login", "app-pass"),
        "TEST_DB_NAME": "task_api_test",
    }
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--reuse-db", *sys.argv[1:]],
        env=test_env,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
