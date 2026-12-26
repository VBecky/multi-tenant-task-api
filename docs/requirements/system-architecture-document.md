# Multi-Tenant Task Management & Audit Log API
## System Architecture Document (SAD)

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; Software Requirements Specification approved by the user on 26 December 2026  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Architecture design only. No requirement is implemented, tested, or verified by this document.

> This document contains architecture, component responsibilities, flows, and decision records. It does not contain application code, Django models, serializers, views, migrations, or endpoint implementations.

---

## 1. Purpose, scope, and architectural drivers

### 1.1 Purpose

This SAD defines how the approved SRS will be realized as a secure, maintainable, production-oriented modular monolith. It gives the implementer the component boundaries, dependency rules, tenant-isolation enforcement points, transaction boundaries, background-job design, deployment topology, and architecture decision records needed before database and API detailed design.

### 1.2 Architectural style

**Modular monolith + shared PostgreSQL database + shared schema + row-level tenant isolation + PostgreSQL RLS defence in depth.**

One deployable Django application contains bounded modules for accounts, organizations, memberships, invitations, tasks, audit logs, notifications, platform administration, and common cross-cutting concerns. PostgreSQL is the system of record. Redis is the Celery broker and rate-limit store, never the authoritative business database. Celery workers send email and deadline reminders only after business transactions commit.

### 1.3 Ranked quality drivers

| Rank | Driver | Architectural consequence |
|---:|---|---|
| 1 | Tenant isolation | Explicit URL tenant context, membership check per request, tenant-scoped selectors/services, composite FKs, RLS, negative tests |
| 2 | Authorization correctness | Role read from current membership; permission order fixed; object-level checks after tenant scoping |
| 3 | Audit completeness/integrity | Explicit audit service in the same transaction; immutable, secret-free events |
| 4 | Data integrity under concurrency | Transactions, row locking, unique/check constraints, version checking, idempotency |
| 5 | Maintainability | Bounded Django apps, thin views, services for writes, selectors for reads, no hidden signal-driven business logic |
| 6 | Operability | Health checks, structured logs, correlation IDs, Sentry, backups/restore, CI gates |
| 7 | Performance at stated v1 scale | Pagination caps, allowlisted filters/sorts, indexes, query budgets, no N+1 list endpoints |
| 8 | Evolvability | Versioned API, stable requirement IDs, ADRs, no speculative microservices or custom-role engine |

### 1.4 Non-goals

Microservices, separate database/schema per tenant, frontend/mobile clients, real-time delivery, file storage, billing, webhooks, SSO/SCIM, custom roles, in-app notification inbox, and break-glass tenant-data API are outside v1 architecture. Extension points are noted only where they do not complicate v1.

---

## 2. High-level system architecture

### Diagram 1 — High-Level System Architecture

```mermaid
flowchart LR
    Client[Web / mobile / API client] -->|HTTPS JSON Bearer JWT| Nginx[Nginx reverse proxy]
    Nginx --> Gunicorn[Gunicorn]
    Gunicorn --> Django[Django + DRF modular monolith]
    Django --> PG[(PostgreSQL shared schema + RLS)]
    Django -->|rate limits / enqueue after commit| Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Beat[Celery Beat] --> Redis
    Worker --> PG
    Worker --> Email[Email provider / SMTP]
    Django --> Sentry[Sentry]
    Worker --> Sentry
    Django --> Logs[Structured logs]
    Worker --> Logs
    CI[GitHub Actions] --> Registry[Container image]
    Registry --> Gunicorn
    Registry --> Worker
```

### 2.1 Runtime components

| Component | Responsibility | Must not do |
|---|---|---|
| Nginx | TLS termination where applicable, reverse proxy, request size/time limits, security headers, static handling if enabled | Business authorization or tenant decisions |
| Gunicorn | Run Django WSGI workers with documented worker/timeout configuration | Hold tenant state between requests |
| Django/DRF application | Authentication, tenant resolution, RBAC, business services, selectors, audit creation, OpenAPI | Trust client-supplied tenant/role fields; unscoped tenant queries |
| PostgreSQL | System of record, constraints, transactions, indexes, RLS | Be bypassed by application DB role or used as a job queue in v1 |
| Redis | Celery broker, rate-limit counters | Store authoritative business data or tenant cache in v1 |
| Celery worker | Email/reminder delivery with tenant revalidation and idempotency | Create primary audit events or act without organization context |
| Celery Beat | Schedule reminder scans; single-instance safe | Send email directly or duplicate reminders |
| Email provider | Deliver activation/reset/invitation/assignment/reminder email | Receive tenant data beyond template allowlist |
| Sentry/logs | Error visibility with correlation IDs and redaction | Capture secrets, tokens, or tenant payloads |

### 2.2 Trust boundaries

1. **Internet → Nginx/API:** all input untrusted; TLS, size limits, rate limits, authentication.
2. **API → PostgreSQL:** application role is least-privilege, non-owner, no `BYPASSRLS`; migration role is separate and unavailable to the web process.
3. **API → Redis/Celery:** job payloads contain IDs and safe metadata only, never raw tokens except the email-delivery payload design must avoid persisting raw action tokens in Redis; see §8.6.
4. **Worker → Email provider:** template allowlist only; invitation/activation/reset links are the sole intended secret-bearing content.
5. **Platform → Tenant data:** metadata-only by default; no silent bypass.
6. **CI/CD → Production:** pinned dependencies/images, protected secrets, migration gate, rollback plan.

---

## 3. Application component architecture

### Diagram 2 — Application Component Diagram

```mermaid
flowchart TB
    subgraph API[DRF API layer]
        Views[Thin views]
        Serializers[Serializers: input/output allowlists]
        Permissions[Permission classes]
        Errors[Consistent error handler]
    end
    subgraph Domain[Domain modules]
        Accounts[accounts]
        Orgs[organizations]
        Members[memberships]
        Invites[invitations]
        Tasks[tasks]
        Audit[audit_logs]
        Notify[notifications]
        Platform[platform]
    end
    subgraph Common[common]
        Tenant[Tenant context]
        RBAC[RBAC evaluator]
        Idem[Idempotency guard]
        Corr[Correlation / logging]
    end
    Views --> Serializers
    Views --> Permissions
    Permissions --> Tenant
    Permissions --> RBAC
    Views --> Accounts
    Views --> Orgs
    Views --> Members
    Views --> Invites
    Views --> Tasks
    Views --> Audit
    Views --> Platform
    Orgs --> Audit
    Members --> Audit
    Invites --> Audit
    Tasks --> Audit
    Platform --> Audit
    Invites --> Notify
    Tasks --> Notify
    Accounts --> Notify
    Domain --> Common
```

### 3.1 Layer responsibilities

| Layer | Responsibility | Rules |
|---|---|---|
| Views | HTTP translation: parse route/query/body, invoke permission/service/selector, return response | Thin; no business rules, no direct tenant object fetch by global ID, no audit logic |
| Serializers | Input shape/field validation and output allowlists | No authorization decisions, no membership creation, no cross-tenant lookup that leaks existence |
| Permissions | Authentication state, tenant membership, role, platform role | Fixed evaluation order; generic 404 for non-member/cross-tenant |
| Services | Write use cases, transactions, business rules, audit calls, after-commit job enqueue | Explicit actor + organization + membership parameters; one use case per service function |
| Selectors | Read queries, filtering/search/sort/pagination inputs, query optimization | Every tenant selector requires organization; allowlists only; query budgets |
| Models/data layer | Persistence invariants and relationships | Constraints mirror business invariants; no hidden workflow in save methods/signals |
| Validators | Reusable field/business validation that does not need transaction state | Must not replace service/DB checks for race-sensitive rules |
| Celery tasks | Email/reminder side effects after commit | Revalidate tenant/state; idempotent; safe payloads |
| Tests | Prove requirements, especially P0 negative cases | Tenant/RBAC matrices are release gates |

### 3.2 Dependency rules

- `common` must not import domain apps.
- Domain apps may import `common` and the audit service interface.
- Cross-domain writes go through the owning app's service, not by directly mutating another app's models in a view.
- `notifications` receives committed-event instructions; domain services do not send email inline.
- `platform` uses metadata selectors and platform audit paths; it must not import tenant business serializers to expose task/audit content.
- Circular imports are architecture defects. Shared identifiers/value objects belong in `common` only when genuinely cross-cutting.
- Django signals must not carry critical business/audit workflow. Explicit service calls are required so transaction and old/new values are visible.

---

## 4. Django project structure

The structure below is a design contract for module boundaries, not implemented code.

```text
project/
  config/                  # settings split by environment, URLs, Celery app, WSGI
  apps/
    accounts/              # custom user, activation, password, profile, token lifecycle
    organizations/         # organization lifecycle and ownership transfer
    memberships/           # membership, roles, removal/leaving
    invitations/           # invitation lifecycle and token handling
    tasks/                 # task lifecycle, assignment, state machine
    audit_logs/            # audit creation service and retrieval selectors
    notifications/         # email templates, delivery/reminder jobs, idempotency
    platform/              # platform metadata and audited platform operations
    common/                # tenant context, permissions, errors, pagination, correlation
  tests/                   # cross-cutting tenant/RBAC/security/contract tests
  docs/                    # approved documentation package or links to it
  docker/                  # Dockerfile, Compose, Nginx/Gunicorn configuration
  .github/workflows/       # CI/CD
```

Each domain app follows the same internal pattern where applicable: models, serializers, views, services, selectors, permissions, validators, tasks, urls, and tests. An app omits a layer only when it has no responsibility for it; it does not invent a parallel pattern.

| App | Owns | Key requirement groups |
|---|---|---|
| accounts | Global user identity, activation, password, profile, deactivation, token revocation integration | AUTH-001 to AUTH-016 |
| organizations | Organization state, profile/timezone, ownership transfer, deactivation/deletion | ORG-001 to ORG-012 |
| memberships | Membership state/role, member list, role change, removal/leaving | MEMBER-001 to MEMBER-012, RBAC-001 to RBAC-006 |
| invitations | Invitation creation/resend/cancel/reject/accept, token hashing/expiry | INV-001 to INV-014 |
| tasks | Task fields, assignment, state machine, search/filter/sort/pagination, version/idempotency | TASK-001 to TASK-024 |
| audit_logs | Audit event creation contract, retrieval/filtering, immutability/retention interfaces | AUDIT-001 to AUDIT-014 |
| notifications | Email queueing, templates, reminder scheduling/idempotency, delivery failure handling | NOTIF-001 to NOTIF-010 |
| platform | Platform metadata, organization/user state operations, platform audit | PLATFORM-001 to PLATFORM-007 |
| common | Tenant context, permissions, error envelope, pagination, correlation, security helpers | SEC-*, API-*, parts of NFR/DB/QA |

---

## 5. API-layer architecture

- Base path `/api/v1/`; tenant resources nested under `/api/v1/organizations/{organization_id}/...`.
- Views are thin. A view resolves authenticated user, tenant context, and validated input, then calls one service or selector.
- Serializers use explicit input/output allowlists. Output serializers never expose password hashes, token hashes, raw tokens, platform internals, or another tenant's data.
- Error handling is centralized into the SRS error envelope with stable `code`, `message`, optional field errors, and `request_id`.
- Pagination is page-number based, default 20, maximum 100. Filtering/search/sorting are selector allowlists.
- drf-spectacular generates OpenAPI from the implemented contract; schema validation is a CI gate. Documentation must state permission and tenant rules per operation.
- Idempotency-Key handling for task creation, invitation acceptance, and ownership transfer is a common guard invoked by services, scoped to actor + endpoint + organization where applicable.
- Task version checking is enforced in the task service within the update transaction, not only in serializer validation.

---

## 6. Domain component design

### 6.1 Accounts and authentication

Accounts owns global identity only. It does not grant organization access. Authentication verifies JWT signature/expiry and then checks current user active/verified state where the endpoint requires it. Refresh rotation/blacklist uses Simple JWT blacklist records. Password/activation/reset token services hash tokens at rest, enforce expiry/single-use, and revoke refresh tokens as specified. Rate limiting is applied before expensive credential work where practical and returns generic errors.

### Diagram 3 — Authentication Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant API as API
    participant DB as PostgreSQL
    participant Q as Celery/Redis
    participant E as Email
    C->>API: Register email + password
    API->>DB: Create unverified user + hashed activation token
    API->>Q: Enqueue activation email after commit
    Q->>E: Send activation link
    C->>API: Activate with token
    API->>DB: Verify hash/expiry, mark verified, consume token
    C->>API: Login
    API->>DB: Verify password, active + verified state
    API-->>C: Access token 15 min + refresh token 7 days
    C->>API: Refresh
    API->>DB: Blacklist old refresh, issue rotated pair
    C->>API: Logout with refresh token
    API->>DB: Blacklist presented refresh token
```

### 6.2 Organizations

Organization service owns creation, profile/timezone update, deactivation/reactivation, soft deletion, and ownership transfer coordination. Creation and ownership transfer are transactional and audited. Organization selectors return only organizations where the caller has active membership, except platform metadata selectors with a separate permission path.

### 6.3 Memberships and RBAC

Membership service owns role/status transitions and removal/leaving side effects on open tasks. RBAC evaluation reads role from the membership row for the requested organization on every request. Role changes therefore take effect on the next request without token reissue. Owner-protection, self-promotion, and zero-owner rules are enforced in service logic and database constraints.

### 6.4 Invitations

Invitation service owns token generation/hashing, pending uniqueness, resend supersession, cancel/reject/expire, and acceptance. Acceptance locks/validates invitation state, verifies account email match, creates/reactivates the single membership, marks invitation accepted, and writes audit in one transaction.

### Diagram 4 — Invitation Workflow

```mermaid
sequenceDiagram
    participant Admin as Owner/Admin
    participant API as API
    participant DB as PostgreSQL
    participant Q as Celery
    participant Invitee
    Admin->>API: Invite email + role admin/member
    API->>DB: Check membership/role, create pending invitation with token hash
    API->>Q: Enqueue invitation email after commit
    Q-->>Invitee: Email with single-use link
    Invitee->>API: Register/verify same email if needed
    Invitee->>API: Accept invitation
    API->>DB: Lock invitation, verify hash/expiry/email, create/reactivate membership, accept invitation, write audit
    API-->>Invitee: Membership created with invited role
```

### 6.5 Tasks

Task service owns creation, update, assignment/reassignment/unassignment, deletion, and status transitions. It receives actor membership and organization explicitly, validates assignee membership in the same organization, enforces object permission and state machine, checks version, writes audit, and enqueues assignment email after commit. Task selectors own list/search/filter/sort/pagination and query optimization.

### Diagram 5 — Task Lifecycle

```mermaid
stateDiagram-v2
    [*] --> todo
    todo --> in_progress
    todo --> cancelled
    in_progress --> todo
    in_progress --> in_review
    in_progress --> done
    in_progress --> cancelled
    in_review --> in_progress
    in_review --> done
    in_review --> cancelled
    done --> in_progress: reopen
    cancelled --> todo: reopen
```

Overdue is derived from due date and non-terminal status; it is not a state in the diagram.

### 6.6 Audit logs

Audit service is called explicitly by business services inside the mutation transaction. It accepts actor, actor type, organization, action, resource, allowlisted old/new values, and request metadata. It rejects secret fields. Audit selectors are organization-scoped for owner/admin, actor-scoped for own activity, and platform-scoped for platform events. No normal update/delete service exists.

### Diagram 6 — Audit Logging Workflow

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Business service
    participant DB as PostgreSQL transaction
    participant Q as Celery
    C->>S: Mutating request with tenant context
    S->>DB: Begin transaction, lock/validate rows
    S->>DB: Apply business change
    S->>DB: Insert audit event with safe old/new values
    alt Commit succeeds
        DB-->>S: Commit
        S->>Q: Enqueue email/reminder side effect after commit
        S-->>C: Success response
    else Any step fails
        DB-->>S: Rollback business change and audit event
        S-->>C: Documented error, no false audit, no email
    end
```

### 6.7 Notifications

Notifications owns email template rendering, delivery queueing, retry policy, and reminder scheduling. It does not own task/membership business rules. Workers reload organization, resource, assignee, and account state before sending. Reminder uniqueness is enforced by idempotency records/keys. Raw activation/reset/invitation tokens must not be persisted in Redis job payloads longer than necessary; the preferred design generates the action link inside the worker from a one-time delivery record or passes the token only through a short-lived, access-controlled mechanism finalized in detailed design with security review. If a token must transit the broker, broker access, TLS/auth, payload retention, and log redaction become explicit security controls.

### Diagram 7 — Background Job Processing

```mermaid
sequenceDiagram
    participant API as API service
    participant DB as PostgreSQL
    participant R as Redis broker
    participant W as Celery worker
    participant E as Email provider
    API->>DB: Commit business change + audit
    API->>R: Enqueue job with organization/resource IDs
    R->>W: Deliver job
    W->>DB: Set tenant context, reload and revalidate state
    alt State still valid and not already sent
        W->>E: Send allowlisted email
        W->>DB: Record delivery/reminder idempotency
    else Stale, wrong tenant, removed member, deleted/done task
        W->>DB: Record skipped outcome without sending
    end
```

### 6.8 Platform administration

Platform app exposes metadata selectors and audited state operations. It does not reuse tenant task/audit serializers. Platform organization/user deactivation requires reason and writes platform audit. Break-glass is not implemented in v1; adding it later requires a new approved requirement set and security design.

---

## 7. Multi-tenant architecture

### 7.1 Tenant identification

Tenant is identified by `organization_id` in the URL path for tenant resources. The ID is a locator, not proof of access. Headers, JWT claims, request-body organization fields, and frontend state are never authoritative for membership or role.

### 7.2 Tenant context object

After authentication and membership validation, the request carries an explicit tenant context containing: authenticated user, organization, active membership, role, organization state, request/correlation ID, IP address, and user agent. Services and selectors receive this context or its explicit fields. They must not rediscover tenant from global state, thread-locals, or client body fields.

### Diagram 8 — Multi-Tenant Request Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant API as DRF view/permission
    participant DB as PostgreSQL
    participant S as Service/selector
    C->>API: Request /organizations/{org_id}/tasks/{task_id}/ with JWT
    API->>API: Authenticate token and current account state
    API->>DB: Load active membership for user + org_id
    alt No active membership
        API-->>C: Generic 404
    else Active membership
        API->>API: Check role permission
        API->>S: Call with explicit tenant context
        S->>DB: Begin transaction, set transaction-local RLS tenant
        S->>DB: Fetch task scoped by organization_id + task_id
        alt Task in another tenant or absent
            S-->>C: Generic 404, no change
        else Task in tenant
            S->>S: Object permission + business validation
            S-->>C: Documented success or 403/409
        end
    end
```

### 7.3 Permission evaluation order

1. Authenticate token and account state → `401` on failure.
2. Resolve organization and active membership → generic `404` on failure.
3. Check organization state allows action → documented `404`/`409`.
4. Check role → `403`.
5. Fetch object scoped by organization → generic `404`.
6. Check object-level rule → `403`.
7. Validate payload/business transition/concurrency → `400`/`409`/`422`.

### 7.4 Multiple organization memberships

A user may be owner in one organization, admin in another, and member in a third. Each request evaluates only the membership for the URL organization. Listing own organizations is a global authenticated endpoint returning only the caller's memberships. Switching organization is a client navigation choice; the server keeps no authoritative current-organization session.

### 7.5 Tenant-scoped data access

- Every tenant-owned table carries `organization_id`.
- Every tenant selector/service query starts from the tenant context organization.
- Detail/update/delete operations fetch by organization + object ID, never by object ID alone.
- Creator/assignee and similar references use membership references with composite tenant integrity.
- Counts, search, filters, exports, audit retrieval, and email content are tenant-scoped.
- Code review and tests must search for unscoped tenant model access patterns.

### 7.6 Platform and system paths

Platform metadata queries are separate selectors with platform permission and allowlisted fields. System jobs carry organization/resource IDs and revalidate. Management commands that touch tenant data must require explicit organization scope or a documented platform procedure with audit/logging. There is no general all-tenant business-data service for normal API use.

### 7.7 PostgreSQL Row-Level Security design

- RLS is enabled on tenant-owned tables before production release.
- Application DB role: non-owner, least-privilege, no `BYPASSRLS`, no audit update/delete grant.
- Migration DB role: owns schema objects and runs migrations; credentials are not available to web/worker runtime.
- Tenant context is set transaction-locally inside each tenant transaction. Session-level tenant settings are prohibited because connection pooling could leak context.
- If PgBouncer or another pooler is used, pooling mode and transaction-local settings must be tested together; session pooling assumptions must not be made silently.
- Celery jobs set tenant context inside their DB transaction after loading job organization ID.
- Platform metadata paths use narrowly reviewed policies/queries that return metadata only; they do not connect as superuser.
- Tests must attempt a deliberately unfiltered tenant query under tenant A context and prove tenant B rows are invisible/unmodifiable.
- RLS is defence in depth. It does not replace membership, role, selector, service, or composite-FK checks.

---

## 8. Key workflows and transaction boundaries

### 8.1 Organization creation and ownership transfer

Creation: organization + owner membership + audit in one transaction. Transfer: lock organization/owner/target memberships, validate target, swap roles, write audit events, commit. Concurrent transfers must not create zero/two owners; database partial unique constraint is the final guard.

### 8.2 Member removal/leaving

Lock membership and affected open tasks, validate actor/target rules, unassign or reassign open tasks to an active same-organization member, change membership status, write audit, commit. Removed user's next request fails membership validation even if access token is unexpired.

### 8.3 Invitation acceptance

Lock invitation, verify token hash/expiry/status/email match, create/reactivate membership, mark invitation accepted, write audit, commit. Idempotency/concurrency handling prevents duplicate membership.

### 8.4 Task mutation

Lock task where mutation/concurrency requires it, validate tenant/object permission/state/version/assignee, apply change, increment version, write audit, commit, then enqueue assignment email if applicable.

### 8.5 Audit retrieval

Owner/admin audit selectors filter by organization first, then actor/action/resource/date. Own-activity selector filters by actor and does not expose full organization audit. Platform audit selector filters platform events and allowlisted fields.

### 8.6 Email and reminder jobs

Jobs are enqueued after commit. Worker reloads current state, checks idempotency record, sends only if still valid, records outcome. Beat scans due tasks in bounded batches, creates reminder jobs/records idempotently, and is safe if accidentally run twice. Email-provider failure retries with backoff and does not roll back business data.

---

## 9. Cross-cutting architecture

### 9.1 Configuration and secrets

Settings are environment-driven with separate development/test/production profiles. Required secrets fail startup when missing in production. Documentation contains placeholders only. Database, Redis, email, Sentry, CORS origins, public base URL, token lifetimes, rate limits, and retention values are configuration with safe defaults only where the SRS permits.

### 9.2 Logging, correlation, and error handling

Every request/job carries a correlation/request ID. Structured logs record actor ID, organization ID where applicable, endpoint/job, outcome, duration, and error code. Logs must not record passwords, tokens, authorization headers, full request bodies, task descriptions, or audit old/new payloads. Sentry scrubbing mirrors log redaction.

### 9.3 Rate limiting and abuse controls

Redis-backed rate limits protect login, registration, activation resend, password reset, and token acceptance. Limits are keyed by IP and normalized email/token context as specified in the SRS. Rate-limit failure returns `429` without account/tenant enumeration.

### 9.4 Caching

No tenant business-data caching in v1. Redis is for broker/rate limits. Any future cache must include tenant/user scope in keys, define invalidation on membership/role/task changes, and prove cross-tenant separation before release.

### 9.5 Time handling

Server timestamps are UTC. Organization timezone is used for reminder presentation/scheduling rules and reporting defaults. User display timezone affects presentation only. Due dates are timezone-aware instants stored UTC.

---

## 10. Security architecture summary

Detailed threat modelling belongs to the Security Architecture Document. Architecture controls required here are:

- Broken object-level authorization prevented by tenant-scoped fetch and generic 404.
- Broken function-level authorization prevented by explicit permission classes and RBAC matrix tests.
- Broken authentication limited by short access tokens, refresh rotation/blacklist, activation, rate limits, and current account-state checks.
- Privilege escalation prevented by serializer allowlists, service role checks, owner/self rules, and DB constraints.
- SQL injection prevented by ORM parameterization and filter/sort allowlists; raw SQL requires review and parameterization.
- CSRF posture matches Bearer API; cookie/session surfaces require CSRF protection.
- CORS explicit allowlist; no wildcard with credentials.
- Sensitive-data exposure prevented by output allowlists, audit secret exclusion, log/Sentry redaction, platform metadata-only design.
- Invitation/reset/activation token abuse limited by hashing, expiry, single-use, email match, and rate limits.
- Audit tampering limited by no mutation API/service, DB grants, retention process, and tests.
- Tenant-isolation failure limited by layered controls in §7 and release-blocking negative tests.

---

## 11. Performance, scalability, and reliability architecture

- V1 scale/latency/error targets are those in the SRS NFR section. They are targets to measure, not claims.
- List endpoints cap page size at 100, use tenant-first composite indexes, and have query-count budgets.
- Selectors use eager loading for member/task/invitation/audit list relationships to prevent N+1 queries.
- Search begins with indexed case-insensitive title/description matching scoped by tenant; full-text search is added only if measurement justifies it.
- Audit growth is isolated by indexes and retention/archival; partitioning is considered only with measured need and migration plan.
- Web and worker processes scale horizontally because tenant state is in PostgreSQL and request context is explicit. Beat remains single-instance safe.
- PostgreSQL connection pooling must be sized with Gunicorn/Celery concurrency and tested with transaction-local RLS context.
- Redis loss delays email/reminders/rate-limit state; it must not lose committed business/audit data. Recovery procedures requeue or reconcile reminder/email work where required.
- Email provider outage retries with backoff and operator visibility; business mutations remain committed.
- Backup/restore, migration rollback, and deployment rollback are operational requirements, not afterthoughts.

---

## 12. Failure modes and architectural responses

| Failure | Response | Requirement impact |
|---|---|---|
| Cross-tenant ID supplied | Generic 404, no change, security signal | SEC-001, SEC-002, ORG-012, TASK-003 |
| Role changed after token issued | Next request reads current membership role | RBAC-005 |
| Concurrent ownership transfer | Locking + partial unique owner constraint; one succeeds or conflicts safely | ORG-005, ORG-006, DB-006 |
| Concurrent invitation acceptance | Locking + unique membership; one membership only | INV-014, MEMBER-002 |
| Stale task version | 409, no change, no false audit | TASK-022 |
| Audit insert fails | Whole business transaction rolls back | AUDIT-001, NFR-007 |
| Email provider fails | Retry/backoff, operator visibility, business data intact | NOTIF-008 |
| Duplicate Beat/reminder job | Idempotency key prevents duplicate email | NOTIF-006, OPS-010 |
| Worker receives stale/wrong-tenant job | Revalidation skips send | NOTIF-007 |
| Redis unavailable | API business writes remain DB-backed; queue/rate-limit degradation is explicit and monitored | NFR-004, OPS-002 |
| Migration fails | Release stops; rollback/backup procedure invoked | OPS-005, OPS-009 |
| RLS context missing | Tenant query returns no rows or fails safely; tests/alerts detect defect | SEC-014, DB-008 |

---

## 13. Deployment architecture

### Diagram 9 — Deployment Architecture

```mermaid
flowchart TB
    Internet[Internet] --> Nginx[Nginx TLS / reverse proxy]
    subgraph Host[Production host or container platform]
        Nginx --> Web[Web container: Gunicorn + Django]
        Worker[Worker container: Celery]
        Beat[Beat container: single scheduler]
        Redis[(Redis broker / rate limits)]
        Web --> Redis
        Beat --> Redis
        Redis --> Worker
    end
    Web --> PG[(PostgreSQL primary)]
    Worker --> PG
    PG --> Backup[Protected backups / archive]
    Worker --> Email[Email provider]
    Web --> Sentry[Sentry]
    Worker --> Sentry
    CI[GitHub Actions] --> Image[Versioned container image]
    Image --> Web
    Image --> Worker
    Image --> Beat
```

Development uses Docker Compose with web, worker, Beat where needed, PostgreSQL, and Redis. Production may use managed PostgreSQL/Redis/email/Sentry, but component responsibilities and trust boundaries remain the same. Migrations run as a controlled release step with the migration DB role. Web/worker/Beat use the application DB role.

---

## 14. Testing architecture

- Unit tests for services, state machine, token rules, permission evaluator, audit redaction, and reminder idempotency.
- API tests with APIClient for contract, status codes, error envelope, pagination/filter/search/sort, and OpenAPI examples.
- Database tests for constraints, composite FKs, RLS, transactions, locking, and migration from empty database.
- Tenant-isolation matrix: cross-tenant read/update/delete/assign/audit/membership/invitation/job, forged IDs, role switching across organizations.
- RBAC matrix: anonymous, member, admin, owner, platform admin against every protected action.
- Background tests: after-commit enqueue, retry, duplicate Beat, stale state, wrong tenant, email failure.
- Performance tests: stated dataset/load, p95 latency, error rate, query budgets.
- Security tests: token tamper/expiry/reuse, privilege-escalation fields, injection payloads, CORS/CSRF posture, secret exclusion.
- CI gates: Ruff/pre-commit, tests, migration check, OpenAPI validation, container build, dependency/container scans.

---

## 15. Architecture Decision Records

### ADR-001 Shared database

- **Context:** Multiple tenants need isolation without operational explosion.
- **Options considered:** Separate DB per tenant; shared DB.
- **Decision:** Shared PostgreSQL database.
- **Reason:** Simpler migrations, user accounts across organizations, platform aggregates, backups.
- **Trade-offs:** A DB defect can affect all tenants; requires strong row isolation and RLS.
- **Security implications:** Tenant isolation becomes a P0 layered control.

### ADR-002 Shared schema

- **Context:** Tenants share the same product model.
- **Options considered:** Schema per tenant; shared schema with organization_id.
- **Decision:** Shared schema.
- **Reason:** One migration path, consistent constraints/indexes, easier reporting.
- **Trade-offs:** Every tenant query must be scoped; noisy-neighbour risk at scale.
- **Security implications:** organization_id, composite FKs, and RLS are mandatory.

### ADR-003 Modular monolith

- **Context:** V1 domain is cohesive and transaction-heavy.
- **Options considered:** Microservices; modular monolith.
- **Decision:** Modular monolith with bounded Django apps.
- **Reason:** Atomic transactions, simpler deployment/testing, clear modules without network failure modes.
- **Trade-offs:** Scaling is process-level, not service-level; discipline needed to avoid coupling.
- **Security implications:** Fewer auth/tenant propagation surfaces.

### ADR-004 JWT authentication

- **Context:** API clients need stateless access with revocation controls.
- **Options considered:** Session cookies; opaque tokens; JWT access + rotating refresh.
- **Decision:** Simple JWT access 15 min, refresh 7 days, rotation/blacklist.
- **Reason:** Fits API/mobile clients; refresh revocation; account/membership state still checked in DB.
- **Trade-offs:** Access token cannot be instantly erased before expiry.
- **Security implications:** Short access lifetime and DB state checks limit theft impact.

### ADR-005 Fixed RBAC roles

- **Context:** V1 needs predictable authorization.
- **Options considered:** Custom roles/permissions; fixed owner/admin/member + platform role.
- **Decision:** Fixed roles.
- **Reason:** Exhaustive matrix testing, simple mental model.
- **Trade-offs:** Less flexibility for unusual organizations.
- **Security implications:** Least privilege and owner protection are testable.

### ADR-006 Tenant identification in URL

- **Context:** Users belong to multiple organizations.
- **Options considered:** Header; JWT claim; subdomain; URL path.
- **Decision:** Organization ID in URL path.
- **Reason:** Explicit, loggable, testable, no stale current-tenant state.
- **Trade-offs:** URLs are longer; ID still requires membership validation.
- **Security implications:** Forged ID returns generic 404.

### ADR-007 Audit implementation

- **Context:** Audit must be complete and atomic.
- **Options considered:** Signals; Celery async; explicit same-transaction service.
- **Decision:** Explicit audit service in business transaction.
- **Reason:** No lost/false audit from queue failure or hidden signal flow.
- **Trade-offs:** Adds write cost and service discipline.
- **Security implications:** Secret allowlist and immutability enforced.

### ADR-008 Soft deletion

- **Context:** History/audit must survive deletion.
- **Options considered:** Hard delete; soft delete.
- **Decision:** Soft-delete organizations/tasks; preserve membership/audit history.
- **Reason:** Recovery/retention/audit integrity.
- **Trade-offs:** Unique/list/reporting rules are more complex.
- **Security implications:** Deleted data inaccessible to normal operations.

### ADR-009 Background processing

- **Context:** Email/reminders must not block or roll back business writes.
- **Options considered:** Inline email; Celery/Redis; DB queue.
- **Decision:** Celery + Redis after commit.
- **Reason:** Retry, scheduling, worker scaling.
- **Trade-offs:** Broker/job idempotency and token-payload care required.
- **Security implications:** Jobs revalidate tenant/state and carry IDs only where possible.

### ADR-010 API versioning

- **Context:** Clients need stable contracts.
- **Options considered:** No version; header version; URL version.
- **Decision:** URL `/api/v1/`.
- **Reason:** Visible, routable, documentable.
- **Trade-offs:** Breaking changes require new version discipline.
- **Security implications:** Old versions must not retain weaker tenant rules.

### ADR-011 Error response structure

- **Context:** Clients and tests need consistent errors without leaks.
- **Options considered:** Framework defaults; custom envelope.
- **Decision:** Stable code/message/field errors/request_id envelope.
- **Reason:** Predictable clients, safer generic tenant errors.
- **Trade-offs:** Mapping discipline required.
- **Security implications:** No stack/SQL/secret/tenant-existence leakage.

### ADR-012 PostgreSQL RLS

- **Context:** Application filters alone are a single point of failure.
- **Options considered:** App-only isolation; RLS defence in depth.
- **Decision:** RLS enabled before production with transaction-local context.
- **Reason:** Second enforcement layer for tenant tables.
- **Trade-offs:** Pooling/jobs/platform paths need careful design/testing.
- **Security implications:** App role no BYPASSRLS; migration role separate.

### ADR-013 Membership references for tasks

- **Context:** Assignee must belong to task organization.
- **Options considered:** User FK + app check; membership FK + composite FK.
- **Decision:** Creator/assignee reference membership with composite tenant FK.
- **Reason:** Database prevents cross-tenant assignment.
- **Trade-offs:** Member removal must handle open tasks/history.
- **Security implications:** TASK-015 enforced in service and DB.

### ADR-014 Email-only notifications

- **Context:** V1 needs reliable notices without inbox scope.
- **Options considered:** Email + inbox; email only.
- **Decision:** Email only; no in-app inbox.
- **Reason:** Smaller scope, clearer retention.
- **Trade-offs:** No in-app unread history.
- **Security implications:** Templates allowlisted; jobs idempotent.

### ADR-015 Concurrency and idempotency

- **Context:** Retries/concurrent edits must not duplicate or overwrite silently.
- **Options considered:** Last-write-wins; version check; idempotency keys.
- **Decision:** Task version check; Idempotency-Key for task creation, invitation acceptance, ownership transfer.
- **Reason:** Predictable conflict behaviour.
- **Trade-offs:** Clients must handle 409 and send keys/version.
- **Security implications:** Prevents duplicate membership/task/transfer effects.

---

## 16. Risks, assumptions, and open items

Open items OI-01 to OI-08 from the SRS remain open with safe defaults. Architecture-specific risks:

| Risk | Mitigation |
|---|---|
| RLS/pooling misconfiguration leaks or blocks tenant context | Transaction-local context, pooler-mode tests, app-role grants, RLS negative tests |
| Raw action token exposure through broker/logs | Prefer worker-side one-time delivery design; broker auth/TLS, short retention, redaction, security review before implementation |
| Audit table growth slows writes/queries | Tenant/action/time indexes, retention/archive, measured partitioning decision |
| Platform metadata selector gradually exposes tenant content | Allowlist review, platform tests, no tenant serializers in platform app |
| Service layer bypassed by future view/admin/command | Dependency rules, code review checklist, unscoped-query search, tenant tests |
| Email deliverability failure | Provider/domain authentication, retry/backoff, operator visibility, resend flows |
| Performance targets missed at real scale | Query budgets, indexes, load test, pagination caps, measured caching only if tenant-safe |

---

## 17. Requirements traceability to architecture

Every RTM requirement maps to an architecture component and SAD section below. This appendix does not change requirement status; all remain `DESIGNED`.

| Requirement ID | Priority | Architecture component | SAD section |
|---|---|---|---|
| AUTH-001 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-002 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-003 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-004 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-005 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-006 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-007 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-008 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-009 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-010 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-011 | P1 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-012 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-013 | P1 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-014 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-015 | P0 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| AUTH-016 | P1 | accounts app; authentication service; token blacklist; rate-limit service | §6.1, §8.1 |
| ORG-001 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-002 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-003 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-004 | P1 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-005 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-006 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-007 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-008 | P1 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-009 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-010 | P1 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-011 | P1 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| ORG-012 | P0 | organizations app; organization service/selector; tenant context resolver | §6.2, §7 |
| MEMBER-001 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-002 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-003 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-004 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-005 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-006 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-007 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-008 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-009 | P1 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-010 | P0 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-011 | P1 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| MEMBER-012 | P1 | memberships app; membership service/selector; RBAC permission layer | §6.3, §7 |
| INV-001 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-002 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-003 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-004 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-005 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-006 | P1 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-007 | P1 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-008 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-009 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-010 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-011 | P1 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-012 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-013 | P1 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| INV-014 | P0 | invitations app; invitation service; token hasher; email queue | §6.4, §8.3 |
| RBAC-001 | P0 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| RBAC-002 | P0 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| RBAC-003 | P0 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| RBAC-004 | P0 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| RBAC-005 | P0 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| RBAC-006 | P1 | common permission layer; membership role evaluator; object-permission services | §7.3 |
| TASK-001 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-002 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-003 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-004 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-005 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-006 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-007 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-008 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-009 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-010 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-011 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-012 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-013 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-014 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-015 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-016 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-017 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-018 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-019 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-020 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-021 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-022 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-023 | P0 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| TASK-024 | P1 | tasks app; task service/selector; state machine; concurrency/idempotency guard | §6.5, §8.4 |
| AUDIT-001 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-002 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-003 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-004 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-005 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-006 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-007 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-008 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-009 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-010 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-011 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-012 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-013 | P0 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| AUDIT-014 | P1 | audit_logs app; explicit audit service in business transaction; audit selector | §6.6, §8.5 |
| NOTIF-001 | P0 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-002 | P0 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-003 | P1 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-004 | P1 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-005 | P1 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-006 | P0 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-007 | P0 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-008 | P1 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-009 | P2 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| NOTIF-010 | P1 | notifications app; Celery email/reminder tasks; idempotency records | §6.7, §8.6 |
| PLATFORM-001 | P0 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-002 | P0 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-003 | P1 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-004 | P1 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-005 | P0 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-006 | P1 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| PLATFORM-007 | P0 | platform app; metadata selectors; platform audit path | §6.8, §7.6 |
| SEC-001 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-002 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-003 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-004 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-005 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-006 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-007 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-008 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-009 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-010 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-011 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-012 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-013 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-014 | P0 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-015 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| SEC-016 | P1 | common security layer; permission/selector/RLS defence in depth | §7, §10 |
| NFR-001 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-002 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-003 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-004 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-005 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-006 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-007 | P0 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-008 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-009 | P1 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| NFR-010 | P2 | cross-cutting performance, observability, reliability architecture | §11, §12 |
| API-001 | P0 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-002 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-003 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-004 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-005 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-006 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-007 | P1 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| API-008 | P2 | DRF API layer; serializers; error handler; drf-spectacular schema | §5, §9 |
| DB-001 | P0 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-002 | P0 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-003 | P0 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-004 | P1 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-005 | P1 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-006 | P1 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-007 | P1 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| DB-008 | P1 | PostgreSQL schema constraints, indexes, roles, RLS policies | §7.5, §7.7 |
| OPS-001 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-002 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-003 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-004 | P0 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-005 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-006 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-007 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-008 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-009 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| OPS-010 | P1 | Docker/Compose/Gunicorn/Nginx/Celery/CI/Sentry deployment architecture | §13 |
| QA-001 | P0 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-002 | P0 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-003 | P0 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-004 | P0 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-005 | P1 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-006 | P1 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-007 | P0 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |
| QA-008 | P1 | test architecture, factories, tenant/RBAC matrices, CI quality gates | §14 |

---

## 18. Consistency and completeness review

- Requirement baseline checked: **175** requirements, **P0 92, P1 80, P2 3, P3 0**.
- All 175 RTM IDs appear in §17 traceability appendix.
- Required diagrams included: high-level architecture, component, authentication, invitation, task lifecycle, audit, background jobs, multi-tenant request, deployment — **9 diagrams**.
- ADRs included for shared database/schema, modular monolith, JWT, RBAC, tenant identification, audit, soft deletion, background processing, API versioning, error structure, RLS, membership references, notifications, concurrency/idempotency — **15 ADRs**.
- Architecture matches approved decisions D-01 to D-24 and approved SRS roles, permission matrix, state machine, token lifetimes, retention defaults, and open items.
- No application code, models, serializers, views, migrations, or endpoint implementations are included.
- No requirement is marked implemented, tested, or verified.

---

## 19. Approval gate

This System Architecture Document was approved by the user on 26 December 2026. Step 4, Database Design, was authorized on that approval.
