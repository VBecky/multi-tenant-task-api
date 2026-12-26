# Multi-Tenant Task Management & Audit Log API
## Development Roadmap

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS, architecture, database design, API specification, and QA specification approved by the user  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Roadmap only. No phase has started and no requirement is implemented, tested, or verified by this document.

> Dates are intentionally not promised. Phase order, dependencies, exit criteria, and relative risk are the commitment; calendar estimates require team size, availability, hosting/email decisions, and implementation-start version verification.

---

## 1. Roadmap principles

- Build tenant isolation and RBAC before task features; never add tenant features on an unproven permission foundation.
- Each phase ends with mapped tests executed and RTM evidence updated, not merely code merged.
- Audit integration is designed from the first mutation phase, even though audit retrieval completes in Phase 5.
- Security, API consistency, database constraints, and QA gates are continuous; Phases 8–10 harden and verify, they do not introduce security for the first time.
- No out-of-scope feature enters a phase without new RTM requirements and document revisions.
- A phase is not complete while its P0 tests fail, are skipped, or lack evidence.

---

## 2. Phase plan

| Phase | Name | Deliverables | Entry criteria | Exit criteria | Requirements | P0/P1 |
|---:|---|---|---|---|---:|---:|
| 0 | Foundations and engineering baseline | Repository, pinned dependencies, settings, Docker/Compose, PostgreSQL/Redis, CI, lint/pre-commit, test harness, DB roles/RLS skeleton, API error/pagination conventions, health endpoints | Approved documentation package; D-01 version verification at implementation start | Empty DB migrates; CI runs; app/worker/DB/Redis health verified; no tenant feature claimed | 8 | 3/5 |
| 1 | Identity and authentication | Custom user, registration, activation, login, JWT refresh/logout, password reset/change, profile, deactivation state, auth rate limits | Phase 0 | AUTH tests pass; token reuse/expiry/deactivation negative tests pass | 16 | 13/3 |
| 2 | Organizations, memberships, and RBAC | Organizations, memberships, owner invariant, role changes, removal/leave, tenant permission layer, RLS tenant policies | Phases 0–1 | Tenant/RBAC matrix passes; exactly-one-owner and cross-tenant tests pass | 30 | 22/8 |
| 3 | Invitations | Invitation create/list/cancel/resend/accept/reject, hashed tokens, email matching, membership creation/reactivation | Phases 1–2; email delivery foundation | Invitation lifecycle/token/email-match tests pass; duplicate/concurrent acceptance safe | 14 | 10/4 |
| 4 | Tasks | Task CRUD, assignment, state machine, filters/search/sort/pagination, version concurrency, idempotent creation, soft deletion | Phases 2–3 | Task/RBAC/tenant/state/version/idempotency tests pass; TASK-015 cross-tenant assignment rejected | 24 | 11/13 |
| 5 | Audit logging | Audit service integration for all critical mutations, organization audit list/detail, own activity, immutability/grants, secret allowlist | Phases 1–4 mutation points identified; can start alongside Phase 2 | Audit completeness/rollback/immutability/secret-absence tests pass | 14 | 7/7 |
| 6 | Email notifications and reminders | Celery email jobs, assignment/invitation/account emails, deadline reminders, delivery records, retry/idempotency | Phases 1,3,4; email provider config OI-01 | After-commit, duplicate-job, stale-state, timezone reminder tests pass | 10 | 4/5 |
| 7 | Platform administration | Platform metadata lists/details, organization/user state actions with reason/audit, metadata-only boundary | Phases 1–2,5 | Platform boundary tests pass; no tenant business-data leak | 7 | 4/3 |
| 8 | API, security, and performance hardening | OpenAPI completeness, validation/error consistency, headers/CORS, rate-limit review, query budgets, indexes, performance/security test pass | Phases 1–7 feature-complete | Schema validates 51 operations; security/performance reports meet QA gates or misses are recorded | 34 | 12/20 |
| 9 | Deployment and operations readiness | Production Docker/Gunicorn/Nginx, migration process, backups/restore, Sentry/logging, environment validation, rollback/forward-fix, runbooks | Phase 8; hosting OI-03, legal retention OI-04 | Staging deploy, migration, backup/restore, health, rollback drills pass with evidence | 10 | 1/9 |
| 10 | Acceptance and release verification | Alice/Bob/Sarah/Mallory acceptance, full regression, RTM status/evidence update, release checklist, final technical audit | Phases 0–9 | All P0 verified; P1 verified or written waiver; package/release decision recorded | 8 | 5/3 |

Requirement counts are primary completion-phase counts. Cross-cutting requirements are implemented continuously and verified in their primary phase.

---

## 3. Dependency graph

```mermaid
flowchart LR
    P0[0 Foundations] --> P1[1 Auth]
    P0 --> P2[2 Orgs/RBAC]
    P1 --> P2
    P2 --> P3[3 Invitations]
    P2 --> P4[4 Tasks]
    P3 --> P4
    P2 --> P5[5 Audit]
    P4 --> P5
    P3 --> P6[6 Notifications]
    P4 --> P6
    P5 --> P7[7 Platform]
    P6 --> P8[8 Hardening]
    P7 --> P8
    P8 --> P9[9 Operations]
    P9 --> P10[10 Acceptance]
```

Critical path: **0 → 1 → 2 → 3/4 → 5/6 → 8 → 9 → 10**. Audit service hooks start in Phase 2; email delivery foundation starts before invitation email completion; platform metadata can be prepared after Phase 5.

---

## 4. Milestones

| Milestone | Phase | Evidence required |
|---|---:|---|
| M0 Engineering baseline ready | 0 | CI, Docker, empty-DB migration, health checks |
| M1 Secure identity ready | 1 | Auth/token/deactivation test report |
| M2 Tenant boundary proven | 2 | RBAC/tenant/RLS matrix report |
| M3 Collaboration ready | 3–4 | Invitation + task workflow test report |
| M4 Accountability ready | 5–6 | Audit completeness + notification idempotency report |
| M5 Platform-safe operations | 7–8 | Platform boundary, schema, security/performance reports |
| M6 Production candidate | 9 | Staging deploy, backup/restore, rollback drill evidence |
| M7 Release decision | 10 | Acceptance report, RTM VERIFIED evidence, final audit |

---

## 5. Workstreams and parallelism

| Workstream | Phases | Parallelism rule |
|---|---|---|
| Backend domain | 1–7 | Sequential by dependency; invitations/tasks may parallelize only after Phase 2 tenant/RBAC exit |
| Database/RLS | 0,2,4,5,8 | Constraints/RLS land with each tenant table, never deferred to hardening |
| QA/security | 0–10 | Tests written with each phase; security matrix expands per endpoint |
| DevOps | 0,9 | Local/CI early; production hardening after feature-complete |
| Documentation/RTM | 0–10 | Updated in same change as behaviour; no end-of-project traceability reconstruction |

---

## 6. Open-item decision deadlines

| Open item | Needed by | Default if undecided |
|---|---|---|
| OI-01 Email provider/domain/SPF/DKIM/DMARC | Before Phase 3 email completion / Phase 6 | Provider-agnostic Celery email; staging sandbox |
| OI-02 CORS origins/email-link landing pages | Before external client integration / Phase 8 | Explicit deployment allowlist + public base URL |
| OI-03 Hosting/managed DB/Redis | Before Phase 9 | Portable Docker/Compose; verified supported versions |
| OI-04 Legal retention/erasure/legal hold | Before production/customer contracts | Audit 24 months; purge after 90 days subject to hold |
| OI-05 Real scale/load | Before Phase 8 performance sign-off | QA dataset/targets; report limits |
| OI-06 Break-glass authority | Only if scope changes | No break-glass API in v1 |
| OI-07 Same-status task behaviour | Resolved in API spec | No-op success, no version/audit change |
| OI-08 Docs URL/access | Resolved in API spec | /api/v1/schema/ and /api/v1/docs/, authenticated in production |

---

## 7. Risks and mitigations

| Risk | Phase | Mitigation / gate |
|---|---:|---|
| Tenant leak through selector/serializer/job | 2–8 | Tenant-first queries, composite FKs, RLS, matrix tests, distinctive cross-tenant fixtures |
| RBAC drift between endpoints | 2–8 | Central permissions, permission matrix tests, OpenAPI review |
| Audit gaps or secret leakage | 2–5 | Explicit audit service, allowlist, rollback/secret tests |
| Invitation token misuse | 3 | Hash, expiry, single-use locking, email match, rate limits |
| Celery duplicate/stale jobs | 6 | Idempotency keys, delivery records, tenant/state revalidation |
| Performance/N+1 at scale | 4,8 | Query budgets, indexes, seeded performance report |
| Package/version incompatibility | 0 | D-01 verification and pinning before feature work |
| Migration/rollback failure | 0,9 | Empty/existing DB migration tests, backup/restore/rollback drills |
| Scope creep | All | RTM change control; out-of-scope list enforced |

---

## 8. Definition of done

A requirement is done only when: implementation matches SRS/API/DDD; mapped primary test passes; P0 negative test passes; audit/tenant/RBAC effects are covered; OpenAPI/RTM/docs are updated; code review and CI gates pass; evidence is recorded. Only then may RTM status become `VERIFIED`.

A phase is done only when all its P0 requirements are verified, P1 requirements are verified or formally waived, phase exit criteria evidence exists, and known defects/risks are recorded.

Release is ready only when Phase 10 acceptance passes, all P0 requirements are verified, P1 waivers are written, backup/restore and rollback drills pass, and production configuration/secrets/monitoring are verified without exposing tenant data.

---

## 9. Requirement-to-phase mapping

Every requirement, including every P0 and P1 requirement, has exactly one primary completion phase below.

| Requirement ID | Priority | Primary phase | Phase name | Test ID |
|---|---|---:|---|---|
| AUTH-001 | P0 | 1 | Identity and authentication | TEST-AUTH-001 + TEST-AUTH-001-NEG |
| AUTH-002 | P0 | 1 | Identity and authentication | TEST-AUTH-002 + TEST-AUTH-002-NEG |
| AUTH-003 | P0 | 1 | Identity and authentication | TEST-AUTH-003 + TEST-AUTH-003-NEG |
| AUTH-004 | P0 | 1 | Identity and authentication | TEST-AUTH-004 + TEST-AUTH-004-NEG |
| AUTH-005 | P0 | 1 | Identity and authentication | TEST-AUTH-005 + TEST-AUTH-005-NEG |
| AUTH-006 | P0 | 1 | Identity and authentication | TEST-AUTH-006 + TEST-AUTH-006-NEG |
| AUTH-007 | P0 | 1 | Identity and authentication | TEST-AUTH-007 + TEST-AUTH-007-NEG |
| AUTH-008 | P0 | 1 | Identity and authentication | TEST-AUTH-008 + TEST-AUTH-008-NEG |
| AUTH-009 | P0 | 1 | Identity and authentication | TEST-AUTH-009 + TEST-AUTH-009-NEG |
| AUTH-010 | P0 | 1 | Identity and authentication | TEST-AUTH-010 + TEST-AUTH-010-NEG |
| AUTH-011 | P1 | 1 | Identity and authentication | TEST-AUTH-011 |
| AUTH-012 | P0 | 1 | Identity and authentication | TEST-AUTH-012 + TEST-AUTH-012-NEG |
| AUTH-013 | P1 | 1 | Identity and authentication | TEST-AUTH-013 |
| AUTH-014 | P0 | 1 | Identity and authentication | TEST-AUTH-014 + TEST-AUTH-014-NEG |
| AUTH-015 | P0 | 1 | Identity and authentication | TEST-AUTH-015 + TEST-AUTH-015-NEG |
| AUTH-016 | P1 | 1 | Identity and authentication | TEST-AUTH-016 |
| ORG-001 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-001 + TEST-ORG-001-NEG |
| ORG-002 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-002 + TEST-ORG-002-NEG |
| ORG-003 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-003 + TEST-ORG-003-NEG |
| ORG-004 | P1 | 2 | Organizations, memberships, and RBAC | TEST-ORG-004 |
| ORG-005 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-005 + TEST-ORG-005-NEG |
| ORG-006 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-006 + TEST-ORG-006-NEG |
| ORG-007 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-007 + TEST-ORG-007-NEG |
| ORG-008 | P1 | 2 | Organizations, memberships, and RBAC | TEST-ORG-008 |
| ORG-009 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-009 + TEST-ORG-009-NEG |
| ORG-010 | P1 | 2 | Organizations, memberships, and RBAC | TEST-ORG-010 |
| ORG-011 | P1 | 2 | Organizations, memberships, and RBAC | TEST-ORG-011 |
| ORG-012 | P0 | 2 | Organizations, memberships, and RBAC | TEST-ORG-012 + TEST-ORG-012-NEG |
| MEMBER-001 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-001 + TEST-MEMBER-001-NEG |
| MEMBER-002 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-002 + TEST-MEMBER-002-NEG |
| MEMBER-003 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-003 + TEST-MEMBER-003-NEG |
| MEMBER-004 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-004 + TEST-MEMBER-004-NEG |
| MEMBER-005 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-005 + TEST-MEMBER-005-NEG |
| MEMBER-006 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-006 + TEST-MEMBER-006-NEG |
| MEMBER-007 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-007 + TEST-MEMBER-007-NEG |
| MEMBER-008 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-008 + TEST-MEMBER-008-NEG |
| MEMBER-009 | P1 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-009 |
| MEMBER-010 | P0 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-010 + TEST-MEMBER-010-NEG |
| MEMBER-011 | P1 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-011 |
| MEMBER-012 | P1 | 2 | Organizations, memberships, and RBAC | TEST-MEMBER-012 |
| INV-001 | P0 | 3 | Invitations | TEST-INV-001 + TEST-INV-001-NEG |
| INV-002 | P0 | 3 | Invitations | TEST-INV-002 + TEST-INV-002-NEG |
| INV-003 | P0 | 3 | Invitations | TEST-INV-003 + TEST-INV-003-NEG |
| INV-004 | P0 | 3 | Invitations | TEST-INV-004 + TEST-INV-004-NEG |
| INV-005 | P0 | 3 | Invitations | TEST-INV-005 + TEST-INV-005-NEG |
| INV-006 | P1 | 3 | Invitations | TEST-INV-006 |
| INV-007 | P1 | 3 | Invitations | TEST-INV-007 |
| INV-008 | P0 | 3 | Invitations | TEST-INV-008 + TEST-INV-008-NEG |
| INV-009 | P0 | 3 | Invitations | TEST-INV-009 + TEST-INV-009-NEG |
| INV-010 | P0 | 3 | Invitations | TEST-INV-010 + TEST-INV-010-NEG |
| INV-011 | P1 | 3 | Invitations | TEST-INV-011 |
| INV-012 | P0 | 3 | Invitations | TEST-INV-012 + TEST-INV-012-NEG |
| INV-013 | P1 | 3 | Invitations | TEST-INV-013 |
| INV-014 | P0 | 3 | Invitations | TEST-INV-014 + TEST-INV-014-NEG |
| RBAC-001 | P0 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-001 + TEST-RBAC-001-NEG |
| RBAC-002 | P0 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-002 + TEST-RBAC-002-NEG |
| RBAC-003 | P0 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-003 + TEST-RBAC-003-NEG |
| RBAC-004 | P0 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-004 + TEST-RBAC-004-NEG |
| RBAC-005 | P0 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-005 + TEST-RBAC-005-NEG |
| RBAC-006 | P1 | 2 | Organizations, memberships, and RBAC | TEST-RBAC-006 |
| TASK-001 | P0 | 4 | Tasks | TEST-TASK-001 + TEST-TASK-001-NEG |
| TASK-002 | P0 | 4 | Tasks | TEST-TASK-002 + TEST-TASK-002-NEG |
| TASK-003 | P0 | 4 | Tasks | TEST-TASK-003 + TEST-TASK-003-NEG |
| TASK-004 | P1 | 4 | Tasks | TEST-TASK-004 |
| TASK-005 | P1 | 4 | Tasks | TEST-TASK-005 |
| TASK-006 | P0 | 4 | Tasks | TEST-TASK-006 + TEST-TASK-006-NEG |
| TASK-007 | P0 | 4 | Tasks | TEST-TASK-007 + TEST-TASK-007-NEG |
| TASK-008 | P1 | 4 | Tasks | TEST-TASK-008 |
| TASK-009 | P0 | 4 | Tasks | TEST-TASK-009 + TEST-TASK-009-NEG |
| TASK-010 | P0 | 4 | Tasks | TEST-TASK-010 + TEST-TASK-010-NEG |
| TASK-011 | P1 | 4 | Tasks | TEST-TASK-011 |
| TASK-012 | P1 | 4 | Tasks | TEST-TASK-012 |
| TASK-013 | P1 | 4 | Tasks | TEST-TASK-013 |
| TASK-014 | P1 | 4 | Tasks | TEST-TASK-014 |
| TASK-015 | P0 | 4 | Tasks | TEST-TASK-015 + TEST-TASK-015-NEG |
| TASK-016 | P1 | 4 | Tasks | TEST-TASK-016 |
| TASK-017 | P1 | 4 | Tasks | TEST-TASK-017 |
| TASK-018 | P0 | 4 | Tasks | TEST-TASK-018 + TEST-TASK-018-NEG |
| TASK-019 | P0 | 4 | Tasks | TEST-TASK-019 + TEST-TASK-019-NEG |
| TASK-020 | P1 | 4 | Tasks | TEST-TASK-020 |
| TASK-021 | P1 | 4 | Tasks | TEST-TASK-021 |
| TASK-022 | P1 | 4 | Tasks | TEST-TASK-022 |
| TASK-023 | P0 | 4 | Tasks | TEST-TASK-023 + TEST-TASK-023-NEG |
| TASK-024 | P1 | 4 | Tasks | TEST-TASK-024 |
| AUDIT-001 | P0 | 5 | Audit logging | TEST-AUDIT-001 + TEST-AUDIT-001-NEG |
| AUDIT-002 | P0 | 5 | Audit logging | TEST-AUDIT-002 + TEST-AUDIT-002-NEG |
| AUDIT-003 | P1 | 5 | Audit logging | TEST-AUDIT-003 |
| AUDIT-004 | P1 | 5 | Audit logging | TEST-AUDIT-004 |
| AUDIT-005 | P0 | 5 | Audit logging | TEST-AUDIT-005 + TEST-AUDIT-005-NEG |
| AUDIT-006 | P0 | 5 | Audit logging | TEST-AUDIT-006 + TEST-AUDIT-006-NEG |
| AUDIT-007 | P0 | 5 | Audit logging | TEST-AUDIT-007 + TEST-AUDIT-007-NEG |
| AUDIT-008 | P1 | 5 | Audit logging | TEST-AUDIT-008 |
| AUDIT-009 | P1 | 5 | Audit logging | TEST-AUDIT-009 |
| AUDIT-010 | P0 | 5 | Audit logging | TEST-AUDIT-010 + TEST-AUDIT-010-NEG |
| AUDIT-011 | P1 | 5 | Audit logging | TEST-AUDIT-011 |
| AUDIT-012 | P1 | 5 | Audit logging | TEST-AUDIT-012 |
| AUDIT-013 | P0 | 5 | Audit logging | TEST-AUDIT-013 + TEST-AUDIT-013-NEG |
| AUDIT-014 | P1 | 5 | Audit logging | TEST-AUDIT-014 |
| NOTIF-001 | P0 | 6 | Email notifications and reminders | TEST-NOTIF-001 + TEST-NOTIF-001-NEG |
| NOTIF-002 | P0 | 6 | Email notifications and reminders | TEST-NOTIF-002 + TEST-NOTIF-002-NEG |
| NOTIF-003 | P1 | 6 | Email notifications and reminders | TEST-NOTIF-003 |
| NOTIF-004 | P1 | 6 | Email notifications and reminders | TEST-NOTIF-004 |
| NOTIF-005 | P1 | 6 | Email notifications and reminders | TEST-NOTIF-005 |
| NOTIF-006 | P0 | 6 | Email notifications and reminders | TEST-NOTIF-006 + TEST-NOTIF-006-NEG |
| NOTIF-007 | P0 | 6 | Email notifications and reminders | TEST-NOTIF-007 + TEST-NOTIF-007-NEG |
| NOTIF-008 | P1 | 6 | Email notifications and reminders | TEST-NOTIF-008 |
| NOTIF-009 | P2 | 6 | Email notifications and reminders | TEST-NOTIF-009 |
| NOTIF-010 | P1 | 6 | Email notifications and reminders | TEST-NOTIF-010 |
| PLATFORM-001 | P0 | 7 | Platform administration | TEST-PLATFORM-001 + TEST-PLATFORM-001-NEG |
| PLATFORM-002 | P0 | 7 | Platform administration | TEST-PLATFORM-002 + TEST-PLATFORM-002-NEG |
| PLATFORM-003 | P1 | 7 | Platform administration | TEST-PLATFORM-003 |
| PLATFORM-004 | P1 | 7 | Platform administration | TEST-PLATFORM-004 |
| PLATFORM-005 | P0 | 7 | Platform administration | TEST-PLATFORM-005 + TEST-PLATFORM-005-NEG |
| PLATFORM-006 | P1 | 7 | Platform administration | TEST-PLATFORM-006 |
| PLATFORM-007 | P0 | 7 | Platform administration | TEST-PLATFORM-007 + TEST-PLATFORM-007-NEG |
| SEC-001 | P0 | 8 | API, security, and performance hardening | TEST-SEC-001 + TEST-SEC-001-NEG |
| SEC-002 | P0 | 8 | API, security, and performance hardening | TEST-SEC-002 + TEST-SEC-002-NEG |
| SEC-003 | P0 | 8 | API, security, and performance hardening | TEST-SEC-003 + TEST-SEC-003-NEG |
| SEC-004 | P0 | 8 | API, security, and performance hardening | TEST-SEC-004 + TEST-SEC-004-NEG |
| SEC-005 | P0 | 8 | API, security, and performance hardening | TEST-SEC-005 + TEST-SEC-005-NEG |
| SEC-006 | P0 | 8 | API, security, and performance hardening | TEST-SEC-006 + TEST-SEC-006-NEG |
| SEC-007 | P1 | 8 | API, security, and performance hardening | TEST-SEC-007 |
| SEC-008 | P1 | 8 | API, security, and performance hardening | TEST-SEC-008 |
| SEC-009 | P0 | 8 | API, security, and performance hardening | TEST-SEC-009 + TEST-SEC-009-NEG |
| SEC-010 | P0 | 8 | API, security, and performance hardening | TEST-SEC-010 + TEST-SEC-010-NEG |
| SEC-011 | P0 | 8 | API, security, and performance hardening | TEST-SEC-011 + TEST-SEC-011-NEG |
| SEC-012 | P1 | 8 | API, security, and performance hardening | TEST-SEC-012 |
| SEC-013 | P1 | 8 | API, security, and performance hardening | TEST-SEC-013 |
| SEC-014 | P0 | 8 | API, security, and performance hardening | TEST-SEC-014 + TEST-SEC-014-NEG |
| SEC-015 | P1 | 8 | API, security, and performance hardening | TEST-SEC-015 |
| SEC-016 | P1 | 8 | API, security, and performance hardening | TEST-SEC-016 |
| NFR-001 | P1 | 8 | API, security, and performance hardening | TEST-NFR-001 |
| NFR-002 | P1 | 8 | API, security, and performance hardening | TEST-NFR-002 |
| NFR-003 | P1 | 8 | API, security, and performance hardening | TEST-NFR-003 |
| NFR-004 | P1 | 8 | API, security, and performance hardening | TEST-NFR-004 |
| NFR-005 | P1 | 8 | API, security, and performance hardening | TEST-NFR-005 |
| NFR-006 | P1 | 8 | API, security, and performance hardening | TEST-NFR-006 |
| NFR-007 | P0 | 8 | API, security, and performance hardening | TEST-NFR-007 + TEST-NFR-007-NEG |
| NFR-008 | P1 | 8 | API, security, and performance hardening | TEST-NFR-008 |
| NFR-009 | P1 | 8 | API, security, and performance hardening | TEST-NFR-009 |
| NFR-010 | P2 | 8 | API, security, and performance hardening | TEST-NFR-010 |
| API-001 | P0 | 8 | API, security, and performance hardening | TEST-API-001 + TEST-API-001-NEG |
| API-002 | P1 | 8 | API, security, and performance hardening | TEST-API-002 |
| API-003 | P1 | 8 | API, security, and performance hardening | TEST-API-003 |
| API-004 | P1 | 8 | API, security, and performance hardening | TEST-API-004 |
| API-005 | P1 | 8 | API, security, and performance hardening | TEST-API-005 |
| API-006 | P1 | 8 | API, security, and performance hardening | TEST-API-006 |
| API-007 | P1 | 8 | API, security, and performance hardening | TEST-API-007 |
| API-008 | P2 | 8 | API, security, and performance hardening | TEST-API-008 |
| DB-001 | P0 | 0 | Foundations and engineering baseline | TEST-DB-001 + TEST-DB-001-NEG |
| DB-002 | P0 | 0 | Foundations and engineering baseline | TEST-DB-002 + TEST-DB-002-NEG |
| DB-003 | P0 | 0 | Foundations and engineering baseline | TEST-DB-003 + TEST-DB-003-NEG |
| DB-004 | P1 | 0 | Foundations and engineering baseline | TEST-DB-004 |
| DB-005 | P1 | 0 | Foundations and engineering baseline | TEST-DB-005 |
| DB-006 | P1 | 0 | Foundations and engineering baseline | TEST-DB-006 |
| DB-007 | P1 | 0 | Foundations and engineering baseline | TEST-DB-007 |
| DB-008 | P1 | 0 | Foundations and engineering baseline | TEST-DB-008 |
| OPS-001 | P1 | 9 | Deployment and operations readiness | TEST-OPS-001 |
| OPS-002 | P1 | 9 | Deployment and operations readiness | TEST-OPS-002 |
| OPS-003 | P1 | 9 | Deployment and operations readiness | TEST-OPS-003 |
| OPS-004 | P0 | 9 | Deployment and operations readiness | TEST-OPS-004 + TEST-OPS-004-NEG |
| OPS-005 | P1 | 9 | Deployment and operations readiness | TEST-OPS-005 |
| OPS-006 | P1 | 9 | Deployment and operations readiness | TEST-OPS-006 |
| OPS-007 | P1 | 9 | Deployment and operations readiness | TEST-OPS-007 |
| OPS-008 | P1 | 9 | Deployment and operations readiness | TEST-OPS-008 |
| OPS-009 | P1 | 9 | Deployment and operations readiness | TEST-OPS-009 |
| OPS-010 | P1 | 9 | Deployment and operations readiness | TEST-OPS-010 |
| QA-001 | P0 | 10 | Acceptance and release verification | TEST-QA-001 + TEST-QA-001-NEG |
| QA-002 | P0 | 10 | Acceptance and release verification | TEST-QA-002 + TEST-QA-002-NEG |
| QA-003 | P0 | 10 | Acceptance and release verification | TEST-QA-003 + TEST-QA-003-NEG |
| QA-004 | P0 | 10 | Acceptance and release verification | TEST-QA-004 + TEST-QA-004-NEG |
| QA-005 | P1 | 10 | Acceptance and release verification | TEST-QA-005 |
| QA-006 | P1 | 10 | Acceptance and release verification | TEST-QA-006 |
| QA-007 | P0 | 10 | Acceptance and release verification | TEST-QA-007 + TEST-QA-007-NEG |
| QA-008 | P1 | 10 | Acceptance and release verification | TEST-QA-008 |

---

## 10. Phase requirement summary

| Phase | Total | P0 | P1 | P2 |
|---:|---:|---:|---:|---:|
| 0 — Foundations and engineering baseline | 8 | 3 | 5 | 0 |
| 1 — Identity and authentication | 16 | 13 | 3 | 0 |
| 2 — Organizations, memberships, and RBAC | 30 | 22 | 8 | 0 |
| 3 — Invitations | 14 | 10 | 4 | 0 |
| 4 — Tasks | 24 | 11 | 13 | 0 |
| 5 — Audit logging | 14 | 7 | 7 | 0 |
| 6 — Email notifications and reminders | 10 | 4 | 5 | 1 |
| 7 — Platform administration | 7 | 4 | 3 | 0 |
| 8 — API, security, and performance hardening | 34 | 12 | 20 | 2 |
| 9 — Deployment and operations readiness | 10 | 1 | 9 | 0 |
| 10 — Acceptance and release verification | 8 | 5 | 3 | 0 |

---

## 11. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Phases: **11** (Phase 0 to Phase 10).
- Every requirement appears exactly once in §9 with one primary completion phase and mapped test ID.
- Every P0 requirement includes its negative test ID; every P1 requirement has a primary phase, closing the RTM roadmap-mapping gap.
- Dependencies, milestones, workstreams, open-item deadlines, risks, definition of done, and release criteria are specified.
- No calendar estimate, implementation start, test result, or production readiness is claimed.
- No requirement is marked implemented, tested, or verified.

---

## 12. Approval gate

This Development Roadmap was approved by the user on 26 December 2026. Step 8, Security Architecture Document, was authorized on that approval.
