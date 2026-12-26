# Final Implementation Report — Corrected Package

Date: 26 December 2026

## Owner-reported issues: corrected

1. **PostgreSQL RLS + DB roles** — `apps/common/migrations/0002_postgres_rls_composite_fks.py`
   enables and FORCES RLS on organizations, memberships, invitations, tasks,
   audit_logs, reminder_deliveries; creates `task_api_app` / `task_api_migration`
   (NOSUPERUSER, NOBYPASSRLS); least-privilege grants; audit_logs SELECT/INSERT
   only for the app role. Tenant context is transaction-local
   (`apps/common/db_context.py`, ATOMIC_REQUESTS) so pooling cannot leak it.
2. **Composite FK (TASK-015)** — 9 composite FKs: task creator/assignee/
   completed_by/deleted_by, invitation invited_by/accepted_membership, audit
   actor_membership, reminder task/recipient — all `(organization_id, x) ->
   (organization_id, id)`. Cross-organization assignment now fails at the
   database even bypassing the API.
3. **Priority MEDIUM** — `Task.Priority.MEDIUM = "medium"`, default medium,
   data migration `tasks/0002` converts normal->medium, check constraint added.
4. **Status COMPLETED** — `Task.Status.COMPLETED = "completed"`, data migration
   converts done->completed, state machine/overdue/reminders updated, check
   constraint added. Note: the earlier approved package text said normal/done;
   your 26 Dec correction supersedes it and copied docs were updated.
5. **RTM in ZIP** — complete approved documentation (15 files) in
   `docs/requirements/`, plus evidence-updated 175-requirement RTM at
   `docs/requirements-traceability-matrix.md`.

## Additional gaps found in the 175-requirement audit and fixed
Own-organizations stub; invitation acceptance could demote sole owner / ignore
org state; member removal could reassign to the removed member; no row locking;
idempotency missing on invitation accept + ownership transfer; audit missing
assignee change / wrong transfer actor / non-recursive sanitization / no auth
audit rows; assignee notified on every edit; reminder job ignored org/recipient
state; invalid UUID filter 500; platform reason optional + no token revocation
+ admin self-deactivation; Django admin bypass (removed); per-process throttle
cache (Redis cache configured); login timing signal; task creation bypassing
state machine; missing DB check constraints; CI never testing PostgreSQL
(now runs full suite as restricted app role + pip-audit + Docker build);
Compose auto-migrating as superuser (now separate migrate profile, web/worker
as restricted app_user); synchronous plaintext-token email (now Celery with
Fernet-encrypted payload + retry/backoff); no factories/RBAC matrix (added).

## Executed evidence (this environment)
- Ruff check + format check: passed. Django check: passed.
- `makemigrations --check`: no changes. OpenAPI validation: passed, 38 paths.
- SQLite: **46 passed, 4 skipped** (PostgreSQL-only tests).
- Real PostgreSQL, full suite as restricted `app_login` in `task_api_app`:
  **50 passed** (`python scripts/run_postgres_tests.py`, embedded PostgreSQL).
  Includes RLS cross-tenant hiding, composite-FK rejection, audit append-only
  permission denial, role NOBYPASSRLS checks.
- RTM status counts: VERIFIED 30, TESTED 44, IMPLEMENTED 98, DESIGNED 3,
  BLOCKED 0 — total 175. See RTM for per-requirement evidence.

## Still not verified (not claimed)
- NFR-001/003/004 performance/scale/availability: no load test, scale dataset,
  or backup/restore drill executed here. Scripts/procedures exist
  (`scripts/backup.sh`, `scripts/restore.sh`, `docs/operations.md`).
- Docker Compose runtime, Redis/Celery broker runtime, real email provider
  (SPF/DKIM/DMARC), hosting, CORS origins, legal retention (OI-01..OI-05),
  penetration test, staging deploy: require your environment/decisions.
- CI workflow is updated but its execution on GitHub is not evidence yet;
  GitHub push was blocked earlier because VBecky/multi-tenant-task-api was
  not accessible to Muse (404).

## Run
```bash
pip install -r requirements-dev.txt && pytest -q
pip install pgserver && python scripts/run_postgres_tests.py
docker compose run --rm migrate && docker compose up --build
```
