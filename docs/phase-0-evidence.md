# Phase 0 Evidence

Date: 26 December 2026

## Version decision

- Python target: 3.13 in Docker/CI; local verification environment Python 3.12.3.
- Django: 5.2.20 LTS. Django supported-versions page checked 26 December 2026 lists 5.2 LTS latest 5.2.20 with extended support to April 2028.
- Companion packages pinned in requirements.txt / requirements-dev.txt after PyPI metadata check:
  DRF 3.18.3 requires Django>=5.2; Simple JWT 5.5.1 requires Django>=4.2 and DRF>=3.14;
  drf-spectacular 0.30.0 requires Django>=2.2 and DRF>=3.10.3;
  django-cors-headers 4.9.0 requires Django>=4.2; pytest-django 4.14.0 test extra requires Django>=5.2.

## Scope completed

- Repository scaffold, modular app packages, settings split, env validation for production.
- Health/readiness endpoints, request ID middleware, error envelope, pagination defaults.
- JWT lifetime/rotation settings, OpenAPI schema/docs routes authenticated.
- Docker/Compose for web/worker/beat/PostgreSQL/Redis, GitHub Actions CI, Ruff/pre-commit, pytest harness.

## Honest limits

- Docker/PostgreSQL/Redis were not available in the local verification environment, so Compose runtime and PostgreSQL migration/RLS evidence must be captured in CI or a Docker-capable environment before Phase 0 is declared fully verified.
- DB-001 to DB-008 remain DESIGNED in the RTM until PostgreSQL-backed evidence exists; Phase 0 code is foundation only.
- No tenant business feature is implemented in Phase 0.

## Local verification results

- Django version installed: 5.2.20
- Ruff check: passed
- Ruff format check: passed
- Django system check (test settings): passed, 0 issues
- Empty test DB migrations: passed on SQLite test settings
- OpenAPI schema generation/validation: passed
- Pytest: 4 passed
