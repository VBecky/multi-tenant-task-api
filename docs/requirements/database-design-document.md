# Multi-Tenant Task Management & Audit Log API
## Database Design Document (DDD)

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS approved; System Architecture Document approved by the user on 26 December 2026  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Database design only. No migrations, models, DDL, or requirement implementation are included or claimed.

> This document defines the logical/physical PostgreSQL design, constraints, indexes, RLS, transactions, retention, and migration rules. It does not contain executable DDL or Django model code.

---

## 1. Design goals and principles

- Shared database and shared schema with row-level tenant isolation.
- Every tenant-owned row carries `organization_id`; tenant relationships cannot cross organizations.
- Database constraints enforce invariants even if a serializer or service check is bypassed.
- UUID primary keys for externally exposed resources; timezone-aware UTC timestamps.
- Soft deletion for organizations/tasks; historical membership/audit references preserved.
- Audit events immutable through normal application operations and secret-free.
- PostgreSQL RLS as defence in depth with least-privilege application role.
- Indexes designed from tenant-first query patterns, pagination, filtering, reminders, and audit retrieval.
- No speculative tables for out-of-scope inbox, billing, attachments, comments, projects, or custom roles.

### 1.1 Naming and type conventions

| Item | Convention |
|---|---|
| Tables | Plural snake_case |
| Columns | snake_case; foreign keys end `_id` |
| Primary keys | `id` UUID, generated server-side |
| Timestamps | `timestamptz`, stored UTC, names end `_at` |
| Booleans | `is_*` or clear state names |
| Enums | `varchar` + check constraint in v1 for migration clarity; controlled vocabulary in services/tests |
| JSON | `jsonb` only for audit old/new/metadata; object shape enforced |
| Email | `varchar(254)`, normalized lower-case, unique on `lower(email)` |
| Token hashes | Fixed-length hash text; raw tokens never stored |
| Money/files | Out of v1 scope; no columns invented |

---

## 2. Conceptual model

A global user joins organizations through memberships. Each organization owns memberships, invitations, tasks, audit events, reminders, and tenant email-delivery metadata. Tasks reference creator/assignee memberships, not bare users, so tenant integrity is enforceable. Audit events reference actor/resource logically and survive soft deletion. Account action tokens and refresh-token records are global security records.

### 2.1 Entity list

| Entity/table | Tenant scope | Purpose |
|---|---|---|
| `users` | Global | Global person account and platform-role flag. Organization access is never stored here. |
| `account_action_tokens` | Global | Hashed single-use activation and password-reset tokens. |
| `organizations` | Tenant root | Tenant boundary and organization profile/state. |
| `memberships` | Tenant-owned | One user's role/status in one organization; historical row preserved. |
| `invitations` | Tenant-owned | Email invitation credential and lifecycle for one organization. |
| `tasks` | Tenant-owned | Organization task with membership references, workflow, version, soft deletion. |
| `audit_logs` | Tenant-owned or platform/auth | Immutable business/security audit events. Organization is null only for platform/auth events. |
| `idempotency_keys` | Actor/tenant scoped | Retry protection for task creation, invitation acceptance, ownership transfer. |
| `reminder_deliveries` | Tenant-owned | Deadline reminder idempotency and delivery outcome. |
| `email_deliveries` | Tenant-owned or global | Operational email delivery metadata. No message body or raw action token. |
| `token_blacklist_outstandingtoken` | Global, package-managed | Simple JWT outstanding refresh-token records. Exact physical names/fields follow the pinned package version. |
| `token_blacklist_blacklistedtoken` | Global, package-managed | Simple JWT blacklisted refresh-token records. |

Additional entities considered and rejected for v1: in-app `notifications` inbox, `projects`, `comments`, `attachments`, `roles/permissions` custom RBAC tables, `billing/subscriptions`, and `break_glass_grants`. Each is out of approved v1 scope; adding one requires new RTM requirements.

---

## 3. Entity Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ MEMBERSHIPS : has
    ORGANIZATIONS ||--o{ INVITATIONS : issues
    MEMBERSHIPS ||--o{ INVITATIONS : invites
    USERS ||--o{ INVITATIONS : accepts
    ORGANIZATIONS ||--o{ TASKS : owns
    MEMBERSHIPS ||--o{ TASKS : creates
    MEMBERSHIPS ||--o{ TASKS : assigned
    ORGANIZATIONS ||--o{ AUDIT_LOGS : records
    USERS ||--o{ AUDIT_LOGS : acts
    MEMBERSHIPS ||--o{ AUDIT_LOGS : actor_membership
    USERS ||--o{ ACCOUNT_ACTION_TOKENS : receives
    USERS ||--o{ IDEMPOTENCY_KEYS : retries
    ORGANIZATIONS ||--o{ IDEMPOTENCY_KEYS : scopes
    ORGANIZATIONS ||--o{ REMINDER_DELIVERIES : owns
    TASKS ||--o{ REMINDER_DELIVERIES : reminds
    MEMBERSHIPS ||--o{ REMINDER_DELIVERIES : recipient
    ORGANIZATIONS ||--o{ EMAIL_DELIVERIES : scopes
    USERS ||--o{ EMAIL_DELIVERIES : recipient
    USERS ||--o{ TOKEN_BLACKLIST_OUTSTANDINGTOKEN : refresh_tokens
    TOKEN_BLACKLIST_OUTSTANDINGTOKEN ||--o| TOKEN_BLACKLIST_BLACKLISTEDTOKEN : revoked_by
```

Cardinality notes:

- One user has many memberships; one organization has many memberships; `(organization_id, user_id)` is unique.
- One organization has exactly one active owner membership, enforced by partial unique constraint plus service transaction.
- One task has one creator membership and zero/one assignee membership, both in the task organization.
- Audit `resource_id` is a logical UUID reference, not a cascading FK, so history survives soft deletion/purge rules.
- Email/reminder delivery rows are operational records, not a user inbox.

---

## 4. Data dictionary

Nullability, defaults, keys/constraints, indexes, and descriptions below are design requirements. Exact package-managed blacklist table details follow the pinned Simple JWT version verified at implementation.

### 4.1 `users` — Global

Global person account and platform-role flag. Organization access is never stored here.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | User identity exposed as UUID |
| email | varchar(254) | No | — | Unique on lower(email) | Unique expression index | Normalized login email |
| password_hash | varchar(255) | No | — | Check length > 0 | — | Django strong password hash only |
| display_name | varchar(120) | No | '' | Check trimmed length 1–120 when set by profile rules | — | Display name |
| display_timezone | varchar(64) | No | 'UTC' | Valid IANA checked in service | — | Presentation timezone only |
| is_email_verified | boolean | No | false | — | Partial index where false | Activation state |
| email_verified_at | timestamptz | Yes | NULL | Check consistent with verified flag | — | Activation timestamp |
| is_active | boolean | No | true | — | Index with email lookup path | Deactivation blocks auth/tenant access |
| deactivated_at | timestamptz | Yes | NULL | Check consistent with is_active | — | Deactivation timestamp |
| deactivation_reason | text | Yes | NULL | Platform/self reason allowlist; no secrets | — | Operational reason where applicable |
| is_platform_admin | boolean | No | false | — | Partial index where true | Platform role, separate from membership |
| last_login_at | timestamptz | Yes | NULL | — | — | Last successful login |
| created_at | timestamptz | No | now() UTC | — | Index | Creation timestamp |
| updated_at | timestamptz | No | now() UTC | — | — | Last profile/account update |

### 4.2 `account_action_tokens` — Global

Hashed single-use activation and password-reset tokens.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Token record identity |
| user_id | uuid | No | — | FK → users.id, delete RESTRICT | Index (user_id,purpose,status) | Account the token acts on |
| purpose | varchar(32) | No | — | Check in activation/password_reset | Index with user/status | Token purpose |
| token_hash | char(64) or varchar(128) | No | — | Unique | Unique index | Hash of raw token; raw token never stored |
| status | varchar(16) | No | 'pending' | Check pending/consumed/expired/superseded | Index (status,expires_at) | Token lifecycle |
| expires_at | timestamptz | No | purpose-based | Check > created_at | Index | Activation 24h; reset 1h |
| consumed_at | timestamptz | Yes | NULL | Check consistent with status | — | Single-use consumption time |
| created_at | timestamptz | No | now() UTC | — | Index | Issue time |
| requested_ip | inet | Yes | NULL | — | — | Abuse investigation, minimized |

### 4.3 `organizations` — Tenant root

Tenant boundary and organization profile/state.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Organization/tenant identity |
| name | varchar(120) | No | — | Check trimmed length 2–120 | Index lower(name) for platform search | Display name, not globally unique |
| timezone | varchar(64) | No | 'UTC' | Valid IANA checked in service | — | Reminder/reporting timezone |
| status | varchar(16) | No | 'active' | Check active/deactivated/deleted | Index (status,created_at) | Organization lifecycle |
| deactivated_at | timestamptz | Yes | NULL | Check consistent with status | — | Deactivation time |
| deleted_at | timestamptz | Yes | NULL | Check consistent with status | Partial index where deleted | Soft-deletion time |
| purge_after_at | timestamptz | Yes | NULL | Check >= deleted_at + retention when deleted | Index where not null | Earliest controlled hard-purge time |
| created_by_user_id | uuid | No | — | FK → users.id, delete RESTRICT | Index | Creator account |
| created_at | timestamptz | No | now() UTC | — | Index | Creation time |
| updated_at | timestamptz | No | now() UTC | — | — | Last update |

### 4.4 `memberships` — Tenant-owned

One user's role/status in one organization; historical row preserved.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK; Unique (organization_id,id) | PK; unique composite | Membership identity; composite FK target |
| organization_id | uuid | No | — | FK → organizations.id, delete RESTRICT | Index (organization_id,status,role) | Tenant owner |
| user_id | uuid | No | — | FK → users.id, delete RESTRICT; Unique (organization_id,user_id) | Unique composite; index user_id | Member account |
| role | varchar(16) | No | 'member' | Check owner/admin/member | Index (organization_id,role,status) | Per-organization role |
| status | varchar(16) | No | 'active' | Check active/removed/left | Index (organization_id,status) | Membership lifecycle |
| joined_at | timestamptz | No | now() UTC | — | Index | First joined time |
| removed_at | timestamptz | Yes | NULL | Check consistent with status | — | Removal time |
| left_at | timestamptz | Yes | NULL | Check consistent with status | — | Voluntary leave time |
| created_at | timestamptz | No | now() UTC | — | — | Row creation |
| updated_at | timestamptz | No | now() UTC | — | — | Last role/status change |

### 4.5 `invitations` — Tenant-owned

Email invitation credential and lifecycle for one organization.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK; Unique (organization_id,id) | PK; unique composite | Invitation identity |
| organization_id | uuid | No | — | FK → organizations.id, delete RESTRICT | Index (organization_id,status,created_at) | Tenant owner |
| email | varchar(254) | No | — | Normalized; partial unique pending (organization_id, lower(email)) | Partial unique; index email | Invited verified-email match target |
| intended_role | varchar(16) | No | 'member' | Check admin/member only | Index with organization/status | Role granted on acceptance |
| token_hash | char(64) or varchar(128) | No | — | Unique | Unique index | Hash only; raw token never stored |
| status | varchar(16) | No | 'pending' | Check pending/accepted/rejected/cancelled/expired/superseded | Index (organization_id,status) | Invitation lifecycle |
| expires_at | timestamptz | No | created_at + 7 days | Check > created_at | Index (status,expires_at) | Expiry |
| invited_by_membership_id | uuid | No | — | Composite FK (organization_id, invited_by_membership_id) → memberships | Index | Inviter membership in same tenant |
| accepted_by_user_id | uuid | Yes | NULL | FK → users.id, delete RESTRICT; check consistent with status | Index | Accepting account |
| accepted_membership_id | uuid | Yes | NULL | Composite FK (organization_id, accepted_membership_id) → memberships | Index | Membership created/reactivated |
| responded_at | timestamptz | Yes | NULL | Check consistent with terminal status | — | Accept/reject/cancel time |
| created_at | timestamptz | No | now() UTC | — | Index | Creation/resend issue time |
| updated_at | timestamptz | No | now() UTC | — | — | Last lifecycle change |

### 4.6 `tasks` — Tenant-owned

Organization task with membership references, workflow, version, soft deletion.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK; Unique (organization_id,id) | PK; unique composite | Task identity; composite FK target |
| organization_id | uuid | No | — | FK → organizations.id, delete RESTRICT | Tenant-first indexes below | Tenant owner |
| creator_membership_id | uuid | No | — | Composite FK (organization_id, creator_membership_id) → memberships | Index (organization_id,creator_membership_id) | Creator in same tenant |
| assignee_membership_id | uuid | Yes | NULL | Composite FK (organization_id, assignee_membership_id) → memberships | Index (organization_id,assignee_membership_id,status) | Assignee in same tenant or unassigned |
| title | varchar(200) | No | — | Check trimmed length 1–200 | Search index strategy with organization_id | Task title |
| description | text | No | '' | Check length ≤ 10000 | Search index strategy | Task description |
| status | varchar(16) | No | 'todo' | Check todo/in_progress/in_review/completed/cancelled | Index (organization_id,status,due_at) | Workflow state |
| priority | varchar(16) | No | 'normal' | Check low/normal/high/urgent | Index (organization_id,priority,status) | Priority |
| due_at | timestamptz | Yes | NULL | — | Index (organization_id,due_at,status) | UTC due instant; overdue derived |
| completed_at | timestamptz | Yes | NULL | Check done consistency | Index | Completion time |
| completed_by_membership_id | uuid | Yes | NULL | Composite FK (organization_id, completed_by_membership_id) → memberships | Index | Completing membership |
| deleted_at | timestamptz | Yes | NULL | Check deleted consistency | Partial indexes where deleted_at IS NULL | Soft-deletion time |
| deleted_by_membership_id | uuid | Yes | NULL | Composite FK (organization_id, deleted_by_membership_id) → memberships | Index | Deleting membership |
| version | integer | No | 1 | Check version ≥ 1 | — | Optimistic concurrency version |
| created_at | timestamptz | No | now() UTC | — | Index (organization_id,created_at) | Creation time |
| updated_at | timestamptz | No | now() UTC | — | Index (organization_id,updated_at) | Last mutation |

### 4.7 `audit_logs` — Tenant-owned or platform/auth

Immutable business/security audit events. Organization is null only for platform/auth events.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Audit event identity |
| organization_id | uuid | Yes | NULL | FK → organizations.id, delete RESTRICT; null only platform/auth | Index (organization_id,created_at) | Tenant owner where applicable |
| actor_user_id | uuid | Yes | NULL | FK → users.id, delete RESTRICT | Index (actor_user_id,created_at) | Actor account; null only true system event |
| actor_membership_id | uuid | Yes | NULL | Composite FK (organization_id, actor_membership_id) → memberships when organization present | Index | Actor membership in tenant |
| actor_type | varchar(16) | No | 'user' | Check user/platform_admin/system | Index with action/time | Actor category |
| action | varchar(80) | No | — | Controlled vocabulary checked in service | Index (organization_id,action,created_at) | Namespaced action |
| resource_type | varchar(40) | No | — | Controlled vocabulary | Index (organization_id,resource_type,resource_id) | Resource category |
| resource_id | uuid | Yes | NULL | Logical reference; no cascade FK to mutable resources | Index with organization/resource type | Resource identity |
| old_values | jsonb | No | '{}' | Object only; secret-key prohibition in service/check | — | Allowlisted changed fields before |
| new_values | jsonb | No | '{}' | Object only; secret-key prohibition in service/check | — | Allowlisted changed fields after |
| metadata | jsonb | No | '{}' | Object only; safe allowlist | — | Reason/correlation-safe metadata |
| request_id | uuid | Yes | NULL | — | Index | Correlation ID |
| ip_address | inet | Yes | NULL | — | — | Request IP where available |
| user_agent | text | Yes | NULL | Length cap in service | — | Request user agent where available |
| created_at | timestamptz | No | now() UTC | Immutable after insert | Index (organization_id,created_at) | Event time |

### 4.8 `idempotency_keys` — Actor/tenant scoped

Retry protection for task creation, invitation acceptance, ownership transfer.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Record identity |
| actor_user_id | uuid | No | — | FK → users.id, delete RESTRICT | Unique scope below | Actor |
| organization_id | uuid | Yes | NULL | FK → organizations.id, delete RESTRICT | Unique scope below | Tenant scope where applicable |
| endpoint_key | varchar(120) | No | — | Controlled endpoint identifier | Unique scope below | Operation scope |
| idempotency_key_hash | char(64) | No | — | Unique with actor/endpoint/organization scope | Unique composite | Hash of client key |
| request_hash | char(64) | No | — | — | — | Canonical request body hash |
| response_status | smallint | Yes | NULL | Check HTTP status range | — | Stored outcome status |
| resource_type | varchar(40) | Yes | NULL | — | — | Created/affected resource type |
| resource_id | uuid | Yes | NULL | Logical reference | Index | Created/affected resource |
| expires_at | timestamptz | No | created_at + 24 hours minimum | Check > created_at | Index | Retention expiry |
| created_at | timestamptz | No | now() UTC | — | Index | First request time |

### 4.9 `reminder_deliveries` — Tenant-owned

Deadline reminder idempotency and delivery outcome.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Reminder record identity |
| organization_id | uuid | No | — | FK → organizations.id, delete RESTRICT | Index (organization_id,status,scheduled_for) | Tenant owner |
| task_id | uuid | No | — | Composite FK (organization_id, task_id) → tasks | Index | Task in same tenant |
| assignee_membership_id | uuid | No | — | Composite FK (organization_id, assignee_membership_id) → memberships | Index | Recipient membership |
| reminder_type | varchar(24) | No | — | Check due_24h/due_now | Unique reminder key below | Reminder window |
| due_at_snapshot | timestamptz | No | — | — | Unique reminder key below | Due value this reminder belongs to |
| scheduled_for | timestamptz | No | — | — | Index (status,scheduled_for) | Planned send time |
| status | varchar(16) | No | 'pending' | Check pending/sent/skipped/failed | Index | Delivery state |
| sent_at | timestamptz | Yes | NULL | Check consistent with status | — | Successful send time |
| attempt_count | smallint | No | 0 | Check ≥ 0 | — | Delivery attempts |
| last_error_code | varchar(80) | Yes | NULL | No provider secret/payload | — | Safe failure category |
| created_at | timestamptz | No | now() UTC | — | Index | Creation time |
| updated_at | timestamptz | No | now() UTC | — | — | Last attempt/state change |

### 4.10 `email_deliveries` — Tenant-owned or global

Operational email delivery metadata. No message body or raw action token.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | uuid | No | generated UUID | PK | PK | Delivery record identity |
| organization_id | uuid | Yes | NULL | FK → organizations.id, delete RESTRICT | Index (organization_id,created_at) | Tenant where applicable |
| recipient_user_id | uuid | Yes | NULL | FK → users.id, delete RESTRICT | Index | Recipient account where known |
| recipient_email_hash | char(64) | No | — | — | Index | Hashed recipient for operations without extra exposure |
| email_type | varchar(40) | No | — | Controlled vocabulary | Index (email_type,status,created_at) | Activation/reset/invitation/assignment/reminder |
| resource_type | varchar(40) | Yes | NULL | — | Index with resource_id | Related resource type |
| resource_id | uuid | Yes | NULL | Logical reference | Index | Related resource |
| status | varchar(16) | No | 'queued' | Check queued/sent/failed/skipped | Index | Delivery state |
| attempt_count | smallint | No | 0 | Check ≥ 0 | — | Attempts |
| provider_message_id | varchar(255) | Yes | NULL | — | Index | Provider correlation ID |
| last_error_code | varchar(80) | Yes | NULL | Safe category only | — | Failure category |
| queued_at | timestamptz | No | now() UTC | — | Index | Queue time |
| sent_at | timestamptz | Yes | NULL | Check consistent with status | — | Send time |
| created_at | timestamptz | No | now() UTC | — | Index | Creation time |
| updated_at | timestamptz | No | now() UTC | — | — | Last state change |

### 4.11 `token_blacklist_outstandingtoken` — Global, package-managed

Simple JWT outstanding refresh-token records. Exact physical names/fields follow the pinned package version.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | bigint or uuid per package | No | package-generated | PK | PK | Package record identity |
| user_id | uuid | No | — | FK → users.id | Index | Token owner |
| jti | varchar(255) | No | — | Unique | Unique index | Refresh token identifier |
| token | text | No | — | Package-managed; treat as sensitive | — | Package token record; never expose via API/logs/audit |
| created_at | timestamptz | Yes | package default | — | Index | Issued/recorded time |
| expires_at | timestamptz | Yes | package value | — | Index | Refresh expiry |

### 4.12 `token_blacklist_blacklistedtoken` — Global, package-managed

Simple JWT blacklisted refresh-token records.

| Field | PostgreSQL type | Null | Default | Key / constraint | Index | Description |
|---|---|---|---|---|---|---|
| id | bigint or uuid per package | No | package-generated | PK | PK | Package record identity |
| token_id | package FK type | No | — | FK → outstanding token, unique | Unique index | Blacklisted outstanding token |
| blacklisted_at | timestamptz | No | now() UTC | — | Index | Revocation time |

---

## 5. Constraints catalogue

| ID | Constraint | Enforcement | Requirements |
|---|---|---|---|
| C-01 | Unique normalized user email | Unique index on lower(email) | AUTH-001, DB-003 |
| C-02 | One membership per organization/user | Unique (organization_id,user_id) | MEMBER-002, INV-014 |
| C-03 | One active owner per organization | Partial unique index where role=owner and status=active | ORG-005, ORG-006, RBAC-001 |
| C-04 | Membership composite target | Unique (organization_id,id) on memberships | TASK-015, TASK-023, DB-002 |
| C-05 | Task creator in tenant | Composite FK (organization_id,creator_membership_id) | TASK-023 |
| C-06 | Task assignee in tenant | Composite FK (organization_id,assignee_membership_id) | TASK-006, TASK-015 |
| C-07 | Task completer/deleter in tenant | Composite FKs for completed_by/deleted_by membership | TASK-005, TASK-020 |
| C-08 | Invitation inviter/acceptor membership in tenant | Composite FKs on invitations | INV-001, INV-004 |
| C-09 | One pending invitation per organization/email | Partial unique index where status=pending | INV-010, INV-011 |
| C-10 | Invitation intended role admin/member only | Check constraint | INV-001, RBAC-001 |
| C-11 | Valid role/status/priority vocabularies | Check constraints | RBAC-001, TASK-009, TASK-011 |
| C-12 | Task completion consistency | Done requires completed_at/by; non-done clears them, enforced service + check where expressible | TASK-020, TASK-021 |
| C-13 | Task version positive and increments | Check version ≥1; service increments in transaction | TASK-022 |
| C-14 | Soft-delete consistency | Deleted status/timestamps/by fields consistent | ORG-009, TASK-005 |
| C-15 | Token single-use/expiry consistency | Status/consumed/expires checks + locking | AUTH-003, AUTH-008, INV-008, INV-009 |
| C-16 | Reminder uniqueness | Unique (task_id,assignee_membership_id,reminder_type,due_at_snapshot) | NOTIF-005, NOTIF-006 |
| C-17 | Idempotency scope uniqueness | Unique actor+endpoint+organization scope+key hash, handling null organization explicitly | API-006, TASK-024, INV-014 |
| C-18 | Audit JSON object and secret prohibition | jsonb object checks + service allowlist + tests | AUDIT-003, AUDIT-005 |
| C-19 | Audit immutability | No app update/delete grants; no mutation service/API; trigger only if detailed design proves need | AUDIT-010, DB-008 |
| C-20 | Tenant row organization presence | organization_id NOT NULL on tenant-owned tables | DB-001, SEC-001 |

Null-organization idempotency uniqueness requires special care because PostgreSQL unique indexes treat nulls distinctly by default. Detailed implementation must use an explicit scope key, nulls-not-distinct unique index where supported, or equivalent design proven by tests.

---

## 6. Foreign-key deletion behaviour

| Relationship | On delete | Reason |
|---|---|---|
| memberships.organization_id → organizations | RESTRICT | Tenant history must not cascade away |
| memberships.user_id → users | RESTRICT | Membership/audit history preserved |
| invitations.organization_id → organizations | RESTRICT | Invitation history preserved |
| tasks.organization_id → organizations | RESTRICT | Soft deletion/purge is controlled |
| tasks creator/assignee/completer/deleter membership | RESTRICT | Historical references preserved; open-task handling is service logic |
| audit_logs.organization_id/actor/membership | RESTRICT | Audit integrity |
| account_action_tokens.user_id → users | RESTRICT | Security history until retention cleanup |
| reminder/email delivery tenant/task/membership refs | RESTRICT | Operational history and idempotency |
| idempotency actor/organization | RESTRICT until expiry cleanup | Retry safety |
| blacklisted token → outstanding token | Package behaviour, reviewed at pin time | Refresh revocation integrity |

Normal application operations do not hard-delete users, organizations, memberships, tasks, invitations, or audit rows. Cleanup jobs may delete expired token/idempotency/delivery records only under retention rules.

---

## 7. Index design and query patterns

| Query pattern | Required index direction |
|---|---|
| Login by normalized email | Unique lower(email) on users |
| Own organizations | memberships (user_id,status,organization_id) |
| Organization members list/filter | memberships (organization_id,status,role,created_at) |
| Pending invitation duplicate check | Partial unique invitations (organization_id,lower(email)) where pending |
| Invitation expiry scan | invitations (status,expires_at) |
| Task list default | tasks (organization_id,deleted_at,created_at DESC) or partial active-task equivalent |
| Task status/due filters | tasks (organization_id,status,due_at) where deleted_at IS NULL |
| Task assignee/creator filters | tasks (organization_id,assignee_membership_id,status); creator equivalent |
| Task priority filter | tasks (organization_id,priority,status) |
| Overdue scan | tasks (due_at,status) partial where due_at not null and deleted_at null, plus tenant index for API |
| Audit organization timeline | audit_logs (organization_id,created_at DESC) |
| Audit actor/action/resource filters | audit_logs (organization_id,actor_user_id,created_at); action/resource equivalents |
| Own activity | audit_logs (actor_user_id,created_at DESC) |
| Reminder due scan | reminder_deliveries (status,scheduled_for); tasks due scan above |
| Email operations | email_deliveries (status,queued_at), (organization_id,created_at) |
| Idempotency lookup | Unique scope index in C-17 |
| Token lookup | Unique token_hash indexes; expiry/status indexes |

Search: begin with tenant-scoped case-insensitive title/description search and measure. If PostgreSQL full-text/trigram indexes are introduced, they must include or be used with organization scoping and be proven by query-plan/performance tests. Sorting is allowlisted to indexed or bounded fields.

N+1 prevention: member list loads user display fields in one query pattern; task list loads creator/assignee membership + user display fields; invitation list loads inviter; audit list loads actor display fields. Query-count tests enforce budgets independent of page size within the 100 cap.

---

## 8. Tenant isolation and PostgreSQL Row-Level Security (RLS) design

### 8.1 Tenant ownership

| Table | organization_id rule |
|---|---|
| `users` | Global security/account table; no tenant business data |
| `account_action_tokens` | Global security/account table; no tenant business data |
| `organizations` | Row id is tenant identity; membership/platform policy |
| `memberships` | NOT NULL; RLS tenant policy |
| `invitations` | NOT NULL; RLS tenant policy |
| `tasks` | NOT NULL; RLS tenant policy |
| `audit_logs` | NOT NULL; RLS tenant policy |
| `idempotency_keys` | Nullable only global auth/platform operation; tenant rows scoped |
| `reminder_deliveries` | NOT NULL; RLS tenant policy |
| `email_deliveries` | NOT NULL; RLS tenant policy |
| `token_blacklist_outstandingtoken` | Global security/account table; no tenant business data |
| `token_blacklist_blacklistedtoken` | Global security/account table; no tenant business data |

### 8.2 RLS policy matrix

| Actor/path | Tenant tables | Organizations | Audit logs | Global auth tables |
|---|---|---|---|---|
| App role with tenant context A | Select/insert/update/delete only rows organization_id=A, subject to grants and service rules | Read/update organization A only through service paths | Insert/read organization A only; no update/delete | Only rows needed for authenticated account/token flows |
| App role without tenant context | No tenant rows visible/modifiable | No tenant organization access except approved global own-membership path design | No organization audit access | Auth flows only |
| Celery worker with job tenant context | Only job organization rows needed for revalidation/delivery | Read job organization state | Insert system/platform event only where specified; no update/delete | Email/token delivery records as needed |
| Platform metadata path | Aggregates/metadata only; no task/audit content | Metadata/state operations with audit | Platform events only; no tenant audit detail | User account state operations |
| Migration role | Schema owner for migrations only | Schema owner | Schema owner | Schema owner; credentials unavailable to runtime |

RLS implementation rules:

- Enable RLS on tenant-owned tables before production; force RLS where table-owner access could otherwise bypass policy, after migration-role testing.
- Application role has no BYPASSRLS, is not table owner, and has no audit update/delete grant.
- Tenant context is transaction-local and set from validated membership/job organization, never directly from unvalidated client input alone.
- Connection pooling mode is tested with transaction-local context; session-level tenant state is prohibited.
- Platform aggregates use reviewed metadata queries/views/policies; no superuser runtime connection.
- Tests prove unfiltered query under tenant A cannot read/modify tenant B, and missing context fails closed.

---

## 9. Transactions, locking, and concurrency

| Operation | Transaction/locking design | Invariant protected |
|---|---|---|
| Register/activate/reset | Lock token/user rows as needed; consume token and update account atomically | Single-use token, verified state |
| Create organization | Insert organization + owner membership + audit atomically | No ownerless organization |
| Transfer ownership | Lock organization + current owner + target membership; swap roles; audit | Exactly one owner |
| Accept invitation | Lock invitation; validate email/expiry; create/reactivate membership; terminal invitation; audit | One membership, single-use token |
| Remove/leave member | Lock membership + open assigned tasks; unassign/reassign; status; audit | No open task assigned to inactive membership |
| Task create | Idempotency record + task + audit atomically; email after commit | No duplicate retry task |
| Task update/status/assign/delete | Lock task or version-check update; validate assignee/state; increment version; audit | No lost update/cross-tenant assignee |
| Audit creation | Same transaction as business mutation | Complete, non-false audit |
| Reminder creation/send | Unique reminder key; claim/status transition; send; record outcome | No duplicate reminder |
| Platform state change | Lock user/organization; reason required; platform audit | Audited platform action |

Deadlock avoidance: lock rows in a consistent order, organization before memberships before tasks where multiple locks are needed; keep transactions short; never send email or call external services inside a DB transaction.

---

## 10. Audit-log database design

- Audit rows are append-only for the application role: insert and scoped select only.
- `old_values`/`new_values` are JSON objects containing changed allowlisted fields only. Secret keys and raw tokens are prohibited by service allowlist, tests, and database checks where expressible.
- `resource_id` is logical, not cascading, so soft deletion/purge does not erase history. Resource type vocabulary is controlled.
- Organization audit queries always filter organization first. Own-activity queries filter actor. Platform queries filter platform actor/action and allowlisted fields.
- Retention minimum is 24 months online or archive-retrievable. Archival must preserve organization/actor/action/resource/time search needed by approved requirements or explicitly change them.
- Partitioning by time is not required at initial scale. Revisit when audit row count/query plans prove need; any partitioning migration must preserve RLS, indexes, and retention.
- Business audit events are distinct from technical logs: audit is durable accountability; logs are operational diagnostics with shorter retention and redaction.

---

## 11. Normalization, integrity, and data quality

- Core entities are normalized to third normal form for v1: user, organization, membership, invitation, task, audit, delivery, idempotency facts are stored once.
- Denormalization is limited to operational snapshots: reminder due_at snapshot, email recipient hash/provider ID, audit old/new values. Each has a stated reason.
- Derived values are not stored as authoritative state: overdue, member/task counts, organization owner display, and task completion state beyond completed metadata.
- Email, timezone, role/status/priority vocabularies, title/description lengths, and timestamp consistency are validated in services and constrained in DB where practical.
- JSONB is not a substitute for relational tenant/task/membership fields.

---

## 12. Retention, purge, backup, and recovery

| Data | Retention/purge rule |
|---|---|
| Organizations/tasks soft-deleted | Hard purge no earlier than 90 days, controlled platform process, legal-hold/audit check |
| Audit logs | Minimum 24 months online/archive-retrievable; purge only controlled process |
| Memberships/invitations | Preserve history while organization/audit retention requires; purge with organization only under approved process |
| Account action tokens | Delete/anonymize after expiry/consumption plus short security retention defined in operations guide |
| Refresh blacklist records | Retain until token expiry plus cleanup window; package cleanup process |
| Idempotency keys | Minimum 24 hours; cleanup after expiry |
| Reminder/email deliveries | Operational retention defined in deployment guide; no body/raw token retention |
| Backups | Protected, access-controlled, restore-tested; RPO/RTO targets from SRS |

Personal-data erasure is a controlled anonymization process preserving audit/referential integrity, subject to OI-04 legal confirmation. It is not a cascade delete.

---

## 13. Migration and evolution rules

- Migrations run with migration role as a controlled release step; runtime uses app role.
- Every migration is tested from an empty database and against representative existing data where it alters populated tables.
- Adding tenant tables requires organization_id, indexes, RLS policy, grants, RTM mapping, and tenant tests in the same change.
- Adding enum values requires SRS/RTM/API/test updates; removing/renaming values requires a compatibility plan.
- Backfills are batched, idempotent, observable, and separated from schema changes where risk requires it.
- Irreversible migrations require explicit warning, backup confirmation, and rollback/forward-fix plan.
- Package-managed blacklist tables follow pinned Simple JWT migrations; custom changes require compatibility review.

---

## 14. Test data and database verification design

Minimum fixtures: two organizations; Alice owner, Bob admin, Sarah member in organization A; Mallory owner/admin in B; user with admin role in A and member role in B; removed/left members; deactivated user/organization; pending/accepted/expired/cancelled invitations; tasks in every status/priority, assigned/unassigned, overdue, soft-deleted; audit events for critical actions.

Database tests must prove constraints C-01 to C-20, composite FK rejection, RLS fail-closed behaviour, transaction rollback, concurrent ownership/invitation/task-version behaviour, query budgets, migration from empty DB, and restore drill before production claims.

---

## 15. Risks and open items

| Risk/open item | Database response |
|---|---|
| OI-04 legal retention/erasure | Defaults in §12; confirm before production/customer contracts |
| Audit JSONB accidentally contains secrets | Allowlist, secret-key checks, sampled audit tests, log redaction |
| RLS + pooling context leak | Transaction-local context, pooler-mode tests, fail-closed missing context |
| Idempotency null-organization uniqueness | Explicit scope-key/nulls-not-distinct design proven by tests |
| Search performance at scale | Tenant-scoped indexes first; full-text/trigram only with query-plan evidence |
| Audit growth | Indexes, retention/archive, measured partitioning decision |
| Package blacklist schema changes | Pin version, review migrations, compatibility tests |

---

## 16. Requirements traceability to database design

Every RTM requirement maps to database tables/design areas below. Status remains `DESIGNED` for all requirements.

| Requirement ID | Priority | Database tables / design area |
|---|---|---|
| AUTH-001 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-002 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-003 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-004 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-005 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-006 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-007 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-008 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-009 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-010 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-011 | P1 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-012 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-013 | P1 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-014 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-015 | P0 | users; account_action_tokens; token blacklist tables; audit_logs |
| AUTH-016 | P1 | users; account_action_tokens; token blacklist tables; audit_logs |
| ORG-001 | P0 | organizations; memberships; audit_logs |
| ORG-002 | P0 | organizations; memberships; audit_logs |
| ORG-003 | P0 | organizations; memberships; audit_logs |
| ORG-004 | P1 | organizations; memberships; audit_logs |
| ORG-005 | P0 | organizations; memberships; audit_logs |
| ORG-006 | P0 | organizations; memberships; audit_logs |
| ORG-007 | P0 | organizations; memberships; audit_logs |
| ORG-008 | P1 | organizations; memberships; audit_logs |
| ORG-009 | P0 | organizations; memberships; audit_logs |
| ORG-010 | P1 | organizations; memberships; audit_logs |
| ORG-011 | P1 | organizations; memberships; audit_logs |
| ORG-012 | P0 | organizations; memberships; audit_logs |
| MEMBER-001 | P0 | memberships; tasks; audit_logs |
| MEMBER-002 | P0 | memberships; tasks; audit_logs |
| MEMBER-003 | P0 | memberships; tasks; audit_logs |
| MEMBER-004 | P0 | memberships; tasks; audit_logs |
| MEMBER-005 | P0 | memberships; tasks; audit_logs |
| MEMBER-006 | P0 | memberships; tasks; audit_logs |
| MEMBER-007 | P0 | memberships; tasks; audit_logs |
| MEMBER-008 | P0 | memberships; tasks; audit_logs |
| MEMBER-009 | P1 | memberships; tasks; audit_logs |
| MEMBER-010 | P0 | memberships; tasks; audit_logs |
| MEMBER-011 | P1 | memberships; tasks; audit_logs |
| MEMBER-012 | P1 | memberships; tasks; audit_logs |
| INV-001 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-002 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-003 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-004 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-005 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-006 | P1 | invitations; memberships; email_deliveries; audit_logs |
| INV-007 | P1 | invitations; memberships; email_deliveries; audit_logs |
| INV-008 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-009 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-010 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-011 | P1 | invitations; memberships; email_deliveries; audit_logs |
| INV-012 | P0 | invitations; memberships; email_deliveries; audit_logs |
| INV-013 | P1 | invitations; memberships; email_deliveries; audit_logs |
| INV-014 | P0 | invitations; memberships; email_deliveries; audit_logs |
| RBAC-001 | P0 | memberships; users.is_platform_admin; RLS policies |
| RBAC-002 | P0 | memberships; users.is_platform_admin; RLS policies |
| RBAC-003 | P0 | memberships; users.is_platform_admin; RLS policies |
| RBAC-004 | P0 | memberships; users.is_platform_admin; RLS policies |
| RBAC-005 | P0 | memberships; users.is_platform_admin; RLS policies |
| RBAC-006 | P1 | memberships; users.is_platform_admin; RLS policies |
| TASK-001 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-002 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-003 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-004 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-005 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-006 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-007 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-008 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-009 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-010 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-011 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-012 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-013 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-014 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-015 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-016 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-017 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-018 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-019 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-020 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-021 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-022 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-023 | P0 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| TASK-024 | P1 | tasks; memberships; idempotency_keys; reminder_deliveries; audit_logs |
| AUDIT-001 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-002 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-003 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-004 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-005 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-006 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-007 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-008 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-009 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-010 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-011 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-012 | P1 | audit_logs; organizations; users; memberships |
| AUDIT-013 | P0 | audit_logs; organizations; users; memberships |
| AUDIT-014 | P1 | audit_logs; organizations; users; memberships |
| NOTIF-001 | P0 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-002 | P0 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-003 | P1 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-004 | P1 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-005 | P1 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-006 | P0 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-007 | P0 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-008 | P1 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-009 | P2 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| NOTIF-010 | P1 | email_deliveries; reminder_deliveries; tasks; invitations; account_action_tokens |
| PLATFORM-001 | P0 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-002 | P0 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-003 | P1 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-004 | P1 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-005 | P0 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-006 | P1 | organizations; users; audit_logs; aggregate selectors |
| PLATFORM-007 | P0 | organizations; users; audit_logs; aggregate selectors |
| SEC-001 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-002 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-003 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-004 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-005 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-006 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-007 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-008 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-009 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-010 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-011 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-012 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-013 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-014 | P0 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-015 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| SEC-016 | P1 | All tables; constraints; RLS policies; DB roles/grants |
| NFR-001 | P1 | Indexes; query patterns; backup/retention design |
| NFR-002 | P1 | Indexes; query patterns; backup/retention design |
| NFR-003 | P1 | Indexes; query patterns; backup/retention design |
| NFR-004 | P1 | Indexes; query patterns; backup/retention design |
| NFR-005 | P1 | Indexes; query patterns; backup/retention design |
| NFR-006 | P1 | Indexes; query patterns; backup/retention design |
| NFR-007 | P0 | Indexes; query patterns; backup/retention design |
| NFR-008 | P1 | Indexes; query patterns; backup/retention design |
| NFR-009 | P1 | Indexes; query patterns; backup/retention design |
| NFR-010 | P2 | Indexes; query patterns; backup/retention design |
| API-001 | P0 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-002 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-003 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-004 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-005 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-006 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-007 | P1 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| API-008 | P2 | UUIDs; pagination/filter/sort indexes; idempotency_keys; tasks.version |
| DB-001 | P0 | All tables, constraints, indexes, RLS, roles |
| DB-002 | P0 | All tables, constraints, indexes, RLS, roles |
| DB-003 | P0 | All tables, constraints, indexes, RLS, roles |
| DB-004 | P1 | All tables, constraints, indexes, RLS, roles |
| DB-005 | P1 | All tables, constraints, indexes, RLS, roles |
| DB-006 | P1 | All tables, constraints, indexes, RLS, roles |
| DB-007 | P1 | All tables, constraints, indexes, RLS, roles |
| DB-008 | P1 | All tables, constraints, indexes, RLS, roles |
| OPS-001 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-002 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-003 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-004 | P0 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-005 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-006 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-007 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-008 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-009 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| OPS-010 | P1 | Migrations, backups, roles, retention/purge, health of DB/Redis |
| QA-001 | P0 | Test data design, constraint/RLS/transaction tests |
| QA-002 | P0 | Test data design, constraint/RLS/transaction tests |
| QA-003 | P0 | Test data design, constraint/RLS/transaction tests |
| QA-004 | P0 | Test data design, constraint/RLS/transaction tests |
| QA-005 | P1 | Test data design, constraint/RLS/transaction tests |
| QA-006 | P1 | Test data design, constraint/RLS/transaction tests |
| QA-007 | P0 | Test data design, constraint/RLS/transaction tests |
| QA-008 | P1 | Test data design, constraint/RLS/transaction tests |

---

## 17. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Tables designed: **12**, including package-managed refresh-token blacklist tables.
- ERD, entity list, data dictionary, constraints catalogue, FK deletion behaviour, indexes/query patterns, tenant ownership, RLS matrix, transactions/locking, audit design, normalization, retention, migrations, and test-data design are included.
- Every tenant-owned table has organization_id rule; task creator/assignee/completer/deleter use composite tenant FK design.
- All 175 RTM IDs appear in §16 traceability.
- No executable DDL, Django models, migrations, serializers, views, or endpoint implementations are included.
- No requirement is marked implemented, tested, or verified.

---

## 18. Approval gate

This Database Design Document was approved by the user on 26 December 2026. Step 5, REST API Specification, was authorized on that approval.
