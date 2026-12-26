# Multi-Tenant Task Management & Audit Log API
## Step 1 — Analysis, Ambiguities, Risks, and Proposed Decisions

**Status:** Decisions D-01 to D-24 approved by the user on 26 December 2026; Step 2 SRS drafted for review  
**Scope of this step:** Requirements analysis and architecture decisions only  
**Explicitly out of scope for this step:** Application code, Django models, migrations, and API implementation  
**Date prepared:** 26 December 2026

---

## 1. Executive verdict

The project is feasible as specified, and the central architectural choice is correct:

> **Modular monolith + shared PostgreSQL database + shared schema + row-level tenant isolation.**

Microservices would add deployment, transaction, authentication, and audit-consistency complexity without solving a problem this system has yet. Separate databases or schemas per organization would make migrations, platform reporting, connection management, and cross-organization user accounts substantially harder.

The difficult part is not creating tasks. The difficult part is proving, on every request and every background job, that:

1. the authenticated user is who the token says they are;
2. the user currently belongs to the organization named in the request;
3. the user's role in **that** organization permits the action;
4. every object read or changed belongs to that same organization;
5. related objects — especially task assignees — cannot point into another organization;
6. the audit event is written atomically with the business change; and
7. platform administration cannot silently become a tenant-data bypass.

If those seven properties are designed and tested properly, the rest of the system is conventional Django/DRF engineering. If any one of them is left to frontend behaviour, middleware alone, or serializer validation alone, the product is not safely multi-tenant.

### 1.1 What is already clear

The brief already settles these points, so they should not be reopened without a reason:

| Area | Settled direction |
|---|---|
| Product | REST API only; no frontend or mobile app in the initial release |
| Architecture | Modular monolith, not microservices |
| Tenancy | Shared database, shared schema, row-level isolation |
| Database | PostgreSQL |
| Backend | Python, Django, Django REST Framework |
| Authentication | Custom user model + Simple JWT |
| Authorization | Organization RBAC + object-level permissions |
| Background work | Redis + Celery |
| API documentation | drf-spectacular / OpenAPI / Swagger UI |
| Testing | Pytest, pytest-django, Factory Boy, APIClient |
| Quality | Ruff, pre-commit, Git/GitHub |
| Deployment | Docker, Docker Compose, Gunicorn, Nginx |
| Operations | GitHub Actions, Sentry |
| Future scope | Attachments, analytics, webhooks, billing, subscriptions, and real-time features are excluded from v1 |

### 1.2 What is not yet safe to assume

The brief names the modules, but several business rules materially change the database, API, permissions, and tests. Those are listed as decisions D-01 to D-24 in §6. Each has a recommendation so approval can be fast: **accept all recommendations**, or name only the decisions to change.

---

## 2. System boundary and actors

### 2.1 In scope for v1

- Registration, email activation, login, refresh, logout/revocation, password change/reset, profile, account deactivation.
- Organization creation, profile, deactivation/reactivation, ownership transfer, controlled deletion.
- Memberships with exactly three organization roles: `owner`, `admin`, `member`.
- Email invitations with expiring, single-use, hashed tokens.
- Tasks with assignment, status workflow, priority, due date, search, filtering, sorting, and pagination.
- Immutable business audit log, tenant-scoped retrieval and filtering.
- Email notifications for invitations, assignment/reassignment, password reset, and deadline reminders.
- Platform administration that is powerful for platform operations but does not silently read tenant business data.
- OpenAPI documentation, automated tests, Docker deployment, CI, health checks, logging, and Sentry.

### 2.2 Out of scope for v1

- Frontend, mobile app, real-time updates, comments, attachments, subtasks, projects/boards, labels/tags, time tracking, billing, subscriptions, webhooks, public API keys, SSO/SAML/OIDC, SCIM, and advanced analytics.
- Custom per-organization roles or a general permission-builder. Three fixed roles are enough for v1 and are much easier to test exhaustively.
- Cross-organization tasks, shared tasks, guest access, and public task links.

Adding any of these later is possible, but none should leak into v1 models “just in case” without a requirement.

### 2.3 Actors

| Actor | Meaning | Important distinction |
|---|---|---|
| Anonymous visitor | No valid access token | May register, log in, request password reset, and inspect an invitation only through a valid invitation token flow |
| Authenticated user | A person account | Authentication alone grants no organization access |
| Organization owner | The single accountable owner of one organization | Ownership is per organization; the same user may own one organization and be a member of another |
| Organization admin | Delegated organization manager | Powerful inside one organization, powerless in every other organization |
| Organization member | Normal organization user | Works on tasks under the rules in the permission matrix |
| Platform administrator | Operator of the SaaS platform | Platform power is not organization membership and must not silently grant tenant-data access |
| System / Celery worker | Background actor | Must carry explicit organization and actor context; “system” must not mean “all tenants” |

---

## 3. Core architectural analysis

### 3.1 Tenant context must be explicit in the URL

**Recommendation:** tenant-owned resources live under the organization:

```text
/api/v1/organizations/{organization_id}/tasks/
/api/v1/organizations/{organization_id}/tasks/{task_id}/
/api/v1/organizations/{organization_id}/members/
/api/v1/organizations/{organization_id}/invitations/
/api/v1/organizations/{organization_id}/audit-logs/
```

Why:

- The tenant is visible in logs, tests, OpenAPI, and client code.
- A user belonging to several organizations cannot accidentally act in a stale “current organization” stored in a token or session.
- Authorization can be evaluated in one consistent order: authenticate → resolve organization → validate active membership → check role → fetch object inside that organization.
- A forged organization ID is easy to test.

A header such as `X-Organization-ID` is easier to forget, harder to see in shared links/logs, and easier for clients to send inconsistently. A tenant claim inside the JWT is worse: membership and role can change after the token is issued, so the token must never be the authority for current membership.

**Rule:** the organization ID in the URL identifies the requested tenant; it never proves access. Access is proved only by a current active membership row.

### 3.2 Authorization order and error semantics

**Recommendation:**

1. No/invalid/expired access token → `401 Unauthorized`.
2. Organization does not exist **or** the user is not an active member → `404 Not Found` with a generic error body.
3. User is a member but their role cannot perform the action → `403 Forbidden`.
4. Object does not exist inside that organization, including an object ID copied from another organization → `404 Not Found`.
5. Valid request shape but invalid business transition → `409 Conflict` or `422 Unprocessable Entity`, used consistently as defined in the API specification.
6. Field validation failure → `400 Bad Request` with field errors.

Returning `403` for a non-member confirms that the organization exists and helps enumeration. Returning `404` for both “does not exist” and “exists but is not yours” is the safer default for tenant-owned resources.

This must be tested explicitly. A common failure is a correct list endpoint and a leaking detail endpoint.

### 3.3 Defence in depth for tenant isolation

No single layer is enough. The design should require all of these:

| Layer | Control | Failure it catches |
|---|---|---|
| URL + permission classes | Resolve organization, validate active membership and role before the view logic runs | Non-members and wrong-role users |
| Service layer | Every service function receives `actor`, `organization`, and validated membership explicitly | Views or jobs forgetting tenant context |
| Selectors/querysets | Every tenant query starts from `organization_id = current organization` | Detail/update/delete endpoints fetching by global ID |
| Database relationships | Tenant-owned rows carry `organization_id`; composite foreign keys where a relationship must stay inside one tenant | Assignee/creator/resource references crossing tenants even if application code is wrong |
| PostgreSQL RLS | Row-Level Security as a second enforcement layer for tenant tables | A future query that forgets the organization filter |
| Audit + tests | Cross-tenant attempts are tested for read, write, delete, assignment, audit, membership, and jobs | Regressions |
| Code review rules | No unscoped `Task.objects.get(id=...)` style access for tenant resources | New endpoints bypassing the pattern |

Middleware may attach request metadata, but middleware alone must not be the tenant-isolation mechanism.

### 3.4 PostgreSQL Row-Level Security: recommended, with conditions

**Recommendation:** design for RLS from the first tenant table and enable it before the production release gate. Do not treat it as an optional later enhancement.

Conditions that must be specified and tested:

- The application database role must not own the tenant tables and must not have `BYPASSRLS`.
- Migrations run under a separate owner/migration role.
- Tenant context is transaction-local, for example through a transaction-scoped setting, never a session setting that can leak through connection pooling.
- Every request and Celery job that touches tenant data sets tenant context inside its transaction, or uses an explicitly reviewed platform/system path.
- Platform administration uses separate, narrowly scoped queries and audited break-glass access; it does not connect as a superuser from the web process.
- Tests must prove that a query with tenant A context cannot read or modify tenant B rows even when the application-level filter is deliberately omitted in a test-only query.

**Trade-off:** RLS adds real complexity around pooling, Celery, management commands, fixtures, and platform reporting. That cost is justified here because tenant isolation is the product's central security promise. If RLS were postponed, the schema and service boundaries should still be RLS-ready; retrofitting it after endpoints and jobs multiply is riskier.

### 3.5 Composite foreign keys are worth using selectively

A normal foreign key from `tasks.assignee_id` to `users.id` proves the user exists. It does **not** prove the user belongs to the task's organization.

**Recommendation:** model assignment through membership where practical:

- `memberships` has a unique constraint on `(organization_id, id)` in addition to its primary key, and a unique constraint on `(organization_id, user_id)`.
- `tasks` stores `organization_id` and `assignee_membership_id`.
- A composite foreign key `(organization_id, assignee_membership_id)` references `memberships (organization_id, id)`.

That makes a cross-tenant assignee impossible at the database level, not merely invalid in a serializer.

Apply the same thinking to creator membership and any future tenant-owned relationship. Do not force composite keys onto genuinely global relationships, such as a user account itself.

**Consequence to decide:** when a member is removed, their assigned open tasks must be unassigned or reassigned in the same transaction; they cannot keep pointing at a removed membership if membership rows are deleted. This supports soft-removing memberships or explicitly unassigning tasks before removal. See D-12.

### 3.6 Audit logging must be synchronous and transactional

**Recommendation:** write the business audit event in the **same database transaction** as the business change, through an explicit audit service called by the business service.

Do not make the primary audit record depend on Celery. If the task update commits and the Celery message is lost, the audit history has a hole. If the audit event is written first and the business change rolls back, the history claims something happened that did not.

Celery may later export, archive, or notify from committed audit events, but it must not be the only path that creates them.

Avoid relying only on Django signals for audit events: signals hide control flow, make old/new value capture inconsistent, and are easy to bypass with bulk updates. Explicit service calls are clearer and testable.

Each audit event should capture:

- organization, where applicable;
- actor user and actor type (`user`, `platform_admin`, `system`);
- action in a controlled vocabulary, e.g. `task.created`, `task.assigned`, `membership.role_changed`;
- resource type and resource ID;
- old values and new values for changed fields only;
- request/correlation ID, IP address, and user agent where available;
- timestamp in UTC;
- metadata that is safe to store.

Never store passwords, password hashes, JWTs, refresh tokens, invitation raw tokens, password-reset tokens, or secret keys in audit old/new values.

**Immutability:** normal application code may create and read audit rows, never update or delete them. Enforce this in the service/API layer and, where practical, with database privileges/triggers. Retention/archival is a controlled platform process, not an organization endpoint.

### 3.7 Authentication and token revocation

**Recommendation:**

- Email is the unique login identifier, stored normalized, with case-insensitive uniqueness enforced in the database.
- Registration requires email activation before the account can create or join an organization. Login before activation returns a clear, non-enumerating error.
- Access tokens are short-lived. Refresh tokens rotate on every use, and the previous refresh token is blacklisted/revoked.
- Logout revokes the presented refresh token. It cannot magically erase an already-issued access token, so access-token lifetime must be short and this limitation must be documented honestly.
- Password change revokes other refresh tokens. Password reset revokes all refresh tokens.
- Account deactivation blocks login and refresh, and existing access tokens stop being accepted because authentication checks current account status.
- Authentication endpoints are rate-limited and return non-enumerating responses for registration/password-reset where appropriate.

Simple JWT's blacklist app is therefore in scope. “Logout” must be defined as refresh-token revocation plus client token deletion, not as instant access-token invalidation unless an additional denylist check is deliberately designed.

### 3.8 Invitations are security credentials

**Recommendation:**

- Only owner/admin may invite. Admins may invite members and admins only if the permission matrix explicitly allows it; nobody may invite an owner. Ownership changes only through ownership transfer.
- Invitation token is generated with a cryptographically secure random source, shown/sent once, and stored only as a hash.
- Invitation expires, is single-use, can be cancelled, and becomes invalid when accepted, rejected, cancelled, expired, or superseded.
- The invited email must match the accepting account's verified email. An invitation forwarded to another person must not let that person join under a different email.
- If the invited person has no account, they register and verify that same email, then accept.
- Duplicate pending invitations for the same organization + email are prevented by a partial unique constraint; resending creates a new token and invalidates the old one.
- Inviting an existing active member returns a conflict, not a second membership.
- Invitation acceptance creates/reactivates exactly one membership and writes an audit event in the same transaction.

### 3.9 Task workflow needs a small, explicit state machine

**Recommendation for v1 statuses:**

```text
todo → in_progress → in_review → done
  ↑          ↓             ↓
  └──────────┴─────────────┘   (reopen / send back, role-restricted)
```

Also consider `cancelled` as a terminal state separate from `done`.

Decisions still needed:

- Is `in_review` required, or is `todo / in_progress / done / cancelled` enough?
- Who may move a task: assignee only, creator, admin/owner, or any member?
- May a member complete a task assigned to someone else?
- May a completed task be reopened, by whom, and within what period?
- Is `overdue` a stored status or a derived property from due date + not done/cancelled?

**Recommendation:** `overdue` is derived, never stored as a status. Store `completed_at` and `completed_by_membership` when a task enters `done`; clear them on reopen. Record every transition in audit history. Use optimistic concurrency or an equivalent version check for task updates if simultaneous editing is expected; at minimum, define last-write-wins explicitly rather than discovering it later.

### 3.10 Notifications: email first, in-app only if required

The brief lists notifications and also places notifications under “Advanced”. That ambiguity must be resolved.

**Recommendation for v1:**

- Transactional email is required: activation, password reset, invitation.
- Assignment/reassignment email is required and sent through Celery after commit.
- Deadline reminders are required only for tasks with a due date, sent once per defined reminder window, idempotently.
- A persistent in-app notification inbox is **not** required in v1 unless you explicitly want it. If it is required, it becomes a tenant-owned `Notification` entity with read/unread state, retention, and its own API and tests.

Do not build a notification table that only duplicates email logs. Either it is a user-facing inbox with a product purpose, or email delivery is tracked operationally without pretending to be an inbox.

Deadline reminders also need a timezone rule. **Recommendation:** store due dates/timestamps in UTC, store each organization's timezone, calculate reminder windows in the organization timezone, and make the Celery Beat job idempotent so a retry cannot send duplicates.

### 3.11 Platform administration must not be a silent bypass

**Recommendation:**

- Platform admins authenticate as users with a platform role flag/role separate from organization membership.
- Platform endpoints live under `/api/v1/platform/` and require platform permission.
- Platform admins may view platform-level metadata: organization name/status, member counts, task counts, creation dates, and operational health.
- Platform admins may **not** read an organization's tasks, audit details, or member emails through normal platform endpoints merely because they are platform admins.
- Emergency tenant-data access, if ever needed, is a separate break-glass procedure: explicit reason, time-boxed, read-only by default, and written to a platform audit log that the organization owner can later see or request.
- Platform actions such as deactivating an organization or user are audited with actor, reason, old value, and new value.

Django admin, if enabled in production, must be treated as privileged platform access: restricted network/SSO where possible, strong authentication, no casual tenant-data browsing, and audited changes. It is not a substitute for the platform API.

### 3.12 Deletion, deactivation, and retention are different operations

The brief asks for organization deletion, member removal, task deletion, account deactivation, and audit retention. These cannot all mean “hard delete the row”.

**Recommendation:**

| Object | Recommended v1 behaviour |
|---|---|
| User account | Deactivate; do not hard-delete while memberships/audit history reference the user. Personal-data erasure is a separate controlled process that anonymizes profile fields while preserving audit integrity. |
| Organization | Owner-only soft deletion/deactivation first; data becomes inaccessible; audit retained; hard purge only after a defined retention period through a controlled platform process. |
| Membership | Remove access immediately; preserve historical references. Open assigned tasks are unassigned or reassigned in the same transaction. |
| Task | Soft delete by owner/admin or creator under the matrix; soft-deleted tasks disappear from normal lists but remain auditable. Hard purge follows retention policy. |
| Invitation | Cancel/expire; retain the record for audit and abuse investigation, with token hash only. |
| Audit log | No normal update/delete. Archive/purge only under retention policy and platform control. |
| Notification/email record | Retain delivery metadata for a defined short period; do not retain unnecessary message bodies. |

Soft deletion must be designed carefully: unique constraints, list querysets, restore rules, and “deleted but still referenced” behaviour all need explicit rules. A global soft-delete manager that silently hides rows everywhere can cause security and reporting bugs; use explicit selectors.

---

## 4. Preliminary permission matrix

This matrix is a proposal for approval. The SRS and API specification must use exactly the approved version.

Legend: **Yes** = allowed, **Own** = only own/assigned/created as noted, **No** = not allowed.

| Action | Owner | Admin | Member | Platform admin* |
|---|---:|---:|---:|---:|
| View organization profile | Yes | Yes | Yes | Metadata only |
| Update organization profile | Yes | Yes | No | No |
| Deactivate/reactivate organization | Yes | No | No | Yes, audited, with reason |
| Delete organization (soft) | Yes | No | No | No, except controlled purge after retention |
| Transfer ownership | Yes | No | No | No |
| List members | Yes | Yes | Yes | Counts only |
| Invite member | Yes | Yes | No | No |
| Invite admin | Yes | Yes, if approved | No | No |
| Cancel/resend invitation | Yes | Yes | No | No |
| Change member ↔ admin role | Yes | Yes, except own role and owner | No | No |
| Remove member/admin | Yes | Yes, except owner and self-removal rules | No | No |
| Remove owner | No | No | No | No |
| Leave organization | Only after ownership transfer | Yes | Yes | N/A |
| Create task | Yes | Yes | Yes | No |
| View tasks in organization | Yes | Yes | Yes | No |
| Update any task | Yes | Yes | Own/assigned only | No |
| Assign/reassign task | Yes | Yes | Own created tasks only, if approved | No |
| Change status of assigned task | Yes | Yes | Yes, if assignee | No |
| Change status of another member's task | Yes | Yes | No | No |
| Delete task | Yes | Yes | Own created task only, if approved | No |
| View organization audit log | Yes | Yes | No | No, except break-glass |
| View own activity | Yes | Yes | Yes, if approved | Own platform actions |
| Manage platform users/organizations | No | No | No | Yes, audited |

\* Platform admin rights do not include tenant business data by default. See §3.11.

Rules that must accompany the matrix:

- Nobody may promote themselves.
- An admin may not demote/remove the owner.
- An admin may not change their own role.
- The owner cannot leave or be removed until ownership is transferred.
- There is exactly one active owner membership per organization at all times.
- Ownership transfer is atomic: old owner becomes admin, new owner becomes owner, audit events are written, and no intermediate state has zero or two owners.
- A deactivated organization blocks normal member access but preserves data and audit history.
- A removed/deactivated member loses access immediately, even with an unexpired access token, because membership is checked against the database on each tenant request.

---

## 5. Preliminary data model direction

This is not the database design document. It is the minimum entity direction needed to judge whether the decisions make sense.

| Entity | Tenant-owned? | Key relationships and notes |
|---|---:|---|
| `User` | No | Global account; unique normalized email; activation/deactivation state; platform-admin flag/role separate from membership |
| `Organization` | It is the tenant | Name, slug if needed, timezone, status, soft-deletion fields |
| `Membership` | Yes | `(organization, user)` unique; role `owner/admin/member`; status; joined/removed timestamps |
| `Invitation` | Yes | Organization, invited email, intended role (`admin/member` only), token hash, expiry, status, invited by, accepted by |
| `Task` | Yes | Organization, creator membership, optional assignee membership, title, description, status, priority, due date, completed fields, soft-deletion fields, version for concurrency |
| `AuditLog` | Usually | Organization nullable only for platform/auth events; actor, action, resource, old/new values, metadata, timestamp |
| `Notification` | Only if in-app inbox is approved | Recipient user, organization, type, resource reference, read state |
| Refresh-token blacklist records | No | Provided by Simple JWT blacklist app; do not design a parallel session table unless a requirement needs device/session listing |

### 5.1 Identifiers

**Recommendation:** use UUID primary keys for externally exposed tenant resources: organizations, memberships, invitations, tasks, and audit logs. Use UUID for users as well for consistency, unless there is a strong reason not to.

UUIDs reduce ID enumeration and make cross-tenant test data less guessable. They do not replace authorization. Index and storage costs are acceptable for this system. If sequential IDs are preferred for simplicity, the `404` cross-tenant rule and rate limiting become even more important.

### 5.2 Timestamps and timezones

- Store all timestamps in UTC (`timestamptz`).
- API returns ISO 8601 with timezone.
- Organization has an IANA timezone for deadline reminders and reporting.
- User profile may have a display timezone, but it must not change stored UTC values.
- Due date must be defined as either a date or a datetime. **Recommendation:** `due_at` datetime in UTC, with organization timezone used for reminder calculation and display defaults.

### 5.3 Search, filtering, sorting, pagination

**Recommendation:**

- Page-number pagination for v1 list endpoints, with a maximum page size, because admin/member/task lists benefit from total counts.
- Cursor pagination only if a later requirement proves very large, rapidly changing lists need it.
- Task filters: status, priority, assignee membership, creator membership, due range, overdue, created range, updated range.
- Task search: title and description, case-insensitive; PostgreSQL full-text search only if simple indexed search proves insufficient.
- Sorting allowlist only: `created_at`, `updated_at`, `due_at`, `priority`, `title`. Never pass arbitrary client sort fields into the ORM.
- Audit filters: actor, action, resource type, resource ID, date range.

---

## 6. Decisions requiring approval

Each decision includes the recommendation. Approving “all recommendations” is enough to proceed to the full documentation package.

| ID | Decision | Recommendation | If changed later |
|---|---|---|---|
| D-01 | Django version strategy | Use the current LTS line for production stability; verify and pin exact patch versions at implementation start. See §8. | Medium: dependency compatibility must be rechecked |
| D-02 | Tenant context location | Organization ID in the URL path for tenant resources | High: every endpoint, test, and client changes |
| D-03 | Cross-tenant error | `404` for non-member and cross-tenant object access; `403` only for a member with insufficient role | Medium: API contract and security tests change |
| D-04 | PostgreSQL RLS | Design from the start; enable before production release; app role has no `BYPASSRLS` | High if retrofitted after jobs/endpoints multiply |
| D-05 | Task assignee reference | Reference membership, with composite tenant foreign key | High: schema and removal rules change |
| D-06 | Audit creation | Synchronous, same transaction, explicit audit service; no Celery-only audit | High: audit completeness guarantee changes |
| D-07 | Email activation | Required before creating/joining an organization | Medium: registration and invitation flows change |
| D-08 | Logout meaning | Revoke refresh token; short access-token lifetime; document access-token limitation | Medium: stricter instant revocation needs a denylist design |
| D-09 | Invitation email matching | Accepting account's verified email must match invited email | Medium: forwarding/security behaviour changes |
| D-10 | Who may invite admins | Owner and admin may invite admin/member; nobody invites an owner | Low to medium: permission matrix changes |
| D-11 | Member task visibility | Members can view all tasks in their organization | Medium: selectors and tests change if members see only own tasks |
| D-12 | Member removal effect | Access ends immediately; open assigned tasks become unassigned unless reassigned in the same request; history preserved | Medium: task and membership lifecycle changes |
| D-13 | Owner leaving | Owner must transfer ownership before leaving; exactly one owner at all times | Low: already implied by one-owner rule |
| D-14 | Organization deletion | Owner-only soft deletion/deactivation; hard purge only after retention through platform process | High: data recovery, audit, and unique-name rules change |
| D-15 | Task deletion | Soft delete; normal lists hide deleted tasks; audit retained | Medium: restore/reporting rules change |
| D-16 | Task statuses | `todo`, `in_progress`, `in_review`, `completed`, `cancelled`; overdue derived | Medium: workflow, reminders, and reports change |
| D-17 | Member task editing | Members edit/status-change tasks they created or are assigned to; owner/admin edit any task | Medium: object permissions change |
| D-18 | Audit visibility | Owner/admin see full organization audit; members see only their own activity if that endpoint is included | Low to medium: privacy and API scope change |
| D-19 | Platform admin tenant access | No normal tenant business-data access; metadata only; break-glass is separate, reasoned, time-boxed, audited | High: trust model changes |
| D-20 | Notifications | Email required; no in-app inbox in v1 unless explicitly requested | Medium: adds entity, API, retention, and tests |
| D-21 | Deadline reminders | Idempotent Celery Beat reminders using organization timezone; defined windows such as 24 hours before and at due time | Low to medium: scheduling and duplicate-prevention design |
| D-22 | Identifiers | UUIDs for externally exposed resources | Medium if changed after API clients exist |
| D-23 | Pagination | Page-number pagination with max page size in v1 | Low: client contract changes |
| D-24 | Concurrency on task update | Include a version/updated-at check or explicitly accept last-write-wins | Medium: API contract changes |

### 6.1 Questions that genuinely need your answer

Only these materially affect architecture, security, business rules, or data integrity:

1. **Task visibility:** Should every member see every task in the organization, or only tasks they created/are assigned to?  
   **Recommended:** every member sees organization tasks; editing is restricted.

2. **Task workflow:** Is `in_review` needed, or should v1 be only `todo → in_progress → done`, plus `cancelled`?  
   **Recommended:** include `in_review` only if review/approval is a real workflow; otherwise keep four statuses.

3. **Notifications:** Email only, or email plus an in-app notification inbox?  
   **Recommended:** email only for v1.

4. **Platform admin:** Do you accept “metadata only, no silent tenant-data access” with audited break-glass?  
   **Recommended:** yes. This is the trustworthy SaaS model.

5. **Deletion/retention:** Do you accept soft deletion for organizations/tasks and a later controlled purge, rather than immediate hard deletion?  
   **Recommended:** yes, because audit history must survive.

6. **RLS:** Do you accept the extra implementation/testing cost of PostgreSQL RLS as defence in depth?  
   **Recommended:** yes, designed from the start and enabled before production.

7. **Django version:** Stability first with the LTS line, or newest feature release?  
   **Recommended:** LTS for a production-oriented backend, with exact versions verified and pinned at implementation start.

If you do not want to answer each one, reply **“Accept all recommended decisions”** and the documentation package will proceed on that basis, with the assumptions recorded.

---

## 7. Contradictions and gaps found in the brief

| # | Issue | Proposed resolution |
|---|---|---|
| 1 | Notifications are listed as a module, then placed under “Advanced” | Email notifications are v1; in-app inbox is optional scope requiring explicit approval |
| 2 | Celery/Redis are “Advanced”, but invitation/assignment/reminder emails need reliable async delivery | Celery/Redis are required infrastructure for v1 email and reminders, even if caching is later |
| 3 | Organization deletion conflicts with audit retention | Soft deletion + retention + controlled purge |
| 4 | Member removal conflicts with tasks assigned to that member | Unassign/reassign open tasks atomically; preserve history |
| 5 | Platform administration conflicts with tenant isolation if platform admin can read everything | Metadata-only platform access + audited break-glass |
| 6 | Logout with JWT is often overstated | Define logout as refresh revocation; keep access tokens short-lived |
| 7 | “Adding members” could bypass invitations | Normal member addition is invitation-only; direct addition, if ever needed, is a separate audited owner/admin action with explicit rules |
| 8 | Audit retrieval for members is unspecified | Owner/admin full audit; member own-activity only |
| 9 | Task status transitions are unspecified | Explicit state machine with role rules and reopen/cancel rules |
| 10 | Deadline reminders need timezone and duplicate rules | Organization timezone, UTC storage, idempotent reminder records/keys |
| 11 | Idempotency is mentioned only generally | Require idempotency handling for invitation acceptance, ownership transfer, task creation if client retries are expected, and reminder sending |
| 12 | Caching is listed as advanced but no cache requirement is defined | No business-data caching in v1 until a measured need exists; Redis is for Celery/rate limiting first |
| 13 | Search is required but scope is undefined | Title/description search with allowlisted filters/sorts; full-text only if justified |
| 14 | Account deactivation vs membership access is undefined | Deactivation blocks login/refresh and tenant access; membership history remains |
| 15 | Organization slug/name uniqueness is undefined | Organization names need not be globally unique; if a slug exists, define whether it is unique and whether soft-deleted slugs can be reused |

---

## 8. Version and compatibility note

Versions must be verified again and pinned exactly when implementation starts. They must not be copied from memory into requirements.

Checked for this analysis on 26 December 2026:

- Django's download page lists Django 6.1.4 as the latest official version, Django 5.2 LTS with extended support to April 2028, Django 6.1 with extended support to December 2027, and Django 6.2 LTS planned for April 2027.
- Django 5.2 supports Python 3.10–3.14; Django 6.1 supports Python 3.12–3.15. Python 3.13 is therefore a safe common target for either path.
- drf-spectacular's current documentation lists declared support up to Django 6.0 and DRF 3.17, which is a concrete reason not to assume every companion package formally supports the newest Django feature release on day one.
- Celery 5.7 is documented as the current stable line, with Redis as a stable broker.

**Proposed implementation baseline, subject to re-verification and exact pinning at Phase 2:**

| Component | Proposed line | Reason |
|---|---|---|
| Python | 3.13 | Supported by both Django 5.2 LTS and 6.1; avoids end-of-life Python |
| Django | 5.2 LTS line | Longest support window and widest companion-package compatibility |
| Django REST Framework | Latest line formally compatible with Django 5.2 at pin time | Must be verified against release notes/PyPI, not assumed |
| Simple JWT | Latest stable compatible line at pin time, with blacklist app | Rotation + revocation required |
| drf-spectacular | Latest stable compatible line at pin time, pinned exactly | Schema generation can change between releases |
| PostgreSQL | A currently supported major version, pinned in Docker; 17 or 18 line subject to hosting support | Avoid end-of-life majors; verify hosting/provider support |
| Redis | Currently supported 7.4/8.x line, pinned in Docker | Broker + rate limiting; verify provider support |
| Celery | 5.7 line, exact patch pinned at implementation | Current stable line at analysis time |

The documentation package will state version **lines and verification gates**, not pretend that a patch version chosen today will still be correct when coding starts. The implementation phase must produce a lock/pin file and record the verified matrix.

---

## 9. Risk register

| Risk | Impact | Mitigation in design | Test evidence required |
|---|---|---|---|
| Cross-tenant object access by guessed/copied ID | Critical data breach | URL tenant context, membership check, tenant-scoped selectors, composite FKs, RLS, `404` semantics | Cross-tenant read/update/delete for every tenant resource |
| Role confusion across organizations | Privilege escalation | Role always read from membership in the requested organization; never from JWT claim | User is admin in A, member in B; admin actions in B must fail |
| Assignee points to another tenant | Data leak + broken workflow | Membership reference + composite FK | Direct service and database constraint tests |
| Audit event missing after successful change | Loss of accountability | Same-transaction audit service | Rollback test: failed business change leaves no false audit; successful change always has audit |
| Audit contains secrets | Credential leak | Allowlisted old/new fields; redaction rules | Tests assert password/token fields never appear |
| Invitation forwarding or reuse | Unauthorized join | Hashed, expiring, single-use token; email match; resend invalidates old | Reuse, expiry, wrong-email, cancelled, superseded tests |
| Refresh-token theft/reuse | Account takeover | Rotation, blacklist, reuse detection where supported, password-change/reset revocation | Old refresh token fails after rotation/logout/reset |
| Platform admin silent bypass | Trust failure | Metadata-only endpoints, break-glass audit, restricted Django admin | Platform admin cannot read tenant tasks/audit through normal endpoints |
| Member removal leaves orphan assignments | Broken tasks/history | Atomic unassign/reassign + preserved membership history | Removal with open/completed tasks |
| Ownership transfer race | Zero or two owners | Transaction + row locking + partial unique constraint for active owner | Concurrent transfer/role-change tests |
| Celery job runs in wrong tenant | Cross-tenant email/data action | Job payload carries organization/resource IDs; worker revalidates tenant and membership state | Job for tenant A cannot act on tenant B resource |
| Duplicate deadline reminders | Spam, loss of trust | Idempotency key/reminder record, Beat schedule design | Retry and duplicate Beat run tests |
| N+1 queries on task/member lists | Performance failure | Selectors with `select_related`/`prefetch_related`, query-count tests for list endpoints | Assert query budgets in API tests |
| Soft-deleted data leaks into lists/search | Privacy/correctness failure | Explicit selectors, index/unique rules for deleted rows | Deleted task/org/member access tests |
| Rate-limit/CORS misconfiguration | Brute force or browser exposure | Explicit auth rate limits, CORS allowlist, no wildcard with credentials | Settings and endpoint tests |

---

## 10. Documentation package plan

After decision approval, the package will be produced as organized Markdown files, then a combined PDF generated from the same source so the PDF cannot drift from the Markdown.

```text
multi-tenant-task-api-docs/
  00-step1-analysis-and-decisions.md
  software-requirements-specification.md
  02-system-architecture-document.md
  03-database-design-document.md
  04-rest-api-specification.md
  05-testing-and-qa-specification.md
  06-development-roadmap.md
  07-security-architecture-document.md
  08-ai-implementation-instructions.md
  09-deployment-and-operations-guide.md
  10-final-acceptance-testing-guide.md
  11-requirements-traceability-matrix.md
  README.md
  combined-documentation-package.pdf
```

### 10.1 Cross-document consistency rules

- The Requirements Traceability Matrix (`11-requirements-traceability-matrix.md`) is a mandatory central control document, not an optional appendix. It was drafted at Step 1 with 175 requirements so requirement IDs are stable before the SRS is finalized.
- Requirement IDs (`AUTH-001`, `ORG-001`, `TASK-001`, etc.) are defined once in the RTM/SRS and reused everywhere else. New requirements receive new IDs; retired requirements are marked superseded and never renumbered.
- Every requirement maps to priority, module, business rule, database impact, API endpoint or explicit no-endpoint rationale, authentication, authorization, tenant-isolation implication, implementation component, test ID, acceptance criteria, and status.
- Requirement status uses only `NOT_STARTED`, `DESIGNED`, `IMPLEMENTED`, `TESTED`, `VERIFIED`, or `BLOCKED`. `VERIFIED` requires executed tests passing against acceptance criteria; code existence alone is never verification.
- The documentation package cannot be declared complete while critical requirements remain unmapped, while P0/P1 requirements lack roadmap phase mapping, or while unresolved decision dependencies affect mapped requirements.
- The permission matrix is defined once and copied by reference into architecture, API, security, and testing documents. If it changes, every affected document changes in the same revision.
- Every tenant-owned table in the database design names its `organization_id` rule.
- Every API endpoint names its permission, tenant context, audit event, and error semantics.
- Every critical requirement maps to at least one test in the traceability matrix.
- Mermaid diagrams are source text in Markdown, not screenshots, so they can be reviewed and corrected.
- No document claims a test passed, a package version is compatible, or a deployment works without evidence from the implementation phase.

### 10.2 Production order

1. Approve decisions D-01 to D-24.
2. Write SRS with requirement IDs, business rules, use cases, and permission matrix.
3. Write architecture + ADRs + Mermaid diagrams.
4. Write database design + ERD + data dictionary + constraints/indexes.
5. Write API specification endpoint by endpoint.
6. Write testing/QA specification, including tenant-isolation and RBAC matrices.
7. Write roadmap, security architecture, AI implementation instructions, deployment guide, and acceptance guide, mapping every P0/P1 RTM requirement to a roadmap phase.
8. Re-validate the traceability matrix against every finished document; identify unmapped requirements explicitly rather than omitting them.
9. Cross-document review as backend engineer, database architect, security engineer, and QA lead, including RTM validation checks 1–10.
10. Generate combined PDF from the approved Markdown and deliver the full package with an index.

---

## 11. Acceptance gate for Step 1

Step 1 is complete when one of these happens:

- You reply **“Accept all recommended decisions”**; or
- You answer the seven questions in §6.1; or
- You name the decision IDs you want changed, for example: “Accept all except D-11 and D-20.”

Until then, no application code should be written and the remaining documents should not be finalized, because D-02, D-04, D-05, D-11, D-14, D-19, and D-20 change the schema, API, permissions, and tests.

### Assumptions recorded if all recommendations are accepted

- Members can view all tasks in their organization; editing is restricted.
- Email notifications only; no in-app inbox in v1.
- Platform admins do not read tenant business data through normal endpoints.
- Organizations and tasks are soft-deleted first; hard purge is controlled and later.
- PostgreSQL RLS is part of the production design.
- Django LTS line is preferred over the newest feature release.
- Invitation acceptance requires the verified email to match the invited email.
- Audit events are created synchronously in the business transaction.
