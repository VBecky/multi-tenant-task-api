# Multi-Tenant Task Management & Audit Log API
## Software Requirements Specification (SRS)

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved decisions:** D-01 to D-24 accepted by the user on 26 December 2026  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** No requirement is implemented, tested, or verified by this document. Every requirement remains `DESIGNED` in the RTM.

> This SRS is documentation only. It does not authorize or contain application code, Django models, serializers, views, migrations, or API implementations.

---

## 1. Introduction

### 1.1 Purpose

This SRS defines what the Multi-Tenant Task Management & Audit Log API must do, for whom, under which business rules, with which permissions, validations, error conditions, and measurable acceptance criteria. It is the requirements baseline for the architecture, database, API, security, testing, roadmap, deployment, and acceptance documents.

The central product promise is safe multi-tenancy: multiple independent organizations use one backend while their members, invitations, tasks, and audit records remain completely isolated.

### 1.2 Scope

In scope for v1:

- Registration, email activation, login, JWT access/refresh, refresh rotation/revocation, logout, password reset/change, profile, account deactivation/reactivation.
- Organization creation, listing, profile, update, deactivation/reactivation, ownership transfer, and soft deletion.
- Membership listing, role change, removal, leaving, and per-organization RBAC.
- Email invitations with hashed, expiring, single-use, email-matched tokens.
- Task creation, viewing, update, assignment/reassignment/unassignment, status workflow, priority, due date, search, filtering, sorting, pagination, soft deletion, concurrency control, and idempotent creation.
- Immutable audit logging with same-transaction creation, owner/admin retrieval, filtering, pagination, retention, and secret exclusion.
- Email notifications for activation, password reset, invitation, assignment, reassignment, and deadline reminders through Celery/Redis.
- Platform administration limited to metadata/operations by default, with audited organization/user state changes.
- OpenAPI documentation, automated testing, Docker deployment, CI/CD, logging, health checks, backups, and Sentry.

Out of scope for v1:

- Frontend or mobile application.
- File attachments, comments, subtasks, projects/boards, labels/tags, time tracking, advanced analytics, webhooks, billing, subscriptions, public API keys, real-time features.
- Custom per-organization roles or a general permission builder.
- Cross-organization/shared tasks, guest access, public task links.
- SSO/SAML/OIDC, SCIM, social login, email-address change, in-app notification inbox, break-glass tenant-data API.

### 1.3 Intended audience

Product owner, backend implementer/AI coding agent, database architect, security reviewer, QA engineer, DevOps/operator, and acceptance tester. A reader should be able to implement and test the system from the full documentation package without inventing business rules.

### 1.4 Definitions

| Term | Definition |
|---|---|
| Tenant | An organization whose data must be isolated from every other organization. |
| Organization | The tenant boundary. Owns memberships, invitations, tasks, and organization audit events. |
| User | A global person account identified by verified email. A user may belong to many organizations. |
| Membership | The relationship between one user and one organization, carrying role and status. |
| Owner | The single active membership with ultimate organization control. |
| Admin | Delegated organization manager inside one organization only. |
| Member | Normal organization user inside one organization only. |
| Platform administrator | SaaS operator with platform metadata/operations rights, not automatic tenant-data rights. |
| Audit event | Immutable business record of who did what to which resource, when, with safe old/new values. |
| Soft deletion | State change making a resource inaccessible to normal operations while preserving history for retention/recovery rules. |
| Break-glass | Emergency privileged access procedure. Not a v1 API feature. |
| P0/P1/P2/P3 | Priority levels defined in the RTM. P0 is release-blocking. |

### 1.5 Approved architectural decisions affecting requirements

| Decision | Approved requirement consequence |
|---|---|
| D-01 | Django LTS line; exact versions verified and pinned at implementation start. |
| D-02 | Tenant context is explicit in the URL for tenant resources. |
| D-03 | Cross-tenant/non-member access returns generic `404`; insufficient member role returns `403`. |
| D-04 | PostgreSQL RLS is defence in depth, designed from the start and enabled before production. |
| D-05 | Task creator/assignee reference membership with composite tenant integrity. |
| D-06 | Audit events are synchronous and same-transaction; Celery is not the primary audit path. |
| D-07 | Email activation is required before creating/joining an organization. |
| D-08 | Logout revokes refresh token; access tokens are short-lived. |
| D-09 | Invitation acceptance requires verified email match. |
| D-10 | Owner/admin may invite admin/member; nobody invites an owner. |
| D-11 | Members can view all tasks in their organization; editing is restricted. |
| D-12 | Member removal ends access immediately and unassigns/reassigns open tasks atomically. |
| D-13 | Owner must transfer ownership before leaving; exactly one owner at all times. |
| D-14 | Organization deletion is soft deletion first; hard purge is controlled and later. |
| D-15 | Task deletion is soft deletion; audit is retained. |
| D-16 | Task statuses are `todo`, `in_progress`, `in_review`, `completed`, `cancelled`; overdue is derived. |
| D-17 | Members edit/status-change only created/assigned tasks; owner/admin edit any organization task. |
| D-18 | Owner/admin see full organization audit; members see own activity only. |
| D-19 | Platform admin receives metadata only by default; no silent tenant-data access. |
| D-20 | Email notifications only; no in-app inbox in v1. |
| D-21 | Deadline reminders are idempotent and use organization timezone. |
| D-22 | Externally exposed resource IDs are UUIDs. |
| D-23 | Page-number pagination with maximum page size. |
| D-24 | Task concurrency uses version checking; stale updates conflict. |

### 1.6 Requirement conventions

- Requirement IDs are frozen from the RTM. This SRS contains all 175 IDs exactly once as requirement headings.
- `shall` means mandatory for the stated priority/scope. P2 items may be deferred only by explicit scope decision recorded in the RTM.
- Acceptance criteria are measurable test outcomes. For P0 requirements, both positive and negative scenarios are required.
- Endpoint names in this SRS are requirements-level contracts. Full request/response schemas belong to the API Specification and must not contradict this SRS or the RTM.
- Database field names are requirements-level logical names. Physical schema belongs to the Database Design Document and must preserve the invariants stated here.

---

## 2. System overview

The system is a modular-monolithic REST API. Clients authenticate with JWTs, select an organization explicitly in the URL, and operate only through an active membership in that organization. PostgreSQL stores global user accounts and tenant-owned rows in a shared schema. Redis/Celery handle email and reminders after business transactions commit. Audit events commit with the business change.

```mermaid
flowchart LR
    Client[API client] -->|Bearer JWT + organization ID in URL| API[Django / DRF modular monolith]
    API --> Auth[Authentication + membership + RBAC checks]
    Auth --> Services[Business services with explicit organization context]
    Services --> DB[(PostgreSQL shared schema + RLS)]
    Services --> Audit[Audit event in same transaction]
    Audit --> DB
    Services -->|after commit| Queue[Redis / Celery]
    Queue --> Email[Email delivery]
    API --> Docs[OpenAPI / Swagger]
    API --> Obs[Logs / Sentry / health checks]
```

### 2.1 Tenant-isolation model

1. User identity is global; organization access is never global.
2. Every tenant request names one organization in the URL.
3. The server loads the caller's membership for that organization from the database on every request.
4. Role and object permissions are evaluated from that membership.
5. Every tenant query is scoped by `organization_id`.
6. Tenant relationships are constrained so references cannot cross organizations.
7. PostgreSQL RLS provides a second enforcement layer.
8. Background jobs carry organization/resource IDs and revalidate state before acting.
9. Platform administration does not bypass these rules for tenant business data.

### 2.2 Principal workflows

Registration/activation, organization creation, invitation, role change, task lifecycle, audit review, member removal, ownership transfer, deadline reminder, and cross-tenant rejection are specified as use cases in §7 and as requirements in §8.

---

## 3. User roles and permission matrix

### 3.1 Roles

| Role | Responsibilities | Restrictions |
|---|---|---|
| Platform administrator | Operate platform, view metadata/aggregates, deactivate/reactivate organizations/users with reason, oversee health/backups | No normal access to tenant tasks, audit details, invitations, or member lists; no organization role by virtue of platform role |
| Organization owner | Full organization control, ownership transfer, deactivation/deletion, member/invitation/task/audit management | Exactly one per organization; cannot leave/be removed before transfer; cannot access other tenants without membership |
| Organization admin | Manage organization profile, invitations, members except owner/self-role, all organization tasks, full organization audit | Cannot transfer ownership, delete/deactivate organization, modify owner, promote self, or access other tenants |
| Organization member | View organization/members/tasks, create tasks, edit/status-change created/assigned tasks, view own activity | Cannot invite, manage members/roles, view full audit, edit unrelated tasks, or access other tenants |
| Anonymous visitor | Register, activate, log in, request/confirm password reset, use invitation token flow only as specified | No organization, task, member, or audit access |
| System/Celery worker | Send committed email/reminders with explicit tenant context | Must revalidate tenant/resource/membership state; must not act across tenants |

### 3.2 Permission matrix

| Action | Owner | Admin | Member | Platform admin |
|---|---:|---:|---:|---:|
| View organization profile | Yes | Yes | Yes | Metadata only |
| Update organization profile/timezone | Yes | Yes | No | No |
| Deactivate/reactivate organization | Yes | No | No | Yes, with reason and audit |
| Soft-delete organization | Yes | No | No | No; controlled purge only after retention |
| Transfer ownership | Yes | No | No | No |
| List members | Yes | Yes | Yes | Counts only |
| Invite member/admin | Yes | Yes | No | No |
| Cancel/resend/list invitations | Yes | Yes | No | No |
| Change member/admin role | Yes | Yes, except owner/self | No | No |
| Remove member/admin | Yes | Yes, except owner | No | No |
| Leave organization | Only after transfer | Yes | Yes | N/A |
| Create task | Yes | Yes | Yes | No |
| View organization tasks | Yes | Yes | Yes | No |
| Edit/assign/delete any task | Yes | Yes | No | No |
| Edit/assign/delete own created or assigned task | Yes | Yes | Yes, per transition rules | No |
| Change status of assigned/created task | Yes | Yes | Yes, per state machine | No |
| View full organization audit | Yes | Yes | No | No |
| View own activity | Yes | Yes | Yes | Own platform actions |
| Platform metadata/user/org state operations | No | No | No | Yes, audited |

---

## 4. Business rules

| ID | Business rule |
|---|---|
| BR-001 | One user may belong to multiple organizations, with a different role in each. |
| BR-002 | Each active/deactivated organization has exactly one active owner membership; soft-deleted organization history preserves the final owner record. |
| BR-003 | A task belongs to exactly one organization and references only memberships of that organization. |
| BR-004 | A task cannot be assigned to a user/membership outside its organization. |
| BR-005 | Nobody can promote themselves; admin cannot modify/remove the owner. |
| BR-006 | Only the owner can transfer ownership, and transfer is atomic. |
| BR-007 | Invitation, activation, and password-reset tokens expire, are single-use, and are stored hashed. |
| BR-008 | Audit records cannot be modified/deleted through normal application operations and never contain secrets. |
| BR-009 | Organization data must never be exposed across tenants, including through search, filters, counts, errors, email, jobs, logs, or platform endpoints. |
| BR-010 | Removed/left/deactivated users lose tenant access immediately; historical references remain. |
| BR-011 | Open tasks of a removed/left member are unassigned or reassigned atomically; done/cancelled history is preserved. |
| BR-012 | Email activation is required before creating/joining an organization. |
| BR-013 | Platform power is not organization membership. |
| BR-014 | Soft-deleted organizations/tasks are inaccessible to normal operations; hard purge is controlled and retention-bound. |
| BR-015 | Deadline reminders and notification jobs are idempotent and tenant-revalidating. |
| BR-016 | Every critical mutation and its audit event commit or roll back together. |

---

## 5. Data requirements summary

Physical design is deferred to the Database Design Document, but these logical entities and invariants are mandatory:

| Entity | Tenant-owned | Mandatory logical content/invariants |
|---|---:|---|
| User | No | UUID, normalized unique email, password hash, display name, display timezone, verified/active state, platform-admin flag/role, timestamps |
| Organization | Tenant | UUID, name, timezone, status, deactivated/deleted timestamps, timestamps |
| Membership | Yes | UUID, organization, user, role, status, joined/removed/left timestamps; unique organization+user; one active owner |
| Invitation | Yes | UUID, organization, invited email, intended role, token hash, expiry, status, invited by, accepted by/timestamps; one pending per organization+email |
| Task | Yes | UUID, organization, creator membership, optional assignee membership, title, description, status, priority, due_at, completed metadata, deleted metadata, version, timestamps |
| AuditLog | Usually | UUID, organization nullable only for platform/auth events, actor, actor type, action, resource type/ID, old/new values, metadata, timestamp; immutable |
| Refresh-token records | No | Simple JWT outstanding/blacklist records sufficient for rotation/revocation |
| Idempotency records | Scoped | Actor, endpoint, organization where applicable, key, request hash, response reference/status, expiry |
| Reminder records/keys | Yes | Task, assignee membership, reminder type, due_at value, sent state, unique idempotency key |

No in-app Notification entity is required in v1. Email delivery metadata may be retained operationally without becoming a user inbox.

---

## 6. External interfaces and constraints

- REST API over HTTPS in production, JSON request/response bodies, `/api/v1/` base path.
- OpenAPI schema and Swagger UI through drf-spectacular; exact docs URL and access policy are finalized in the API Specification.
- PostgreSQL, Redis, Celery worker/Beat, email provider/SMTP, Sentry, Docker/Compose, Gunicorn, Nginx, GitHub Actions.
- Exact package versions are verified and pinned at implementation start under D-01; this SRS does not invent patch versions.
- Email links require a configured public base URL/origin. The value is deployment configuration, not hard-coded tenant data.

---

## 7. Use cases

### UC-01 Register and activate user

- **Actor:** Anonymous visitor
- **Preconditions:** Valid email/password; email delivery configured
- **Main flow:** Submit registration; system creates unverified account and queues activation email after commit; user follows link within 24 hours; account becomes verified.
- **Alternative flows:** Resend activation invalidates old token.
- **Failure conditions:** Duplicate/weak password/expired or reused token/rate limit.
- **Expected result:** Verified account can log in and create/join organizations; unverified account cannot.

### UC-02 Create organization

- **Actor:** Verified user
- **Preconditions:** Authenticated, active, verified
- **Main flow:** Submit name/timezone; system creates organization, owner membership, and audit event atomically.
- **Alternative flows:** None.
- **Failure conditions:** Unverified/deactivated user; invalid name/timezone.
- **Expected result:** Creator is sole owner; organization appears only in creator's list.

### UC-03 Invite employee

- **Actor:** Owner/admin
- **Preconditions:** Active organization; inviter has role; invitee email/role valid
- **Main flow:** Create pending invitation; queue email after commit; invitee registers/verifies matching email if needed; accepts within 7 days; membership and audit commit atomically.
- **Alternative flows:** Reject, cancel, resend, expire.
- **Failure conditions:** Existing member, duplicate pending, wrong email, reused/expired/cancelled token.
- **Expected result:** Exactly one membership with intended role; token cannot be reused.

### UC-04 Change member role

- **Actor:** Owner/admin
- **Preconditions:** Target is active member/admin in same organization; actor restrictions pass
- **Main flow:** Submit new role; system validates owner/self rules; updates membership and audit atomically; next request uses new role.
- **Alternative flows:** None.
- **Failure conditions:** Admin targets owner/self; member attempts; cross-tenant membership ID.
- **Expected result:** Role changes only in that organization; audit shows old/new role.

### UC-05 Create and assign task

- **Actor:** Owner/admin/member
- **Preconditions:** Active membership; assignee if present is active member of same organization
- **Main flow:** Create task with creator membership; optionally assign; audit commits; assignment email queues after commit.
- **Alternative flows:** Create unassigned; reassign; unassign.
- **Failure conditions:** Cross-tenant assignee; invalid fields; stale version on later update; duplicate idempotency key with different body.
- **Expected result:** Task exists only in its organization; assignee notified once; TASK-015 holds.

### UC-06 Complete task

- **Actor:** Assignee/creator/owner/admin
- **Preconditions:** Task is in a state allowing completion; actor passes object rule; current version supplied
- **Main flow:** Move through allowed transitions to done; completion metadata and audit commit.
- **Alternative flows:** Send back from review; reopen done task; cancel task.
- **Failure conditions:** Invalid transition; unrelated member; stale version.
- **Expected result:** Done task has completed_at/by; reopening clears them; every transition audited.

### UC-07 Review audit history

- **Actor:** Owner/admin
- **Preconditions:** Active membership with owner/admin role
- **Main flow:** List/filter/paginate organization audit events; inspect actor/resource/old/new/metadata.
- **Alternative flows:** Member views own activity only.
- **Failure conditions:** Member requests full audit; non-member forged organization; cross-tenant resource filter.
- **Expected result:** Only own-organization events returned; secrets absent; records immutable.

### UC-08 Attempt cross-tenant access

- **Actor:** Authenticated outsider
- **Preconditions:** Attacker knows/guesses another organization's or task's UUID
- **Main flow:** Request read/update/delete/assign/audit/membership operation under forged tenant context.
- **Alternative flows:** Try copied task ID under attacker's own organization; try platform route.
- **Failure conditions:** System must reject every attempt.
- **Expected result:** Generic 404/denial, no data leak, no data change, security signal recorded.

### UC-09 Remove member

- **Actor:** Owner/admin
- **Preconditions:** Target is removable; open-task handling chosen
- **Main flow:** Remove membership; unassign/reassign open tasks; audit all changes atomically; removed user's next tenant request fails.
- **Alternative flows:** Member leaves voluntarily; owner transfers first.
- **Failure conditions:** Admin removes owner; owner removes self; reassign target outside organization.
- **Expected result:** Access ends immediately; no open task points to removed membership; history preserved.

### UC-10 Transfer ownership

- **Actor:** Owner
- **Preconditions:** Target active member/admin in same organization
- **Main flow:** Owner submits target; old owner becomes admin and target becomes owner atomically; audit events commit.
- **Alternative flows:** None.
- **Failure conditions:** Target outsider/removed/deactivated/self; concurrent transfer.
- **Expected result:** Exactly one owner before, during observable states, and after.

---

## 8. Requirements

Every RTM requirement appears below exactly once as a heading. Priority, permission, database impact, API mapping, test ID, and acceptance criteria are carried from the RTM. Module rules above and error rules in each entry are part of the requirement.

### 8.1 Authentication and Account Management

#### Detailed authentication rules

- Email is the sole login identifier. There is no username login in v1. Email is trimmed and lower-cased for uniqueness and lookup; the display form may preserve the submitted case only if the database design proves case-insensitive uniqueness still holds.
- Password policy: minimum 12 characters, maximum 128 characters, not entirely numeric, not a commonly used password, and not too similar to the email or profile name. Passwords are stored only with Django's configured strong password hasher.
- Registration creates an unverified, active account that cannot create or join an organization until email activation succeeds. Registration responses must not confirm whether an email was already registered beyond the documented validation behaviour needed for usability; password-reset requests always return the same accepted response for known and unknown emails.
- Activation tokens expire after **24 hours**, are single-use, and are stored hashed. Resending activation invalidates the previous activation token.
- Access tokens expire after **15 minutes**. Refresh tokens expire after **7 days from issuance**, rotate on every successful refresh, and the predecessor is blacklisted immediately. Reuse of a rotated refresh token fails and is recorded as a security event.
- Logout blacklists the presented refresh token. An already-issued access token may remain cryptographically valid until its 15-minute expiry, but account deactivation and membership/role changes are still enforced from the database on every request.
- Password-reset tokens expire after **1 hour**, are single-use, and successful reset blacklists every refresh token for the account. Password change requires the current password and blacklists refresh tokens other than the current session's replacement token if one is issued.
- Rate limits, enforced server-side: login **5 failed attempts per 5 minutes per IP + normalized email**; registration **5 per hour per IP**; activation resend **3 per hour per account/IP**; password-reset request **3 per hour per email/IP**; token acceptance endpoints **10 per hour per IP**. Exceeding a limit returns `429` with `Retry-After` where practical.
- Profile update may change display name (1–120 characters) and display timezone (valid IANA name). Email change is **out of scope for v1** and must not be silently implemented through profile update.
- Self-deactivation requires password confirmation. A user who is sole owner of an active organization cannot deactivate until ownership is transferred or the organization is deactivated/deleted under ORG rules. Deactivation preserves membership and audit history.

#### AUTH-001 — User can register with email and password; email is unique case-insensitively

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: User can register with email and password; email is unique case-insensitively.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Valid registration creates inactive/unverified account; duplicate email in any case is rejected without revealing extra account data.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.email normalized + unique index; password hash only. API: POST /api/v1/auth/register/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-001; TEST-AUTH-001-NEG.

#### AUTH-002 — Registration password must satisfy the documented password policy and be stored only as a strong hash

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Registration password must satisfy the documented password policy and be stored only as a strong hash.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Weak password returns field error; database and logs contain no plaintext password.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.password hash; no plaintext anywhere. API: POST /api/v1/auth/register/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-002; TEST-AUTH-002-NEG.

#### AUTH-003 — Email activation is required before creating or joining an organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Email activation is required before creating or joining an organization.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public with token / authenticated.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Unverified user cannot create organization or accept invitation; valid token activates once; reused/expired token fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.is_email_verified, activation token hash/expiry. API: POST /api/v1/auth/activate/ ; POST /api/v1/auth/activate/resend/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-003; TEST-AUTH-003-NEG.

#### AUTH-004 — User can log in with verified email and correct password and receives access + refresh tokens

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: User can log in with verified email and correct password and receives access + refresh tokens.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public, rate-limited.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Correct credentials return token pair; wrong password and unknown email return the same generic error.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.last_login_at; refresh-token blacklist tables. API: POST /api/v1/auth/login/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-004; TEST-AUTH-004-NEG.

#### AUTH-005 — Access tokens are short-lived JWTs validated on every protected request

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Access tokens are short-lived JWTs validated on every protected request.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Expired, malformed, or wrong-signature token returns 401; valid token identifies exactly one user.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: No access-token table; user status checked per request. API: All protected /api/v1/ endpoints. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-005; TEST-AUTH-005-NEG.

#### AUTH-006 — Refresh tokens rotate on every use and the previous token is revoked

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Refresh tokens rotate on every use and the previous token is revoked.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Valid refresh token.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Refresh returns new pair; replaying the old refresh token fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Simple JWT blacklist/outstanding token records. API: POST /api/v1/auth/token/refresh/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-006; TEST-AUTH-006-NEG.

#### AUTH-007 — Logout revokes the presented refresh token

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Logout revokes the presented refresh token.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** After logout the refresh token cannot mint access tokens; limitation for already-issued access tokens is documented.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Refresh-token blacklist record. API: POST /api/v1/auth/logout/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-007; TEST-AUTH-007-NEG.

#### AUTH-008 — Password reset uses an expiring single-use token sent by email and does not enumerate accounts

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Password reset uses an expiring single-use token sent by email and does not enumerate accounts.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public, rate-limited.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Known and unknown emails receive equivalent responses; valid token resets once; expired/reused token fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-008 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Password-reset token hash/expiry or Django token generator state. API: POST /api/v1/auth/password-reset/ ; POST /api/v1/auth/password-reset/confirm/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-008; TEST-AUTH-008-NEG.

#### AUTH-009 — Password reset revokes all refresh tokens for the account

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Password reset revokes all refresh tokens for the account.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public with token.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** All pre-reset refresh tokens fail after reset.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-009 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Refresh-token blacklist records for user. API: POST /api/v1/auth/password-reset/confirm/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-009; TEST-AUTH-009-NEG.

#### AUTH-010 — Authenticated user can change password by proving the current password; other refresh tokens are revoked

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Authenticated user can change password by proving the current password; other refresh tokens are revoked.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Wrong current password fails; success revokes other sessions' refresh tokens.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.password hash; blacklist records. API: POST /api/v1/auth/password-change/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-010; TEST-AUTH-010-NEG.

#### AUTH-011 — Authenticated user can retrieve and update own profile (name, display timezone)

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Authenticated user can retrieve and update own profile (name, display timezone).
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user (self only).
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** User sees only own profile; another user's ID cannot be read or changed through profile endpoints.
- **Traceability:** Database: users profile fields. API: GET/PATCH /api/v1/users/me/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-011.

#### AUTH-012 — Account deactivation blocks login, refresh, and tenant access while preserving history

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Account deactivation blocks login, refresh, and tenant access while preserving history.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Self or platform admin.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Deactivated user cannot log in/refresh/use tenant endpoints; audit and membership history remain.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-012 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users.is_active/deactivated_at; memberships retained. API: POST /api/v1/users/me/deactivate/ ; platform deactivation endpoint. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-012; TEST-AUTH-012-NEG.

#### AUTH-013 — Platform admin can reactivate a deactivated account with an audited reason

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Platform admin can reactivate a deactivated account with an audited reason.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Platform admin.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Reactivation restores login ability and writes platform audit event with actor and reason.
- **Traceability:** Database: users.is_active; audit_logs platform event. API: POST /api/v1/platform/users/{user_id}/reactivate/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-013.

#### AUTH-014 — Authentication endpoints are rate-limited against brute force

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Authentication endpoints are rate-limited against brute force.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Public.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Excess attempts are throttled with 429 and do not reveal whether the account exists.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-014 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Redis rate-limit counters; no password storage. API: POST /api/v1/auth/login/ and reset/register endpoints. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-014; TEST-AUTH-014-NEG.

#### AUTH-015 — Deactivated or unverified account state is enforced even with an unexpired access token

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: Deactivated or unverified account state is enforced even with an unexpired access token.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Token issued before deactivation stops working for protected endpoints.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUTH-015 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users status fields checked in authentication. API: All protected endpoints. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-015; TEST-AUTH-015-NEG.

#### AUTH-016 — User can list own organization memberships with role and status

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** accounts
- **Requirement:** The system shall satisfy the following: User can list own organization memberships with role and status.
- **Authentication:** Public or Bearer JWT as stated per endpoint.
- **Authorization / permission:** Authenticated user (self only).
- **Tenant isolation:** No tenant data exposed; account state checked on every authenticated request.
- **Business rule:** BR-AUTH: identity is global; organization access requires separate active membership.
- **Validation and error conditions:** Unauthenticated/invalid token `401`; validation `400`; rate limit `429`; deactivated/unverified restrictions use the documented auth error without account enumeration. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Only own active memberships are returned; other users' memberships never appear.
- **Traceability:** Database: memberships joined to organizations. API: GET /api/v1/users/me/organizations/. Implementation component: accounts.services + accounts.permissions. Test: TEST-AUTH-016.

### 8.2 Organization Management

#### Detailed organization rules

- Organization name: required, trimmed, 2–120 characters. Names are **not globally unique**. No organization slug is required in v1; the UUID is the identity. This resolves ORG-011 without inventing a public URL namespace.
- Organization timezone: required at creation, valid IANA timezone, default `UTC` only if the client omits it and the API specification records that default.
- Creation is atomic: organization row, owner membership, and audit event commit together or not at all.
- Organization states: `active`, `deactivated`, `deleted` (soft-deleted). Normal tenant endpoints require `active`, except owner/platform recovery actions explicitly specified for deactivated organizations. Deleted organizations have no normal recovery endpoint in v1.
- Soft deletion requires owner authentication, exact organization-name confirmation, and an audit event. Business data becomes inaccessible immediately. Hard purge may occur only after **90 days** through a controlled platform process, subject to audit-retention and legal-hold rules in §9 and open item OI-04.
- Ownership transfer target must be an active member/admin of the same organization, not the current owner, not deactivated, and not removed. Transfer is atomic and audited for both memberships.
- A deactivated organization blocks member task/member/invitation/audit access. The owner may view minimal organization state and reactivate or soft-delete it; platform admin may reactivate/deactivate with reason.

#### ORG-001 — Verified user can create an organization and becomes its sole owner atomically

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Verified user can create an organization and becomes its sole owner atomically.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Verified authenticated user.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Creation returns organization; creator is owner; no state exists with organization but no owner.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organizations row + memberships owner row in one transaction. API: POST /api/v1/organizations/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-001; TEST-ORG-001-NEG.

#### ORG-002 — Authenticated user can list only organizations they actively belong to

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Authenticated user can list only organizations they actively belong to.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** List contains own organizations only; organizations of other tenants are absent.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships + organizations. API: GET /api/v1/organizations/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-002; TEST-ORG-002-NEG.

#### ORG-003 — Member can retrieve own organization profile; non-member receives 404

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Member can retrieve own organization profile; non-member receives 404.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member succeeds; non-member and nonexistent ID both return generic 404.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organizations fields. API: GET /api/v1/organizations/{organization_id}/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-003; TEST-ORG-003-NEG.

#### ORG-004 — Owner/admin can update organization profile and timezone; member cannot

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Owner/admin can update organization profile and timezone; member cannot.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Owner/admin update succeeds and is audited; member receives 403.
- **Traceability:** Database: organizations name/timezone/profile fields. API: PATCH /api/v1/organizations/{organization_id}/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-004.

#### ORG-005 — Exactly one active owner exists per organization at all times

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Exactly one active owner exists per organization at all times.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** System invariant.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Concurrent role/transfer operations cannot produce zero or two owners.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Partial unique constraint on active owner membership. API: All membership/ownership endpoints. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-005; TEST-ORG-005-NEG.

#### ORG-006 — Only owner can transfer ownership to an active admin/member of the same organization, atomically

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Only owner can transfer ownership to an active admin/member of the same organization, atomically.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner only.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** New owner becomes owner and old owner becomes admin in one transaction; transfer to outsider/non-member fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships roles for old/new owner; audit events. API: POST /api/v1/organizations/{organization_id}/transfer-ownership/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-006; TEST-ORG-006-NEG.

#### ORG-007 — Owner can deactivate organization; normal member access is blocked and data preserved

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Owner can deactivate organization; normal member access is blocked and data preserved.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner only.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Members cannot use tenant endpoints while deactivated; data and audit remain intact.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organizations.status/deactivated_at. API: POST /api/v1/organizations/{organization_id}/deactivate/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-007; TEST-ORG-007-NEG.

#### ORG-008 — Owner can reactivate a deactivated organization

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Owner can reactivate a deactivated organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner only.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Reactivation restores member access according to current memberships.
- **Traceability:** Database: organizations.status. API: POST /api/v1/organizations/{organization_id}/reactivate/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-008.

#### ORG-009 — Owner can soft-delete organization after explicit confirmation; hard purge is a later controlled process

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Owner can soft-delete organization after explicit confirmation; hard purge is a later controlled process.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner only.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Deleted organization is inaccessible to members; audit retained; no immediate hard deletion of tenant history.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-009 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organizations.deleted_at/status; retention fields. API: DELETE /api/v1/organizations/{organization_id}/. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-009; TEST-ORG-009-NEG.

#### ORG-010 — Organization timezone is a valid IANA timezone used for reminders/reporting; timestamps stored in UTC

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Organization timezone is a valid IANA timezone used for reminders/reporting; timestamps stored in UTC.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin for update.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invalid timezone rejected; stored timestamps remain UTC.
- **Traceability:** Database: organizations.timezone; timestamptz columns. API: POST/PATCH organization endpoints. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-010.

#### ORG-011 — Organization names need not be globally unique; any slug uniqueness and reuse-after-deletion rule is explicit

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Organization names need not be globally unique; any slug uniqueness and reuse-after-deletion rule is explicit.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Verified user / owner/admin.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Two organizations may share a display name; slug behaviour matches the documented rule in tests.
- **Traceability:** Database: organizations name/slug constraints as designed. API: POST/PATCH organization endpoints. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-011.

#### ORG-012 — Forged organization ID never grants access without active membership

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** organizations
- **Requirement:** The system shall satisfy the following: Forged organization ID never grants access without active membership.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Active member only.
- **Tenant isolation:** Organization resolved from URL; active membership required; non-member receives 404.
- **Business rule:** BR-ORG: exactly one active owner; deactivated/deleted organizations block normal access.
- **Validation and error conditions:** Non-member or deleted/inaccessible organization `404`; member without role `403`; invalid state/confirmation `400` or `409` as specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Authenticated non-member using a real other-tenant ID receives 404 on read and write endpoints.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for ORG-012 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships lookup by organization_id + user_id. API: All /organizations/{organization_id}/ endpoints. Implementation component: organizations.services + organizations.selectors. Test: TEST-ORG-012; TEST-ORG-012-NEG.

### 8.3 Membership Management

#### Detailed membership rules

- Membership states: `active`, `removed`, `left`. Only `active` membership grants access. Historical rows are preserved.
- Roles: exactly `owner`, `admin`, `member`. Role is stored on membership, never as a global user role, except platform administration which is separate.
- Rejoining after removal/leaving occurs only through a new invitation; acceptance reactivates the single membership row with the invited role and preserves history. It must not create a second membership row.
- Removal/leaving immediately ends tenant access and, in the same transaction, unassigns open tasks (`todo`, `in_progress`, `in_review`) assigned to that membership unless the request explicitly reassigns them to another active member of the same organization. Done/cancelled task history keeps the historical assignee reference.
- Admin may change/remove member/admin targets except: the owner, themselves for role change, and any action that would leave zero owners. Owner may change/remove admin/member targets but cannot remove themselves as owner.
- Member list exposes only: membership ID, user ID, display name, email, role, status, joined date. It never exposes password, token, platform, or unrelated profile data.

#### MEMBER-001 — Member can list members of own organization with role and status

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Member can list members of own organization with role and status.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** List is tenant-scoped and exposes only approved member fields.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships + users (limited fields). API: GET /api/v1/organizations/{organization_id}/members/. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-001; TEST-MEMBER-001-NEG.

#### MEMBER-002 — One user has at most one membership per organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: One user has at most one membership per organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** System invariant.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Duplicate membership creation is rejected at service and database level.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Unique (organization_id, user_id) on memberships. API: Invitation acceptance and membership endpoints. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-002; TEST-MEMBER-002-NEG.

#### MEMBER-003 — One user may belong to multiple organizations with different roles in each

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: One user may belong to multiple organizations with different roles in each.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Admin rights in organization A do not grant admin rights in organization B.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships rows per organization. API: GET /api/v1/users/me/organizations/ and tenant endpoints. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-003; TEST-MEMBER-003-NEG.

#### MEMBER-004 — Owner/admin can change member/admin roles within the same organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Owner/admin can change member/admin roles within the same organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin with restrictions.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Role change succeeds for allowed target and is audited with old/new role.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.role; audit event. API: PATCH /api/v1/organizations/{organization_id}/members/{membership_id}/. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-004; TEST-MEMBER-004-NEG.

#### MEMBER-005 — Nobody can promote themselves or change their own role

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Nobody can promote themselves or change their own role.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin with restrictions.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Self role-change attempt is rejected even for admin.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.role. API: PATCH member endpoint. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-005; TEST-MEMBER-005-NEG.

#### MEMBER-006 — Admin cannot demote, remove, or modify the owner

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Admin cannot demote, remove, or modify the owner.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Admin restricted; owner protected.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Admin attempts against owner fail; owner remains owner.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.role/status. API: PATCH/DELETE member endpoints. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-006; TEST-MEMBER-006-NEG.

#### MEMBER-007 — Owner/admin can remove a member/admin; access ends immediately

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Owner/admin can remove a member/admin; access ends immediately.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin with restrictions.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Removed user immediately receives 404 for tenant endpoints even with unexpired access token.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.status/removed_at; tasks assignee handling. API: DELETE /api/v1/organizations/{organization_id}/members/{membership_id}/. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-007; TEST-MEMBER-007-NEG.

#### MEMBER-008 — Removing a member unassigns or reassigns their open tasks in the same transaction

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Removing a member unassigns or reassigns their open tasks in the same transaction.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** No open task remains assigned to removed membership; completed-task history is preserved.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-008 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks.assignee_membership_id; memberships status. API: DELETE member endpoint. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-008; TEST-MEMBER-008-NEG.

#### MEMBER-009 — Admin/member can leave an organization; owner must transfer ownership first

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Admin/member can leave an organization; owner must transfer ownership first.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Admin/member; owner restricted.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member leave succeeds and ends access; owner leave without transfer is rejected.
- **Traceability:** Database: memberships.status/left_at; tasks assignee handling. API: POST /api/v1/organizations/{organization_id}/leave/. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-009.

#### MEMBER-010 — Membership status is validated on every tenant request

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Membership status is validated on every tenant request.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Active member only.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Suspended/removed/deactivated membership cannot access tenant data.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for MEMBER-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.status checked per request. API: All tenant endpoints. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-010; TEST-MEMBER-010-NEG.

#### MEMBER-011 — Direct member addition bypassing invitation is not available in v1

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Direct member addition bypassing invitation is not available in v1.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** N/A.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** API schema contains no direct-add-member endpoint; membership creation paths are only organization creation and invitation acceptance.
- **Traceability:** Database: No direct-add path; memberships created via invitation/creation only. API: No endpoint (explicitly absent). Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-011.

#### MEMBER-012 — Member list pagination, search, and role/status filtering are tenant-scoped and allowlisted

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** memberships
- **Requirement:** The system shall satisfy the following: Member list pagination, search, and role/status filtering are tenant-scoped and allowlisted.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** Membership queries always scoped by organization_id from URL.
- **Business rule:** BR-MEMBER: one membership per user per organization; role is per organization.
- **Validation and error conditions:** Non-member `404`; insufficient role `403`; protected owner/self-role/zero-owner violations `403` or `409` as specified and change nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Filters cannot return members from another organization; invalid sort/filter values are rejected or safely ignored per API spec.
- **Traceability:** Database: memberships indexes (organization_id, role/status). API: GET members endpoint with query parameters. Implementation component: memberships.services + memberships.selectors. Test: TEST-MEMBER-012.

### 8.4 Invitation Management

#### Detailed invitation rules

- Invited email is normalized. Intended role is `admin` or `member` only. Invitation expiry is **7 days** from creation/resend.
- Invitation states: `pending`, `accepted`, `rejected`, `cancelled`, `expired`, `superseded`. Only `pending` and unexpired invitations can be accepted/rejected.
- Raw token is generated with at least 256 bits of entropy, sent only in the invitation email/link, and stored only as a hash. Audit/logs/responses never contain the raw token.
- At most one pending invitation exists per organization + normalized email. Resend supersedes the old token and resets expiry.
- Acceptance requires an authenticated, active, email-verified account whose normalized email exactly matches the invitation email. If no account exists, the person registers and verifies that email first.
- Acceptance, membership creation/reactivation, invitation terminal-state change, and audit event are one transaction. Concurrent acceptance produces one membership and one success; other attempts receive a documented conflict/gone response without duplicating membership.
- Inviting an active member returns `409`. Inviting a removed/left former member is allowed and reactivates membership on acceptance with the invited role.

#### INV-001 — Owner/admin can invite a person by email with intended role admin or member

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Owner/admin can invite a person by email with intended role admin or member.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invitation created pending; intended owner role is rejected.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations organization_id/email/role/status/expiry. API: POST /api/v1/organizations/{organization_id}/invitations/. Implementation component: invitations.services. Test: TEST-INV-001; TEST-INV-001-NEG.

#### INV-002 — Invitation token is cryptographically random, sent once, and stored only as a hash

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitation token is cryptographically random, sent once, and stored only as a hash.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin creates; invitee receives.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Database, logs, and audit contain no raw invitation token.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations.token_hash; no raw token column. API: POST invitation endpoint; email delivery. Implementation component: invitations.services. Test: TEST-INV-002; TEST-INV-002-NEG.

#### INV-003 — Invitation email is delivered asynchronously after commit

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitation email is delivered asynchronously after commit.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Email task runs only for committed invitation and contains correct organization/invitation link.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations row committed before Celery email task. API: POST invitation endpoint; Celery task. Implementation component: invitations.services. Test: TEST-INV-003; TEST-INV-003-NEG.

#### INV-004 — Invitee with verified matching email can accept and becomes a member with intended role

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitee with verified matching email can accept and becomes a member with intended role.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Authenticated verified invitee.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Acceptance creates exactly one membership and audit event; second acceptance fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships created/reactivated; invitations status accepted. API: POST /api/v1/invitations/accept/. Implementation component: invitations.services. Test: TEST-INV-004; TEST-INV-004-NEG.

#### INV-005 — Accepting account's verified email must match invited email

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Accepting account's verified email must match invited email.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Authenticated verified invitee.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Forwarded invitation cannot be accepted under a different email.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations.email vs users.email/is_email_verified. API: POST /api/v1/invitations/accept/. Implementation component: invitations.services. Test: TEST-INV-005; TEST-INV-005-NEG.

#### INV-006 — Invitee can reject an invitation; rejected invitation cannot later be accepted

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitee can reject an invitation; rejected invitation cannot later be accepted.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Invitee with token/account.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Rejection is final for that token and is audited.
- **Traceability:** Database: invitations.status rejected. API: POST /api/v1/invitations/reject/. Implementation component: invitations.services. Test: TEST-INV-006.

#### INV-007 — Owner/admin can cancel a pending invitation

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Owner/admin can cancel a pending invitation.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Cancelled token cannot be accepted; cancellation is audited.
- **Traceability:** Database: invitations.status cancelled. API: POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/cancel/. Implementation component: invitations.services. Test: TEST-INV-007.

#### INV-008 — Invitations expire after the documented period and expired tokens fail

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitations expire after the documented period and expired tokens fail.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Invitee.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Acceptance after expiry fails with documented error; expiry is enforced server-side.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-008 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations.expires_at/status. API: POST accept endpoint. Implementation component: invitations.services. Test: TEST-INV-008; TEST-INV-008-NEG.

#### INV-009 — Invitation tokens are single-use across accept, reject, cancel, expiry, and resend

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitation tokens are single-use across accept, reject, cancel, expiry, and resend.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Invitee / owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Any terminal-state token reuse fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-009 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations.status transitions; token hash. API: Invitation endpoints. Implementation component: invitations.services. Test: TEST-INV-009; TEST-INV-009-NEG.

#### INV-010 — Duplicate pending invitation for same organization and email is prevented

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Duplicate pending invitation for same organization and email is prevented.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Second pending invitation returns conflict or documented resend behaviour, never two live tokens.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Partial unique constraint on pending (organization_id, email). API: POST invitation endpoint. Implementation component: invitations.services. Test: TEST-INV-010; TEST-INV-010-NEG.

#### INV-011 — Resending an invitation issues a new token and invalidates the old one

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Resending an invitation issues a new token and invalidates the old one.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Old link fails; new link works until expiry/terminal state.
- **Traceability:** Database: invitations token hash/expiry updated or superseded row. API: POST .../invitations/{invitation_id}/resend/. Implementation component: invitations.services. Test: TEST-INV-011.

#### INV-012 — Inviting an existing active member returns conflict and creates no duplicate membership

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Inviting an existing active member returns conflict and creates no duplicate membership.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Existing member invitation is rejected; membership count unchanged.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-012 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships + invitations checks. API: POST invitation endpoint. Implementation component: invitations.services. Test: TEST-INV-012; TEST-INV-012-NEG.

#### INV-013 — Owner/admin can list invitations for own organization with status filtering

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Owner/admin can list invitations for own organization with status filtering.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** List shows only own organization's invitations and never raw tokens.
- **Traceability:** Database: invitations tenant-scoped indexes. API: GET /api/v1/organizations/{organization_id}/invitations/. Implementation component: invitations.services. Test: TEST-INV-013.

#### INV-014 — Invitation acceptance is idempotent-safe under retries and concurrency

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** invitations
- **Requirement:** The system shall satisfy the following: Invitation acceptance is idempotent-safe under retries and concurrency.
- **Authentication:** Bearer JWT; token flow for acceptance.
- **Authorization / permission:** Authenticated verified invitee.
- **Tenant isolation:** Invitation belongs to exactly one organization; token never grants access to another.
- **Business rule:** BR-INV: invitations are expiring, single-use, email-matched credentials.
- **Validation and error conditions:** Invalid/expired/used token fails without creating membership; wrong verified email `403`; duplicate/existing-member conflict `409`; non-member inviter `404`; member inviter `403`. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Concurrent accepts create one membership and one success outcome; retries do not duplicate.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for INV-014 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations status transition with locking/unique membership. API: POST /api/v1/invitations/accept/. Implementation component: invitations.services. Test: TEST-INV-014; TEST-INV-014-NEG.

### 8.5 Role-Based Access Control

#### Detailed authorization rules

Authorization is evaluated in this order for tenant endpoints:

1. Authenticate access token and current account state → otherwise `401`.
2. Resolve organization from URL and require active membership → otherwise generic `404`.
3. Require organization state to allow the action → otherwise documented `404`/`409` per endpoint contract.
4. Check role permission → otherwise `403`.
5. Fetch object scoped by `organization_id` → otherwise generic `404`.
6. Check object-level rule → otherwise `403`.
7. Validate payload and business transition → otherwise `400`/`409`/`422` as specified.

Role or membership claims inside a JWT must never substitute for current database membership. Client-supplied `role`, `is_platform_admin`, `organization_id` in a body, or owner fields must be ignored or rejected according to the API specification; they must never elevate privilege.

#### RBAC-001 — Organization roles are exactly owner, admin, and member in v1

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Organization roles are exactly owner, admin, and member in v1.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** System invariant.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invalid role values are rejected by API and database.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for RBAC-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.role check constraint. API: All tenant endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-001; TEST-RBAC-001-NEG.

#### RBAC-002 — Every protected endpoint declares required role/permission in API spec and code

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Every protected endpoint declares required role/permission in API spec and code.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per endpoint matrix.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** OpenAPI/permission audit finds no protected endpoint without a documented permission policy.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for RBAC-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: No direct DB impact; permission classes. API: All protected endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-002; TEST-RBAC-002-NEG.

#### RBAC-003 — Object-level permissions are checked after tenant membership and role checks

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Object-level permissions are checked after tenant membership and role checks.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix + object rule.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member with general access cannot edit another member's restricted task.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for RBAC-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Tenant-scoped object lookup. API: Detail/update/delete endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-003; TEST-RBAC-003-NEG.

#### RBAC-004 — Platform role does not grant organization role

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Platform role does not grant organization role.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Platform admin restricted.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Platform admin without membership receives 404 on tenant business endpoints.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for RBAC-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: users platform flag separate from memberships. API: Platform and tenant endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-004; TEST-RBAC-004-NEG.

#### RBAC-005 — Role changes take effect on the next request without requiring a new token

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Role changes take effect on the next request without requiring a new token.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Active member.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Demoted admin immediately loses admin actions; promoted member immediately gains allowed actions.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for RBAC-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: memberships.role read per request. API: All tenant endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-005; TEST-RBAC-005-NEG.

#### RBAC-006 — Permission matrix is tested for every role against every protected action

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** memberships/common
- **Requirement:** The system shall satisfy the following: Permission matrix is tested for every role against every protected action.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** All roles.
- **Tenant isolation:** Role read from membership in requested organization only, never from JWT claims.
- **Business rule:** BR-RBAC: least privilege; nobody promotes themselves; owner is protected.
- **Validation and error conditions:** Unauthenticated `401`; non-member `404`; insufficient role/object permission `403`; privilege-escalation fields never take effect. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** RBAC matrix tests cover positive and negative cases with no untested protected action.
- **Traceability:** Database: Test fixtures for owner/admin/member/platform/anonymous. API: All protected endpoints. Implementation component: common.permissions + memberships.services. Test: TEST-RBAC-006.

### 8.6 Task Management

#### Detailed task rules

- Fields: title required, trimmed, 1–200 characters; description optional, maximum 10,000 characters; priority one of `low`, `medium`, `high`, `urgent`, default `medium`; status one of `todo`, `in_progress`, `in_review`, `completed`, `cancelled`, default `todo`; due date/time optional, timezone-aware, stored UTC; assignee optional active membership in the same organization.
- Members can view all non-deleted tasks in their organization (approved D-11). Members may create tasks. Members may edit, assign/reassign/unassign, delete, or status-change only tasks they created or are assigned to, subject to transition rules. Owner/admin may perform those actions on any task in the organization.
- Creator and assignee are membership references, not bare user references, so tenant integrity can be enforced by composite foreign keys.
- Every task response includes `version`, starting at 1 and incrementing on every mutation. Task update, assignment, deletion, and status-change requests must present the current version; stale version returns `409` and changes nothing (approved D-24).
- Task creation, invitation acceptance, and ownership transfer support `Idempotency-Key`. Keys are scoped to actor + endpoint + organization where applicable, retained at least 24 hours, and reuse with a different request body returns `409`.
- Soft-deleted tasks are excluded from list, detail, search, filters, reminders, and counts. No restore endpoint is required in v1. Hard purge may occur after 90 days under retention/legal-hold rules.
- `overdue` is derived as `due_at < now AND status NOT IN (completed, cancelled) AND deleted_at IS NULL`. It is never stored as a status.

##### Task state machine

| From | Allowed to | Who may perform | Side effects |
|---|---|---|---|
| `todo` | `in_progress`, `cancelled` | Assignee, creator, owner, admin | Audit transition |
| `in_progress` | `todo`, `in_review`, `done`, `cancelled` | Assignee, creator, owner, admin | Entering `done` sets completion metadata |
| `in_review` | `in_progress`, `done`, `cancelled` | Creator, owner, admin; assignee may send back to `in_progress` | Entering `done` sets completion metadata |
| `done` | `in_progress` | Creator, owner, admin | Reopen clears completion metadata |
| `cancelled` | `todo` | Creator, owner, admin | Reopen from cancellation; completion metadata remains null |

Any transition not listed is invalid, returns the documented conflict/validation error, changes nothing, and writes no false success audit event. Same-status submission is not a transition; it is either a no-op success with no audit event or a validation error, and the API specification must choose one consistently before implementation.

#### TASK-001 — Member can create a task in own organization with title and optional description, priority, due date, assignee

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Member can create a task in own organization with title and optional description, priority, due date, assignee.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Created task belongs to URL organization, creator is current membership, defaults match spec, audit event written.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks organization_id/creator_membership_id/assignee_membership_id/status/priority/due_at. API: POST /api/v1/organizations/{organization_id}/tasks/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-001; TEST-TASK-001-NEG.

#### TASK-002 — Member can list tasks in own organization only

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Member can list tasks in own organization only.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** List never contains another organization's tasks.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks tenant-scoped query + indexes. API: GET /api/v1/organizations/{organization_id}/tasks/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-002; TEST-TASK-002-NEG.

#### TASK-003 — Member can retrieve a task in own organization; cross-tenant task ID returns 404

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Member can retrieve a task in own organization; cross-tenant task ID returns 404.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Own task succeeds; task ID from another tenant under this organization returns generic 404.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks scoped by organization_id + id. API: GET /api/v1/organizations/{organization_id}/tasks/{task_id}/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-003; TEST-TASK-003-NEG.

#### TASK-004 — Authorized user can update task title, description, priority, and due date

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Authorized user can update task title, description, priority, and due date.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin any; member own/assigned.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Allowed update succeeds and audits changed fields; unauthorized member receives 403.
- **Traceability:** Database: tasks fields + version/updated_at. API: PATCH /api/v1/organizations/{organization_id}/tasks/{task_id}/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-004.

#### TASK-005 — Authorized user can soft-delete a task; deleted task disappears from normal lists

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Authorized user can soft-delete a task; deleted task disappears from normal lists.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin; member own created if approved.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Deleted task absent from list/detail normal views; audit history retained.
- **Traceability:** Database: tasks.deleted_at/deleted_by_membership_id. API: DELETE /api/v1/organizations/{organization_id}/tasks/{task_id}/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-005.

#### TASK-006 — Authorized user can assign a task to an active member of the same organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Authorized user can assign a task to an active member of the same organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin; member own created if approved.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Assignment succeeds, assignee notified, audit records old/new assignee.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks.assignee_membership_id composite FK. API: PATCH task endpoint / assignment action as specified. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-006; TEST-TASK-006-NEG.

#### TASK-007 — Authorized user can reassign a task; previous assignee loses assignee rights

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Authorized user can reassign a task; previous assignee loses assignee rights.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin; member own created if approved.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Reassignment updates assignee atomically, notifies new assignee, audits change.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks.assignee_membership_id. API: PATCH task endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-007; TEST-TASK-007-NEG.

#### TASK-008 — Authorized user can unassign a task

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Authorized user can unassign a task.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin; member own created if approved.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Task becomes unassigned and remains visible per visibility rule.
- **Traceability:** Database: tasks.assignee_membership_id nullable. API: PATCH task endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-008.

#### TASK-009 — Task status transitions follow the approved state machine

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task status transitions follow the approved state machine.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Assignee/creator/owner/admin per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Each allowed transition succeeds and is audited; status values outside the set are rejected.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-009 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks.status check constraint; completed fields. API: PATCH /api/v1/organizations/{organization_id}/tasks/{task_id}/status/ or PATCH task. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-009; TEST-TASK-009-NEG.

#### TASK-010 — Invalid task status transitions are rejected without changing the task

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Invalid task status transitions are rejected without changing the task.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invalid transition returns documented conflict/validation error and writes no false audit event.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks.status unchanged on failure. API: Status update endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-010; TEST-TASK-010-NEG.

#### TASK-011 — Task priority uses the approved enumerated values and can be changed by authorized users

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task priority uses the approved enumerated values and can be changed by authorized users.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invalid priority rejected; valid change audited.
- **Traceability:** Database: tasks.priority check constraint. API: POST/PATCH task endpoints. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-011.

#### TASK-012 — Due date is stored in UTC; overdue is derived, not a stored status

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Due date is stored in UTC; overdue is derived, not a stored status.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Past-due incomplete task reports overdue; done/cancelled task does not.
- **Traceability:** Database: tasks.due_at timestamptz; no overdue status value. API: POST/PATCH/GET task endpoints. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-012.

#### TASK-013 — Task search matches title/description within own organization only

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task search matches title/description within own organization only.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Search results are tenant-scoped and case-insensitive per spec.
- **Traceability:** Database: tasks search indexes as designed. API: GET tasks endpoint ?search=. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-013.

#### TASK-014 — Task filtering supports status, priority, assignee, creator, due range, overdue, and date ranges

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task filtering supports status, priority, assignee, creator, due range, overdue, and date ranges.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Each filter returns only matching own-organization tasks; combined filters behave as documented.
- **Traceability:** Database: tasks composite indexes. API: GET tasks endpoint with filters. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-014.

#### TASK-015 — A task cannot be assigned to a user outside its organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: A task cannot be assigned to a user outside its organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin; member own created if approved.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Cross-organization assignment is rejected by service and impossible by database constraint; task unchanged.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-015 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks (organization_id, assignee_membership_id) composite FK to memberships (organization_id, id). API: PATCH /api/v1/organizations/{organization_id}/tasks/{task_id}/. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-015; TEST-TASK-015-NEG.

#### TASK-016 — Task sorting uses an allowlist only

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task sorting uses an allowlist only.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Allowed sorts work; arbitrary field injection cannot alter query structure.
- **Traceability:** Database: tasks indexes for allowed sorts. API: GET tasks endpoint ?ordering=. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-016.

#### TASK-017 — Task list pagination has documented default and maximum page size with total count

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task list pagination has documented default and maximum page size with total count.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Page size above maximum is capped/rejected per spec; pagination metadata is correct.
- **Traceability:** Database: No schema change; query limits. API: GET tasks endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-017.

#### TASK-018 — Members can view all tasks in their organization (pending D-11 approval)

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Members can view all tasks in their organization (pending D-11 approval).
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member can view task created/assigned to another member in same organization; never another tenant's task.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-018 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks tenant-scoped selector. API: GET tasks list/detail endpoints. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-018; TEST-TASK-018-NEG.

#### TASK-019 — Members can edit/status-change only tasks they created or are assigned to; owner/admin can edit any

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Members can edit/status-change only tasks they created or are assigned to; owner/admin can edit any.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Member restricted; owner/admin any.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member editing unrelated task receives 403; assignee/creator and owner/admin succeed per matrix.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-019 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks creator/assignee membership fields. API: PATCH/DELETE/status task endpoints. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-019; TEST-TASK-019-NEG.

#### TASK-020 — Completing a task records completed_at/completed_by; reopening clears them

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Completing a task records completed_at/completed_by; reopening clears them.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Done task has completion metadata; reopened task clears it and audit shows both transitions.
- **Traceability:** Database: tasks.completed_at/completed_by_membership_id. API: Status update endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-020.

#### TASK-021 — Cancelled is a terminal state distinct from done

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Cancelled is a terminal state distinct from done.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/creator per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Cancelled task cannot transition except through documented reopen rule if any; reports do not count it as done.
- **Traceability:** Database: tasks.status cancelled; completed fields null. API: Status update endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-021.

#### TASK-022 — Concurrent task updates use version checking or explicitly documented last-write-wins

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Concurrent task updates use version checking or explicitly documented last-write-wins.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Stale update is rejected with conflict if versioning approved; behaviour is tested either way.
- **Traceability:** Database: tasks.version or updated_at check. API: PATCH task endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-022.

#### TASK-023 — Task creator reference cannot point to a membership in another organization

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task creator reference cannot point to a membership in another organization.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Forged creator membership from another tenant cannot be stored.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for TASK-023 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: tasks (organization_id, creator_membership_id) composite FK. API: POST task endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-023; TEST-TASK-023-NEG.

#### TASK-024 — Task creation retry behaviour and idempotency are documented and tested where required

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** tasks
- **Requirement:** The system shall satisfy the following: Task creation retry behaviour and idempotency are documented and tested where required.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin/member.
- **Tenant isolation:** All task queries scoped by organization_id; composite FKs keep references in-tenant.
- **Business rule:** BR-TASK: a task belongs to exactly one organization and can only reference members of it.
- **Validation and error conditions:** Non-member/cross-tenant task `404`; member editing unrelated task `403`; invalid field/transition `400`/`409`/`422` as specified; stale version `409`; cross-tenant assignee rejected and task unchanged. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Duplicate retry does not create duplicate tasks if idempotency is required by API spec.
- **Traceability:** Database: Idempotency key storage if approved. API: POST task endpoint. Implementation component: tasks.services + tasks.selectors. Test: TEST-TASK-024.

### 8.7 Audit Logging

#### Detailed audit rules

- Audit creation is explicit in the business service and synchronous in the same database transaction as the mutation. Signals alone and Celery-only creation are prohibited for primary audit records.
- Minimum event fields: event ID, organization ID where applicable, actor user ID, actor type (`user`, `platform_admin`, `system`), action, resource type, resource ID, old values, new values, request/correlation ID, IP address, user agent, UTC timestamp, and safe metadata.
- Action vocabulary is controlled and namespaced, for example `organization.created`, `membership.role_changed`, `invitation.accepted`, `task.created`, `task.assigned`, `task.status_changed`, `platform.organization_deactivated`. New actions require documentation and test updates.
- Old/new values contain changed allowlisted fields only. Passwords, password hashes, JWTs, refresh tokens, activation/reset/invitation raw tokens, secret keys, and full request bodies are prohibited.
- Organization audit list/detail is owner/admin only. Members may use own-activity retrieval only. Platform audit is platform-admin only and must not become a route to tenant business content.
- Normal application operations cannot update/delete audit rows. Retention minimum is **24 months online or archive-retrievable**, after which archival/purge requires controlled platform process and legal-hold check (see OI-04).
- Failed authorization attempts do not create false business audit events. Security logging records actor, target organization ID, endpoint, outcome, and correlation ID without tenant payload.

#### AUDIT-001 — Every critical business mutation generates an audit event in the same transaction

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Every critical business mutation generates an audit event in the same transaction.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Actor performing action.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Successful mutation always has matching audit event; rolled-back mutation has no false event.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: audit_logs row inserted with business change. API: All mutating tenant/platform endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-001; TEST-AUDIT-001-NEG.

#### AUDIT-002 — Audit event identifies actor, actor type, organization, action, resource type, and resource ID

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit event identifies actor, actor type, organization, action, resource type, and resource ID.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin for organization audit.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Sampled events for task/member/invitation/organization actions contain correct actor and resource.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: audit_logs actor/organization/action/resource fields. API: Audit retrieval endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-002; TEST-AUDIT-002-NEG.

#### AUDIT-003 — Audit event records old and new values for changed fields only

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit event records old and new values for changed fields only.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Role/status/assignment changes show correct before/after without unrelated fields.
- **Traceability:** Database: audit_logs.old_values/new_values JSONB. API: Audit retrieval endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-003.

#### AUDIT-004 — Audit event records UTC timestamp, request/correlation ID, IP address, and user agent where available

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit event records UTC timestamp, request/correlation ID, IP address, and user agent where available.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Event metadata matches request context and timestamp is timezone-aware UTC.
- **Traceability:** Database: audit_logs.created_at/metadata fields. API: Audit retrieval endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-004.

#### AUDIT-005 — Audit records never contain passwords, hashes, JWTs, refresh tokens, invitation raw tokens, or reset tokens

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit records never contain passwords, hashes, JWTs, refresh tokens, invitation raw tokens, or reset tokens.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** System invariant.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Tests and sampled events assert secret fields/values are absent.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: audit_logs old/new/metadata allowlist. API: All mutating endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-005; TEST-AUDIT-005-NEG.

#### AUDIT-006 — Owner/admin can list organization audit logs; member and non-member cannot

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Owner/admin can list organization audit logs; member and non-member cannot.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin only.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Owner/admin succeed; member receives 403; non-member receives 404.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: audit_logs tenant-scoped query. API: GET /api/v1/organizations/{organization_id}/audit-logs/. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-006; TEST-AUDIT-006-NEG.

#### AUDIT-007 — Audit retrieval cannot cross tenants by forged organization or resource ID

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit retrieval cannot cross tenants by forged organization or resource ID.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin of that organization.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Audit events from another organization never appear.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: audit_logs organization_id scoping. API: GET audit list/detail endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-007; TEST-AUDIT-007-NEG.

#### AUDIT-008 — Audit filtering supports actor, action, resource type, resource ID, and date range

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit filtering supports actor, action, resource type, resource ID, and date range.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Each filter returns only matching own-organization events.
- **Traceability:** Database: audit_logs composite indexes. API: GET audit-logs endpoint with filters. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-008.

#### AUDIT-009 — Audit list pagination and sorting are bounded and documented

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit list pagination and sorting are bounded and documented.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Owner/admin.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Maximum page size enforced; ordering is stable.
- **Traceability:** Database: audit_logs indexes. API: GET audit-logs endpoint. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-009.

#### AUDIT-010 — Audit records cannot be updated or deleted through normal application operations

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit records cannot be updated or deleted through normal application operations.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Nobody via normal API.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** API schema has no audit update/delete; service/DB protections reject tampering attempts in tests.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: No update/delete API; DB privileges/triggers as designed. API: No audit mutation endpoint. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-010; TEST-AUDIT-010-NEG.

#### AUDIT-011 — Authentication and platform events are audited without leaking tenant business data

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Authentication and platform events are audited without leaking tenant business data.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Platform admin for platform audit.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Login/security/platform actions are traceable with actor and outcome.
- **Traceability:** Database: audit_logs organization nullable for platform/auth events. API: Auth/platform endpoints; platform audit retrieval. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-011.

#### AUDIT-012 — Audit retention and archival policy is documented and enforced by controlled process only

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Audit retention and archival policy is documented and enforced by controlled process only.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Platform operator.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Events younger than retention are not purged; archival does not break organization audit retrieval rules.
- **Traceability:** Database: audit_logs retention/archive state as designed. API: No organization endpoint; platform process. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-012.

#### AUDIT-013 — Failed unauthorized cross-tenant attempts are detectable through logs/audit strategy without leaking data

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Failed unauthorized cross-tenant attempts are detectable through logs/audit strategy without leaking data.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** System.
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Cross-tenant attempt returns generic error and produces a security signal with actor and target organization ID only.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for AUDIT-013 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Security log/audit metadata; no tenant payload. API: All tenant endpoints. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-013; TEST-AUDIT-013-NEG.

#### AUDIT-014 — Member can view own activity only if that endpoint is included

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** audit_logs
- **Requirement:** The system shall satisfy the following: Member can view own activity only if that endpoint is included.
- **Authentication:** Bearer JWT.
- **Authorization / permission:** Authenticated user (self only).
- **Tenant isolation:** Audit rows carry organization_id; retrieval scoped to that organization.
- **Business rule:** BR-AUDIT: audit events are immutable, complete, and secret-free.
- **Validation and error conditions:** Non-member `404`; member requesting full organization audit `403`; invalid filters `400`; no audit mutation endpoint exists. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member sees own actions only and no other member's audit detail.
- **Traceability:** Database: audit_logs actor-scoped query. API: GET /api/v1/users/me/activity/ if approved. Implementation component: audit_logs.services (explicit call from business services). Test: TEST-AUDIT-014.

### 8.8 Notifications and Background Processing

#### Detailed notification rules

- V1 notifications are email only. No in-app inbox, unread count, or notification API ships in v1 (approved D-20; NOTIF-009).
- Transactional emails: activation, password reset, invitation. Business emails: task assignment, task reassignment, deadline reminder.
- Email is queued only after the business transaction commits. A rolled-back mutation sends no email.
- Deadline reminders: one reminder in the **24-hours-before** window and one at/after due time if the task is still incomplete, using organization timezone to determine the local due presentation and UTC for storage/scheduling. Reminder jobs run at least every 15 minutes. Each reminder has a unique idempotency key per task + assignee membership + reminder type + due_at value, so changing due date creates a new reminder schedule and retries do not duplicate.
- Done, cancelled, soft-deleted, unassigned tasks and removed/deactivated assignees receive no deadline reminder. Assignment email goes only to the new assignee. Reassignment email goes only to the new assignee unless a later approved requirement adds previous-assignee notice.
- Email templates contain only fields needed for the action. Invitation/activation/reset links contain the intended token; no other secret or cross-tenant data is included.
- Transient delivery failures retry with exponential backoff and a documented maximum attempt count. Permanent failure is logged/visible to operators and does not roll back the business mutation.

#### NOTIF-001 — Activation and password-reset emails are sent reliably and contain expiring links/tokens

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Activation and password-reset emails are sent reliably and contain expiring links/tokens.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Email is sent after commit; link works until expiry and fails after use/expiry.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for NOTIF-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Email delivery metadata; token hashes in auth tables. API: Auth endpoints; Celery email tasks. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-001; TEST-NOTIF-001-NEG.

#### NOTIF-002 — Invitation email identifies organization, inviter, role, and expiry without exposing other tenant data

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Invitation email identifies organization, inviter, role, and expiry without exposing other tenant data.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Email content matches invitation and contains no unrelated member/task data.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for NOTIF-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: invitations + organizations limited fields. API: Invitation creation; Celery task. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-002; TEST-NOTIF-002-NEG.

#### NOTIF-003 — Task assignment notifies the new assignee by email after commit

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Task assignment notifies the new assignee by email after commit.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Assignee receives one notification for committed assignment; rolled-back assignment sends none.
- **Traceability:** Database: tasks assignee; email delivery metadata. API: Task assignment endpoint; Celery task. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-003.

#### NOTIF-004 — Task reassignment notifies the new assignee and does not notify unrelated members

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Task reassignment notifies the new assignee and does not notify unrelated members.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Only new assignee is notified per policy; audit and email agree on assignee.
- **Traceability:** Database: tasks assignee change. API: Task reassignment endpoint; Celery task. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-004.

#### NOTIF-005 — Deadline reminders are sent for due tasks in the approved reminder windows

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Deadline reminders are sent for due tasks in the approved reminder windows.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Due task triggers reminder in organization timezone; done/cancelled/deleted tasks do not.
- **Traceability:** Database: Reminder idempotency records/keys; tasks.due_at; organizations.timezone. API: Celery Beat reminder job. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-005.

#### NOTIF-006 — Reminder and notification jobs are idempotent under retry and duplicate scheduling

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Reminder and notification jobs are idempotent under retry and duplicate scheduling.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Retry/duplicate Beat run does not send duplicate email for same event/window.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for NOTIF-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Unique reminder/notification keys. API: Celery tasks. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-006; TEST-NOTIF-006-NEG.

#### NOTIF-007 — Background jobs revalidate organization, membership, and resource state before acting

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Background jobs revalidate organization, membership, and resource state before acting.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Job for removed member/deleted task/deactivated organization does not send misleading notification.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for NOTIF-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Job payload IDs rechecked against DB. API: Celery tasks. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-007; TEST-NOTIF-007-NEG.

#### NOTIF-008 — Email failures are retried with backoff and visible in operational logs without losing business data

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Email failures are retried with backoff and visible in operational logs without losing business data.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System/operator.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Transient email failure retries; business transaction remains committed and audit intact.
- **Traceability:** Database: Celery retry state; logs/Sentry. API: Celery tasks. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-008.

#### NOTIF-009 — In-app notification inbox exists only if explicitly approved; otherwise it is out of v1 scope

- **Priority:** P2
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: In-app notification inbox exists only if explicitly approved; otherwise it is out of v1 scope.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** Recipient user.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Scope decision is recorded; no half-built inbox ships if email-only is approved.
- **Traceability:** Database: notifications table only if approved. API: Notification endpoints only if approved. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-009.

#### NOTIF-010 — Notification content never includes secrets or another tenant's data

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** notifications
- **Requirement:** The system shall satisfy the following: Notification content never includes secrets or another tenant's data.
- **Authentication:** Bearer JWT for API; system actor for sending.
- **Authorization / permission:** System actor.
- **Tenant isolation:** Job payload carries organization_id and revalidates tenant state before sending.
- **Business rule:** BR-NOTIF: notifications never leak another tenant's data and are idempotent.
- **Validation and error conditions:** Job failure does not roll back business data; duplicate/retry sends no duplicate email; wrong-tenant or stale-state job sends nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Template tests assert no tokens except intended action link and no cross-tenant fields.
- **Traceability:** Database: Email templates allowlisted fields. API: All notification tasks. Implementation component: notifications.services + Celery tasks. Test: TEST-NOTIF-010.

### 8.9 Platform Administration

#### Detailed platform-administration rules

- Platform administrator is a platform role separate from organization membership. It grants no organization role.
- Normal platform endpoints expose metadata and aggregates only: organization ID/name/status/timezone/created date, member/task counts, user account status, and operational state. They do not expose task titles/descriptions, audit old/new values, invitation emails, or member lists.
- Platform deactivation/reactivation of organizations/users requires a non-empty reason and writes a platform audit event.
- Break-glass tenant-data access is **not** a v1 API feature. If a future requirement adds it, PLATFORM-005 controls become mandatory before release: explicit reason, approval authority, time limit, read-only default, per-read audit, and owner visibility.
- Django admin is not a tenant-support back door. If enabled in production, access is limited to platform operators, protected by strong authentication and network/SSO controls where available, and changes are audited or prohibited for tenant business models.

#### PLATFORM-001 — Platform admin can list organizations with platform metadata and counts only

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Platform admin can list organizations with platform metadata and counts only.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform admin.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Response contains metadata/counts and no task titles, audit details, or member emails beyond approved fields.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for PLATFORM-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organizations + aggregate counts. API: GET /api/v1/platform/organizations/. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-001; TEST-PLATFORM-001-NEG.

#### PLATFORM-002 — Platform admin cannot read tenant tasks or audit details through normal platform endpoints

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Platform admin cannot read tenant tasks or audit details through normal platform endpoints.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform admin restricted.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Platform admin without membership cannot retrieve tenant task/audit content.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for PLATFORM-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: No tenant business query in platform services. API: Platform endpoints; tenant endpoints. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-002; TEST-PLATFORM-002-NEG.

#### PLATFORM-003 — Platform admin can deactivate/reactivate an organization with reason and audit event

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Platform admin can deactivate/reactivate an organization with reason and audit event.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform admin.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** State change, reason, actor, old/new values are audited; members see documented effect.
- **Traceability:** Database: organizations.status; audit_logs platform event. API: POST /api/v1/platform/organizations/{organization_id}/deactivate/ and reactivate. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-003.

#### PLATFORM-004 — Platform admin can deactivate/reactivate a user account with reason and audit event

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Platform admin can deactivate/reactivate a user account with reason and audit event.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform admin.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** User access changes as documented and platform audit event exists.
- **Traceability:** Database: users.is_active; audit_logs platform event. API: POST /api/v1/platform/users/{user_id}/deactivate/ and reactivate. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-004.

#### PLATFORM-005 — Break-glass tenant-data access, if implemented, requires reason, time limit, read-only default, and audit visibility

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Break-glass tenant-data access, if implemented, requires reason, time limit, read-only default, and audit visibility.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform admin with break-glass grant.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Access without grant fails; granted access expires and every read is audited.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for PLATFORM-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Break-glass grant/audit records. API: Platform break-glass endpoints if approved. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-005; TEST-PLATFORM-005-NEG.

#### PLATFORM-006 — Platform health/status endpoints expose operational state without tenant data

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Platform health/status endpoints expose operational state without tenant data.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Public or operator per spec.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Health response contains no user/organization/task data.
- **Traceability:** Database: No tenant tables in health response. API: GET /health/ and readiness endpoint as specified. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-006.

#### PLATFORM-007 — Django admin, if enabled in production, is restricted and treated as privileged platform access

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Django admin, if enabled in production, is restricted and treated as privileged platform access.
- **Authentication:** Bearer JWT + platform role.
- **Authorization / permission:** Platform operators only.
- **Tenant isolation:** Metadata only by default; tenant business data requires audited break-glass.
- **Business rule:** BR-PLATFORM: platform power is not organization membership.
- **Validation and error conditions:** Non-platform user `403` or `404` as specified for platform routes; platform admin requesting tenant business data through normal routes is denied/not found and leaks nothing. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Non-platform users cannot access admin; production exposure matches deployment guide.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for PLATFORM-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Admin access controls; audit strategy. API: Django admin URLs. Implementation component: platform services + common.permissions. Test: TEST-PLATFORM-007; TEST-PLATFORM-007-NEG.

### 8.10 Security Requirements

#### Detailed security rules

- Deny by default. Every protected endpoint has an explicit permission policy in the API specification, OpenAPI description, code, RTM, and tests.
- Tenant isolation is layered: URL tenant context, active-membership check, role check, tenant-scoped selectors, service-layer organization parameter, composite foreign keys, PostgreSQL RLS, audit/security logging, and negative tests.
- PostgreSQL RLS is approved (D-04): application DB role has no `BYPASSRLS` and does not own tenant tables; migration role is separate; tenant context is transaction-local; Celery jobs set tenant context explicitly; platform metadata queries use narrowly reviewed paths.
- Cross-tenant/non-member access returns generic `404`; member with insufficient role returns `403`; unauthenticated/invalid token returns `401`; rate limit returns `429`.
- Serializer/response allowlists prevent sensitive-data exposure. Request-body allowlists prevent mass assignment of role, owner, organization, platform, audit, and internal fields.
- CORS is an explicit origin allowlist. Wildcard origin with credentials is prohibited. Bearer-token API authentication does not rely on cookies; any cookie/session surface, including Django admin, requires CSRF protection.
- Production requires HTTPS, secure headers, HSTS, secret management through environment/secret store, dependency/container vulnerability checks, and error responses without stack traces, SQL, secrets, or tenant-existence leaks.

#### SEC-001 — Tenant isolation is enforced on every tenant read, write, delete, assignment, membership, invitation, and audit operation

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Tenant isolation is enforced on every tenant read, write, delete, assignment, membership, invitation, and audit operation.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Active member with role.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Tenant-isolation matrix passes for cross-tenant read/update/delete/assign/audit/membership.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organization_id scoping + constraints + RLS. API: All tenant endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-001; TEST-SEC-001-NEG.

#### SEC-002 — Broken object-level authorization is prevented by tenant-scoped object lookup

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Broken object-level authorization is prevented by tenant-scoped object lookup.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Copied object ID from another tenant returns 404 and changes nothing.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Scoped selectors; composite FKs. API: All detail endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-002; TEST-SEC-002-NEG.

#### SEC-003 — Broken function-level authorization is prevented by explicit permission classes

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Broken function-level authorization is prevented by explicit permission classes.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Member calling admin/owner/platform functions receives 403/404 as specified.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Permission classes per endpoint. API: All protected endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-003; TEST-SEC-003-NEG.

#### SEC-004 — Authentication bypass, token tampering, and expired-token use are rejected

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Authentication bypass, token tampering, and expired-token use are rejected.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Tampered/expired/missing token returns 401.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: JWT validation; user status check. API: All protected endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-004; TEST-SEC-004-NEG.

#### SEC-005 — Privilege escalation through role fields in request bodies is prevented

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Privilege escalation through role fields in request bodies is prevented.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Client-supplied owner/platform role fields cannot elevate privileges.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-005 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Serializer allowlists; service role checks. API: Membership/invitation/task/profile endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-005; TEST-SEC-005-NEG.

#### SEC-006 — SQL injection is prevented by ORM parameterization and allowlisted filtering/sorting

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: SQL injection is prevented by ORM parameterization and allowlisted filtering/sorting.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Authenticated/public as applicable.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Injection payloads in search/filter/sort do not alter query logic or leak data.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-006 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: ORM queries; no raw string interpolation. API: List/search/filter endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-006; TEST-SEC-006-NEG.

#### SEC-007 — CSRF posture matches Bearer-token API design; cookie-authenticated surfaces, if any, are CSRF-protected

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: CSRF posture matches Bearer-token API design; cookie-authenticated surfaces, if any, are CSRF-protected.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** As applicable.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Bearer API does not rely on cookies; admin/session surfaces enforce CSRF.
- **Traceability:** Database: Settings for auth/session/CSRF. API: API and Django admin endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-007.

#### SEC-008 — CORS uses an explicit allowlist and never wildcard with credentials

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: CORS uses an explicit allowlist and never wildcard with credentials.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Browser clients.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Disallowed origins cannot read responses; allowed origins match deployment config.
- **Traceability:** Database: CORS settings. API: All API endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-008.

#### SEC-009 — Sensitive data exposure is prevented by serializer allowlists

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Sensitive data exposure is prevented by serializer allowlists.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per matrix.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Responses never include password hashes, token hashes, raw tokens, or internal fields.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-009 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Serializer field allowlists. API: All endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-009; TEST-SEC-009-NEG.

#### SEC-010 — Invitation, activation, and password-reset tokens are hashed, expiring, single-use, and rate-limited

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Invitation, activation, and password-reset tokens are hashed, expiring, single-use, and rate-limited.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Token holder.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Reuse/expiry/brute-force attempts fail safely.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-010 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Token hash/expiry fields; Redis limits. API: Auth/invitation token endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-010; TEST-SEC-010-NEG.

#### SEC-011 — Refresh-token theft impact is limited by rotation, revocation, and short access-token lifetime

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Refresh-token theft impact is limited by rotation, revocation, and short access-token lifetime.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Authenticated user.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Old refresh token reuse fails; access lifetime matches documented maximum.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-011 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Blacklist records; token lifetimes in settings. API: Auth token endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-011; TEST-SEC-011-NEG.

#### SEC-012 — Security headers and HTTPS/HSTS posture are configured for production

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Security headers and HTTPS/HSTS posture are configured for production.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Public/operator.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Production config check verifies secure headers and HTTPS redirect/HSTS as specified.
- **Traceability:** Database: Nginx/Django security settings. API: All HTTP endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-012.

#### SEC-013 — Error responses do not leak stack traces, SQL, secrets, or tenant existence

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Error responses do not leak stack traces, SQL, secrets, or tenant existence.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Any caller.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Forced errors return documented envelope without internal detail.
- **Traceability:** Database: Error handler; generic 404 body. API: All endpoints. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-013.

#### SEC-014 — PostgreSQL RLS policies protect tenant tables as defence in depth (pending D-04 approval)

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: PostgreSQL RLS policies protect tenant tables as defence in depth (pending D-04 approval).
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** App/migration/platform DB roles.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Query with tenant A context cannot read/write tenant B rows even without app filter in test.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for SEC-014 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: RLS policies; app DB role without BYPASSRLS; transaction-local tenant context. API: Database layer for all tenant operations. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-014; TEST-SEC-014-NEG.

#### SEC-015 — Secrets come from environment/secret management and are never committed or documented with real values

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Secrets come from environment/secret management and are never committed or documented with real values.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Repository and docs contain placeholders only; startup fails safely when required secrets are missing.
- **Traceability:** Database: Environment variables; no secret columns beyond hashes. API: Deployment/config. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-015.

#### SEC-016 — Dependency and container vulnerabilities are checked in CI

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/security
- **Requirement:** The system shall satisfy the following: Dependency and container vulnerabilities are checked in CI.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Operator/developer.
- **Tenant isolation:** Tenant isolation enforced in permissions, services, selectors, DB constraints, and RLS.
- **Business rule:** BR-SEC: deny by default; validate membership, role, and object tenant on every request.
- **Validation and error conditions:** Security failures deny by default with generic errors, no tenant-existence leak, no secret/internal detail, and a security log signal where specified. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** CI reports vulnerable dependencies/images according to policy.
- **Traceability:** Database: Lock/pin files; CI scan reports. API: CI pipeline. Implementation component: common.permissions + security middleware/settings. Test: TEST-SEC-016.

### 8.11 Non-Functional Requirements

#### Measurable non-functional targets

These are design and acceptance targets for v1, not claims that the unbuilt system already meets them. The testing specification must state dataset, hardware/container limits, and measurement method before any target is marked verified.

| Area | Target |
|---|---|
| Initial scale | 100 organizations, 10,000 users, 100,000 tasks, 1,000,000 audit rows |
| Sustained API load | 50 requests/second mixed read/write workload in performance test, excluding email delivery |
| Latency | p95 list/detail ≤ 300 ms; p95 write ≤ 500 ms, excluding queued email and external network |
| Error rate | < 0.1% server errors during the documented performance test, excluding deliberate 4xx cases |
| Query budgets | Task/member/invitation/audit list endpoints have documented maximum query counts independent of page size within the 100-item cap |
| Availability design target | 99.9% monthly for API, excluding announced maintenance; this is a target requiring operational evidence, not a guarantee |
| Backup/recovery design target | RPO ≤ 1 hour and RTO ≤ 4 hours for production database recovery, proven by restore drill before production claim |
| Audit completeness | 100% of successful critical mutations in acceptance tests have matching audit events; 0 false audit events for rolled-back mutations |
| Tenant isolation | 100% pass rate on tenant-isolation matrix; any cross-tenant leak is release-blocking |
| Documentation | OpenAPI schema validates with no unresolved warnings for v1 endpoints |

#### NFR-001 — Common list/detail API responses meet documented latency targets under documented test load

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Common list/detail API responses meet documented latency targets under documented test load.
- **Authentication:** As applicable.
- **Authorization / permission:** Authenticated member.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Performance test report shows p95 within target for stated dataset/load; no unmeasured claim.
- **Traceability:** Database: Indexes; selector query budgets. API: Core list/detail endpoints. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-001.

#### NFR-002 — List endpoints avoid N+1 queries within documented query budgets

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: List endpoints avoid N+1 queries within documented query budgets.
- **Authentication:** As applicable.
- **Authorization / permission:** Authenticated member.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Query-count tests pass for representative page sizes.
- **Traceability:** Database: select_related/prefetch_related in selectors. API: Task/member/invitation/audit lists. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-002.

#### NFR-003 — System supports documented initial scale for organizations, users, tasks, and audit rows

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: System supports documented initial scale for organizations, users, tasks, and audit rows.
- **Authentication:** As applicable.
- **Authorization / permission:** All roles.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Load/seed test at stated scale passes or limits are explicitly recorded.
- **Traceability:** Database: Indexes, pagination, connection pooling as designed. API: All endpoints. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-003.

#### NFR-004 — Availability and recovery targets are documented with backup/restore procedures

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Availability and recovery targets are documented with backup/restore procedures.
- **Authentication:** As applicable.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Restore drill from backup succeeds within documented RTO/RPO assumptions.
- **Traceability:** Database: PostgreSQL backups; restore runbook. API: Operations. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-004.

#### NFR-005 — Code is maintainable through modular apps, service layer, Ruff, and pre-commit

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Code is maintainable through modular apps, service layer, Ruff, and pre-commit.
- **Authentication:** As applicable.
- **Authorization / permission:** Developer.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Ruff/pre-commit pass; architecture rules are documented and reviewed.
- **Traceability:** Database: No schema impact. API: Repository/CI. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-005.

#### NFR-006 — Observability includes structured logs, correlation IDs, health checks, and Sentry error reporting

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Observability includes structured logs, correlation IDs, health checks, and Sentry error reporting.
- **Authentication:** As applicable.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Request/job errors are traceable by correlation ID without leaking secrets/tenant payloads.
- **Traceability:** Database: Log fields; Sentry integration. API: All endpoints/jobs. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-006.

#### NFR-007 — Data integrity is enforced by transactions, constraints, and referential integrity

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Data integrity is enforced by transactions, constraints, and referential integrity.
- **Authentication:** As applicable.
- **Authorization / permission:** System invariant.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Constraint and rollback tests pass for critical invariants.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for NFR-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: FKs, unique/check constraints, transactions. API: All mutating endpoints. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-007; TEST-NFR-007-NEG.

#### NFR-008 — API responses are consistent, documented, and usable by frontend/mobile clients

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: API responses are consistent, documented, and usable by frontend/mobile clients.
- **Authentication:** As applicable.
- **Authorization / permission:** API clients.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Contract tests/OpenAPI examples match actual responses.
- **Traceability:** Database: Response envelope/field naming as specified. API: All endpoints. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-008.

#### NFR-009 — Supported Python/Django/package versions are verified and pinned at implementation start

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Supported Python/Django/package versions are verified and pinned at implementation start.
- **Authentication:** As applicable.
- **Authorization / permission:** Developer/operator.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Compatibility matrix records verified versions; CI installs from pins.
- **Traceability:** Database: Lock/pin files. API: Build/CI. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-009.

#### NFR-010 — Caching is introduced only for measured need and never caches tenant data across tenants

- **Priority:** P2
- **Status:** DESIGNED
- **Module:** platform/common
- **Requirement:** The system shall satisfy the following: Caching is introduced only for measured need and never caches tenant data across tenants.
- **Authentication:** As applicable.
- **Authorization / permission:** Authenticated member.
- **Tenant isolation:** Quality controls must not weaken tenant isolation.
- **Business rule:** BR-NFR: measurable quality targets; no vague performance claims.
- **Validation and error conditions:** Missing a measurable target blocks the related verification claim until measured evidence passes or the target is formally changed. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Cache tests prove tenant separation or caching remains out of v1.
- **Traceability:** Database: Redis cache keys include tenant/user scope if used. API: Cached endpoints if any. Implementation component: Cross-cutting: settings, selectors, CI, monitoring. Test: TEST-NFR-010.

### 8.12 API Contract Requirements

#### Detailed API contract rules

- Base path is `/api/v1/`. Tenant resources are nested under `/api/v1/organizations/{organization_id}/...` (approved D-02).
- JSON field names use `snake_case`. IDs are UUID strings. Timestamps are ISO 8601 timezone-aware UTC, rendered with `Z` or `+00:00` consistently.
- Pagination: page-number pagination, default page size **20**, maximum **100**, response includes count, next, previous, and results or the exact envelope finalized in the API specification.
- Sorting/filtering/search parameters are allowlisted per endpoint. Unknown or invalid parameters return `400` unless the API specification explicitly documents safe ignoring for a named parameter.
- Error envelope contains a stable machine-readable `code`, human-readable `message`, optional field errors, and `request_id`. It never contains stack traces, SQL, secrets, or cross-tenant existence hints.
- Status codes: `200` success with body, `201` created, `204` success without body where specified, `400` validation, `401` unauthenticated, `403` authenticated member/platform user without permission, `404` not found or not a tenant member, `409` state/concurrency/idempotency conflict, `422` only where the API specification distinguishes semantic business-rule failure from field validation, `429` rate limited.
- The API specification must not add an endpoint that lacks an RTM requirement, permission policy, tenant rule, audit rule, and test mapping.

#### API-001 — All business endpoints are under /api/v1/ with documented versioning policy

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: All business endpoints are under /api/v1/ with documented versioning policy.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per endpoint.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Schema lists only versioned business endpoints; breaking-change policy is documented.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for API-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: No schema impact. API: /api/v1/.... Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-001; TEST-API-001-NEG.

#### API-002 — Error response format is consistent across validation, auth, permission, not-found, and conflict errors

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: Error response format is consistent across validation, auth, permission, not-found, and conflict errors.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Any caller.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Contract tests assert documented error envelope and status codes.
- **Traceability:** Database: No schema impact. API: All endpoints. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-002.

#### API-003 — Validation errors identify fields without leaking internal or tenant data

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: Validation errors identify fields without leaking internal or tenant data.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per endpoint.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Invalid payload returns field errors and no object is created/changed.
- **Traceability:** Database: Serializer validation. API: All write endpoints. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-003.

#### API-004 — OpenAPI schema and Swagger UI accurately describe endpoints, permissions, and examples

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: OpenAPI schema and Swagger UI accurately describe endpoints, permissions, and examples.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Public or authenticated per spec.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Schema validates; sampled endpoints match implementation and permission notes.
- **Traceability:** Database: drf-spectacular schema generation. API: GET /api/v1/schema/ and docs UI as specified. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-004.

#### API-005 — Pagination, filtering, searching, and sorting conventions are consistent across list endpoints

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: Pagination, filtering, searching, and sorting conventions are consistent across list endpoints.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per endpoint.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** List contract tests pass for each resource.
- **Traceability:** Database: Indexes for allowed filters/sorts. API: All list endpoints. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-005.

#### API-006 — Idempotency requirements are defined for retry-sensitive operations

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: Idempotency requirements are defined for retry-sensitive operations.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Per endpoint.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Retry tests match documented idempotency behaviour.
- **Traceability:** Database: Idempotency storage if approved. API: Invitation accept, ownership transfer, task create if required. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-006.

#### API-007 — HTTP status codes follow the documented contract

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: HTTP status codes follow the documented contract.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** Any caller.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** 201/200/204/400/401/403/404/409/422/429 usage matches API spec in tests.
- **Traceability:** Database: No schema impact. API: All endpoints. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-007.

#### API-008 — API deprecation and change policy is documented before external clients depend on it

- **Priority:** P2
- **Status:** DESIGNED
- **Module:** common/api
- **Requirement:** The system shall satisfy the following: API deprecation and change policy is documented before external clients depend on it.
- **Authentication:** Bearer JWT unless public endpoint.
- **Authorization / permission:** API clients/developer.
- **Tenant isolation:** Tenant context explicit in URL for tenant resources.
- **Business rule:** BR-API: versioned, consistent, documented contracts.
- **Validation and error conditions:** Contract violations return the documented envelope/status; invalid parameters do not alter query logic or data. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Policy states notice period and versioning approach.
- **Traceability:** Database: No schema impact. API: Documentation. Implementation component: DRF views/serializers + drf-spectacular schema. Test: TEST-API-008.

### 8.13 Database and Data Integrity Requirements

#### Detailed data-integrity rules

- PostgreSQL is the system of record. Redis is not authoritative for business data.
- Tenant-owned tables carry `organization_id`. Relationships that must remain inside a tenant use composite foreign keys or an equivalent database-enforced mechanism approved in the database design.
- Constraints enforce: normalized unique email, one membership per organization/user, one active owner per organization, valid role/status/priority values, one pending invitation per organization/email, and token-hash uniqueness where applicable.
- All timestamps are timezone-aware and stored in UTC. Money, billing, attachments, and file storage are out of v1 scope.
- Foreign-key deletion behaviour is explicit per relationship. Audit and historical membership references must not be cascade-deleted by normal organization/task/member operations.
- Ownership transfer, invitation acceptance, member removal/leaving, task assignment/status change, organization creation/deletion, and audit creation use transactions and row locking where concurrency could break invariants.

#### DB-001 — Every tenant-owned table has organization_id and tenant-scoped indexes

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Every tenant-owned table has organization_id and tenant-scoped indexes.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** App DB role.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Schema review lists tenant tables and proves organization_id presence/indexing.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for DB-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: organization_id columns + composite indexes. API: Database layer. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-001; TEST-DB-001-NEG.

#### DB-002 — Composite foreign keys prevent cross-tenant references where relationships must stay in-tenant

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Composite foreign keys prevent cross-tenant references where relationships must stay in-tenant.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** App DB role.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Direct DB insert with cross-tenant reference fails.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for DB-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Composite FKs for task creator/assignee and similar. API: Database layer. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-002; TEST-DB-002-NEG.

#### DB-003 — Unique and check constraints enforce email, membership, owner, role, status, priority, and invitation invariants

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Unique and check constraints enforce email, membership, owner, role, status, priority, and invitation invariants.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** App DB role.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Constraint tests fail invalid rows even bypassing serializers.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for DB-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Unique/check/partial constraints. API: Database layer. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-003; TEST-DB-003-NEG.

#### DB-004 — Foreign-key deletion behaviour is explicit for every relationship

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Foreign-key deletion behaviour is explicit for every relationship.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** Migration/app roles.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Data dictionary and migrations agree; deletion tests match policy.
- **Traceability:** Database: ON DELETE rules per FK. API: Database layer. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-004.

#### DB-005 — Migrations are reversible or have documented irreversible steps and are tested from empty database

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Migrations are reversible or have documented irreversible steps and are tested from empty database.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** Operator/developer.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Fresh database migrates successfully; migration check passes in CI.
- **Traceability:** Database: Migration files. API: Deployment/CI. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-005.

#### DB-006 — Transactions and row locking protect ownership transfer, invitation acceptance, member removal, and status changes

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Transactions and row locking protect ownership transfer, invitation acceptance, member removal, and status changes.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** Per endpoint.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Concurrency tests cannot create duplicate owners/memberships or lost critical updates.
- **Traceability:** Database: Transaction boundaries; select_for_update where needed. API: Mutating endpoints. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-006.

#### DB-007 — Audit table design supports filtering and retention without slowing core task operations

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Audit table design supports filtering and retention without slowing core task operations.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** Owner/admin; operator.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Query plan/performance test for audit filters meets documented target.
- **Traceability:** Database: audit_logs indexes/partitioning decision if justified. API: Audit endpoints/jobs. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-007.

#### DB-008 — Database roles separate application, migration, and platform/break-glass access

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** database
- **Requirement:** The system shall satisfy the following: Database roles separate application, migration, and platform/break-glass access.
- **Authentication:** Database roles (app vs migration).
- **Authorization / permission:** Operator.
- **Tenant isolation:** organization_id on tenant tables; composite FKs; RLS policies.
- **Business rule:** BR-DB: database constraints enforce invariants application code could miss.
- **Validation and error conditions:** Constraint/transaction failure rolls back the whole mutation and returns a documented API error without partial writes. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** App role cannot bypass RLS or alter audit history; migration role is not used by web process.
- **Traceability:** Database: PostgreSQL roles and grants. API: Database layer. Implementation component: PostgreSQL schema, constraints, indexes, RLS. Test: TEST-DB-008.

### 8.14 Deployment and Operations Requirements

#### Detailed operations rules

- Development and production configuration are separate. Production secrets are supplied through environment/secret management and never committed or printed in documentation.
- Docker/Compose, Gunicorn, Nginx, PostgreSQL, Redis, Celery worker, and Celery Beat configuration must match the architecture and deployment guide. Beat must be single-instance safe for reminder scheduling.
- Migrations are a controlled deployment step. A failed migration stops release. Code rollback and data rollback are documented separately; irreversible migrations require explicit warning and backup confirmation.
- Health/readiness endpoints expose operational state only. Logs are structured, include correlation ID, and redact secrets and tenant payloads. Sentry captures errors with sensitive-data scrubbing.
- CI runs lint/format checks, automated tests, migration checks, OpenAPI validation, and build/security checks. Required checks failing blocks merge/release according to repository policy.

#### OPS-001 — Docker image builds reproducibly and runs as non-root where practical

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Docker image builds reproducibly and runs as non-root where practical.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Image builds in CI and container user/config checks pass.
- **Traceability:** Database: Dockerfile; pinned base image. API: Deployment. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-001.

#### OPS-002 — Docker Compose defines web, worker, Beat if required, PostgreSQL, Redis, and Nginx for applicable environments

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Docker Compose defines web, worker, Beat if required, PostgreSQL, Redis, and Nginx for applicable environments.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Compose stack starts and health checks pass in documented environment.
- **Traceability:** Database: Compose services/volumes/networks. API: Deployment. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-002.

#### OPS-003 — Gunicorn and Nginx configuration is production-appropriate and documented

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Gunicorn and Nginx configuration is production-appropriate and documented.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Config review and smoke test pass; static/media handling is explicit.
- **Traceability:** Database: Server config files. API: Deployment. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-003.

#### OPS-004 — Production environment variables are documented with placeholders and required/optional status

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Production environment variables are documented with placeholders and required/optional status.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Fresh deployment can be configured from guide without real secrets in docs.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for OPS-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Environment config. API: Deployment. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-004; TEST-OPS-004-NEG.

#### OPS-005 — Database migrations run as a controlled deployment step with rollback guidance

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Database migrations run as a controlled deployment step with rollback guidance.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Deployment guide and CI/CD steps match; failed migration stops release.
- **Traceability:** Database: Migration process. API: Deployment pipeline. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-005.

#### OPS-006 — Backups are scheduled, encrypted/protected as specified, and restore is tested

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Backups are scheduled, encrypted/protected as specified, and restore is tested.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Restore drill evidence exists before production claim.
- **Traceability:** Database: Backup storage and retention. API: Operations. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-006.

#### OPS-007 — Logging, Sentry, and health checks are configured without leaking secrets or tenant payloads

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Logging, Sentry, and health checks are configured without leaking secrets or tenant payloads.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Error test event is captured with correlation ID and redacted sensitive fields.
- **Traceability:** Database: Log/Sentry settings. API: Operations. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-007.

#### OPS-008 — GitHub Actions CI runs lint, tests, migration checks, schema validation, and build checks

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: GitHub Actions CI runs lint, tests, migration checks, schema validation, and build checks.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Developer/operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Pull request cannot merge with failing required checks per branch policy.
- **Traceability:** Database: CI workflow. API: Repository. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-008.

#### OPS-009 — Deployment rollback procedure is documented and distinguishes code rollback from data rollback

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Deployment rollback procedure is documented and distinguishes code rollback from data rollback.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Rollback guide covers app image, migrations, Celery, and config.
- **Traceability:** Database: Release/version records. API: Deployment. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-009.

#### OPS-010 — Celery worker and Beat are deployed with tenant-safe job configuration and monitoring

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** deployment/operations
- **Requirement:** The system shall satisfy the following: Celery worker and Beat are deployed with tenant-safe job configuration and monitoring.
- **Authentication:** Operator/platform credentials.
- **Authorization / permission:** Operator/system.
- **Tenant isolation:** Backups, logs, and monitoring must not expose tenant data to unauthorized parties.
- **Business rule:** BR-OPS: reproducible, observable, recoverable operation.
- **Validation and error conditions:** Failed build/migration/health/backup/CI gate stops release or blocks the related production claim. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Worker processes test job; Beat schedule is single-instance safe.
- **Traceability:** Database: Redis broker; worker/Beat services. API: Background processing. Implementation component: Docker, Compose, Gunicorn, Nginx, CI/CD, Sentry. Test: TEST-OPS-010.

### 8.15 Testing and Quality Assurance Requirements

#### Detailed quality rules

- Every requirement maps to at least one test; every P0 requirement maps to positive and negative scenarios. Tenant-isolation and RBAC matrices are release gates.
- Test data must include at least two organizations, owner/admin/member in one, an outsider owner/admin in the other, a user with different roles across organizations, removed/deactivated users, expired/used invitations, and tasks in every status.
- No test result is claimed in this SRS. Requirement status remains `DESIGNED` until implementation and executed-test evidence exist.
- Acceptance testing must include the Alice/Bob/Sarah end-to-end scenario and a cross-tenant attack attempt with exact expected results.

#### QA-001 — Every requirement has at least one automated or explicitly manual test mapped in the RTM

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Every requirement has at least one automated or explicitly manual test mapped in the RTM.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** RTM validation reports zero requirements without test mapping.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for QA-001 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Test data via factories/fixtures. API: Test suite. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-001; TEST-QA-001-NEG.

#### QA-002 — Critical security requirements have positive and negative tests

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Critical security requirements have positive and negative tests.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** P0 security requirements map to success and failure scenarios.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for QA-002 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Security fixtures with multiple tenants/roles. API: Test suite. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-002; TEST-QA-002-NEG.

#### QA-003 — Tenant-isolation test matrix covers read, update, delete, assignment, audit, membership, forged IDs, role switching, and jobs

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Tenant-isolation test matrix covers read, update, delete, assignment, audit, membership, forged IDs, role switching, and jobs.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Matrix passes before release; failures block VERIFIED status.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for QA-003 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Two+ organizations and users. API: Test suite. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-003; TEST-QA-003-NEG.

#### QA-004 — RBAC test matrix covers every role against every protected action

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: RBAC test matrix covers every role against every protected action.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** No protected action lacks role coverage.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for QA-004 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: Role fixtures. API: Test suite. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-004; TEST-QA-004-NEG.

#### QA-005 — Factory Boy factories and fixtures create minimal valid users, organizations, memberships, invitations, tasks, and audit events

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Factory Boy factories and fixtures create minimal valid users, organizations, memberships, invitations, tasks, and audit events.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Factories produce tenant-consistent data without production data.
- **Traceability:** Database: Test database only. API: Test suite. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-005.

#### QA-006 — Acceptance testing guide provides end-to-end Alice/Bob/Sarah scenario with exact expected results

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Acceptance testing guide provides end-to-end Alice/Bob/Sarah scenario with exact expected results.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Human tester.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** Tester can execute scenario and cross-tenant rejection step without guessing expected results.
- **Traceability:** Database: Seed/test accounts as documented. API: Swagger/Postman manual tests. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-006.

#### QA-007 — Requirement status moves to VERIFIED only after executed tests pass against acceptance criteria

- **Priority:** P0
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Requirement status moves to VERIFIED only after executed tests pass against acceptance criteria.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/QA.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** No VERIFIED requirement lacks test evidence reference.
- **Negative acceptance criteria:** The corresponding unauthorized, invalid, cross-tenant, reused-token, stale-state, or failure scenario for QA-007 shall be rejected safely, leak no tenant/secret data, and leave protected data unchanged unless this requirement explicitly defines a state change.
- **Traceability:** Database: RTM status field. API: RTM/CI evidence. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-007; TEST-QA-007-NEG.

#### QA-008 — Regression suite runs in CI for every change

- **Priority:** P1
- **Status:** DESIGNED
- **Module:** testing
- **Requirement:** The system shall satisfy the following: Regression suite runs in CI for every change.
- **Authentication:** Test accounts only.
- **Authorization / permission:** Developer/operator.
- **Tenant isolation:** Tenant-isolation and RBAC matrices are mandatory release gates.
- **Business rule:** BR-QA: no requirement is VERIFIED without executed tests against acceptance criteria.
- **Validation and error conditions:** Missing mapping, missing negative P0 scenario, or unexecuted test blocks `VERIFIED` status. Invalid input or unauthorized action shall not partially mutate data or create a false success audit event.
- **Acceptance criteria:** CI failure blocks merge/release according to policy.
- **Traceability:** Database: CI test database/services. API: GitHub Actions. Implementation component: Pytest suite, factories, CI gates. Test: TEST-QA-008.

---

## 9. Security, audit, retention, and privacy requirements summary

Security requirements SEC-001 to SEC-016, audit requirements AUDIT-001 to AUDIT-014, and platform requirements PLATFORM-001 to PLATFORM-007 in §8 are normative. In particular:

- Tenant isolation, authentication, authorization, and audit integrity are P0 release gates.
- Audit retention minimum is 24 months online or archive-retrievable. Organization/task hard purge after 90 days must not purge audit records before audit retention/legal-hold rules allow it.
- Personal-data erasure, if legally required, is a controlled platform process that anonymizes profile/personal fields while preserving audit integrity and referential history. It is not a normal delete endpoint in v1.
- Logs, Sentry events, emails, error responses, and platform metadata must not expose secrets or another tenant's business content.
- Backups and archives are tenant-data-bearing assets and require access control, encryption/protection as specified in deployment/operations, and restore testing.

---

## 10. Assumptions, dependencies, and remaining ambiguities

Approved decisions D-01 to D-24 are not ambiguities. The following items remain open because they depend on deployment, legal, or product choices not supplied in the brief. Each has a safe default used in this SRS so design can proceed, but the owner should confirm before production.

| ID | Open item | Default used in this SRS | Needed before |
|---|---|---|---|
| OI-01 | Email provider/SMTP, sender domain, SPF/DKIM/DMARC | Provider-agnostic transactional email through Celery; deployment config supplies provider and public base URL | Deployment guide / production |
| OI-02 | Frontend/mobile origins for CORS and email-link landing pages | Explicit CORS allowlist from deployment config; API-only v1 with configured public base URL | API specification / deployment |
| OI-03 | Hosting provider and managed PostgreSQL/Redis availability | Docker/Compose portable design; pinned supported PostgreSQL/Redis lines verified at implementation | Deployment guide |
| OI-04 | Legal retention, erasure, and legal-hold obligations by jurisdiction/customer contract | Audit 24 months; org/task hard purge after 90 days subject to audit/legal hold; controlled anonymization for erasure | Production / customer contracts |
| OI-05 | Real expected scale and latency load beyond v1 targets | NFR targets in §8.11 are design targets to be measured, not guarantees | Testing specification / performance test |
| OI-06 | Break-glass approval authority if ever required | No break-glass API in v1; PLATFORM-005 controls mandatory before any future implementation | Future scope decision |
| OI-07 | Same-status task submission behaviour | API Specification must choose no-op success or validation error consistently before implementation | API Specification |
| OI-08 | Exact OpenAPI/Swagger URL and whether docs are public or authenticated | Schema must exist and validate; access policy finalized in API Specification without exposing tenant data | API Specification |

No other material ambiguity is known at SRS stage. If implementation discovers a contradiction, work on the affected requirement stops, the RTM row is marked `BLOCKED` with the blocker, and the SRS/RTM are corrected before code proceeds.

---

## 11. Consistency and completeness review

Review performed before delivery:

- RTM requirement count checked: **175**.
- Priority count checked: **P0 92, P1 80, P2 3, P3 0**.
- Every RTM requirement ID appears exactly once as an SRS requirement heading in §8.
- No RTM requirement was renamed, renumbered, omitted, or replaced by a summary.
- Approved decisions D-01 to D-24 are reflected in roles, permission matrix, business rules, workflows, module rules, and requirement entries.
- Tenant endpoints use organization-nested URLs; TASK-015 uses the organization-nested task endpoint.
- Permission matrix matches Step 1: members view all organization tasks, editing is restricted, platform admin is metadata-only, audit full access is owner/admin only.
- Every requirement carries priority, authentication, authorization, tenant-isolation rule, validation/error rule, acceptance criteria, database/API/test traceability, and `DESIGNED` status.
- No requirement is marked implemented, tested, or verified.
- Remaining ambiguities are listed in §10 with defaults and decision deadlines instead of being silently assumed.

### 11.1 Requirement count by module

| Module section | Requirements |
|---|---:|
| Authentication and Account Management (AUTH) | 16 |
| Organization Management (ORG) | 12 |
| Membership Management (MEMBER) | 12 |
| Invitation Management (INV) | 14 |
| Role-Based Access Control (RBAC) | 6 |
| Task Management (TASK) | 24 |
| Audit Logging (AUDIT) | 14 |
| Notifications and Background Processing (NOTIF) | 10 |
| Platform Administration (PLATFORM) | 7 |
| Security Requirements (SEC) | 16 |
| Non-Functional Requirements (NFR) | 10 |
| API Contract Requirements (API) | 8 |
| Database and Data Integrity Requirements (DB) | 8 |
| Deployment and Operations Requirements (OPS) | 10 |
| Testing and Quality Assurance Requirements (QA) | 8 |
| **Total** | **175** |

---

## 12. Approval gate

This SRS was approved by the user on 26 December 2026. Step 3, the System Architecture Document, was authorized on that approval.

Approval means: requirement IDs, roles, permission matrix, business rules, workflows, validations, error conditions, measurable targets, and open-item defaults in this SRS become the baseline for architecture, database, API, security, testing, roadmap, deployment, and acceptance documents.
