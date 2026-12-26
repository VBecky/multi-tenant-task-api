# Multi-Tenant Task Management & Audit Log API
## AI Implementation Instructions

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Audience:** The separate AI coding agent / backend developer who will implement the approved documentation package  
**Approved inputs:** Decisions D-01 to D-24; SRS, architecture, database design, API specification, QA specification, roadmap, and security architecture approved by the user  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Instructions only. This document does not authorize skipping review gates and does not claim any code exists.

> Implement exactly the approved package. Do not invent features, endpoints, tables, roles, statuses, or security shortcuts. If documents conflict, stop and report the conflict with requirement IDs instead of silently choosing.

---

## 1. Read order and source hierarchy

Read in this order before writing code:

1. `README.md — package index, current stage, gates`
2. `11-requirements-traceability-matrix.md — central control document, 175 IDs, statuses, tests`
3. `software-requirements-specification.md — requirements, business rules, acceptance criteria`
4. `system-architecture-document.md — modules, layers, ADRs, runtime boundaries`
5. `database-design-document.md — tables, fields, constraints, indexes, RLS, transactions`
6. `rest-api-specification.md — 51 endpoint contracts, errors, pagination, examples`
7. `testing-and-qa-specification.md — 267 mapped tests, matrices, coverage gates`
8. `development-roadmap.md — Phase 0–10 order, dependencies, exit criteria`
9. `security-architecture-document.md — threat model and security controls`
10. `deployment-and-operations-guide.md — when approved, production/operations rules`
11. `final-acceptance-testing-guide.md — when approved, acceptance scenario and evidence`

Conflict hierarchy: user-approved decisions D-01 to D-24 and SRS requirement text control behaviour; RTM controls IDs/status/tests; API spec controls HTTP contract; DDD controls persistence; security architecture controls security controls; roadmap controls sequence. Report any conflict before implementing the affected requirement.

---

## 2. Non-negotiable rules

- Do not change, renumber, delete, or reuse requirement IDs. New scope requires new IDs and document updates.
- Do not mark any requirement IMPLEMENTED, TESTED, or VERIFIED without the evidence defined in §9.
- Do not add out-of-scope v1 features: frontend/mobile, attachments, analytics, webhooks, billing, realtime, custom roles, cross-organization tasks, guest access, SSO/social login, email change, in-app inbox, break-glass API.
- Do not introduce new technologies without concrete justification and approval. Approved stack is Django/DRF, PostgreSQL, Simple JWT, Redis/Celery, drf-spectacular, Pytest/Factory Boy, Ruff/pre-commit, Docker/Compose/Gunicorn/Nginx, GitHub Actions, Sentry.
- Do not invent package versions. At implementation start, verify current supported Django LTS line and companion compatibility, then pin exact versions and record evidence.
- Tenant ID never proves access. Every tenant request checks current active membership in the database.
- Cross-tenant/non-member access returns generic 404; member with insufficient role/object permission returns 403.
- Views stay thin; services own write transactions/audit; selectors own tenant-scoped reads; serializers validate shape/fields; permissions enforce role/object access.
- Django signals must not carry critical business/audit workflow.
- Audit events are explicit, same-transaction, allowlisted, and secret-free.
- Celery jobs enqueue after commit, carry IDs, revalidate tenant/state, and are idempotent.
- No raw passwords/tokens/secrets in DB beyond hashes, logs, audit, responses, broker payloads, or test fixtures committed to source.
- PostgreSQL RLS and composite FKs are required defence in depth, not optional hardening.
- Platform admin is metadata-only; no tenant task/audit/member business-data access.

---

## 3. Repository and module structure

Use the architecture document's modular-monolith structure. Expected bounded areas: accounts, organizations, memberships, invitations, tasks, audit_logs, notifications, platform, common. Each area contains only the layers it needs: models, serializers, views, permissions, services, selectors, validators, tasks, tests, urls.

Rules:

- Cross-module writes go through services; cross-module reads go through selectors or explicit service interfaces.
- Common code contains error envelope, pagination, permission bases, tenant context, idempotency helpers, and security utilities — not domain business rules.
- Tests live with their module and include requirement/test IDs in names or docstrings.
- Migrations are reviewed artifacts; never edit an applied migration to change history.
- Environment examples contain placeholder names only, never real secrets.

---

## 4. Implementation workflow

For every phase and requirement:

1. Select the next roadmap phase; list requirement IDs, endpoints, tables, tests, and exit criteria before coding.
2. Verify dependencies/versions and open items needed for that phase; record decisions/evidence.
3. Write or update mapped tests first or alongside implementation, including P0 negative tests.
4. Implement the smallest complete vertical slice: DB constraint/migration, service/selector, permission, serializer/view, audit, job/email side effect, OpenAPI.
5. Run targeted tests, then module tests, then full CI gates appropriate to the change.
6. Update RTM status/evidence, API/OpenAPI, and docs in the same change.
7. Report phase exit evidence, failures, waivers, and remaining risks. Do not start the next phase while P0 exit tests fail.

Stop and ask/report when: documents conflict; a required open item blocks production behaviour; version compatibility cannot be verified; a security control cannot be implemented as designed; a test reveals tenant leakage; migration/rollback safety is unclear; scope expansion is requested.

---

## 5. Phase-by-phase implementation instructions

### Phase 0 — Foundations

Pin verified versions; settings/env validation; Docker/Compose; PostgreSQL/Redis; CI/lint/pre-commit; test harness; DB roles/RLS skeleton; error/pagination conventions; health/readiness. Exit: empty DB migrates, CI passes, health verified.

Primary requirement IDs (8): DB-001, DB-002, DB-003, DB-004, DB-005, DB-006, DB-007, DB-008.

### Phase 1 — Authentication

Custom user; registration/activation/login/refresh/logout/reset/change/profile/deactivation; rate limits; token hashing/rotation/blacklist. Exit: AUTH primary+negative tests pass.

Primary requirement IDs (16): AUTH-001, AUTH-002, AUTH-003, AUTH-004, AUTH-005, AUTH-006, AUTH-007, AUTH-008, AUTH-009, AUTH-010, AUTH-011, AUTH-012, AUTH-013, AUTH-014, AUTH-015, AUTH-016.

### Phase 2 — Organizations, memberships, RBAC

Organizations/memberships; owner invariant; role change/remove/leave; tenant permission layer; RLS policies; audit hooks for mutations. Exit: tenant/RBAC/RLS matrix passes.

Primary requirement IDs (30): ORG-001, ORG-002, ORG-003, ORG-004, ORG-005, ORG-006, ORG-007, ORG-008, ORG-009, ORG-010, ORG-011, ORG-012, MEMBER-001, MEMBER-002, MEMBER-003, MEMBER-004, MEMBER-005, MEMBER-006, MEMBER-007, MEMBER-008, MEMBER-009, MEMBER-010, MEMBER-011, MEMBER-012, RBAC-001, RBAC-002, RBAC-003, RBAC-004, RBAC-005, RBAC-006.

### Phase 3 — Invitations

Create/list/cancel/resend/accept/reject; hashed expiring email-matched tokens; membership creation/reactivation; invitation email after commit. Exit: invitation lifecycle/token tests pass.

Primary requirement IDs (14): INV-001, INV-002, INV-003, INV-004, INV-005, INV-006, INV-007, INV-008, INV-009, INV-010, INV-011, INV-012, INV-013, INV-014.

### Phase 4 — Tasks

CRUD/assignment/state machine/filter/search/sort/pagination/version/idempotency/soft delete. Exit: task tests pass, including TASK-015 cross-tenant assignment rejection.

Primary requirement IDs (24): TASK-001, TASK-002, TASK-003, TASK-004, TASK-005, TASK-006, TASK-007, TASK-008, TASK-009, TASK-010, TASK-011, TASK-012, TASK-013, TASK-014, TASK-015, TASK-016, TASK-017, TASK-018, TASK-019, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024.

### Phase 5 — Audit logging

Audit service completion for all critical mutations; organization audit list/detail; own activity; immutability/grants; secret allowlist. Exit: audit completeness/rollback/secret tests pass.

Primary requirement IDs (14): AUDIT-001, AUDIT-002, AUDIT-003, AUDIT-004, AUDIT-005, AUDIT-006, AUDIT-007, AUDIT-008, AUDIT-009, AUDIT-010, AUDIT-011, AUDIT-012, AUDIT-013, AUDIT-014.

### Phase 6 — Notifications and reminders

Celery email jobs; assignment/account/invitation emails; deadline reminders; delivery records; retry/idempotency/timezone rules. Exit: duplicate/stale/timezone job tests pass.

Primary requirement IDs (10): NOTIF-001, NOTIF-002, NOTIF-003, NOTIF-004, NOTIF-005, NOTIF-006, NOTIF-007, NOTIF-008, NOTIF-009, NOTIF-010.

### Phase 7 — Platform administration

Metadata lists/details; organization/user state actions with reason/audit; metadata-only boundary. Exit: platform boundary tests pass.

Primary requirement IDs (7): PLATFORM-001, PLATFORM-002, PLATFORM-003, PLATFORM-004, PLATFORM-005, PLATFORM-006, PLATFORM-007.

### Phase 8 — Hardening

OpenAPI completeness; validation/error consistency; headers/CORS; rate-limit review; query budgets/indexes; performance/security pass. Exit: schema/security/performance evidence meets QA gates or misses recorded.

Primary requirement IDs (34): SEC-001, SEC-002, SEC-003, SEC-004, SEC-005, SEC-006, SEC-007, SEC-008, SEC-009, SEC-010, SEC-011, SEC-012, SEC-013, SEC-014, SEC-015, SEC-016, NFR-001, NFR-002, NFR-003, NFR-004, NFR-005, NFR-006, NFR-007, NFR-008, NFR-009, NFR-010, API-001, API-002, API-003, API-004, API-005, API-006, API-007, API-008.

### Phase 9 — Deployment and operations

Production Docker/Gunicorn/Nginx; migrations; backups/restore; Sentry/logging; env validation; rollback/forward-fix; runbooks. Exit: staging/deploy/restore/rollback drills pass.

Primary requirement IDs (10): OPS-001, OPS-002, OPS-003, OPS-004, OPS-005, OPS-006, OPS-007, OPS-008, OPS-009, OPS-010.

### Phase 10 — Acceptance and release

Alice/Bob/Sarah/Mallory acceptance; full regression; RTM evidence; release checklist; final audit. Exit: P0 verified, P1 verified/waived, release decision recorded.

Primary requirement IDs (8): QA-001, QA-002, QA-003, QA-004, QA-005, QA-006, QA-007, QA-008.

---

## 6. Coding standards

- Python/Django/DRF idiomatic code; Ruff formatting/linting and pre-commit must pass.
- Explicit types/docstrings where they clarify service boundaries; no clever hidden control flow for authorization/audit.
- No raw SQL unless justified, parameterized, tenant-scoped, and covered by tests; RLS/migration SQL is reviewed separately.
- No broad exception swallowing. Domain errors map to documented API error codes/statuses.
- No N+1 queries in list/detail serializers; add query-count tests for task/member/audit lists.
- No tenant business-data caching in v1. Redis use is broker/rate-limit/approved ephemeral state only.
- Time is timezone-aware UTC in storage; organization timezone only for reminder/reporting presentation rules.
- UUIDs for externally exposed resources; never expose sequential internal IDs as tenant/object proof.
- Serializer field allowlists only; unknown/privilege fields must not take effect.
- Comments explain why/security invariant, not obvious what. Requirement IDs in tests and critical service docstrings.

---

## 7. Database and migration instructions

- Implement DDD tables/fields/constraints/indexes exactly; justify any deviation through document revision.
- Tenant-owned tables require organization_id NOT NULL, tenant-first indexes, RLS policy, grants, and tenant tests in the same change.
- Composite FKs for task creator/assignee/completer/deleter, invitation memberships, reminder task/membership, and audit actor membership where specified.
- App role non-owner/no BYPASSRLS/no audit update-delete; migration role separate.
- Test migrations from empty DB and representative populated DB; document rollback/forward-fix for irreversible changes.
- Backfills are batched, idempotent, observable, and separated from schema changes where risk requires it.

---

## 8. API, security, and background-job instructions

- Implement only the 51 API-spec operations. Any new endpoint requires SRS/RTM/API/QA/security updates first.
- Authorization order, error envelope, pagination cap, filter/sort allowlists, idempotency, task version, same-status no-op, and docs authentication follow the API spec exactly.
- Security controls follow the security architecture: token lifetimes, hashed single-use tokens, rate limits, headers/CORS, secret redaction, platform boundary, audit allowlist.
- Celery jobs: after commit, IDs only where avoidable, revalidate tenant/state, idempotent delivery records, safe retry, no raw-token persistence in Redis/logs.
- Email links use configured public base URL; sender domain authentication is a production gate.

---

## 9. Testing, RTM status, and evidence

- Implement the QA catalogue: 175 primary tests + 92 P0 negative/security tests, with test IDs traceable in names/docstrings.
- Use real PostgreSQL for constraint/transaction/locking/RLS tests. Mock external email/provider boundaries; include broker integration subset.
- Coverage gates: P0 mapping 100%, P1 mapping 100%, line ≥90%, branch ≥85%, services/permissions/security ≥95% target, schema/migration/secret/performance gates per QA spec.
- Status rules: `DESIGNED` = documented; `IMPLEMENTED` = code exists; `TESTED` = mapped tests executed; `VERIFIED` = executed tests pass against acceptance criteria with evidence; `BLOCKED` = cannot proceed with reason.
- Evidence record: requirement ID, test IDs, commit/build, environment, command/job, result, date, reviewer/waiver if any.
- A failing/skipped P0 test blocks phase exit/release. P1 waiver requires written product-owner decision, risk, and follow-up.

---

## 10. Pull request / change checklist

- [ ] Requirement IDs and phase listed; no unapproved scope added.
- [ ] Endpoint/table/permission/audit/job effects match approved documents.
- [ ] Tenant isolation and RBAC negative tests included for new/changed tenant paths.
- [ ] DB constraints/RLS/indexes/migration safety reviewed.
- [ ] Audit event and secret-absence checked for mutations.
- [ ] OpenAPI schema updated/validated; error/status/pagination contract checked.
- [ ] Targeted + module + CI tests run with results reported honestly.
- [ ] RTM status/evidence and docs updated in same change.
- [ ] No secrets, raw tokens, production data, or fake test results committed.
- [ ] Rollback/forward-fix and operational impact stated for deployment-affecting changes.

---

## 11. Handoff report format

Every phase handoff must report:

- Phase and requirement IDs completed / blocked / waived.
- Files/modules/endpoints/tables changed.
- Tests executed with exact commands/job links and pass/fail counts.
- Coverage/security/performance evidence where applicable.
- RTM status changes with evidence links.
- Open items, risks, defects, and decisions needed.
- What was not implemented/tested/verified — explicitly, without optimistic wording.

---

## 12. Requirement-to-instruction mapping

| Requirement ID | Priority | Primary phase | Instruction focus | Test ID |
|---|---|---:|---|---|
| AUTH-001 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-001 + TEST-AUTH-001-NEG |
| AUTH-002 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-002 + TEST-AUTH-002-NEG |
| AUTH-003 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-003 + TEST-AUTH-003-NEG |
| AUTH-004 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-004 + TEST-AUTH-004-NEG |
| AUTH-005 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-005 + TEST-AUTH-005-NEG |
| AUTH-006 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-006 + TEST-AUTH-006-NEG |
| AUTH-007 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-007 + TEST-AUTH-007-NEG |
| AUTH-008 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-008 + TEST-AUTH-008-NEG |
| AUTH-009 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-009 + TEST-AUTH-009-NEG |
| AUTH-010 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-010 + TEST-AUTH-010-NEG |
| AUTH-011 | P1 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-011 |
| AUTH-012 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-012 + TEST-AUTH-012-NEG |
| AUTH-013 | P1 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-013 |
| AUTH-014 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-014 + TEST-AUTH-014-NEG |
| AUTH-015 | P0 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-015 + TEST-AUTH-015-NEG |
| AUTH-016 | P1 | 1 — Authentication | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUTH-016 |
| ORG-001 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-001 + TEST-ORG-001-NEG |
| ORG-002 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-002 + TEST-ORG-002-NEG |
| ORG-003 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-003 + TEST-ORG-003-NEG |
| ORG-004 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-004 |
| ORG-005 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-005 + TEST-ORG-005-NEG |
| ORG-006 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-006 + TEST-ORG-006-NEG |
| ORG-007 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-007 + TEST-ORG-007-NEG |
| ORG-008 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-008 |
| ORG-009 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-009 + TEST-ORG-009-NEG |
| ORG-010 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-010 |
| ORG-011 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-011 |
| ORG-012 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-ORG-012 + TEST-ORG-012-NEG |
| MEMBER-001 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-001 + TEST-MEMBER-001-NEG |
| MEMBER-002 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-002 + TEST-MEMBER-002-NEG |
| MEMBER-003 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-003 + TEST-MEMBER-003-NEG |
| MEMBER-004 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-004 + TEST-MEMBER-004-NEG |
| MEMBER-005 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-005 + TEST-MEMBER-005-NEG |
| MEMBER-006 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-006 + TEST-MEMBER-006-NEG |
| MEMBER-007 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-007 + TEST-MEMBER-007-NEG |
| MEMBER-008 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-008 + TEST-MEMBER-008-NEG |
| MEMBER-009 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-009 |
| MEMBER-010 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-010 + TEST-MEMBER-010-NEG |
| MEMBER-011 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-011 |
| MEMBER-012 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-MEMBER-012 |
| INV-001 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-001 + TEST-INV-001-NEG |
| INV-002 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-002 + TEST-INV-002-NEG |
| INV-003 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-003 + TEST-INV-003-NEG |
| INV-004 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-004 + TEST-INV-004-NEG |
| INV-005 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-005 + TEST-INV-005-NEG |
| INV-006 | P1 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-006 |
| INV-007 | P1 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-007 |
| INV-008 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-008 + TEST-INV-008-NEG |
| INV-009 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-009 + TEST-INV-009-NEG |
| INV-010 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-010 + TEST-INV-010-NEG |
| INV-011 | P1 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-011 |
| INV-012 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-012 + TEST-INV-012-NEG |
| INV-013 | P1 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-013 |
| INV-014 | P0 | 3 — Invitations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-INV-014 + TEST-INV-014-NEG |
| RBAC-001 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-001 + TEST-RBAC-001-NEG |
| RBAC-002 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-002 + TEST-RBAC-002-NEG |
| RBAC-003 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-003 + TEST-RBAC-003-NEG |
| RBAC-004 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-004 + TEST-RBAC-004-NEG |
| RBAC-005 | P0 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-005 + TEST-RBAC-005-NEG |
| RBAC-006 | P1 | 2 — Organizations/RBAC | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-RBAC-006 |
| TASK-001 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-001 + TEST-TASK-001-NEG |
| TASK-002 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-002 + TEST-TASK-002-NEG |
| TASK-003 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-003 + TEST-TASK-003-NEG |
| TASK-004 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-004 |
| TASK-005 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-005 |
| TASK-006 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-006 + TEST-TASK-006-NEG |
| TASK-007 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-007 + TEST-TASK-007-NEG |
| TASK-008 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-008 |
| TASK-009 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-009 + TEST-TASK-009-NEG |
| TASK-010 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-010 + TEST-TASK-010-NEG |
| TASK-011 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-011 |
| TASK-012 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-012 |
| TASK-013 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-013 |
| TASK-014 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-014 |
| TASK-015 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-015 + TEST-TASK-015-NEG |
| TASK-016 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-016 |
| TASK-017 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-017 |
| TASK-018 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-018 + TEST-TASK-018-NEG |
| TASK-019 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-019 + TEST-TASK-019-NEG |
| TASK-020 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-020 |
| TASK-021 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-021 |
| TASK-022 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-022 |
| TASK-023 | P0 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-023 + TEST-TASK-023-NEG |
| TASK-024 | P1 | 4 — Tasks | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-TASK-024 |
| AUDIT-001 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-001 + TEST-AUDIT-001-NEG |
| AUDIT-002 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-002 + TEST-AUDIT-002-NEG |
| AUDIT-003 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-003 |
| AUDIT-004 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-004 |
| AUDIT-005 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-005 + TEST-AUDIT-005-NEG |
| AUDIT-006 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-006 + TEST-AUDIT-006-NEG |
| AUDIT-007 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-007 + TEST-AUDIT-007-NEG |
| AUDIT-008 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-008 |
| AUDIT-009 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-009 |
| AUDIT-010 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-010 + TEST-AUDIT-010-NEG |
| AUDIT-011 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-011 |
| AUDIT-012 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-012 |
| AUDIT-013 | P0 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-013 + TEST-AUDIT-013-NEG |
| AUDIT-014 | P1 | 5 — Audit | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-AUDIT-014 |
| NOTIF-001 | P0 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-001 + TEST-NOTIF-001-NEG |
| NOTIF-002 | P0 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-002 + TEST-NOTIF-002-NEG |
| NOTIF-003 | P1 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-003 |
| NOTIF-004 | P1 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-004 |
| NOTIF-005 | P1 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-005 |
| NOTIF-006 | P0 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-006 + TEST-NOTIF-006-NEG |
| NOTIF-007 | P0 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-007 + TEST-NOTIF-007-NEG |
| NOTIF-008 | P1 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-008 |
| NOTIF-009 | P2 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-009 |
| NOTIF-010 | P1 | 6 — Notifications | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NOTIF-010 |
| PLATFORM-001 | P0 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-001 + TEST-PLATFORM-001-NEG |
| PLATFORM-002 | P0 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-002 + TEST-PLATFORM-002-NEG |
| PLATFORM-003 | P1 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-003 |
| PLATFORM-004 | P1 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-004 |
| PLATFORM-005 | P0 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-005 + TEST-PLATFORM-005-NEG |
| PLATFORM-006 | P1 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-006 |
| PLATFORM-007 | P0 | 7 — Platform | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-PLATFORM-007 + TEST-PLATFORM-007-NEG |
| SEC-001 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-001 + TEST-SEC-001-NEG |
| SEC-002 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-002 + TEST-SEC-002-NEG |
| SEC-003 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-003 + TEST-SEC-003-NEG |
| SEC-004 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-004 + TEST-SEC-004-NEG |
| SEC-005 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-005 + TEST-SEC-005-NEG |
| SEC-006 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-006 + TEST-SEC-006-NEG |
| SEC-007 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-007 |
| SEC-008 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-008 |
| SEC-009 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-009 + TEST-SEC-009-NEG |
| SEC-010 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-010 + TEST-SEC-010-NEG |
| SEC-011 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-011 + TEST-SEC-011-NEG |
| SEC-012 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-012 |
| SEC-013 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-013 |
| SEC-014 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-014 + TEST-SEC-014-NEG |
| SEC-015 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-015 |
| SEC-016 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-SEC-016 |
| NFR-001 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-001 |
| NFR-002 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-002 |
| NFR-003 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-003 |
| NFR-004 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-004 |
| NFR-005 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-005 |
| NFR-006 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-006 |
| NFR-007 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-007 + TEST-NFR-007-NEG |
| NFR-008 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-008 |
| NFR-009 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-009 |
| NFR-010 | P2 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-NFR-010 |
| API-001 | P0 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-001 + TEST-API-001-NEG |
| API-002 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-002 |
| API-003 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-003 |
| API-004 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-004 |
| API-005 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-005 |
| API-006 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-006 |
| API-007 | P1 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-007 |
| API-008 | P2 | 8 — Hardening | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-API-008 |
| DB-001 | P0 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-001 + TEST-DB-001-NEG |
| DB-002 | P0 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-002 + TEST-DB-002-NEG |
| DB-003 | P0 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-003 + TEST-DB-003-NEG |
| DB-004 | P1 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-004 |
| DB-005 | P1 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-005 |
| DB-006 | P1 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-006 |
| DB-007 | P1 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-007 |
| DB-008 | P1 | 0 — Foundations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-DB-008 |
| OPS-001 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-001 |
| OPS-002 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-002 |
| OPS-003 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-003 |
| OPS-004 | P0 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-004 + TEST-OPS-004-NEG |
| OPS-005 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-005 |
| OPS-006 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-006 |
| OPS-007 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-007 |
| OPS-008 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-008 |
| OPS-009 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-009 |
| OPS-010 | P1 | 9 — Operations | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-OPS-010 |
| QA-001 | P0 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-001 + TEST-QA-001-NEG |
| QA-002 | P0 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-002 + TEST-QA-002-NEG |
| QA-003 | P0 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-003 + TEST-QA-003-NEG |
| QA-004 | P0 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-004 + TEST-QA-004-NEG |
| QA-005 | P1 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-005 |
| QA-006 | P1 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-006 |
| QA-007 | P0 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-007 + TEST-QA-007-NEG |
| QA-008 | P1 | 10 — Acceptance | Implement per SRS/API/DDD/security; phase exit evidence required | TEST-QA-008 |

---

## 13. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Read order, source hierarchy, non-negotiable rules, repository/module structure, workflow, phase instructions, coding standards, DB/migration, API/security/jobs, testing/RTM evidence, PR checklist, stop conditions, and handoff format are specified.
- Every requirement appears in §12 with primary phase and mapped test ID; P0 rows include negative test IDs.
- Instructions preserve approved scope, stack, tenant/RBAC/audit/platform rules, and review gates.
- No application code, model, serializer, view, migration, endpoint, test result, or implementation claim is included.
- No requirement is marked implemented, tested, or verified.

---

## 14. Approval gate

These AI Implementation Instructions were approved by the user on 26 December 2026. Step 10, Deployment and Operations Guide, was authorized on that approval.
