# Phase 1 Evidence — Authentication

Date: 26 December 2026

Implemented:
- Custom UUID user model with normalized unique email, verified/active/platform flags.
- Account action tokens: hashed, single-use, superseding, activation 24h, reset 1h.
- Register, activate, resend activation, login, refresh rotation, logout blacklist,
  password reset request/confirm, password change, profile get/patch, deactivate,
  own-organizations placeholder until memberships land in Phase 2.
- Anti-enumeration responses for resend/reset, generic login failure, auth throttles.
- Profile allowlist prevents email/platform-admin privilege fields taking effect.

Verification (local SQLite test settings):
- Ruff check/format: passed
- Django check: passed
- Migrations: passed
- OpenAPI validation: passed; 12 auth/user paths in schema
- Pytest: 14 passed total (4 Phase 0 + 10 Phase 1)

Honest limits:
- PostgreSQL/Docker/Redis runtime evidence still pending CI/Docker environment.
- Email is sent after commit via Django mail in Phase 1; Celery delivery with reviewed
  raw-token design is Phase 6. Raw tokens are not stored/logged.
- Audit events are security logs until audit model/service lands in Phase 5.
- Sole-owner deactivation block lands with memberships in Phase 2.
- AUTH requirements are implemented/tested locally but not marked VERIFIED in RTM until
  PostgreSQL/CI evidence and phase review are complete.
