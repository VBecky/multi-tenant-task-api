# Operations

## Database roles (critical)
- `task_api_migration` / migration login: owns schema, runs migrations only.
- `task_api_app` / runtime login (`app_user`): NOSUPERUSER, NOBYPASSRLS, not table
  owner. RLS is FORCEd; audit_logs is SELECT/INSERT only for this role.
- Never run web/worker as the migration or superuser role.

## Deploy
1. Back up (`scripts/backup.sh`) and confirm checksum.
2. Run migrations as a separate release step with the migration role
   (`docker compose run --rm migrate`), then `grant_app_role`.
3. Deploy web/worker/beat with the app role. Check `/health/ready/`.
4. Rollback: redeploy previous image for code-only changes. Data rollback is
   restore-from-backup or a forward-fix migration; never blindly reverse a
   migration that dropped/renamed data. RLS/composite-FK migration reverse
   removes those protections, so treat it as forward-fix only in production.

## Backup / restore
Daily `pg_dump` custom format + SHA-256, stored encrypted off-host.
Restore drill quarterly into an empty database (`scripts/restore.sh`), then
verify row counts, tenant isolation (RLS tests), audit integrity, and smoke
login/task flow. A backup that has not been restored is not evidence.

## Retention
Audit logs: minimum 24 months online or archive-retrievable, subject to legal
hold (OI-04). No normal API deletes audit rows; the app role cannot UPDATE or
DELETE them. Organization/task hard purge only after 90 days via a controlled
migration-role job that preserves audit rows required by retention/legal hold.

## API change policy
`/api/v1/` is stable: additive fields/endpoints only. Breaking changes require
`/api/v2/`, 6 months deprecation notice, and `Deprecation`/`Sunset` headers on
v1 responses before removal.
