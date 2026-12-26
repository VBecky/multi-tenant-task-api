# Multi-Tenant Task Management & Audit Log API
## REST API Specification

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS, System Architecture Document, and Database Design Document approved by the user  
**Base path:** `/api/v1/` for business endpoints  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** API contract design only. No endpoint is implemented, tested, or verified by this document.

> This specification defines endpoint contracts. It does not contain views, serializers, URL configuration, or endpoint implementation code.

---

## 1. Purpose and scope

This document defines every v1 REST endpoint, its authentication, authorization, tenant context, headers, parameters, request body, validation, success response, error responses, status codes, audit event, and requirement traceability. No endpoint may be implemented unless it appears here or is added through SRS/RTM/API revision.

Endpoint count in this specification: **51** operations, including health/readiness and OpenAPI/docs operations.

Explicitly absent in v1: direct add-member endpoint, in-app notification inbox endpoints, audit update/delete endpoints, break-glass tenant-data endpoints, email-change endpoint, task restore endpoint, file/comment/project/billing/webhook endpoints.

---

## 2. Roles and permission matrix

| Action | Owner | Admin | Member | Platform admin |
|---|---:|---:|---:|---:|
| View organization/members/tasks | Yes | Yes | Yes | Metadata only |
| Update organization; invite/list/cancel/resend invitations | Yes | Yes | No | No |
| Change/remove member/admin | Yes | Yes, except owner/self-role | No | No |
| Transfer ownership; deactivate/delete organization | Yes | No | No | Platform deactivate/reactivate with reason only |
| Create task | Yes | Yes | Yes | No |
| Edit/assign/delete any task | Yes | Yes | No | No |
| Edit/assign/delete created/assigned task | Yes | Yes | Yes, per rules | No |
| Full organization audit | Yes | Yes | No | No |
| Own activity | Yes | Yes | Yes | Own platform actions |
| Platform metadata/user/org state | No | No | No | Yes, audited |

---

## 3. Common API conventions

### 3.1 Headers

| Header | Required when | Rule |
|---|---|---|
| Authorization: Bearer <access_token> | Protected endpoints | Access token max 15 minutes; account/membership state still checked in DB |
| Content-Type: application/json | Requests with JSON body | Invalid content type/body returns 400 |
| Accept: application/json | API clients | Schema endpoint may return OpenAPI JSON/YAML by content negotiation |
| Idempotency-Key | Task creation, invitation acceptance, ownership transfer | Client-generated unique key; scoped actor+endpoint+organization; retained ≥24h; different body with same key returns 409 |
| X-Request-ID | Optional client correlation | Server generates if absent; returned in error envelope and logs; client value length/charset validated |

### 3.2 Formats

- JSON field names: `snake_case`. IDs: UUID strings. Timestamps: ISO 8601 UTC with `Z`. Dates without time are not used for due dates; `due_at` is a timezone-aware instant.
- Unknown request fields are rejected with `400` unless an endpoint explicitly documents ignoring a field. Privilege fields such as `role` outside role-change/invitation contexts, `is_platform_admin`, `organization_id` in body, owner IDs, and audit fields must never take effect.
- Empty PATCH bodies return `400`. Null is meaningful only where specified, notably `assignee_membership_id: null` to unassign and optional fields documented nullable.

### 3.3 Authorization and tenant order

1. Authenticate token/account state → `401`.
2. Resolve URL organization and active membership → generic `404` for non-member/nonexistent/deleted organization.
3. Check organization state → documented `404`/`409`.
4. Check role → `403`.
5. Fetch object scoped by organization → generic `404` for cross-tenant/absent object.
6. Check object-level permission → `403`.
7. Validate body/business transition/version/idempotency → `400`/`409`/`422`.

### 3.4 Pagination, filtering, searching, sorting

- Page-number pagination: `page` default 1, `page_size` default 20, maximum 100. `page_size > 100` is capped to 100 or rejected consistently; implementation must choose cap-to-100 as the v1 contract.
- List response envelope: `count`, `next`, `previous`, `results`.
- Filters/search/sort parameters are allowlisted per endpoint. Invalid enum/UUID/date/order values return `400`. Arbitrary ordering fields are rejected.
- Ordering syntax: field name ascending, `-field` descending, only allowlisted fields. Default ordering is documented per list endpoint in implementation/OpenAPI and must be stable with ID tie-breaker.

### 3.5 Error envelope and status codes

```json
{
  "error": {
    "code": "not_found",
    "message": "Resource not found.",
    "fields": {},
    "request_id": "00000000-0000-4000-8000-000000000000"
  }
}
```

| Status | Meaning | Typical codes |
|---:|---|---|
| 200 | Success with body | — |
| 201 | Resource created | — |
| 202 | Accepted async/email flow | — |
| 204 | Success without body | — |
| 400 | Validation / malformed request | validation_error, invalid_token |
| 401 | Unauthenticated/invalid token | authentication_required, invalid_token |
| 403 | Authenticated but permission/object rule denies | permission_denied, email_not_verified, account_deactivated |
| 404 | Not found, non-member, or cross-tenant object | not_found |
| 409 | State, concurrency, duplicate, idempotency conflict | conflict, stale_version, invalid_transition, idempotency_conflict |
| 422 | Semantic business-rule failure only where endpoint distinguishes it from validation | business_rule_violation |
| 429 | Rate limited | rate_limited with Retry-After where practical |
| 503 | Health/readiness dependency unavailable | service_unavailable |

Error messages must not reveal stack traces, SQL, secrets, password/token validity beyond documented auth behaviour, or whether another tenant's resource exists.

### 3.6 Rate limits

Login 5 failed attempts/5 minutes/IP+email; registration 5/hour/IP; activation resend 3/hour/account+IP; password-reset request 3/hour/email+IP; token acceptance 10/hour/IP. Invitation resend and other abuse-sensitive writes may be throttled by documented policy. Exceeding limits returns `429`.

### 3.7 Versioning and deprecation

Business endpoints are under `/api/v1/`. Breaking changes require a new major URL version or a formally approved compatibility plan. Additive optional fields and new endpoints may be added to v1 only with RTM/API/test updates. Deprecation notice period and support window are recorded before external clients depend on the API.

---

## 4. Resource representations and field validation

| Resource | Response fields | Exposure rule |
|---|---|---|
| User profile | id, email, display_name, display_timezone, is_email_verified, is_active, created_at, updated_at | Never password_hash, platform internals beyond caller-safe fields, token data |
| Organization | id, name, timezone, status, created_at, updated_at, caller_role where member context exists | No member/task/audit content embedded by default |
| Membership | id, organization_id, user_id, display_name, email, role, status, joined_at, created_at, updated_at | No password/token/platform data |
| Invitation | id, organization_id, email, intended_role, status, expires_at, invited_by_membership_id, created_at, updated_at | Never token or token_hash |
| Task | id, organization_id, creator_membership_id, assignee_membership_id, title, description, status, priority, due_at, is_overdue, completed_at, completed_by_membership_id, version, created_at, updated_at | Soft-deleted tasks not returned by normal endpoints; deleted fields not exposed unless admin/audit context requires |
| Audit event | id, organization_id, actor_user_id, actor_membership_id, actor_type, action, resource_type, resource_id, old_values, new_values, metadata, request_id, created_at | IP/user-agent exposed only to owner/admin/platform where policy allows; secrets never present |
| Platform organization | id, name, timezone, status, member_count, task_count, created_at, updated_at | No task titles/descriptions, audit details, invitations, member emails |
| Platform user | id, email, display_name, is_email_verified, is_active, is_platform_admin, organization_count, created_at, updated_at | No password/token data |

### 4.1 Task state machine and same-status rule

Allowed transitions are those in the SRS: todo→in_progress/cancelled; in_progress→todo/in_review/completed/cancelled; in_review→in_progress/completed/cancelled; completed→in_progress; cancelled→todo. Same-status submission with current version is a **no-op success**: `200`, task unchanged, version not incremented, no audit event. This resolves OI-07.

### 4.2 Idempotency and concurrency

- `Idempotency-Key` is required for task creation, invitation acceptance, and ownership transfer. Replay with same key/body returns the original outcome/resource without duplicate side effects. Same key/different body returns `409 idempotency_conflict`.
- Task mutation requires current `version`. Stale version returns `409 stale_version`, changes nothing, writes no false audit event.

### 4.3 Audit action mapping

Mutating endpoints name their audit action in §6. Read endpoints normally create no business audit event. Failed authorization creates no false business audit event; security logging records actor, target organization ID, endpoint, outcome, and correlation ID without tenant payload.

### 4.4 OpenAPI/docs access

Schema and Swagger UI require authentication by default in production. Development may allow public docs by explicit configuration. Docs never expose tenant data. This resolves OI-08.

### 4.5 Notifications

There are no notification inbox endpoints. Email side effects are named in auth, invitation, and task endpoint entries and occur only after commit.

---

## 5. Endpoint inventory

| # | Group | Operation | Method | URL | Permission |
|---:|---|---|---|---|---|
| 1 | Authentication | Register user | POST | `/api/v1/auth/register/` | Anonymous |
| 2 | Authentication | Activate account | POST | `/api/v1/auth/activate/` | Token holder |
| 3 | Authentication | Resend activation | POST | `/api/v1/auth/activate/resend/` | Account email holder flow |
| 4 | Authentication | Login | POST | `/api/v1/auth/login/` | Verified active user |
| 5 | Authentication | Refresh token | POST | `/api/v1/auth/token/refresh/` | Token owner |
| 6 | Authentication | Logout | POST | `/api/v1/auth/logout/` | Authenticated user |
| 7 | Authentication | Request password reset | POST | `/api/v1/auth/password-reset/` | Anonymous |
| 8 | Authentication | Confirm password reset | POST | `/api/v1/auth/password-reset/confirm/` | Token holder |
| 9 | Authentication | Change password | POST | `/api/v1/auth/password-change/` | Authenticated user |
| 10 | Users | Get own profile | GET | `/api/v1/users/me/` | Self |
| 11 | Users | Update own profile | PATCH | `/api/v1/users/me/` | Self |
| 12 | Users | Deactivate own account | POST | `/api/v1/users/me/deactivate/` | Self |
| 13 | Users | List own organizations | GET | `/api/v1/users/me/organizations/` | Self |
| 14 | Users | List own activity | GET | `/api/v1/users/me/activity/` | Self |
| 15 | Organizations | Create organization | POST | `/api/v1/organizations/` | Verified active user |
| 16 | Organizations | List own organizations | GET | `/api/v1/organizations/` | Authenticated member |
| 17 | Organizations | Get organization | GET | `/api/v1/organizations/{organization_id}/` | Owner/admin/member |
| 18 | Organizations | Update organization | PATCH | `/api/v1/organizations/{organization_id}/` | Owner/admin |
| 19 | Organizations | Deactivate organization | POST | `/api/v1/organizations/{organization_id}/deactivate/` | Owner only |
| 20 | Organizations | Reactivate organization | POST | `/api/v1/organizations/{organization_id}/reactivate/` | Owner only |
| 21 | Organizations | Soft-delete organization | DELETE | `/api/v1/organizations/{organization_id}/` | Owner only |
| 22 | Organizations | Transfer ownership | POST | `/api/v1/organizations/{organization_id}/transfer-ownership/` | Owner only |
| 23 | Organizations | Leave organization | POST | `/api/v1/organizations/{organization_id}/leave/` | Admin/member; owner only after transfer |
| 24 | Memberships | List members | GET | `/api/v1/organizations/{organization_id}/members/` | Owner/admin/member |
| 25 | Memberships | Change member role | PATCH | `/api/v1/organizations/{organization_id}/members/{membership_id}/` | Owner/admin with restrictions |
| 26 | Memberships | Remove member | DELETE | `/api/v1/organizations/{organization_id}/members/{membership_id}/` | Owner/admin with restrictions |
| 27 | Invitations | Create invitation | POST | `/api/v1/organizations/{organization_id}/invitations/` | Owner/admin |
| 28 | Invitations | List invitations | GET | `/api/v1/organizations/{organization_id}/invitations/` | Owner/admin |
| 29 | Invitations | Cancel invitation | POST | `/api/v1/organizations/{organization_id}/invitations/{invitation_id}/cancel/` | Owner/admin |
| 30 | Invitations | Resend invitation | POST | `/api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend/` | Owner/admin |
| 31 | Invitations | Accept invitation | POST | `/api/v1/invitations/accept/` | Verified active invitee with matching email |
| 32 | Invitations | Reject invitation | POST | `/api/v1/invitations/reject/` | Invitee |
| 33 | Tasks | Create task | POST | `/api/v1/organizations/{organization_id}/tasks/` | Owner/admin/member |
| 34 | Tasks | List tasks | GET | `/api/v1/organizations/{organization_id}/tasks/` | Owner/admin/member |
| 35 | Tasks | Get task | GET | `/api/v1/organizations/{organization_id}/tasks/{task_id}/` | Owner/admin/member |
| 36 | Tasks | Update task / assign / reassign / unassign | PATCH | `/api/v1/organizations/{organization_id}/tasks/{task_id}/` | Owner/admin any; member created/assigned only |
| 37 | Tasks | Change task status | PATCH | `/api/v1/organizations/{organization_id}/tasks/{task_id}/status/` | Owner/admin any; member created/assigned per transition |
| 38 | Tasks | Soft-delete task | DELETE | `/api/v1/organizations/{organization_id}/tasks/{task_id}/` | Owner/admin any; member own created only |
| 39 | Audit Logs | List organization audit logs | GET | `/api/v1/organizations/{organization_id}/audit-logs/` | Owner/admin only |
| 40 | Audit Logs | Get audit event | GET | `/api/v1/organizations/{organization_id}/audit-logs/{audit_log_id}/` | Owner/admin only |
| 41 | Platform Administration | List platform organizations | GET | `/api/v1/platform/organizations/` | Platform admin |
| 42 | Platform Administration | Get platform organization metadata | GET | `/api/v1/platform/organizations/{organization_id}/` | Platform admin |
| 43 | Platform Administration | Platform deactivate organization | POST | `/api/v1/platform/organizations/{organization_id}/deactivate/` | Platform admin |
| 44 | Platform Administration | Platform reactivate organization | POST | `/api/v1/platform/organizations/{organization_id}/reactivate/` | Platform admin |
| 45 | Platform Administration | List platform users | GET | `/api/v1/platform/users/` | Platform admin |
| 46 | Platform Administration | Platform deactivate user | POST | `/api/v1/platform/users/{user_id}/deactivate/` | Platform admin |
| 47 | Platform Administration | Platform reactivate user | POST | `/api/v1/platform/users/{user_id}/reactivate/` | Platform admin |
| 48 | System | Health check | GET | `/health/` | Public/operator |
| 49 | System | Readiness check | GET | `/health/ready/` | Public/operator |
| 50 | System | OpenAPI schema | GET | `/api/v1/schema/` | Authenticated user |
| 51 | System | Swagger UI | GET | `/api/v1/docs/` | Authenticated user |

---

## 6. Endpoint specifications

### 6.1 Authentication

#### POST /api/v1/auth/register/ — Register user

- **Purpose:** Create unverified account and queue activation email.
- **Authentication:** Public.
- **Required role/permission:** Anonymous.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** email, password, display_name optional.
- **Validation rules:** Email normalized/unique; password policy; display name 1–120 if present. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 201 user summary without tokens/password.
- **Error responses:** 400 validation/duplicate; 429 rate limit. Errors use the §3.5 envelope.
- **Audit event:** auth.registered security/audit event without password.
- **Requirement IDs:** AUTH-001, AUTH-002, AUTH-003, AUTH-014.

#### POST /api/v1/auth/activate/ — Activate account

- **Purpose:** Verify email with single-use token.
- **Authentication:** Public with token.
- **Required role/permission:** Token holder.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** token.
- **Validation rules:** Token hash matches pending unexpired activation token. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 activation confirmation.
- **Error responses:** 400 invalid/expired/used token; 429. Errors use the §3.5 envelope.
- **Audit event:** auth.email_activated.
- **Requirement IDs:** AUTH-003.

#### POST /api/v1/auth/activate/resend/ — Resend activation

- **Purpose:** Issue new activation token and invalidate previous.
- **Authentication:** Public, rate-limited.
- **Required role/permission:** Account email holder flow.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** email.
- **Validation rules:** Equivalent response for known/unknown/unverified states per anti-enumeration rule. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 202 accepted.
- **Error responses:** 400 validation; 429. Errors use the §3.5 envelope.
- **Audit event:** auth.activation_resent where account exists.
- **Requirement IDs:** AUTH-003, AUTH-014.

#### POST /api/v1/auth/login/ — Login

- **Purpose:** Authenticate verified active user and issue token pair.
- **Authentication:** Public, rate-limited.
- **Required role/permission:** Verified active user.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** email, password.
- **Validation rules:** Generic failure for unknown email/wrong password; unverified/deactivated documented auth error. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 access, refresh, token_type, expires_in, user summary.
- **Error responses:** 400 validation; 401 invalid credentials; 403 unverified/deactivated; 429. Errors use the §3.5 envelope.
- **Audit event:** auth.login_succeeded / auth.login_failed security event.
- **Requirement IDs:** AUTH-004, AUTH-005, AUTH-014, AUTH-015.

#### POST /api/v1/auth/token/refresh/ — Refresh token

- **Purpose:** Rotate refresh token and issue new pair.
- **Authentication:** Valid refresh token.
- **Required role/permission:** Token owner.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** refresh.
- **Validation rules:** Refresh valid, not blacklisted/expired; account active. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 new access + refresh pair.
- **Error responses:** 401 invalid/expired/reused refresh; 403 deactivated. Errors use the §3.5 envelope.
- **Audit event:** auth.token_refreshed; reuse security event.
- **Requirement IDs:** AUTH-006, AUTH-011, SEC-011.

#### POST /api/v1/auth/logout/ — Logout

- **Purpose:** Blacklist presented refresh token.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Authenticated user.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** refresh.
- **Validation rules:** Refresh belongs to caller and is valid/blacklistable. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 204 no body.
- **Error responses:** 400 validation; 401 unauthenticated/invalid refresh. Errors use the §3.5 envelope.
- **Audit event:** auth.logout.
- **Requirement IDs:** AUTH-007.

#### POST /api/v1/auth/password-reset/ — Request password reset

- **Purpose:** Queue reset email without account enumeration.
- **Authentication:** Public, rate-limited.
- **Required role/permission:** Anonymous.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** email.
- **Validation rules:** Same accepted response known/unknown. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 202 accepted.
- **Error responses:** 400 validation; 429. Errors use the §3.5 envelope.
- **Audit event:** auth.password_reset_requested where account exists.
- **Requirement IDs:** AUTH-008, AUTH-014.

#### POST /api/v1/auth/password-reset/confirm/ — Confirm password reset

- **Purpose:** Set new password with single-use token and revoke refresh tokens.
- **Authentication:** Public with token.
- **Required role/permission:** Token holder.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** token, new_password.
- **Validation rules:** Token pending/unexpired; password policy. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 confirmation.
- **Error responses:** 400 invalid/expired/used token or weak password; 429. Errors use the §3.5 envelope.
- **Audit event:** auth.password_reset_completed.
- **Requirement IDs:** AUTH-008, AUTH-009.

#### POST /api/v1/auth/password-change/ — Change password

- **Purpose:** Change own password and revoke other refresh tokens.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Authenticated user.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** current_password, new_password.
- **Validation rules:** Current password correct; new password policy and different from current. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 confirmation, optional replacement token pair if specified by implementation contract.
- **Error responses:** 400 validation/wrong current; 401. Errors use the §3.5 envelope.
- **Audit event:** auth.password_changed.
- **Requirement IDs:** AUTH-010.

### 6.2 Users

#### GET /api/v1/users/me/ — Get own profile

- **Purpose:** Return caller profile.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Self.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** None.
- **Validation rules:** Caller active. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 user profile.
- **Error responses:** 401. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** AUTH-011.

#### PATCH /api/v1/users/me/ — Update own profile

- **Purpose:** Update display name/timezone only.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Self.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** display_name, display_timezone optional.
- **Validation rules:** At least one field; name 1–120; valid IANA timezone; email/role/platform fields rejected or ignored per allowlist and never effective. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 user profile.
- **Error responses:** 400 validation; 401. Errors use the §3.5 envelope.
- **Audit event:** user.profile_updated with changed fields.
- **Requirement IDs:** AUTH-011, SEC-005.

#### POST /api/v1/users/me/deactivate/ — Deactivate own account

- **Purpose:** Deactivate caller account.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Self.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** password, reason optional.
- **Validation rules:** Password correct; not sole owner of active organization. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 deactivated account summary.
- **Error responses:** 400 wrong password/sole-owner conflict; 401; 409 state conflict. Errors use the §3.5 envelope.
- **Audit event:** user.deactivated.
- **Requirement IDs:** AUTH-012, AUTH-015.

#### GET /api/v1/users/me/organizations/ — List own organizations

- **Purpose:** List caller active memberships.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Self.
- **Tenant context:** Caller-scoped.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page, page_size, ordering allowlist.
- **Request body:** None.
- **Validation rules:** Pagination bounds. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated organization membership summaries.
- **Error responses:** 400 invalid query; 401. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** AUTH-016, MEMBER-003, ORG-002.

#### GET /api/v1/users/me/activity/ — List own activity

- **Purpose:** List caller audit activity only.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Self.
- **Tenant context:** Actor-scoped.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page, page_size, action, resource_type, created_from, created_to, ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted filters; max page size 100. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated own audit events.
- **Error responses:** 400 invalid query; 401. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** AUDIT-014, D-18.

### 6.3 Organizations

#### POST /api/v1/organizations/ — Create organization

- **Purpose:** Create organization; caller becomes sole owner.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Verified active user.
- **Tenant context:** Creates tenant.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Authorization header.
- **Request body:** name, timezone optional.
- **Validation rules:** Name 2–120; valid IANA timezone; caller verified/active. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 201 organization with caller membership role owner.
- **Error responses:** 400 validation; 401; 403 unverified/deactivated. Errors use the §3.5 envelope.
- **Audit event:** organization.created; membership.created owner.
- **Requirement IDs:** ORG-001, ORG-005, ORG-010, ORG-011.

#### GET /api/v1/organizations/ — List own organizations

- **Purpose:** List organizations caller actively belongs to.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Authenticated member.
- **Tenant context:** Caller memberships only.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page, page_size, search, status, ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted query; tenant-scoped by membership. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated organizations.
- **Error responses:** 400 invalid query; 401. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** ORG-002, AUTH-016.

#### GET /api/v1/organizations/{organization_id}/ — Get organization

- **Purpose:** Return organization profile for member.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin/member.
- **Tenant context:** URL organization; active membership.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id path UUID.
- **Request body:** None.
- **Validation rules:** Organization active, or owner minimal view when deactivated as specified. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 organization.
- **Error responses:** 401; 404 non-member/nonexistent/deleted. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** ORG-003, ORG-012, SEC-001.

#### PATCH /api/v1/organizations/{organization_id}/ — Update organization

- **Purpose:** Update name/timezone.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** name, timezone optional.
- **Validation rules:** At least one field; name/timezone valid; member denied. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 organization.
- **Error responses:** 400; 401; 403 member; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** organization.updated old/new.
- **Requirement IDs:** ORG-004, ORG-010.

#### POST /api/v1/organizations/{organization_id}/deactivate/ — Deactivate organization

- **Purpose:** Block normal tenant access, preserve data.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** reason optional.
- **Validation rules:** Organization active; owner only. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 organization status deactivated.
- **Error responses:** 401; 403 admin/member; 404 non-member; 409 already deactivated/deleted. Errors use the §3.5 envelope.
- **Audit event:** organization.deactivated.
- **Requirement IDs:** ORG-007.

#### POST /api/v1/organizations/{organization_id}/reactivate/ — Reactivate organization

- **Purpose:** Restore member access.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** None.
- **Validation rules:** Organization deactivated; not deleted. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 organization status active.
- **Error responses:** 401; 403; 404; 409 not deactivated. Errors use the §3.5 envelope.
- **Audit event:** organization.reactivated.
- **Requirement IDs:** ORG-008.

#### DELETE /api/v1/organizations/{organization_id}/ — Soft-delete organization

- **Purpose:** Soft-delete organization after confirmation.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** confirm_name.
- **Validation rules:** Exact organization name confirmation; owner only; not already deleted. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 204 no body.
- **Error responses:** 400 confirmation mismatch; 401; 403; 404; 409 already deleted. Errors use the §3.5 envelope.
- **Audit event:** organization.deleted soft.
- **Requirement IDs:** ORG-009, AUDIT-012.

#### POST /api/v1/organizations/{organization_id}/transfer-ownership/ — Transfer ownership

- **Purpose:** Atomically transfer owner role.
- **Authentication:** Bearer JWT + Idempotency-Key required.
- **Required role/permission:** Owner only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional; Idempotency-Key required.
- **Request parameters:** organization_id; Idempotency-Key header.
- **Request body:** target_membership_id.
- **Validation rules:** Target active member/admin same org, not current owner/deactivated; idempotency body match. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 organization + old/new owner membership summaries.
- **Error responses:** 400; 401; 403 non-owner; 404 non-member/target outside tenant; 409 idempotency/state conflict. Errors use the §3.5 envelope.
- **Audit event:** organization.ownership_transferred; membership.role_changed x2.
- **Requirement IDs:** ORG-005, ORG-006, API-006.

#### POST /api/v1/organizations/{organization_id}/leave/ — Leave organization

- **Purpose:** Admin/member leaves; open tasks unassigned/reassigned.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Admin/member; owner only after transfer.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** reassign_to_membership_id optional.
- **Validation rules:** Reassign target active same-org member if present; owner blocked. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 204 no body.
- **Error responses:** 400 invalid reassign target; 401; 403 owner; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** membership.left; task.assigned/unassigned as applicable.
- **Requirement IDs:** MEMBER-008, MEMBER-009.

### 6.4 Memberships

#### GET /api/v1/organizations/{organization_id}/members/ — List members

- **Purpose:** List tenant members.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin/member.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page, page_size, search, role, status, ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted filters/sort; tenant-scoped. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated member summaries.
- **Error responses:** 400 invalid query; 401; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** MEMBER-001, MEMBER-012.

#### PATCH /api/v1/organizations/{organization_id}/members/{membership_id}/ — Change member role

- **Purpose:** Change member/admin role.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin with restrictions.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, membership_id.
- **Request body:** role.
- **Validation rules:** Role admin/member only; no self role change; admin cannot modify owner; target active same tenant. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 membership.
- **Error responses:** 400 invalid role; 401; 403 restricted; 404 non-member/cross-tenant membership; 409 state conflict. Errors use the §3.5 envelope.
- **Audit event:** membership.role_changed old/new.
- **Requirement IDs:** MEMBER-004, MEMBER-005, MEMBER-006, RBAC-005.

#### DELETE /api/v1/organizations/{organization_id}/members/{membership_id}/ — Remove member

- **Purpose:** Remove member/admin and handle open tasks.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin with restrictions.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, membership_id.
- **Request body:** reassign_to_membership_id optional.
- **Validation rules:** Admin cannot remove owner; owner cannot remove self as owner; reassign target active same tenant. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 204 no body.
- **Error responses:** 400 invalid reassign; 401; 403 restricted; 404 non-member/cross-tenant; 409 state conflict. Errors use the §3.5 envelope.
- **Audit event:** membership.removed; task assignment changes.
- **Requirement IDs:** MEMBER-006, MEMBER-007, MEMBER-008.

### 6.5 Invitations

#### POST /api/v1/organizations/{organization_id}/invitations/ — Create invitation

- **Purpose:** Invite email as admin/member.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** email, intended_role.
- **Validation rules:** Email normalized; role admin/member; not active member; no duplicate pending. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 201 invitation summary without token.
- **Error responses:** 400 validation; 401; 403 member; 404 non-member; 409 duplicate/existing member. Errors use the §3.5 envelope.
- **Audit event:** invitation.created without token.
- **Requirement IDs:** INV-001, INV-002, INV-003, INV-010, INV-012.

#### GET /api/v1/organizations/{organization_id}/invitations/ — List invitations

- **Purpose:** List tenant invitations.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page, page_size, status, email search, ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted query; no raw tokens. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated invitation summaries.
- **Error responses:** 400; 401; 403 member; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** INV-013.

#### POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/cancel/ — Cancel invitation

- **Purpose:** Cancel pending invitation.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, invitation_id.
- **Request body:** None.
- **Validation rules:** Invitation pending and same tenant. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 invitation status cancelled.
- **Error responses:** 401; 403 member; 404 non-member/cross-tenant; 409 terminal state. Errors use the §3.5 envelope.
- **Audit event:** invitation.cancelled.
- **Requirement IDs:** INV-007, INV-009.

#### POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend/ — Resend invitation

- **Purpose:** Supersede old token and send new invitation email.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, invitation_id.
- **Request body:** None.
- **Validation rules:** Invitation pending; resend rate/policy limits. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 invitation summary without token, new expiry.
- **Error responses:** 401; 403; 404; 409 terminal state; 429 if resend throttled. Errors use the §3.5 envelope.
- **Audit event:** invitation.resent without token.
- **Requirement IDs:** INV-011, INV-003.

#### POST /api/v1/invitations/accept/ — Accept invitation

- **Purpose:** Accept invitation and create/reactivate membership.
- **Authentication:** Bearer JWT + Idempotency-Key required.
- **Required role/permission:** Verified active invitee with matching email.
- **Tenant context:** Invitation organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional; Idempotency-Key required.
- **Request parameters:** Idempotency-Key header.
- **Request body:** token.
- **Validation rules:** Token pending/unexpired; verified email exact match; idempotency body match. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 201 membership + organization summary.
- **Error responses:** 400 invalid token; 401; 403 wrong/unverified email; 409 used/expired/terminal/idempotency conflict; 429. Errors use the §3.5 envelope.
- **Audit event:** invitation.accepted; membership.created/reactivated.
- **Requirement IDs:** INV-004, INV-005, INV-008, INV-009, INV-014.

#### POST /api/v1/invitations/reject/ — Reject invitation

- **Purpose:** Reject pending invitation.
- **Authentication:** Token flow; Bearer JWT if account exists.
- **Required role/permission:** Invitee.
- **Tenant context:** Invitation organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** token.
- **Validation rules:** Token pending/unexpired. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 invitation status rejected.
- **Error responses:** 400 invalid/expired/used token; 409 terminal; 429. Errors use the §3.5 envelope.
- **Audit event:** invitation.rejected.
- **Requirement IDs:** INV-006, INV-009.

### 6.6 Tasks

#### POST /api/v1/organizations/{organization_id}/tasks/ — Create task

- **Purpose:** Create task in tenant.
- **Authentication:** Bearer JWT + Idempotency-Key required.
- **Required role/permission:** Owner/admin/member.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional; Idempotency-Key required.
- **Request parameters:** organization_id; Idempotency-Key header.
- **Request body:** title, description optional, priority optional, due_at optional, assignee_membership_id optional.
- **Validation rules:** Title 1–200; description ≤10000; priority enum; due_at timezone-aware; assignee active same tenant; idempotency match. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 201 task version 1.
- **Error responses:** 400 validation; 401; 404 non-member/cross-tenant assignee; 409 idempotency conflict. Errors use the §3.5 envelope.
- **Audit event:** task.created; task.assigned if assignee present.
- **Requirement IDs:** TASK-001, TASK-006, TASK-015, TASK-023, TASK-024.

#### GET /api/v1/organizations/{organization_id}/tasks/ — List tasks

- **Purpose:** List/search/filter/sort tenant tasks.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin/member.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page,page_size,search,status,priority,assignee_membership_id,creator_membership_id,due_from,due_to,overdue,created_from,created_to,updated_from,updated_to,ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted filters/sort; page size ≤100; soft-deleted excluded. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated tasks.
- **Error responses:** 400 invalid query; 401; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** TASK-002, TASK-013, TASK-014, TASK-016, TASK-017, TASK-018.

#### GET /api/v1/organizations/{organization_id}/tasks/{task_id}/ — Get task

- **Purpose:** Return tenant task.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin/member.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, task_id.
- **Request body:** None.
- **Validation rules:** Task active/non-deleted in tenant. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 task.
- **Error responses:** 401; 404 non-member/cross-tenant/deleted task. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** TASK-003, TASK-018, SEC-002.

#### PATCH /api/v1/organizations/{organization_id}/tasks/{task_id}/ — Update task / assign / reassign / unassign

- **Purpose:** Update fields and assignee with version check.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin any; member created/assigned only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, task_id.
- **Request body:** version required; title/description/priority/due_at/assignee_membership_id optional, assignee may be null.
- **Validation rules:** At least one mutable field; version current; assignee active same tenant or null; status not accepted here. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 task with incremented version.
- **Error responses:** 400 validation; 401; 403 unrelated member; 404 non-member/cross-tenant task/assignee; 409 stale version. Errors use the §3.5 envelope.
- **Audit event:** task.updated; task.assigned/reassigned/unassigned as applicable.
- **Requirement IDs:** TASK-004, TASK-006, TASK-007, TASK-008, TASK-011, TASK-012, TASK-015, TASK-019, TASK-022.

#### PATCH /api/v1/organizations/{organization_id}/tasks/{task_id}/status/ — Change task status

- **Purpose:** Transition task status through state machine.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin any; member created/assigned per transition.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, task_id.
- **Request body:** status, version.
- **Validation rules:** Status enum; transition allowed; version current; same-status is no-op success with no version increment/audit. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 task, version incremented only on real transition.
- **Error responses:** 400 invalid status; 401; 403 unrelated/restricted member; 404; 409 invalid transition/stale version. Errors use the §3.5 envelope.
- **Audit event:** task.status_changed on real transition.
- **Requirement IDs:** TASK-009, TASK-010, TASK-019, TASK-020, TASK-021, TASK-022.

#### DELETE /api/v1/organizations/{organization_id}/tasks/{task_id}/ — Soft-delete task

- **Purpose:** Soft-delete task.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin any; member own created only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, task_id.
- **Request body:** version required.
- **Validation rules:** Version current; task not already deleted. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 204 no body.
- **Error responses:** 400 missing version; 401; 403 unrelated member; 404; 409 stale/already deleted. Errors use the §3.5 envelope.
- **Audit event:** task.deleted soft.
- **Requirement IDs:** TASK-005, TASK-019, TASK-022.

### 6.7 Audit Logs

#### GET /api/v1/organizations/{organization_id}/audit-logs/ — List organization audit logs

- **Purpose:** List/filter tenant audit events.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page,page_size,actor_user_id,action,resource_type,resource_id,created_from,created_to,ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted filters/sort; page size ≤100. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated audit events.
- **Error responses:** 400 invalid query; 401; 403 member; 404 non-member. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** AUDIT-006, AUDIT-007, AUDIT-008, AUDIT-009.

#### GET /api/v1/organizations/{organization_id}/audit-logs/{audit_log_id}/ — Get audit event

- **Purpose:** Return one tenant audit event.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Owner/admin only.
- **Tenant context:** URL organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id, audit_log_id.
- **Request body:** None.
- **Validation rules:** Event belongs to tenant. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 audit event.
- **Error responses:** 401; 403 member; 404 non-member/cross-tenant event. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** AUDIT-006, AUDIT-007.

### 6.8 Platform Administration

#### GET /api/v1/platform/organizations/ — List platform organizations

- **Purpose:** List organization metadata/counts.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform metadata only.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page,page_size,search,status,ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted query; metadata fields only. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated platform organization summaries.
- **Error responses:** 400; 401; 403 non-platform. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** PLATFORM-001, PLATFORM-002.

#### GET /api/v1/platform/organizations/{organization_id}/ — Get platform organization metadata

- **Purpose:** Return organization metadata/counts.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform metadata only.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** None.
- **Validation rules:** Metadata fields only; no tasks/audit/member list. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 platform organization summary.
- **Error responses:** 401; 403 non-platform; 404 unknown organization. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** PLATFORM-001, PLATFORM-002.

#### POST /api/v1/platform/organizations/{organization_id}/deactivate/ — Platform deactivate organization

- **Purpose:** Deactivate organization with reason.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform operation on named organization.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** reason required.
- **Validation rules:** Reason non-empty; organization not deleted. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 platform organization summary.
- **Error responses:** 400 missing reason; 401; 403; 404; 409 state conflict. Errors use the §3.5 envelope.
- **Audit event:** platform.organization_deactivated with reason.
- **Requirement IDs:** PLATFORM-003.

#### POST /api/v1/platform/organizations/{organization_id}/reactivate/ — Platform reactivate organization

- **Purpose:** Reactivate organization with reason.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform operation.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** organization_id.
- **Request body:** reason required.
- **Validation rules:** Reason non-empty; organization deactivated. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 platform organization summary.
- **Error responses:** 400; 401; 403; 404; 409. Errors use the §3.5 envelope.
- **Audit event:** platform.organization_reactivated with reason.
- **Requirement IDs:** PLATFORM-003.

#### GET /api/v1/platform/users/ — List platform users

- **Purpose:** List user account metadata.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform metadata only.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** page,page_size,search,is_active,is_email_verified,ordering.
- **Request body:** None.
- **Validation rules:** Allowlisted query; no password/token/membership business data beyond counts if specified. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 paginated platform user summaries.
- **Error responses:** 400; 401; 403 non-platform. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** PLATFORM-004, PLATFORM-002.

#### POST /api/v1/platform/users/{user_id}/deactivate/ — Platform deactivate user

- **Purpose:** Deactivate user with reason.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform operation.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** user_id.
- **Request body:** reason required.
- **Validation rules:** Reason non-empty; target exists. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 platform user summary.
- **Error responses:** 400; 401; 403; 404; 409 already deactivated. Errors use the §3.5 envelope.
- **Audit event:** platform.user_deactivated with reason.
- **Requirement IDs:** PLATFORM-004, AUTH-012.

#### POST /api/v1/platform/users/{user_id}/reactivate/ — Platform reactivate user

- **Purpose:** Reactivate user with reason.
- **Authentication:** Bearer JWT.
- **Required role/permission:** Platform admin.
- **Tenant context:** Platform operation.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** user_id.
- **Request body:** reason required.
- **Validation rules:** Reason non-empty; target deactivated. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 platform user summary.
- **Error responses:** 400; 401; 403; 404; 409 already active. Errors use the §3.5 envelope.
- **Audit event:** platform.user_reactivated with reason.
- **Requirement IDs:** PLATFORM-004, AUTH-013.

### 6.9 System

#### GET /health/ — Health check

- **Purpose:** Liveness without tenant data.
- **Authentication:** Public or operator per deployment.
- **Required role/permission:** Public/operator.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** None.
- **Validation rules:** No tenant/user data in response. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 status ok.
- **Error responses:** 503 unhealthy. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** PLATFORM-006, OPS-007.

#### GET /health/ready/ — Readiness check

- **Purpose:** Readiness of DB/Redis dependencies without tenant data.
- **Authentication:** Public or operator per deployment.
- **Required role/permission:** Public/operator.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** None.
- **Validation rules:** Dependency checks bounded; no secrets/tenant data. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 ready.
- **Error responses:** 503 not ready. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** PLATFORM-006, OPS-007.

#### GET /api/v1/schema/ — OpenAPI schema

- **Purpose:** Return OpenAPI schema.
- **Authentication:** Bearer JWT by default in production.
- **Required role/permission:** Authenticated user.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** Accept header.
- **Request body:** None.
- **Validation rules:** Schema validates; permission/tenant notes present. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 OpenAPI document.
- **Error responses:** 401 unauthenticated. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** API-004, OPS-008.

#### GET /api/v1/docs/ — Swagger UI

- **Purpose:** Interactive API documentation.
- **Authentication:** Bearer JWT by default in production.
- **Required role/permission:** Authenticated user.
- **Tenant context:** None.
- **Request headers:** Authorization Bearer where auth requires it; Content-Type application/json for body; X-Request-ID optional.
- **Request parameters:** None.
- **Request body:** None.
- **Validation rules:** Docs do not expose tenant data. Unknown/privilege fields must not take effect; invalid input changes nothing.
- **Success response:** 200 HTML UI.
- **Error responses:** 401 unauthenticated. Errors use the §3.5 envelope.
- **Audit event:** None.
- **Requirement IDs:** API-004.

---

## 7. Example requests and responses

Examples use placeholder UUIDs/tokens and are contract illustrations, not real credentials or tenant data.

### 7.1 Create organization request

```text
POST /api/v1/organizations/
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "name": "ABC Technologies",
  "timezone": "Africa/Addis_Ababa"
}
```

### 7.2 Create task request

```text
POST /api/v1/organizations/{organization_id}/tasks/
Authorization: Bearer <access_token>
Idempotency-Key: <client-generated-key>
Content-Type: application/json

{
  "title": "Prepare release checklist",
  "description": "Confirm backups and rollback plan.",
  "priority": "high",
  "due_at": "2027-01-15T09:00:00Z",
  "assignee_membership_id": "00000000-0000-4000-8000-000000000001"
}
```

### 7.3 Task success response

```json
{
  "id": "00000000-0000-4000-8000-000000000002",
  "organization_id": "00000000-0000-4000-8000-000000000003",
  "creator_membership_id": "00000000-0000-4000-8000-000000000004",
  "assignee_membership_id": "00000000-0000-4000-8000-000000000001",
  "title": "Prepare release checklist",
  "description": "Confirm backups and rollback plan.",
  "status": "todo",
  "priority": "high",
  "due_at": "2027-01-15T09:00:00Z",
  "is_overdue": false,
  "completed_at": null,
  "completed_by_membership_id": null,
  "version": 1,
  "created_at": "2026-12-26T10:00:00Z",
  "updated_at": "2026-12-26T10:00:00Z"
}
```

### 7.4 Assign task to another organization — expected rejection

```text
PATCH /api/v1/organizations/{organization_a_id}/tasks/{task_id}/
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "version": 3,
  "assignee_membership_id": "<membership-id-from-organization-b>"
}

Expected: 404 not_found generic envelope; task assignee and version unchanged; no assignment email; no false success audit event. TASK-015.
```

### 7.5 Unauthorized request — expected rejection

```text
GET /api/v1/organizations/{organization_id}/tasks/

Expected without access token: 401 authentication_required envelope; no task data.
```

### 7.6 Cross-tenant read — expected rejection

```text
GET /api/v1/organizations/{other_organization_id}/tasks/{task_id}/
Authorization: Bearer <valid-token-for-non-member>

Expected: 404 not_found generic envelope, indistinguishable from nonexistent organization/task; no data leak.
```

### 7.7 Member attempts admin action — expected rejection

```text
POST /api/v1/organizations/{organization_id}/invitations/
Authorization: Bearer <member-access-token>

Expected: 403 permission_denied; no invitation created; no email queued.
```

### 7.8 Validation error example

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "fields": {
      "title": ["This field is required."]
    },
    "request_id": "00000000-0000-4000-8000-000000000000"
  }
}
```

---

## 8. Requirements traceability to API specification

Every RTM requirement maps to API sections/endpoints or an explicit no-endpoint design rule below. Status remains `DESIGNED`.

| Requirement ID | Priority | API specification mapping |
|---|---|---|
| AUTH-001 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-002 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-003 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-004 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-005 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-006 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-007 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-008 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-009 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-010 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-011 | P1 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-012 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-013 | P1 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-014 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-015 | P0 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| AUTH-016 | P1 | Authentication/Users endpoints §6.1–6.2; §3 auth/rate-limit rules |
| ORG-001 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-002 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-003 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-004 | P1 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-005 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-006 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-007 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-008 | P1 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-009 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-010 | P1 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-011 | P1 | Organization endpoints §6.3; §3 tenant/error rules |
| ORG-012 | P0 | Organization endpoints §6.3; §3 tenant/error rules |
| MEMBER-001 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-002 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-003 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-004 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-005 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-006 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-007 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-008 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-009 | P1 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-010 | P0 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-011 | P1 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| MEMBER-012 | P1 | Membership/leave endpoints §6.3–6.4; permission matrix §2 |
| INV-001 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-002 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-003 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-004 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-005 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-006 | P1 | Invitation endpoints §6.5; token rules §3 |
| INV-007 | P1 | Invitation endpoints §6.5; token rules §3 |
| INV-008 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-009 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-010 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-011 | P1 | Invitation endpoints §6.5; token rules §3 |
| INV-012 | P0 | Invitation endpoints §6.5; token rules §3 |
| INV-013 | P1 | Invitation endpoints §6.5; token rules §3 |
| INV-014 | P0 | Invitation endpoints §6.5; token rules §3 |
| RBAC-001 | P0 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| RBAC-002 | P0 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| RBAC-003 | P0 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| RBAC-004 | P0 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| RBAC-005 | P0 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| RBAC-006 | P1 | Permission matrix §2; authorization order §3.3; endpoint permissions §6 |
| TASK-001 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-002 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-003 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-004 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-005 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-006 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-007 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-008 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-009 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-010 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-011 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-012 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-013 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-014 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-015 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-016 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-017 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-018 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-019 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-020 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-021 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-022 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-023 | P0 | Task endpoints §6.6; state machine/version/idempotency §4 |
| TASK-024 | P1 | Task endpoints §6.6; state machine/version/idempotency §4 |
| AUDIT-001 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-002 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-003 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-004 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-005 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-006 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-007 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-008 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-009 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-010 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-011 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-012 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-013 | P0 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| AUDIT-014 | P1 | Audit endpoints §6.7; audit action mapping in endpoint entries |
| NOTIF-001 | P0 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-002 | P0 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-003 | P1 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-004 | P1 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-005 | P1 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-006 | P0 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-007 | P0 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-008 | P1 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-009 | P2 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| NOTIF-010 | P1 | No inbox endpoint by design; email side effects in auth/invitation/task endpoint entries; §4.5 |
| PLATFORM-001 | P0 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-002 | P0 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-003 | P1 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-004 | P1 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-005 | P0 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-006 | P1 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| PLATFORM-007 | P0 | Platform/System endpoints §6.8–6.9; metadata-only rule §2 |
| SEC-001 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-002 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-003 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-004 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-005 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-006 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-007 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-008 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-009 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-010 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-011 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-012 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-013 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-014 | P0 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-015 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| SEC-016 | P1 | §2–§5 security, error, header, rate-limit, tenant rules; endpoint negative errors |
| NFR-001 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-002 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-003 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-004 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-005 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-006 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-007 | P0 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-008 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-009 | P1 | §3 pagination/query rules; §5 performance/observability contract notes |
| NFR-010 | P2 | §3 pagination/query rules; §5 performance/observability contract notes |
| API-001 | P0 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-002 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-003 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-004 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-005 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-006 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-007 | P1 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| API-008 | P2 | §3–§5 conventions, errors, pagination, idempotency, OpenAPI |
| DB-001 | P0 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-002 | P0 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-003 | P0 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-004 | P1 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-005 | P1 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-006 | P1 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-007 | P1 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| DB-008 | P1 | Resource representations §4 and validation/error mapping; DDD constraints referenced |
| OPS-001 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-002 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-003 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-004 | P0 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-005 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-006 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-007 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-008 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-009 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| OPS-010 | P1 | Health/readiness/schema endpoints; §5 operational contract notes |
| QA-001 | P0 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-002 | P0 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-003 | P0 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-004 | P0 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-005 | P1 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-006 | P1 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-007 | P0 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |
| QA-008 | P1 | Endpoint acceptance/error examples §7; traceability §8; contract-test requirements §5 |

---

## 9. Consistency and completeness review

- Endpoint operations specified: **51**.
- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Every endpoint entry includes purpose, authentication, permission, tenant context, headers, parameters, body, validation, success, errors/status, audit event, and requirement IDs.
- Permission matrix matches SRS/SAD/DDD: member task visibility with restricted editing, owner/admin audit, platform metadata-only.
- Tenant endpoints are organization-nested; TASK-015 assignment uses the nested task PATCH endpoint.
- Pagination, filtering, searching, sorting, versioning, error envelope, validation errors, rate limits, idempotency, task versioning, same-status no-op, and docs access are defined.
- Unauthorized, cross-tenant, member-admin-attempt, validation, and cross-tenant assignment examples include exact expected rejection behaviour.
- All 175 RTM IDs appear in §8 traceability.
- No views, serializers, URL configuration, or endpoint implementation code are included.
- No requirement or endpoint is marked implemented, tested, or verified.

---

## 10. Approval gate

This REST API Specification was approved by the user on 26 December 2026. Step 6, Testing and QA Specification, was authorized on that approval.
