# Multi-Tenant Task Management & Audit Log API
## Deployment and Operations Guide

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS, architecture, database design, API specification, QA specification, roadmap, security architecture, and AI implementation instructions approved by the user  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Operations design only. No deployment, backup, restore, monitoring, or production configuration is claimed as performed or verified.

> Hosting provider, email provider, CORS origins, and legal retention remain open items OI-01 to OI-05. This guide is portable Docker/Compose-first and must be adapted with evidence once those decisions are made.

---

## 1. Operations objectives

- Reproducible deployment from pinned dependencies and reviewed configuration.
- Tenant data protection in runtime, backups, logs, monitoring, and operator access.
- Safe migrations with backup, rollback/forward-fix, and verification.
- Observable API, worker, database, Redis, email, and security signals without secret/tenant leakage.
- Recoverability proven by restore drills, not assumed from backup jobs.
- Release gates tied to RTM/QA evidence; no production claim from design alone.

---

## 2. Environments and topology

| Environment | Purpose | Data/config rule |
|---|---|---|
| Local development | Feature work | Docker Compose; synthetic data; debug only locally |
| CI | Tests/scans/schema/migration checks | Ephemeral PostgreSQL/Redis; no production secrets/data |
| Staging | Deploy/email/performance/acceptance rehearsal | Production-like config; synthetic tenants; email sandbox or controlled domain |
| Production | Live service | TLS, least-privilege roles, backups, monitoring, protected deploy |

```mermaid
flowchart LR
    Client -->|HTTPS| Nginx[Nginx TLS / limits]
    Nginx --> Gunicorn[Gunicorn Django/DRF]
    Gunicorn -->|app role + RLS| PG[(PostgreSQL)]
    Gunicorn --> Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Redis --> Beat[Celery beat / scheduler]
    Worker --> PG
    Worker --> Email[Email provider]
    Gunicorn --> Sentry[Sentry / logs / metrics]
    Worker --> Sentry
    PG --> Backups[Encrypted backups]
```

Services: `web` (Gunicorn/Django), `worker` (Celery), `beat` (scheduler, single active instance), `db` (PostgreSQL or managed equivalent), `redis`, `nginx` or managed ingress equivalent. Managed services may replace db/redis/nginx only if security/backup/network controls are verified.

---

## 3. Container and runtime standards

- Pin Python, Django LTS line, and all dependencies after D-01 compatibility verification; lockfiles committed.
- Minimal base images, non-root runtime user where practical, no build secrets in final layers, image scanning in CI.
- Web/worker/beat use the same application image/version; configuration differs only by environment/command.
- Gunicorn worker count/timeouts, Nginx body/time limits, proxy trust, and forwarded-header handling are explicit and load-tested.
- Static/docs assets served without exposing tenant data; OpenAPI/Swagger authenticated in production.
- Containers have health checks, resource limits, restart policy, and log rotation/collection.

---

## 4. Database operations

### 4.1 Roles and access

- App role: non-owner, least privilege, no BYPASSRLS, no audit update/delete.
- Migration role: schema owner, used only by controlled migration job; credentials unavailable to web/worker.
- Operator DB access: break-glass infrastructure procedure, time-limited, logged, never routine tenant support.

### 4.2 Migrations

1. Review migration SQL/operations, lock risk, backfill plan, rollback/forward-fix.
2. Test from empty DB and representative populated DB in CI/staging.
3. Confirm backup/restore point before production migration.
4. Run migrations as a separate release step with migration role.
5. Verify schema, RLS policies/grants, indexes, health, and smoke tests before traffic shift.
6. For risky changes use expand/contract: additive schema → deploy compatible code → backfill → contract in later release.

### 4.3 Backup and restore

- Automated encrypted backups with access control, retention aligned to OI-04, and separate failure domain from primary DB.
- Restore drills into isolated environment verify row counts, tenant isolation, audit integrity, RLS/grants, and application smoke tests.
- Record RPO/RTO targets from SRS, last successful backup, last restore drill, and failures/alerts.
- Backup access is operator-only and logged; backups are tenant-data assets.

---

## 5. Configuration and secrets

Configuration is environment/secret-manager supplied and validated at startup. Missing/invalid production config fails closed.

| Variable group | Examples | Rule |
|---|---|---|
| Django core | SECRET_KEY, DEBUG, ALLOWED_HOSTS | DEBUG false in production; secret rotatable |
| Database | DATABASE_URL or host/name/user/password; migration credentials separate | App vs migration role separation |
| Redis/Celery | broker/result URLs, queue names | Authenticated/network-restricted |
| JWT/auth | signing key/secret, lifetimes if configurable | Defaults match SRS; rotation plan |
| Email | provider/SMTP, from address, public base URL | SPF/DKIM/DMARC production gate |
| CORS/docs | allowed origins, docs auth flag | Explicit allowlist; docs authenticated in prod |
| Monitoring | Sentry DSN, log level, environment/release | Scrub secrets/tenant payload |
| Rate limits/security | auth/token limits, header/TLS flags | Defaults match API/security specs |

Secrets never appear in source, images, logs, audit, error reports, documentation examples, or CI output. Rotation covers Django secret, JWT signing, DB passwords, Redis credentials, email provider keys, Sentry DSN, and CI/deploy credentials.

---

## 6. CI/CD and release process

CI on every pull request: Ruff/format, tests with PostgreSQL/Redis, coverage gates, OpenAPI validation, migration-from-empty check, dependency/secret/image scans.

Release process:

1. Merge only after review, CI pass, RTM/docs update, and phase exit criteria evidence.
2. Build immutable image tagged with commit/release; scan image; record dependency lockfile.
3. Deploy to staging; run migrations, smoke, acceptance subset, email sandbox, performance/security checks.
4. Confirm production backup, migration plan, rollback/forward-fix, monitoring, and communication window.
5. Run production migration step, deploy web/worker/beat consistently, verify health/readiness and smoke tests.
6. Monitor error rate, latency, queue depth, DB/Redis health, auth/security signals during release window.
7. Record release evidence in RTM/operations log; reopen requirements if defects invalidate verification.

Rollback: prefer forward-fix for data migrations; application rollback only when schema compatibility is proven. Never rollback by restoring backup over live tenant data without incident decision and data-loss assessment.

---

## 7. Celery, Redis, scheduler, and email operations

- Worker queues, concurrency, visibility timeout, retry/backoff, dead-letter/failure handling, and task time limits are explicit.
- Beat runs as a single active scheduler; reminder/cleanup jobs are idempotent if duplicated.
- Queue depth, task failure rate, retry count, oldest queued task, and email delivery failure alerts are monitored.
- Jobs revalidate tenant/state and record delivery outcome; stale jobs skip safely.
- Redis persistence/eviction settings match broker/rate-limit use; Redis is not authoritative business storage.
- Email provider bounce/complaint handling, sender reputation, SPF/DKIM/DMARC, and sandbox-to-production promotion are operational checks.

---

## 8. Observability, health, and alerting

Health: `/health/` liveness without tenant data. Readiness: `/health/ready/` checks bounded DB/Redis dependencies without secrets/tenant data.

| Signal | Alert examples |
|---|---|
| API | 5xx rate, p95 latency, auth failure spike, rate-limit spike |
| Tenant security | Cross-tenant denial spike, platform action, token reuse, RLS/DB permission errors |
| Database | Connection saturation, slow queries, replication/backup failure, disk growth |
| Redis/Celery | Queue depth/age, worker down, task failures/retries, beat absence/duplication |
| Email | Delivery failure/bounce/complaint spike, provider outage |
| Infrastructure | Container restarts, CPU/memory/disk, TLS certificate expiry |
| Release | Error/latency regression after deploy, migration failure |

Logs are structured, correlation-ID based, redacted, access-controlled, and retained separately from business audit logs. Sentry scrubbing removes authorization headers, passwords, tokens, secret request fields, and tenant-sensitive payloads.

---

## 9. Retention, cleanup, and purge operations

- Audit logs: minimum 24 months online/archive-retrievable, subject to OI-04 legal hold.
- Soft-deleted organizations/tasks: hard purge no earlier than 90 days through controlled process with audit/legal-hold check.
- Expired account/invitation tokens, idempotency keys after minimum retention, refresh blacklist after expiry window, and delivery records are cleaned by idempotent scheduled jobs.
- Personal-data erasure uses controlled anonymization preserving audit/referential integrity, subject to legal confirmation.
- Cleanup/purge jobs log counts/outcomes without tenant payload and are tested in staging before production enablement.

---

## 10. Incident runbooks

| Incident | First actions |
|---|---|
| Tenant data leak suspected | Contain endpoint/feature, preserve audit/logs, identify affected tenants, revoke sessions/tokens if needed, notify per policy, add regression tests |
| Credential/token compromise | Rotate secrets/signing keys, revoke refresh tokens, force reset where needed, review auth/audit telemetry |
| Database outage/corruption | Stop unsafe writes, assess backup/restore point, communicate status, restore to isolated env first where possible |
| Redis/worker outage | Pause non-critical jobs, protect DB/API, drain/replay idempotent jobs after recovery, check email duplicates |
| Email provider outage/spoofing | Pause/slow sending, verify SPF/DKIM/DMARC/provider status, requeue safely, warn users if phishing risk |
| Bad deploy/migration | Halt rollout, forward-fix or compatible rollback, verify health/data integrity, record RTM impact |
| Dependency vulnerability | Assess exposure, patch/pin, scan, deploy through emergency release process, rotate exposed secrets |
| Backup failure | Alert, repair backup path, verify restore point, restrict risky migrations until recoverability restored |

Every incident records timeline, impact, affected tenants if known, containment, root cause, corrective actions, regression tests, and RTM/document updates.

---

## 11. Scaling and capacity

- Scale web/worker horizontally only after DB connection, Redis, RLS context, and job idempotency behaviour are verified under load.
- Database connection pooling must preserve transaction-local RLS context; session-level tenant state is prohibited.
- Capacity decisions use QA performance reports: dataset, concurrency, p50/p95/p99, error rate, slowest queries, queue behaviour.
- Index/partitioning changes require query-plan evidence and migration safety review; audit partitioning is measured, not speculative.
- Rate limits, pagination cap, payload limits, and query budgets remain enabled during scale-up.

---

## 12. Deployment verification checklist

- [ ] Pinned versions/lockfiles and image scan evidence recorded.
- [ ] Production config validated; DEBUG off; hosts/CORS/docs/TLS/headers correct.
- [ ] App/migration DB roles separated; RLS/grants verified; audit immutability checked.
- [ ] Migrations tested empty/populated; backup confirmed; rollback/forward-fix stated.
- [ ] Web/worker/beat versions consistent; single beat; queues healthy.
- [ ] Health/readiness, smoke, auth, tenant isolation, invitation/task/audit/platform checks pass in staging.
- [ ] Email SPF/DKIM/DMARC/provider/sandbox promotion verified.
- [ ] Logs/Sentry redaction and alerts tested without tenant/secret leakage.
- [ ] Backup restore drill and incident contacts/runbooks current.
- [ ] RTM evidence, release notes, known risks/waivers recorded.

---

## 13. Requirements traceability to operations design

| Requirement ID | Priority | Deployment/operations mapping |
|---|---|---|
| AUTH-001 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-002 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-003 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-004 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-005 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-006 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-007 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-008 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-009 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-010 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-011 | P1 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-012 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-013 | P1 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-014 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-015 | P0 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| AUTH-016 | P1 | §5 config/secrets; §8 monitoring; §10 incident runbooks |
| ORG-001 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-002 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-003 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-004 | P1 | §4 DB/RLS ops; §9 retention/purge |
| ORG-005 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-006 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-007 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-008 | P1 | §4 DB/RLS ops; §9 retention/purge |
| ORG-009 | P0 | §4 DB/RLS ops; §9 retention/purge |
| ORG-010 | P1 | §4 DB/RLS ops; §9 retention/purge |
| ORG-011 | P1 | §4 DB/RLS ops; §9 retention/purge |
| ORG-012 | P0 | §4 DB/RLS ops; §9 retention/purge |
| MEMBER-001 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-002 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-003 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-004 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-005 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-006 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-007 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-008 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-009 | P1 | §4 DB ops; §8 monitoring |
| MEMBER-010 | P0 | §4 DB ops; §8 monitoring |
| MEMBER-011 | P1 | §4 DB ops; §8 monitoring |
| MEMBER-012 | P1 | §4 DB ops; §8 monitoring |
| INV-001 | P0 | §5 email config; §7 worker ops |
| INV-002 | P0 | §5 email config; §7 worker ops |
| INV-003 | P0 | §5 email config; §7 worker ops |
| INV-004 | P0 | §5 email config; §7 worker ops |
| INV-005 | P0 | §5 email config; §7 worker ops |
| INV-006 | P1 | §5 email config; §7 worker ops |
| INV-007 | P1 | §5 email config; §7 worker ops |
| INV-008 | P0 | §5 email config; §7 worker ops |
| INV-009 | P0 | §5 email config; §7 worker ops |
| INV-010 | P0 | §5 email config; §7 worker ops |
| INV-011 | P1 | §5 email config; §7 worker ops |
| INV-012 | P0 | §5 email config; §7 worker ops |
| INV-013 | P1 | §5 email config; §7 worker ops |
| INV-014 | P0 | §5 email config; §7 worker ops |
| RBAC-001 | P0 | §5 config; §8 security monitoring |
| RBAC-002 | P0 | §5 config; §8 security monitoring |
| RBAC-003 | P0 | §5 config; §8 security monitoring |
| RBAC-004 | P0 | §5 config; §8 security monitoring |
| RBAC-005 | P0 | §5 config; §8 security monitoring |
| RBAC-006 | P1 | §5 config; §8 security monitoring |
| TASK-001 | P0 | §6 release; §8 performance monitoring |
| TASK-002 | P0 | §6 release; §8 performance monitoring |
| TASK-003 | P0 | §6 release; §8 performance monitoring |
| TASK-004 | P1 | §6 release; §8 performance monitoring |
| TASK-005 | P1 | §6 release; §8 performance monitoring |
| TASK-006 | P0 | §6 release; §8 performance monitoring |
| TASK-007 | P0 | §6 release; §8 performance monitoring |
| TASK-008 | P1 | §6 release; §8 performance monitoring |
| TASK-009 | P0 | §6 release; §8 performance monitoring |
| TASK-010 | P0 | §6 release; §8 performance monitoring |
| TASK-011 | P1 | §6 release; §8 performance monitoring |
| TASK-012 | P1 | §6 release; §8 performance monitoring |
| TASK-013 | P1 | §6 release; §8 performance monitoring |
| TASK-014 | P1 | §6 release; §8 performance monitoring |
| TASK-015 | P0 | §6 release; §8 performance monitoring |
| TASK-016 | P1 | §6 release; §8 performance monitoring |
| TASK-017 | P1 | §6 release; §8 performance monitoring |
| TASK-018 | P0 | §6 release; §8 performance monitoring |
| TASK-019 | P0 | §6 release; §8 performance monitoring |
| TASK-020 | P1 | §6 release; §8 performance monitoring |
| TASK-021 | P1 | §6 release; §8 performance monitoring |
| TASK-022 | P1 | §6 release; §8 performance monitoring |
| TASK-023 | P0 | §6 release; §8 performance monitoring |
| TASK-024 | P1 | §6 release; §8 performance monitoring |
| AUDIT-001 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-002 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-003 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-004 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-005 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-006 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-007 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-008 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-009 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-010 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-011 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-012 | P1 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-013 | P0 | §8 logging/audit retention; §9 archive/purge |
| AUDIT-014 | P1 | §8 logging/audit retention; §9 archive/purge |
| NOTIF-001 | P0 | §7 Celery/Redis/email operations |
| NOTIF-002 | P0 | §7 Celery/Redis/email operations |
| NOTIF-003 | P1 | §7 Celery/Redis/email operations |
| NOTIF-004 | P1 | §7 Celery/Redis/email operations |
| NOTIF-005 | P1 | §7 Celery/Redis/email operations |
| NOTIF-006 | P0 | §7 Celery/Redis/email operations |
| NOTIF-007 | P0 | §7 Celery/Redis/email operations |
| NOTIF-008 | P1 | §7 Celery/Redis/email operations |
| NOTIF-009 | P2 | §7 Celery/Redis/email operations |
| NOTIF-010 | P1 | §7 Celery/Redis/email operations |
| PLATFORM-001 | P0 | §8 platform monitoring; §10 runbooks |
| PLATFORM-002 | P0 | §8 platform monitoring; §10 runbooks |
| PLATFORM-003 | P1 | §8 platform monitoring; §10 runbooks |
| PLATFORM-004 | P1 | §8 platform monitoring; §10 runbooks |
| PLATFORM-005 | P0 | §8 platform monitoring; §10 runbooks |
| PLATFORM-006 | P1 | §8 platform monitoring; §10 runbooks |
| PLATFORM-007 | P0 | §8 platform monitoring; §10 runbooks |
| SEC-001 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-002 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-003 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-004 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-005 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-006 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-007 | P1 | §5 secrets/TLS/headers; §10 incident response |
| SEC-008 | P1 | §5 secrets/TLS/headers; §10 incident response |
| SEC-009 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-010 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-011 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-012 | P1 | §5 secrets/TLS/headers; §10 incident response |
| SEC-013 | P1 | §5 secrets/TLS/headers; §10 incident response |
| SEC-014 | P0 | §5 secrets/TLS/headers; §10 incident response |
| SEC-015 | P1 | §5 secrets/TLS/headers; §10 incident response |
| SEC-016 | P1 | §5 secrets/TLS/headers; §10 incident response |
| NFR-001 | P1 | §8 observability; §11 scaling/capacity |
| NFR-002 | P1 | §8 observability; §11 scaling/capacity |
| NFR-003 | P1 | §8 observability; §11 scaling/capacity |
| NFR-004 | P1 | §8 observability; §11 scaling/capacity |
| NFR-005 | P1 | §8 observability; §11 scaling/capacity |
| NFR-006 | P1 | §8 observability; §11 scaling/capacity |
| NFR-007 | P0 | §8 observability; §11 scaling/capacity |
| NFR-008 | P1 | §8 observability; §11 scaling/capacity |
| NFR-009 | P1 | §8 observability; §11 scaling/capacity |
| NFR-010 | P2 | §8 observability; §11 scaling/capacity |
| API-001 | P0 | §6 release/schema checks; §8 health |
| API-002 | P1 | §6 release/schema checks; §8 health |
| API-003 | P1 | §6 release/schema checks; §8 health |
| API-004 | P1 | §6 release/schema checks; §8 health |
| API-005 | P1 | §6 release/schema checks; §8 health |
| API-006 | P1 | §6 release/schema checks; §8 health |
| API-007 | P1 | §6 release/schema checks; §8 health |
| API-008 | P2 | §6 release/schema checks; §8 health |
| DB-001 | P0 | §4 database/migration/backup/restore |
| DB-002 | P0 | §4 database/migration/backup/restore |
| DB-003 | P0 | §4 database/migration/backup/restore |
| DB-004 | P1 | §4 database/migration/backup/restore |
| DB-005 | P1 | §4 database/migration/backup/restore |
| DB-006 | P1 | §4 database/migration/backup/restore |
| DB-007 | P1 | §4 database/migration/backup/restore |
| DB-008 | P1 | §4 database/migration/backup/restore |
| OPS-001 | P1 | §2–§12 deployment/operations controls |
| OPS-002 | P1 | §2–§12 deployment/operations controls |
| OPS-003 | P1 | §2–§12 deployment/operations controls |
| OPS-004 | P0 | §2–§12 deployment/operations controls |
| OPS-005 | P1 | §2–§12 deployment/operations controls |
| OPS-006 | P1 | §2–§12 deployment/operations controls |
| OPS-007 | P1 | §2–§12 deployment/operations controls |
| OPS-008 | P1 | §2–§12 deployment/operations controls |
| OPS-009 | P1 | §2–§12 deployment/operations controls |
| OPS-010 | P1 | §2–§12 deployment/operations controls |
| QA-001 | P0 | §6 CI/CD gates; §12 verification checklist |
| QA-002 | P0 | §6 CI/CD gates; §12 verification checklist |
| QA-003 | P0 | §6 CI/CD gates; §12 verification checklist |
| QA-004 | P0 | §6 CI/CD gates; §12 verification checklist |
| QA-005 | P1 | §6 CI/CD gates; §12 verification checklist |
| QA-006 | P1 | §6 CI/CD gates; §12 verification checklist |
| QA-007 | P0 | §6 CI/CD gates; §12 verification checklist |
| QA-008 | P1 | §6 CI/CD gates; §12 verification checklist |

---

## 14. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Environments/topology, containers, database roles/migrations/backup/restore, config/secrets, CI/CD/release/rollback, Celery/Redis/email, observability/alerting, retention/purge, incident runbooks, scaling, and deployment checklist are specified.
- Open items OI-01 to OI-05 remain explicit production decisions; portable defaults are stated without claiming hosting/email/legal readiness.
- All 175 RTM IDs appear in §13 traceability.
- No deployment, backup, restore, monitoring, scan, or production configuration is claimed as performed or verified.
- No requirement is marked implemented, tested, or verified.

---

## 15. Approval gate

This Deployment and Operations Guide was approved by the user on 26 December 2026. Step 11, Final Acceptance Testing Guide, was authorized on that approval.
