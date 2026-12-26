# Multi-Tenant Task Management & Audit Log API

Django 5.2 LTS / DRF backend: organizations, memberships, RBAC, invitations,
tasks, immutable audit log, email notifications, platform administration.
PostgreSQL shared-schema row-level tenant isolation with **forced RLS**,
**composite tenant foreign keys**, restricted DB roles, Simple JWT,
Celery/Redis, drf-spectacular.

Task priority: `low | medium | high | urgent` (default `medium`).
Task status: `todo | in_progress | in_review | completed | cancelled`.

## Documentation
Complete approved package, including the 175-requirement RTM, is in
`docs/requirements/`. The evidence-updated RTM is
`docs/requirements-traceability-matrix.md`; final audit/report:
`docs/final-implementation-report.md`; operations: `docs/operations.md`.

## Local tests (SQLite unit + PostgreSQL security)
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
pip install pgserver   # optional, embedded PostgreSQL without Docker
python scripts/run_postgres_tests.py
```

## Docker
```bash
docker compose run --rm migrate   # migrations as migration role + grant app role
docker compose up --build         # web/worker/beat run as restricted app_user
curl http://localhost:8000/health/ready/
```
