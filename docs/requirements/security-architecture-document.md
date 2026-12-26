# Multi-Tenant Task Management & Audit Log API
## Security Architecture Document

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS, architecture, database design, API specification, QA specification, and roadmap approved by the user  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Security design only. No control is implemented, tested, penetration-tested, or verified by this document.

> Security claims in this package are design requirements until executed tests, configuration review, and deployment evidence prove them.

---

## 1. Security objectives

- Prevent cross-tenant disclosure or modification, including through lists, search, jobs, logs, errors, and platform tools.
- Ensure only verified, active users with current active membership and sufficient role can perform tenant actions.
- Protect credentials, tokens, invitations, audit history, backups, and operational secrets.
- Make critical actions attributable through immutable, secret-free audit events.
- Fail closed: missing tenant context, invalid token, stale membership, or ambiguous authorization denies access.
- Limit blast radius through least-privilege database/runtime roles, metadata-only platform access, and no break-glass API in v1.

---

## 2. Assets, actors, and trust boundaries

| Asset | Protection need |
|---|---|
| User credentials/password hashes | Confidentiality, integrity, brute-force resistance |
| Access/refresh/activation/reset/invitation tokens | Confidentiality, expiry, single-use/rotation, revocation |
| Organization membership/role data | Tenant confidentiality, authorization integrity |
| Tasks and descriptions | Tenant confidentiality/integrity/availability |
| Audit logs | Integrity, completeness, tenant confidentiality, retention |
| Email delivery data | Confidentiality, anti-spoofing, no token leakage |
| Database/backups | Confidentiality, integrity, recoverability, access control |
| Redis/Celery payloads | Integrity, tenant revalidation, no secret persistence |
| Secrets/configuration | Confidentiality, rotation, least privilege |
| Logs/monitoring data | Redaction, access control, correlation without tenant payload leakage |

Actors: anonymous attacker, unverified user, member, admin, owner, removed/left member, dual-role user, platform admin, Celery worker, email provider, operator, dependency/supply-chain attacker.

Trust boundaries: client ↔ Nginx/API; API ↔ PostgreSQL; API/worker ↔ Redis/Celery; worker ↔ email provider; operator ↔ deployment/backups/monitoring; platform admin ↔ tenant data boundary.

```mermaid
flowchart LR
    Client -->|HTTPS Bearer JWT| API[Django/DRF API]
    API -->|least-privilege app role + RLS| DB[(PostgreSQL)]
    API -->|after-commit jobs| Redis[(Redis/Celery)]
    Redis --> Worker[Celery worker]
    Worker -->|revalidate tenant/state| DB
    Worker -->|TLS| Email[Email provider]
    Platform[Platform admin] -->|metadata only| API
    Operator -->|controlled deploy/backup| Infra[Docker / backups / monitoring]
```

---

## 3. Threat model

| ID | Threat | Example | Primary controls | Verification |
|---|---|---|---|---|
| T-01 | Cross-tenant read/write | Mallory uses Organization A task ID | Membership check, tenant-scoped selectors, composite FKs, RLS, generic 404 | Tenant matrix + RLS tests |
| T-02 | Privilege escalation | Member invites admin or changes own role | Central RBAC, object rules, owner protection, privilege-field rejection | Permission matrix tests |
| T-03 | Credential brute force / enumeration | Login/reset probing | Rate limits, generic errors, password policy/hash, monitoring | Auth negative/rate-limit tests |
| T-04 | Token theft/reuse | Replay refresh/invitation/reset token | Short access life, rotation/blacklist, hash/expiry/single-use, email match | Token lifecycle tests |
| T-05 | Stale access after removal/deactivation | Removed member uses unexpired JWT | DB membership/account check every tenant request | Stale-token tests |
| T-06 | Platform-admin bypass | Platform admin reads tenant tasks/audit | Metadata-only serializers/selectors, reason/audit, no break-glass API | Platform boundary tests |
| T-07 | Audit tampering/gaps/secrets | Update audit row or log raw token | Append-only grants, same-transaction audit, allowlist/redaction | Audit immutability/secret tests |
| T-08 | Injection / mass assignment | SQL/JSON payload sets is_platform_admin | ORM parameterization, serializer allowlists, unknown-field rejection | API security tests |
| T-09 | Job payload tampering / stale job | Celery job sends wrong-tenant email | IDs only, revalidation, idempotency, broker access control | Background security tests |
| T-10 | Email spoofing/token leak | Fake invitation/reset email | SPF/DKIM/DMARC, TLS, hashed tokens, safe links/base URL | Email config review + delivery tests |
| T-11 | Denial of service / resource exhaustion | Huge page/search/payload, auth flood | Pagination cap, payload limits, rate limits, query budgets, timeouts | Performance/abuse tests |
| T-12 | Secret/backup disclosure | Leaked env/backup/log | Secret management, encryption/access control, redaction, rotation | Secret scan, restore/access review |
| T-13 | Dependency/supply-chain compromise | Vulnerable package/image | Pinning, scanning, minimal images, update process | CI dependency/image scans |
| T-14 | Concurrency integrity failure | Two owners, duplicate membership/task | Transactions, locking, unique constraints, version/idempotency | Concurrency tests |

STRIDE coverage: spoofing (auth/token/email), tampering (RBAC/DB/audit/jobs), repudiation (audit), information disclosure (tenant/platform/log boundaries), denial of service (rate/pagination/query limits), elevation of privilege (RBAC/mass assignment/platform boundary).

---

## 4. Security principles

- Deny by default; explicit permission for every endpoint and object action.
- Tenant ID identifies the requested tenant; it never proves access.
- Authorization uses current database membership/role, never JWT role claims alone.
- Defence in depth: API permission → service rule → selector scoping → DB constraint/composite FK → RLS.
- Least privilege for users, platform admins, DB roles, workers, operators, and CI credentials.
- Secrets and raw tokens never appear in responses, audit, logs, analytics, or error messages.
- Security failures return safe generic errors and create security telemetry without tenant payload.

---

## 5. Identity, credentials, and tokens

### 5.1 Passwords and account recovery

- Email is the sole login identifier, normalized and unique case-insensitively.
- Password minimum 12 characters plus SRS policy; stored only as a strong Django password hash.
- Login/reset/registration responses avoid account enumeration; auth endpoints are rate-limited.
- Password reset/change revokes refresh tokens as specified; current-password proof is required for authenticated change.

### 5.2 JWT access and refresh tokens

- Access token lifetime 15 minutes; refresh token lifetime 7 days, rotating, predecessor blacklisted.
- Logout blacklists the presented refresh token. Already-issued access tokens remain technically valid until expiry, but account/membership state checks block deactivated/removed access on protected tenant endpoints.
- JWT signing key/secret is environment-managed, rotatable, and never committed or logged.
- Token claims contain only necessary identity/expiry/type data; organization role is not authoritative from claims.

### 5.3 Activation and reset tokens

- Cryptographically random, hashed at rest, single-use, expiring: activation 24 hours, reset 1 hour.
- Resend/reissue supersedes prior token; consumption is transactional/locked.

### 5.4 Invitation tokens

- Cryptographically random, hashed at rest, 7-day expiry, single-use, intended role admin/member only.
- Acceptance requires authenticated verified user whose email exactly matches invited email.
- Raw invitation token appears only in the invitation email/link flow, never in API responses, DB, audit, or logs.

---

## 6. Authorization and tenant isolation

### 6.1 Authorization order

Authenticate → resolve organization + active membership (generic 404) → organization state → role (403) → tenant-scoped object (generic 404) → object rule (403) → validation/business/version/idempotency (400/409/422).

### 6.2 RBAC rules

- Roles are per organization: owner, admin, member. Platform admin is separate and grants no membership.
- Nobody promotes/changes their own role; admin cannot modify/remove/demote owner; exactly one active owner.
- Members view all organization tasks; editing/assignment/deletion is restricted to created/assigned rules in the SRS/API spec.
- Owner/admin view full organization audit; members view own activity only.

### 6.3 Tenant isolation layers

| Layer | Control |
|---|---|
| URL/routing | Tenant context explicit in organization-nested URLs |
| Authentication | Active verified account state checked |
| Permission | Active membership in requested organization required |
| Service | Business rules validate actor/target/task membership tenant |
| Selector | Every tenant query filters organization_id first |
| Serializer | Allowlisted fields; tenant/privilege fields cannot be injected |
| Database | organization_id NOT NULL, composite FKs, unique/check constraints |
| RLS | Transaction-local tenant context; missing context fails closed; app role no BYPASSRLS |
| Jobs/email | Organization/resource IDs revalidated before send |
| Logs/audit/errors | No cross-tenant payload; generic 404 for non-member/cross-tenant object |

### 6.4 Platform boundary

- Platform endpoints return metadata/counts only; no task titles/descriptions, audit details, invitation tokens, or member business data.
- Platform organization/user state changes require reason and platform audit event.
- Django admin, if enabled in production, is privileged platform access with equivalent restrictions and auditing; it is not a tenant-support back door.
- No break-glass tenant-data API in v1. Any future break-glass requires new requirements, approval authority, time limit, audit, and tenant notification policy.

---

## 7. Database security

- Application DB role: non-owner, least privilege, no BYPASSRLS, no audit update/delete grant.
- Migration role: schema owner for controlled migrations only; credentials unavailable to web/worker runtime.
- PostgreSQL Row-Level Security (RLS) enabled on tenant-owned tables before production; tenant context transaction-local, never session-level.
- Composite FKs prevent task/invitation/reminder/audit membership references crossing tenants.
- Backups encrypted/access-controlled, restore-tested, retained under OI-04 legal rules.
- Direct DB access is operator-only, audited by infrastructure controls, and never a substitute for API authorization.

---

## 8. API and transport security

- HTTPS/TLS in production; HTTP redirects or is disabled according to deployment design; secure proxy/header configuration reviewed.
- CORS explicit allowlist from deployment configuration; no wildcard with credentials.
- Security headers: HSTS, X-Content-Type-Options, frame protection, referrer policy, and content-security policy appropriate to API/docs.
- JSON body size limits, pagination cap 100, filter/sort allowlists, UUID/enum/date validation, unknown/privilege field rejection.
- Error envelope contains safe code/message/fields/request_id only; no stack/SQL/secret/tenant existence leak.
- Rate limits for auth/token/invitation-resend abuse; 429 with Retry-After where practical.
- OpenAPI/Swagger authenticated by default in production; schema contains no tenant data or secrets.
- Idempotency-Key and task version checks protect retry/concurrency integrity; they are not authorization substitutes.

---

## 9. Celery, Redis, and email security

- Jobs enqueue after DB commit and carry organization/resource IDs, not tenant payload snapshots where avoidable.
- Worker revalidates organization, membership, task/invitation/account state, and recipient before sending.
- Reminder/email delivery records and unique keys make retries idempotent; duplicate jobs do not duplicate email.
- Redis/broker access is authenticated/network-restricted; Redis is not authoritative business storage.
- Raw activation/reset/invitation tokens must not persist unnecessarily in broker payloads/logs. Detailed implementation must choose a reviewed token-delivery design: either short-lived encrypted payload, DB-backed delivery record consumed by worker, or synchronous email composition with async send boundary that does not expose raw token in logs/Redis.
- Email provider uses TLS; sender domain requires SPF/DKIM/DMARC before production (OI-01). Links use configured public base URL and expire with their tokens.

---

## 10. Audit, logging, and monitoring security

- Business audit events are created explicitly in the same transaction as the mutation; failed/rolled-back mutations create no false success event.
- Audit old/new/metadata use allowlists; passwords, raw tokens, authorization headers, secrets, and full sensitive payloads are prohibited.
- Application role can insert/select scoped audit rows only; no normal update/delete path.
- Technical logs are structured, correlation-ID based, redacted, access-controlled, and retained separately from audit logs.
- Security telemetry covers auth failures, rate limits, cross-tenant denials, platform actions, token reuse, RLS/DB errors, and job failures without tenant payload.
- Sentry/error reporting must scrub authorization headers, passwords, tokens, request bodies with secrets, and tenant-sensitive fields.

---

## 11. Deployment, secrets, and operations security

- Secrets come from environment/secret manager, never source control, images, logs, or documentation examples with real values.
- Dependency versions are verified/pinned at implementation start; CI runs dependency, secret, and container-image scanning.
- Docker images run as non-root where practical, with minimal base image and no build secrets in final layers.
- Gunicorn/Nginx timeouts, body limits, TLS, proxy trust, and forwarded-header handling are explicitly configured/reviewed.
- CI credentials are least-privilege; production deploy requires protected branch/review and migration/backup checks.
- Health/readiness endpoints expose no tenant/user/secret data.
- Incident response covers credential/token compromise, tenant leak, audit gap, email compromise, backup exposure, and dependency vulnerability: contain, revoke/rotate, preserve audit, assess tenant impact, notify according to legal/product policy, and add regression tests.

---

## 12. Security testing and release gates

- QA catalogue negative/security tests for all 92 P0 requirements must pass before release.
- Tenant/RBAC matrix, RLS fail-closed, composite FK, token lifecycle, platform boundary, audit secret/immutability, rate-limit, mass-assignment, and job revalidation tests are release gates.
- Schema, dependency, secret, and image scans must pass or have written risk acceptance.
- Performance/abuse tests verify pagination/query/rate-limit protections under documented load.
- Backup/restore and rollback drills verify recoverability without exposing tenant data.
- No production security claim is made from design alone; evidence is recorded in the RTM.

---

## 13. Residual risks and open security decisions

| Risk/decision | Status | Required action |
|---|---|---|
| Email provider/domain authentication OI-01 | Open | Decide before production email; configure SPF/DKIM/DMARC |
| CORS/client origins OI-02 | Open | Explicit allowlist before external clients |
| Hosting/managed services OI-03 | Open | Verify encryption, network, backup, access controls |
| Legal retention/erasure OI-04 | Open | Confirm audit/purge/anonymization obligations |
| Scale/DoS profile OI-05 | Open | Measure under QA load; tune limits/indexes |
| Break-glass OI-06 | Closed for v1 | No API; future scope requires new design |
| Raw token in async email path | Design constraint | Choose reviewed delivery design in implementation; test Redis/logs absence |
| Access token after logout | Accepted limitation | 15-minute expiry + account/membership DB checks; document to clients |

---

## 14. Requirements traceability to security design

| Requirement ID | Priority | Security architecture mapping |
|---|---|---|
| AUTH-001 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-002 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-003 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-004 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-005 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-006 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-007 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-008 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-009 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-010 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-011 | P1 | §5 identity/token controls; §12 security tests |
| AUTH-012 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-013 | P1 | §5 identity/token controls; §12 security tests |
| AUTH-014 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-015 | P0 | §5 identity/token controls; §12 security tests |
| AUTH-016 | P1 | §5 identity/token controls; §12 security tests |
| ORG-001 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-002 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-003 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-004 | P1 | §6 tenant/RBAC controls; §7 data protection |
| ORG-005 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-006 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-007 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-008 | P1 | §6 tenant/RBAC controls; §7 data protection |
| ORG-009 | P0 | §6 tenant/RBAC controls; §7 data protection |
| ORG-010 | P1 | §6 tenant/RBAC controls; §7 data protection |
| ORG-011 | P1 | §6 tenant/RBAC controls; §7 data protection |
| ORG-012 | P0 | §6 tenant/RBAC controls; §7 data protection |
| MEMBER-001 | P0 | §6 membership/RBAC controls |
| MEMBER-002 | P0 | §6 membership/RBAC controls |
| MEMBER-003 | P0 | §6 membership/RBAC controls |
| MEMBER-004 | P0 | §6 membership/RBAC controls |
| MEMBER-005 | P0 | §6 membership/RBAC controls |
| MEMBER-006 | P0 | §6 membership/RBAC controls |
| MEMBER-007 | P0 | §6 membership/RBAC controls |
| MEMBER-008 | P0 | §6 membership/RBAC controls |
| MEMBER-009 | P1 | §6 membership/RBAC controls |
| MEMBER-010 | P0 | §6 membership/RBAC controls |
| MEMBER-011 | P1 | §6 membership/RBAC controls |
| MEMBER-012 | P1 | §6 membership/RBAC controls |
| INV-001 | P0 | §5.4 invitation token controls; §9 email security |
| INV-002 | P0 | §5.4 invitation token controls; §9 email security |
| INV-003 | P0 | §5.4 invitation token controls; §9 email security |
| INV-004 | P0 | §5.4 invitation token controls; §9 email security |
| INV-005 | P0 | §5.4 invitation token controls; §9 email security |
| INV-006 | P1 | §5.4 invitation token controls; §9 email security |
| INV-007 | P1 | §5.4 invitation token controls; §9 email security |
| INV-008 | P0 | §5.4 invitation token controls; §9 email security |
| INV-009 | P0 | §5.4 invitation token controls; §9 email security |
| INV-010 | P0 | §5.4 invitation token controls; §9 email security |
| INV-011 | P1 | §5.4 invitation token controls; §9 email security |
| INV-012 | P0 | §5.4 invitation token controls; §9 email security |
| INV-013 | P1 | §5.4 invitation token controls; §9 email security |
| INV-014 | P0 | §5.4 invitation token controls; §9 email security |
| RBAC-001 | P0 | §6 authorization model and permission matrix |
| RBAC-002 | P0 | §6 authorization model and permission matrix |
| RBAC-003 | P0 | §6 authorization model and permission matrix |
| RBAC-004 | P0 | §6 authorization model and permission matrix |
| RBAC-005 | P0 | §6 authorization model and permission matrix |
| RBAC-006 | P1 | §6 authorization model and permission matrix |
| TASK-001 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-002 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-003 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-004 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-005 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-006 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-007 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-008 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-009 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-010 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-011 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-012 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-013 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-014 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-015 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-016 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-017 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-018 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-019 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-020 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-021 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-022 | P1 | §6 object authorization; §7 integrity/concurrency |
| TASK-023 | P0 | §6 object authorization; §7 integrity/concurrency |
| TASK-024 | P1 | §6 object authorization; §7 integrity/concurrency |
| AUDIT-001 | P0 | §10 audit/logging controls |
| AUDIT-002 | P0 | §10 audit/logging controls |
| AUDIT-003 | P1 | §10 audit/logging controls |
| AUDIT-004 | P1 | §10 audit/logging controls |
| AUDIT-005 | P0 | §10 audit/logging controls |
| AUDIT-006 | P0 | §10 audit/logging controls |
| AUDIT-007 | P0 | §10 audit/logging controls |
| AUDIT-008 | P1 | §10 audit/logging controls |
| AUDIT-009 | P1 | §10 audit/logging controls |
| AUDIT-010 | P0 | §10 audit/logging controls |
| AUDIT-011 | P1 | §10 audit/logging controls |
| AUDIT-012 | P1 | §10 audit/logging controls |
| AUDIT-013 | P0 | §10 audit/logging controls |
| AUDIT-014 | P1 | §10 audit/logging controls |
| NOTIF-001 | P0 | §9 Celery/Redis/email controls |
| NOTIF-002 | P0 | §9 Celery/Redis/email controls |
| NOTIF-003 | P1 | §9 Celery/Redis/email controls |
| NOTIF-004 | P1 | §9 Celery/Redis/email controls |
| NOTIF-005 | P1 | §9 Celery/Redis/email controls |
| NOTIF-006 | P0 | §9 Celery/Redis/email controls |
| NOTIF-007 | P0 | §9 Celery/Redis/email controls |
| NOTIF-008 | P1 | §9 Celery/Redis/email controls |
| NOTIF-009 | P2 | §9 Celery/Redis/email controls |
| NOTIF-010 | P1 | §9 Celery/Redis/email controls |
| PLATFORM-001 | P0 | §6.4 platform boundary; §11 operations |
| PLATFORM-002 | P0 | §6.4 platform boundary; §11 operations |
| PLATFORM-003 | P1 | §6.4 platform boundary; §11 operations |
| PLATFORM-004 | P1 | §6.4 platform boundary; §11 operations |
| PLATFORM-005 | P0 | §6.4 platform boundary; §11 operations |
| PLATFORM-006 | P1 | §6.4 platform boundary; §11 operations |
| PLATFORM-007 | P0 | §6.4 platform boundary; §11 operations |
| SEC-001 | P0 | §4–§12 security controls and threat mitigations |
| SEC-002 | P0 | §4–§12 security controls and threat mitigations |
| SEC-003 | P0 | §4–§12 security controls and threat mitigations |
| SEC-004 | P0 | §4–§12 security controls and threat mitigations |
| SEC-005 | P0 | §4–§12 security controls and threat mitigations |
| SEC-006 | P0 | §4–§12 security controls and threat mitigations |
| SEC-007 | P1 | §4–§12 security controls and threat mitigations |
| SEC-008 | P1 | §4–§12 security controls and threat mitigations |
| SEC-009 | P0 | §4–§12 security controls and threat mitigations |
| SEC-010 | P0 | §4–§12 security controls and threat mitigations |
| SEC-011 | P0 | §4–§12 security controls and threat mitigations |
| SEC-012 | P1 | §4–§12 security controls and threat mitigations |
| SEC-013 | P1 | §4–§12 security controls and threat mitigations |
| SEC-014 | P0 | §4–§12 security controls and threat mitigations |
| SEC-015 | P1 | §4–§12 security controls and threat mitigations |
| SEC-016 | P1 | §4–§12 security controls and threat mitigations |
| NFR-001 | P1 | §11 availability/performance security; §12 verification |
| NFR-002 | P1 | §11 availability/performance security; §12 verification |
| NFR-003 | P1 | §11 availability/performance security; §12 verification |
| NFR-004 | P1 | §11 availability/performance security; §12 verification |
| NFR-005 | P1 | §11 availability/performance security; §12 verification |
| NFR-006 | P1 | §11 availability/performance security; §12 verification |
| NFR-007 | P0 | §11 availability/performance security; §12 verification |
| NFR-008 | P1 | §11 availability/performance security; §12 verification |
| NFR-009 | P1 | §11 availability/performance security; §12 verification |
| NFR-010 | P2 | §11 availability/performance security; §12 verification |
| API-001 | P0 | §8 API security controls |
| API-002 | P1 | §8 API security controls |
| API-003 | P1 | §8 API security controls |
| API-004 | P1 | §8 API security controls |
| API-005 | P1 | §8 API security controls |
| API-006 | P1 | §8 API security controls |
| API-007 | P1 | §8 API security controls |
| API-008 | P2 | §8 API security controls |
| DB-001 | P0 | §7 database/RLS/role controls |
| DB-002 | P0 | §7 database/RLS/role controls |
| DB-003 | P0 | §7 database/RLS/role controls |
| DB-004 | P1 | §7 database/RLS/role controls |
| DB-005 | P1 | §7 database/RLS/role controls |
| DB-006 | P1 | §7 database/RLS/role controls |
| DB-007 | P1 | §7 database/RLS/role controls |
| DB-008 | P1 | §7 database/RLS/role controls |
| OPS-001 | P1 | §11 deployment/operations security |
| OPS-002 | P1 | §11 deployment/operations security |
| OPS-003 | P1 | §11 deployment/operations security |
| OPS-004 | P0 | §11 deployment/operations security |
| OPS-005 | P1 | §11 deployment/operations security |
| OPS-006 | P1 | §11 deployment/operations security |
| OPS-007 | P1 | §11 deployment/operations security |
| OPS-008 | P1 | §11 deployment/operations security |
| OPS-009 | P1 | §11 deployment/operations security |
| OPS-010 | P1 | §11 deployment/operations security |
| QA-001 | P0 | §12 security testing and release gates |
| QA-002 | P0 | §12 security testing and release gates |
| QA-003 | P0 | §12 security testing and release gates |
| QA-004 | P0 | §12 security testing and release gates |
| QA-005 | P1 | §12 security testing and release gates |
| QA-006 | P1 | §12 security testing and release gates |
| QA-007 | P0 | §12 security testing and release gates |
| QA-008 | P1 | §12 security testing and release gates |

---

## 15. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Threats modelled: **14**, covering STRIDE categories.
- Assets, actors, trust boundaries, identity/tokens, RBAC, tenant isolation layers, platform boundary, database/RLS, API/transport, Celery/Redis/email, audit/logging, deployment/secrets, incident response, security testing, and residual risks are specified.
- Controls agree with SRS/SAD/DDD/API/QA/roadmap: generic 404 cross-tenant, 403 member-insufficient, metadata-only platform, no break-glass v1, hashed single-use tokens, RLS defence in depth.
- All 175 RTM IDs appear in §14 traceability.
- No security control, penetration test, scan, or production configuration is claimed as implemented or verified.
- No requirement is marked implemented, tested, or verified.

---

## 16. Approval gate

This Security Architecture Document was approved by the user on 26 December 2026. Step 9, AI Implementation Instructions, was authorized on that approval.
