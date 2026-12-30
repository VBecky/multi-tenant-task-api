<div align="center">

# Multi-Tenant Task Management & Audit Log API

**Many organizations, one application, one PostgreSQL database — each tenant's data strictly isolated.**

[![CI](https://github.com/VBecky/multi-tenant-task-api/actions/workflows/ci.yml/badge.svg)](https://github.com/VBecky/multi-tenant-task-api/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![Django 5.2](https://img.shields.io/badge/Django-5.2_LTS-092E20?style=flat&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-REST_API-A30000?style=flat)](https://www.django-rest-framework.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-RLS-336791?style=flat&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Celery](https://img.shields.io/badge/Celery-Redis-37814A?style=flat&logo=celery&logoColor=white)](https://docs.celeryq.dev/)
[![Tests](https://img.shields.io/badge/tests-50_PostgreSQL_passing-success?style=flat)](#testing-and-verification)

[Quickstart](#getting-started) · [Architecture](#architecture) · [API](#api-overview) · [Docs](#documentation) · [Portfolio](https://bekuma-biranu.vercel.app)

</div>

A production-style backend API where many organizations (tenants) share one application and one PostgreSQL database, while each organization's data stays strictly isolated from every other organization. Built with **Python, Django 5.2 LTS, Django REST Framework, and PostgreSQL**, with JWT authentication, role-based access control (RBAC), invitations, task management, an append-only audit log, and background email notifications with Celery and Redis.

| PostgreSQL suite | SQLite suite | CI | Requirements |
| :---: | :---: | :---: | :---: |
| **50 passing** (restricted app role) | **46 passing** | GitHub Actions · PostgreSQL + Docker build | **175** spec-first, traceability matrix |

> [!NOTE]
> **Why this project exists:** in a multi-tenant SaaS product, one tenant must never see or change another tenant's data. This API enforces that rule at three levels — the API, the application logic, and the database itself — so a single bug in one layer does not expose another organization's data.

## Highlights

| Area | What is implemented |
| --- | --- |
| **Organizations & memberships** | Create an organization, invite members by email, manage roles, transfer ownership, leave, deactivate, reactivate |
| **RBAC** | `owner`, `admin`, `member` roles per organization, plus a separate platform-admin role |
| **Task management** | Assign, edit, track with priorities, statuses, due dates, overdue detection, optimistic locking (`version`) |
| **Secure invitations** | Hashed, single-use, expiring tokens matched to the invited email |
| **Append-only audit log** | Written in the same transaction as the change; the runtime DB role can only `SELECT`/`INSERT` audit rows |
| **Authentication** | Email registration + activation, JWT with rotation/blacklisting, logout, password reset/change |
| **Background jobs** | Celery + Redis email notifications and deadline reminders; sensitive payloads encrypted before queueing |
| **Platform administration** | Separate audited admin surface; platform admins get no tenant task data through the tenant API |
| **API docs & health** | OpenAPI/Swagger via drf-spectacular; `/health/` and `/health/ready/` endpoints |

## How tenant isolation works

Tenant data is protected by defence in depth:

1. **Tenant context in the URL.** Tenant resources live under `/api/v1/organizations/{organization_id}/...`. Every request first checks that the signed-in user is an active member. Non-members receive a generic `404`, so the API does not reveal whether another organization exists.
2. **RBAC in the application.** Owners and admins manage members, invitations, and the audit log. Members work with tasks but cannot invite people, read the organization audit log, or edit other people's tasks.
3. **PostgreSQL Row-Level Security (RLS).** Enabled and **forced** on tenant tables, with tenant context set per transaction so connection pooling cannot leak context between requests.
4. **Composite tenant foreign keys.** References such as a task's assignee are stored as `(organization_id, assignee_id)` pairs — assigning a task to another organization's member fails at the database level, even if the API layer is bypassed.
5. **Restricted database roles.** Migrations run as a migration role; web app and workers run as a restricted role (`NOSUPERUSER`, `NOBYPASSRLS`, not the table owner), so the application cannot bypass RLS.

## Tech stack

| Area | Technology |
| --- | --- |
| Language | Python 3.12+ |
| Web framework | Django 5.2 LTS, Django REST Framework |
| Database | PostgreSQL 17 (shared schema, row-level tenant isolation) |
| Authentication | Simple JWT (access + rotating refresh tokens, blacklist) |
| Background jobs | Celery + Redis |
| API docs | drf-spectacular (OpenAPI / Swagger UI) |
| Server | Gunicorn |
| Testing | pytest, pytest-django, factory-boy |
| Code quality | Ruff, pre-commit, GitHub Actions CI |
| Deployment | Docker, Docker Compose |

## Architecture

```mermaid
flowchart LR
    Client[API client] -->|HTTPS + JWT| Web[Django / DRF API]
    Web -->|restricted app role<br/>forced RLS| DB[(PostgreSQL)]
    Web -->|queue email + reminders| Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Beat[Celery beat] -->|hourly reminders| Redis
    Worker -->|restricted app role| DB
    Migrate[Migration job<br/>migration role] -->|schema changes only| DB
```

The codebase is a modular monolith: each domain area is its own Django app with its own models, serializers, views, and services.

```text
apps/
  accounts/       registration, activation, login, JWT, profile
  organizations/  organizations, members, ownership transfer
  memberships/    membership and role model
  invitations/    email invitations and acceptance
  tasks/          task CRUD, assignment, status workflow
  audit_logs/     append-only audit log and activity views
  notifications/  Celery email tasks and deadline reminders
  platform/       platform-admin endpoints
  common/         tenant context, RLS helpers, pagination, errors, health
config/           settings (base/dev/prod/test), URLs, Celery app
docs/             requirements, architecture, security, operations, RTM
tests/            acceptance, RBAC matrix, and PostgreSQL security tests
```

## API overview

All tenant and account endpoints are under `/api/v1/`. Authenticated requests use a JWT bearer token: `Authorization: Bearer <access_token>`

| Area | Example endpoints |
| --- | --- |
| Auth | `POST /auth/register/`, `POST /auth/activate/`, `POST /auth/login/`, `POST /auth/token/refresh/`, `POST /auth/logout/`, `POST /auth/password-reset/` |
| Profile | `GET/PATCH /users/me/`, `GET /users/me/organizations/`, `GET /users/me/activity/` |
| Organizations | `GET/POST /organizations/`, `GET/PATCH/DELETE /organizations/{id}/`, `POST /organizations/{id}/transfer-ownership/`, `POST /organizations/{id}/leave/` |
| Members | `GET /organizations/{id}/members/`, `PATCH/DELETE /organizations/{id}/members/{membership_id}/` |
| Invitations | `GET/POST /organizations/{id}/invitations/`, `POST /invitations/accept/`, `POST /invitations/reject/` |
| Tasks | `GET/POST /organizations/{id}/tasks/`, `GET/PATCH/DELETE /organizations/{id}/tasks/{task_id}/`, `POST /organizations/{id}/tasks/{task_id}/status/` |
| Audit log | `GET /organizations/{id}/audit-logs/`, `GET /organizations/{id}/audit-logs/{audit_log_id}/` |
| Platform admin | `GET /platform/organizations/`, `GET /platform/users/` and deactivate/reactivate actions |
| Docs & health | `GET /api/v1/schema/`, `GET /api/v1/docs/`, `GET /health/`, `GET /health/ready/` |

Full request/response details: OpenAPI schema and [`docs/requirements/rest-api-specification.md`](docs/requirements/rest-api-specification.md).

### Example flow

```bash
# 1. Log in (after registering and activating the account by email)
curl -X POST http://localhost:8000/api/v1/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "your-password"}'

# 2. Create an organization (you become its owner)
curl -X POST http://localhost:8000/api/v1/organizations/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"name": "Acme Team", "timezone": "UTC"}'

# 3. Create a task inside that organization
curl -X POST http://localhost:8000/api/v1/organizations/<organization_id>/tasks/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"title": "Prepare release notes", "priority": "high"}'
```

## Getting started

### Option 1: Docker Compose (recommended)

Requirements: Docker with the Compose plugin.

```bash
git clone https://github.com/VBecky/multi-tenant-task-api.git
cd multi-tenant-task-api

# Run database migrations as the migration role and grant the app role
docker compose --profile release run --rm migrate

# Start the API, Celery worker, Celery beat, PostgreSQL, and Redis
docker compose up --build
```

Then check readiness: `curl http://localhost:8000/health/ready/`

The Compose defaults are for local development only. Set real secrets and passwords through environment variables before using this anywhere else.

### Option 2: Local Python (tests and development)

Requirements: Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
```

The default test run uses SQLite for fast unit/API tests. The PostgreSQL security tests (RLS, composite foreign keys, restricted-role permissions) run against a real PostgreSQL database:

```bash
pip install pgserver             # embedded PostgreSQL, no Docker needed
python scripts/run_postgres_tests.py
```

## Configuration

Configuration is read from environment variables — see [`.env.example`](.env.example) for the full list.

| Variable | Purpose |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev`, `config.settings.prod`, or `config.settings.test` |
| `DJANGO_SECRET_KEY` | Django secret key (required outside local development) |
| `DJANGO_DEBUG` | `true` only for local development |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hostnames |
| `DATABASE_URL` | PostgreSQL connection URL for the restricted app role |
| `REDIS_URL` / `CELERY_BROKER_URL` | Redis cache and Celery broker |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins |
| `PUBLIC_BASE_URL` | Public base URL used in email links |
| `SENTRY_DSN` | Optional error reporting |

Never run the web app or workers with the migration or superuser database role; they must use the restricted app role so RLS always applies. See [`docs/operations.md`](docs/operations.md).

## Testing and verification

Built against a written specification of **175 requirements**, tracked in a [requirements traceability matrix](docs/requirements-traceability-matrix.md) mapping every requirement to its implementation and test evidence.

| Suite | Result |
| --- | --- |
| **Real PostgreSQL** (restricted app role) | **50 passed** — cross-tenant RLS hiding, composite FK rejection, audit-log update/delete denial |
| **SQLite** (fast unit/API) | **46 passed**, 4 skipped (PostgreSQL-only security tests) |
| **RBAC matrix** | Owner/admin/member/outsider/platform-admin verified per action (outsiders `404` on tenant data, members `403` on invitations/audit log) |
| **Quality gates** | Ruff, Django checks, migration checks, OpenAPI validation |
| **CI** | GitHub Actions against PostgreSQL as the restricted app role, dependency auditing, Docker build |

## Documentation

| Document | Contents |
| --- | --- |
| [`docs/requirements/`](docs/requirements/) | Full specification package: requirements, architecture, database design, REST API spec, security, testing, deployment |
| [`docs/requirements-traceability-matrix.md`](docs/requirements-traceability-matrix.md) | Evidence for all 175 requirements |
| [`docs/final-implementation-report.md`](docs/final-implementation-report.md) | What was implemented and how it was verified |
| [`docs/operations.md`](docs/operations.md) | Database roles, deployment, backup/restore, retention |

## Scope & next steps

This project demonstrates multi-tenant SaaS design, database-level security, and specification-driven development with test evidence — built production-style throughout (restricted DB role, forced RLS, encrypted queued payloads, CI against real PostgreSQL). Deployment is configuration: hosting, an email provider, and environment secrets (see [`docs/operations.md`](docs/operations.md)). Next steps for a hosted launch: load testing and a penetration test against the target environment.

---

<div align="center">

**Bekuma Biranu** — Python Backend Developer · Engineering Student at AASTU

[Portfolio](https://bekuma-biranu.vercel.app) · [LinkedIn](https://www.linkedin.com/in/bekuma-biranu/) · [GitHub](https://github.com/VBecky)

More backend systems: [Webhook Payment Ledger](https://github.com/VBecky/webhook-payment-ledger) · [Async Document Pipeline](https://github.com/VBecky/async-document-pipeline) · [E-commerce Order API](https://github.com/VBecky/ecommerce-order-api)

</div>
