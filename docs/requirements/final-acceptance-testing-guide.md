# Multi-Tenant Task Management & Audit Log API
## Final Acceptance Testing Guide

**Document status:** Approved by the user on 26 December 2026  
**Prepared:** 26 December 2026  
**Approved inputs:** Decisions D-01 to D-24; SRS, architecture, database design, API specification, QA specification, roadmap, security architecture, AI implementation instructions, and deployment/operations guide approved by the user  
**Requirement baseline:** 175 RTM requirements — 92 P0, 80 P1, 3 P2, 0 P3  
**Implementation status:** Acceptance design only. No acceptance test has been executed and no pass/sign-off is claimed.

> Acceptance passes only with executed evidence. A scripted expected result in this guide is not a result.

---

## 1. Purpose and acceptance principles

- Prove the complete tenant workflow through the public API: identity, organization, invitation, task, audit, RBAC, platform boundary, and cross-tenant rejection.
- Use synthetic Alice/Bob/Sarah/Mallory data in staging or an isolated acceptance environment; never production tenant data.
- Record request/response evidence without passwords, raw tokens, authorization headers, or tenant-sensitive payloads beyond synthetic test data.
- Every failed P0 step blocks acceptance. P1 failure requires fix or written waiver with risk/follow-up.
- Acceptance complements, and does not replace, the 267-test QA catalogue, security/performance reports, and operations drills.

---

## 2. Entry criteria

- Implementation phases 0–9 complete or explicitly waived with RTM impact recorded.
- Staging environment deployed from immutable image/commit; migrations applied; health/readiness green.
- Email sandbox/provider, worker/beat, Redis, PostgreSQL, Sentry/log redaction, and backup restore evidence available.
- QA catalogue executed: P0 primary+negative pass; P1 pass or waiver; coverage/schema/scan gates pass or waiver.
- Test accounts/data reset procedure ready; platform admin test account provisioned through approved process.
- Known defects, open items OI-01 to OI-05 status, and production decision risks listed before execution.

---

## 3. Test actors and data

| Actor | Role/data |
|---|---|
| Alice | Organization A owner, later admin after transfer test, then owner again |
| Bob | Organization A admin, task assignee, temporary owner during transfer test |
| Sarah | Organization A member, task creator, later removed member |
| Mallory | Organization B owner/admin, cross-tenant attacker against A |
| Platform admin | Metadata/state operations only, no A/B membership |
| Anonymous | No token |
| Disposable organization | Soft-delete acceptance without destroying main A evidence |

Seed distinctive Organization B task titles/member emails/audit actions so any leak into A responses, counts, emails, logs sampled, or audit views is detectable.

---

## 4. Acceptance scenario

| Step | Actor | Action | Endpoint / method | Expected result | Requirement IDs |
|---|---|---|---|---|---|
| A1 | Alice | Register with email/password | POST /api/v1/auth/register/ | 201 unverified account; activation email queued; no token/password in response | AUTH-001, AUTH-002, AUTH-003 |
| A2 | Alice | Try create organization before activation | POST /api/v1/organizations/ | 403 email-not-verified; no organization created | AUTH-003 |
| A3 | Alice | Activate with valid token, then reuse token | POST /api/v1/auth/activate/ | First 200; reuse rejected; account verified once | AUTH-003 |
| A4 | Alice/Bob/Sarah/Mallory | Register/activate/login each test user | Auth endpoints | Token pairs issued; wrong password generic 401; refresh rotates and old refresh fails | AUTH-004, AUTH-005, AUTH-006 |
| B1 | Alice | Create Organization A | POST /api/v1/organizations/ | 201; Alice sole owner; organization.created audit exists | ORG-001, ORG-005, AUDIT-001 |
| B2 | Mallory | Create Organization B | POST /api/v1/organizations/ | 201; Mallory sole owner of B only | ORG-001, MEMBER-003 |
| B3 | Alice | List own organizations | GET /api/v1/organizations/ | Only Organization A returned; B absent | ORG-002, ORG-012 |
| C1 | Alice | Invite Bob as admin and Sarah as member | POST /api/v1/organizations/{A}/invitations/ | 201 pending invitations; emails queued after commit; no raw token in response/DB/audit/logs | INV-001, INV-002, INV-003 |
| C2 | Sarah | Try accept Bob invitation with Sarah verified email | POST /api/v1/invitations/accept/ | 403 wrong-email; no membership created | INV-004, INV-005 |
| C3 | Bob/Sarah | Accept own invitations with Idempotency-Key; replay same request | POST /api/v1/invitations/accept/ | 201 memberships; replay returns original outcome; no duplicate membership | INV-004, INV-014, MEMBER-002 |
| C4 | Bob | Reuse accepted invitation token with new key | POST /api/v1/invitations/accept/ | 409 used/terminal; membership unchanged | INV-008, INV-009 |
| C5 | Sarah | Try invite another user as member | POST /api/v1/organizations/{A}/invitations/ | 403 permission denied; no invitation/email | RBAC-002, INV-001 |
| D1 | Sarah | Create task assigned to Bob with Idempotency-Key; replay same key/body | POST /api/v1/organizations/{A}/tasks/ | 201 task version 1; replay same task; assignment email queued once | TASK-001, TASK-006, TASK-024, NOTIF-001 |
| D2 | Sarah | Replay task creation key with different body | POST /api/v1/organizations/{A}/tasks/ | 409 idempotency conflict; no second task | TASK-024, API-006 |
| D3 | Bob | Move task todo → in_progress → in_review → done with current versions | PATCH /api/v1/organizations/{A}/tasks/{task}/status/ | Each real transition 200, version increments, completed metadata set on done, audit events present | TASK-009, TASK-010, TASK-020, AUDIT-004 |
| D4 | Bob | Submit same status with current version | PATCH task status | 200 no-op; version unchanged; no audit event | TASK-010 |
| D5 | Sarah | Try invalid transition done → todo | PATCH task status | 409 invalid transition; task/version unchanged | TASK-010 |
| D6 | Alice | List/filter/search tasks; verify pagination cap | GET /api/v1/organizations/{A}/tasks/ | Only A tasks; filters/sort allowlisted; page_size capped at 100 | TASK-002, TASK-013, TASK-014, TASK-016 |
| E1 | Mallory | Read Organization A profile/members/tasks/audit using real A IDs | GET tenant endpoints | Generic 404 each; no A data/counts leak | ORG-012, SEC-001, SEC-002 |
| E2 | Mallory | Create/update/delete task in Organization A | Tenant task endpoints | Generic 404; A task unchanged; no false audit/email | SEC-001, TASK-015 |
| E3 | Alice | Assign A task to Mallory membership from B | PATCH /api/v1/organizations/{A}/tasks/{task}/ | 404 generic; assignee/version unchanged; no email/false audit. TASK-015 | TASK-006, TASK-015, TASK-023 |
| E4 | Sarah | Edit unrelated A task created/assigned to others | PATCH task | 403; task unchanged | TASK-004, TASK-019, RBAC-003 |
| E5 | Anonymous | Call tenant task list without token | GET tasks | 401 authentication required; no data | AUTH-005, SEC-003 |
| E6 | Sarah | Try full organization audit list | GET /api/v1/organizations/{A}/audit-logs/ | 403; own activity endpoint returns only Sarah events | AUDIT-006, AUDIT-014 |
| F1 | Bob | Try change Alice owner role / remove Alice | PATCH/DELETE member endpoints | 403/409 documented denial; Alice remains owner | MEMBER-006, ORG-005 |
| F2 | Bob | Try promote self / change own role | PATCH member endpoint | Rejected; Bob role unchanged | MEMBER-005 |
| F3 | Alice | Transfer ownership to Bob with Idempotency-Key | POST transfer-ownership | 200; Bob owner, Alice admin atomically; audit events present; exactly one owner | ORG-005, ORG-006 |
| F4 | Bob | Transfer ownership back to Alice | POST transfer-ownership | 200; Alice owner, Bob admin; exactly one owner | ORG-006 |
| F5 | Alice | Remove Sarah while Sarah has open assigned task, with reassignment to Bob | DELETE member endpoint | 204; Sarah access immediately 404; open task reassigned atomically; history preserved | MEMBER-007, MEMBER-008, MEMBER-010 |
| F6 | Sarah | Use unexpired access token after removal | GET tenant endpoints | 404 tenant access denied despite token expiry not reached | MEMBER-010, AUTH-015 |
| G1 | Platform admin | List platform organizations/users | GET /api/v1/platform/... | Metadata/counts only; no task titles, audit details, invitation tokens, member business data | PLATFORM-001, PLATFORM-002, PLATFORM-004 |
| G2 | Platform admin | Try read Organization A tasks/audit through tenant endpoints without membership | GET tenant endpoints | 404; platform role grants no membership | PLATFORM-002, SEC-001 |
| G3 | Platform admin | Deactivate/reactivate Organization A with reason | POST platform organization actions | State changes audited with actor/reason; member access blocked/restored correctly | PLATFORM-003, ORG-007, ORG-008 |
| G4 | Alice | Soft-delete a disposable test organization with confirmation | DELETE organization | 204; members lose access; audit retained; no immediate hard purge | ORG-009, AUDIT-012 |
| H1 | Tester | Refresh-token reuse, logout, password reset/change checks | Auth endpoints | Old refresh fails; logout revokes; reset/change revoke other refresh tokens | AUTH-006, AUTH-007, AUTH-008, AUTH-009, AUTH-010 |
| H2 | Tester | Rate-limit login/reset/invitation acceptance abuse | Auth/invitation endpoints | 429 after documented threshold; no enumeration/leak | AUTH-014, SEC-008 |
| H3 | Tester | OpenAPI schema/docs access and operation inventory | GET /api/v1/schema/, /api/v1/docs/ | Authenticated in production; 51 operations; schema validates | API-004, OPS-008 |
| H4 | Tester | Database constraint/RLS checks with app role | DB verification suite | Cross-tenant composite FK rejected; missing RLS context fails closed; audit update/delete denied | DB-001, DB-002, DB-008, SEC-010 |
| H5 | Tester | Reminder/email idempotency and stale-state job checks | Worker/job suite | Duplicate jobs send once; removed member/deleted task reminders skip safely | NOTIF-005, NOTIF-006, NOTIF-008 |
| H6 | Tester | Performance/query-budget report review | Performance suite | p95 list/detail ≤300 ms, write ≤500 ms target or miss recorded; no N+1 budget breach | NFR-001, NFR-002, QA-005 |
| H7 | Operator | Staging deploy, migration, backup restore, rollback/forward-fix drill | Operations checklist | Evidence recorded; restore verifies counts/tenant isolation/audit/RLS; health green | OPS-001, OPS-003, OPS-005, OPS-007 |
| H8 | QA lead | RTM evidence and coverage gate review | RTM/QA reports | P0 verified; P1 verified/waived; coverage/schema/scan gates pass or waivers recorded | QA-001, QA-002, QA-003, QA-008 |

---

## 5. Additional acceptance checks

- Validation errors: malformed JSON, unknown/privilege fields, invalid UUID/enum/date/order/page values return documented error envelope and change nothing.
- Search/filter/sort leakage: Organization B distinctive values never appear in A list/search/count/pagination/error responses.
- Audit secret check: sampled audit/log/Sentry payloads contain no passwords, raw tokens, authorization headers, or secrets.
- Invitation expiry/cancel/resend/reject and duplicate pending invitation checks pass.
- Task overdue derivation, priority/due filters, soft-delete exclusion, stale-version conflict, and member object-permission checks pass.
- Organization deactivation/reactivation, member leave, owner-leave block, and dual-role wrong-organization checks pass.
- Health/readiness expose no tenant/user/secret data; docs require authentication in production.

---

## 6. Evidence template

| Field | Record |
|---|---|
| Acceptance run ID/date/environment |  |
| Commit/image/release |  |
| Tester/QA lead/product approver |  |
| Step ID and requirement IDs |  |
| Request summary without secrets |  |
| Expected vs actual status/body summary |  |
| Audit/email/job evidence references |  |
| Pass/fail/blocked/waived |  |
| Defect/waiver link and RTM status change |  |

Evidence must be sufficient for another tester to reproduce the result without access to raw credentials/tokens.

---

## 7. Exit criteria and sign-off

Acceptance may be signed off only when:

- All acceptance steps pass, or P1-only failures have written waiver, risk, owner, and follow-up requirement.
- All 92 P0 requirements are VERIFIED with executed primary+negative test evidence.
- All 80 P1 requirements are VERIFIED or formally waived; P2 status is explicitly recorded.
- Tenant isolation, RBAC, platform boundary, audit, token, RLS/constraint, performance, backup/restore, and deployment evidence are attached.
- Open production items OI-01 to OI-05 are decided or explicitly accepted as launch risks by the product owner.
- RTM, release notes, operations runbooks, and known-defect list are updated.

| Role | Name | Decision | Date | Signature/evidence link |
|---|---|---|---|---|
| Product owner |  | Approve / reject / waive |  |  |
| QA lead |  | Approve / reject / waive |  |  |
| Backend lead |  | Approve / reject / waive |  |  |
| Security reviewer |  | Approve / reject / waive |  |  |
| Operations owner |  | Approve / reject / waive |  |  |

---

## 8. Defect and waiver rules

- P0 defect: acceptance fails; fix, regression test, rerun affected steps plus tenant/RBAC/audit smoke.
- P1 defect: fix or written waiver with user impact, workaround, risk, owner, expiry/follow-up requirement.
- Security/tenant leak defect: stop acceptance, preserve evidence, assess affected data, add regression tests, rerun full cross-tenant matrix.
- Waiver never changes a requirement to VERIFIED; RTM records waiver separately from verification evidence.

---

## 9. Requirements traceability to acceptance design

| Requirement ID | Priority | Acceptance mapping |
|---|---|---|
| AUTH-001 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-001 + TEST-AUTH-001-NEG |
| AUTH-002 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-002 + TEST-AUTH-002-NEG |
| AUTH-003 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-003 + TEST-AUTH-003-NEG |
| AUTH-004 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-004 + TEST-AUTH-004-NEG |
| AUTH-005 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-005 + TEST-AUTH-005-NEG |
| AUTH-006 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-006 + TEST-AUTH-006-NEG |
| AUTH-007 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-007 + TEST-AUTH-007-NEG |
| AUTH-008 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-008 + TEST-AUTH-008-NEG |
| AUTH-009 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-009 + TEST-AUTH-009-NEG |
| AUTH-010 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-010 + TEST-AUTH-010-NEG |
| AUTH-011 | P1 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-011 |
| AUTH-012 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-012 + TEST-AUTH-012-NEG |
| AUTH-013 | P1 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-013 |
| AUTH-014 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-014 + TEST-AUTH-014-NEG |
| AUTH-015 | P0 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-015 + TEST-AUTH-015-NEG |
| AUTH-016 | P1 | Acceptance Steps A/B/H; auth evidence checklist; TEST-AUTH-016 |
| ORG-001 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-001 + TEST-ORG-001-NEG |
| ORG-002 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-002 + TEST-ORG-002-NEG |
| ORG-003 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-003 + TEST-ORG-003-NEG |
| ORG-004 | P1 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-004 |
| ORG-005 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-005 + TEST-ORG-005-NEG |
| ORG-006 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-006 + TEST-ORG-006-NEG |
| ORG-007 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-007 + TEST-ORG-007-NEG |
| ORG-008 | P1 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-008 |
| ORG-009 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-009 + TEST-ORG-009-NEG |
| ORG-010 | P1 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-010 |
| ORG-011 | P1 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-011 |
| ORG-012 | P0 | Acceptance Steps B/F/G; organization evidence; TEST-ORG-012 + TEST-ORG-012-NEG |
| MEMBER-001 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-001 + TEST-MEMBER-001-NEG |
| MEMBER-002 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-002 + TEST-MEMBER-002-NEG |
| MEMBER-003 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-003 + TEST-MEMBER-003-NEG |
| MEMBER-004 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-004 + TEST-MEMBER-004-NEG |
| MEMBER-005 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-005 + TEST-MEMBER-005-NEG |
| MEMBER-006 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-006 + TEST-MEMBER-006-NEG |
| MEMBER-007 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-007 + TEST-MEMBER-007-NEG |
| MEMBER-008 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-008 + TEST-MEMBER-008-NEG |
| MEMBER-009 | P1 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-009 |
| MEMBER-010 | P0 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-010 + TEST-MEMBER-010-NEG |
| MEMBER-011 | P1 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-011 |
| MEMBER-012 | P1 | Acceptance Steps C/F; membership evidence; TEST-MEMBER-012 |
| INV-001 | P0 | Acceptance Step C; invitation evidence; TEST-INV-001 + TEST-INV-001-NEG |
| INV-002 | P0 | Acceptance Step C; invitation evidence; TEST-INV-002 + TEST-INV-002-NEG |
| INV-003 | P0 | Acceptance Step C; invitation evidence; TEST-INV-003 + TEST-INV-003-NEG |
| INV-004 | P0 | Acceptance Step C; invitation evidence; TEST-INV-004 + TEST-INV-004-NEG |
| INV-005 | P0 | Acceptance Step C; invitation evidence; TEST-INV-005 + TEST-INV-005-NEG |
| INV-006 | P1 | Acceptance Step C; invitation evidence; TEST-INV-006 |
| INV-007 | P1 | Acceptance Step C; invitation evidence; TEST-INV-007 |
| INV-008 | P0 | Acceptance Step C; invitation evidence; TEST-INV-008 + TEST-INV-008-NEG |
| INV-009 | P0 | Acceptance Step C; invitation evidence; TEST-INV-009 + TEST-INV-009-NEG |
| INV-010 | P0 | Acceptance Step C; invitation evidence; TEST-INV-010 + TEST-INV-010-NEG |
| INV-011 | P1 | Acceptance Step C; invitation evidence; TEST-INV-011 |
| INV-012 | P0 | Acceptance Step C; invitation evidence; TEST-INV-012 + TEST-INV-012-NEG |
| INV-013 | P1 | Acceptance Step C; invitation evidence; TEST-INV-013 |
| INV-014 | P0 | Acceptance Step C; invitation evidence; TEST-INV-014 + TEST-INV-014-NEG |
| RBAC-001 | P0 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-001 + TEST-RBAC-001-NEG |
| RBAC-002 | P0 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-002 + TEST-RBAC-002-NEG |
| RBAC-003 | P0 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-003 + TEST-RBAC-003-NEG |
| RBAC-004 | P0 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-004 + TEST-RBAC-004-NEG |
| RBAC-005 | P0 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-005 + TEST-RBAC-005-NEG |
| RBAC-006 | P1 | Acceptance Steps C–G; permission matrix evidence; TEST-RBAC-006 |
| TASK-001 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-001 + TEST-TASK-001-NEG |
| TASK-002 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-002 + TEST-TASK-002-NEG |
| TASK-003 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-003 + TEST-TASK-003-NEG |
| TASK-004 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-004 |
| TASK-005 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-005 |
| TASK-006 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-006 + TEST-TASK-006-NEG |
| TASK-007 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-007 + TEST-TASK-007-NEG |
| TASK-008 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-008 |
| TASK-009 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-009 + TEST-TASK-009-NEG |
| TASK-010 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-010 + TEST-TASK-010-NEG |
| TASK-011 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-011 |
| TASK-012 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-012 |
| TASK-013 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-013 |
| TASK-014 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-014 |
| TASK-015 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-015 + TEST-TASK-015-NEG |
| TASK-016 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-016 |
| TASK-017 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-017 |
| TASK-018 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-018 + TEST-TASK-018-NEG |
| TASK-019 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-019 + TEST-TASK-019-NEG |
| TASK-020 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-020 |
| TASK-021 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-021 |
| TASK-022 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-022 |
| TASK-023 | P0 | Acceptance Steps D/E; task evidence; TEST-TASK-023 + TEST-TASK-023-NEG |
| TASK-024 | P1 | Acceptance Steps D/E; task evidence; TEST-TASK-024 |
| AUDIT-001 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-001 + TEST-AUDIT-001-NEG |
| AUDIT-002 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-002 + TEST-AUDIT-002-NEG |
| AUDIT-003 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-003 |
| AUDIT-004 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-004 |
| AUDIT-005 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-005 + TEST-AUDIT-005-NEG |
| AUDIT-006 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-006 + TEST-AUDIT-006-NEG |
| AUDIT-007 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-007 + TEST-AUDIT-007-NEG |
| AUDIT-008 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-008 |
| AUDIT-009 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-009 |
| AUDIT-010 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-010 + TEST-AUDIT-010-NEG |
| AUDIT-011 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-011 |
| AUDIT-012 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-012 |
| AUDIT-013 | P0 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-013 + TEST-AUDIT-013-NEG |
| AUDIT-014 | P1 | Acceptance Steps D–G; audit evidence; TEST-AUDIT-014 |
| NOTIF-001 | P0 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-001 + TEST-NOTIF-001-NEG |
| NOTIF-002 | P0 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-002 + TEST-NOTIF-002-NEG |
| NOTIF-003 | P1 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-003 |
| NOTIF-004 | P1 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-004 |
| NOTIF-005 | P1 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-005 |
| NOTIF-006 | P0 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-006 + TEST-NOTIF-006-NEG |
| NOTIF-007 | P0 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-007 + TEST-NOTIF-007-NEG |
| NOTIF-008 | P1 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-008 |
| NOTIF-009 | P2 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-009 |
| NOTIF-010 | P1 | Acceptance Steps C/D/H; email/reminder evidence; TEST-NOTIF-010 |
| PLATFORM-001 | P0 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-001 + TEST-PLATFORM-001-NEG |
| PLATFORM-002 | P0 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-002 + TEST-PLATFORM-002-NEG |
| PLATFORM-003 | P1 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-003 |
| PLATFORM-004 | P1 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-004 |
| PLATFORM-005 | P0 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-005 + TEST-PLATFORM-005-NEG |
| PLATFORM-006 | P1 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-006 |
| PLATFORM-007 | P0 | Acceptance Step G; platform boundary evidence; TEST-PLATFORM-007 + TEST-PLATFORM-007-NEG |
| SEC-001 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-001 + TEST-SEC-001-NEG |
| SEC-002 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-002 + TEST-SEC-002-NEG |
| SEC-003 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-003 + TEST-SEC-003-NEG |
| SEC-004 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-004 + TEST-SEC-004-NEG |
| SEC-005 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-005 + TEST-SEC-005-NEG |
| SEC-006 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-006 + TEST-SEC-006-NEG |
| SEC-007 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-007 |
| SEC-008 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-008 |
| SEC-009 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-009 + TEST-SEC-009-NEG |
| SEC-010 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-010 + TEST-SEC-010-NEG |
| SEC-011 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-011 + TEST-SEC-011-NEG |
| SEC-012 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-012 |
| SEC-013 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-013 |
| SEC-014 | P0 | Acceptance Steps E–H; security evidence; TEST-SEC-014 + TEST-SEC-014-NEG |
| SEC-015 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-015 |
| SEC-016 | P1 | Acceptance Steps E–H; security evidence; TEST-SEC-016 |
| NFR-001 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-001 |
| NFR-002 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-002 |
| NFR-003 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-003 |
| NFR-004 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-004 |
| NFR-005 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-005 |
| NFR-006 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-006 |
| NFR-007 | P0 | Acceptance Step H; performance/quality evidence; TEST-NFR-007 + TEST-NFR-007-NEG |
| NFR-008 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-008 |
| NFR-009 | P1 | Acceptance Step H; performance/quality evidence; TEST-NFR-009 |
| NFR-010 | P2 | Acceptance Step H; performance/quality evidence; TEST-NFR-010 |
| API-001 | P0 | Acceptance Steps A–H; contract evidence; TEST-API-001 + TEST-API-001-NEG |
| API-002 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-002 |
| API-003 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-003 |
| API-004 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-004 |
| API-005 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-005 |
| API-006 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-006 |
| API-007 | P1 | Acceptance Steps A–H; contract evidence; TEST-API-007 |
| API-008 | P2 | Acceptance Steps A–H; contract evidence; TEST-API-008 |
| DB-001 | P0 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-001 + TEST-DB-001-NEG |
| DB-002 | P0 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-002 + TEST-DB-002-NEG |
| DB-003 | P0 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-003 + TEST-DB-003-NEG |
| DB-004 | P1 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-004 |
| DB-005 | P1 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-005 |
| DB-006 | P1 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-006 |
| DB-007 | P1 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-007 |
| DB-008 | P1 | Acceptance Steps E/H; database/RLS evidence; TEST-DB-008 |
| OPS-001 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-001 |
| OPS-002 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-002 |
| OPS-003 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-003 |
| OPS-004 | P0 | Acceptance Step H; deployment/backup evidence; TEST-OPS-004 + TEST-OPS-004-NEG |
| OPS-005 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-005 |
| OPS-006 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-006 |
| OPS-007 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-007 |
| OPS-008 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-008 |
| OPS-009 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-009 |
| OPS-010 | P1 | Acceptance Step H; deployment/backup evidence; TEST-OPS-010 |
| QA-001 | P0 | Entry/exit criteria, evidence template, sign-off; TEST-QA-001 + TEST-QA-001-NEG |
| QA-002 | P0 | Entry/exit criteria, evidence template, sign-off; TEST-QA-002 + TEST-QA-002-NEG |
| QA-003 | P0 | Entry/exit criteria, evidence template, sign-off; TEST-QA-003 + TEST-QA-003-NEG |
| QA-004 | P0 | Entry/exit criteria, evidence template, sign-off; TEST-QA-004 + TEST-QA-004-NEG |
| QA-005 | P1 | Entry/exit criteria, evidence template, sign-off; TEST-QA-005 |
| QA-006 | P1 | Entry/exit criteria, evidence template, sign-off; TEST-QA-006 |
| QA-007 | P0 | Entry/exit criteria, evidence template, sign-off; TEST-QA-007 + TEST-QA-007-NEG |
| QA-008 | P1 | Entry/exit criteria, evidence template, sign-off; TEST-QA-008 |

---

## 10. Consistency and completeness review

- Requirement baseline checked: **175**, P0 92, P1 80, P2 3, P3 0.
- Acceptance scenario steps: **42**, covering Alice/Bob/Sarah/Mallory, platform admin, anonymous, cross-tenant assignment/read/write, ownership transfer, member removal, audit, token, RLS/constraint, reminder, performance, deployment/backup, and RTM evidence.
- Entry criteria, actors/data, additional checks, evidence template, exit criteria, sign-off table, and defect/waiver rules are specified.
- All 175 RTM IDs appear in §9 traceability with mapped test IDs; P0 rows include negative tests.
- No acceptance execution, pass result, sign-off, deployment, or production readiness is claimed.
- No requirement is marked implemented, tested, or verified.

---

## 11. Approval gate

This Final Acceptance Testing Guide was approved by the user on 26 December 2026. Step 12, final RTM revalidation and traceability report, was authorized on that approval.
