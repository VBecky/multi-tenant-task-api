"""PostgreSQL defence-in-depth: composite tenant FKs, RLS, roles/grants.

No-op on SQLite (local unit tests). On PostgreSQL this migration:
- adds composite FKs so membership references cannot cross organizations
  (TASK-015 and equivalents), even via direct SQL / ORM misuse;
- enables + FORCES row-level security on tenant tables, keyed to
  transaction-local settings set by apps.common.db_context;
- creates restricted roles: task_api_app (runtime, NOBYPASSRLS) and
  task_api_migration (schema owner role). The runtime login user must be a
  member of task_api_app only, never owner/superuser/BYPASSRLS;
- revokes UPDATE/DELETE on audit_logs from the app role (append-only).
"""

from django.db import migrations

COMPOSITE_FKS = [
    # (constraint, table, columns, ref_table, ref_columns)
    ("task_creator_same_org_fk", "tasks", "organization_id, creator_id", "memberships", "organization_id, id"),
    ("task_assignee_same_org_fk", "tasks", "organization_id, assignee_id", "memberships", "organization_id, id"),
    ("task_completed_by_same_org_fk", "tasks", "organization_id, completed_by_id", "memberships", "organization_id, id"),
    ("task_deleted_by_same_org_fk", "tasks", "organization_id, deleted_by_id", "memberships", "organization_id, id"),
    ("invitation_invited_by_same_org_fk", "invitations", "organization_id, invited_by_id", "memberships", "organization_id, id"),
    ("invitation_accepted_membership_same_org_fk", "invitations", "organization_id, accepted_membership_id", "memberships", "organization_id, id"),
    ("audit_actor_membership_same_org_fk", "audit_logs", "organization_id, actor_membership_id", "memberships", "organization_id, id"),
    ("reminder_task_same_org_fk", "reminder_deliveries", "organization_id, task_id", "tasks", "organization_id, id"),
    ("reminder_recipient_same_org_fk", "reminder_deliveries", "organization_id, recipient_membership_id", "memberships", "organization_id, id"),
]

CTX_ORG = "nullif(current_setting('app.current_organization_id', true), '')::uuid"
CTX_USER = "nullif(current_setting('app.current_user_id', true), '')::uuid"
CTX_EMAIL = "lower(coalesce(current_setting('app.current_user_email', true), ''))"
PLATFORM = "coalesce(current_setting('app.platform_admin', true), 'false') = 'true'"
SYSTEM = "coalesce(current_setting('app.system_job', true), 'false') = 'true'"

# table -> policy predicate (USING and WITH CHECK)
POLICIES = {
    "organizations": (
        f"id = {CTX_ORG} OR created_by_id = {CTX_USER} OR {PLATFORM} OR {SYSTEM} "
        f"OR EXISTS (SELECT 1 FROM memberships m WHERE m.organization_id = organizations.id "
        f"AND m.user_id = {CTX_USER})"
    ),
    "memberships": f"organization_id = {CTX_ORG} OR user_id = {CTX_USER} OR {SYSTEM}",
    "invitations": (
        f"organization_id = {CTX_ORG} OR lower(email) = {CTX_EMAIL} OR {SYSTEM}"
    ),
    "tasks": f"organization_id = {CTX_ORG} OR {SYSTEM}",
    "audit_logs": (
        f"organization_id = {CTX_ORG} OR actor_user_id = {CTX_USER} OR {SYSTEM}"
    ),
    "reminder_deliveries": f"organization_id = {CTX_ORG} OR {SYSTEM}",
}


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cur:
        # --- roles (idempotent) ---
        cur.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'task_api_app') THEN
                    CREATE ROLE task_api_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'task_api_migration') THEN
                    CREATE ROLE task_api_migration NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                END IF;
            END $$;
            ALTER ROLE task_api_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
            ALTER ROLE task_api_migration NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
            """
        )
        # --- composite FKs ---
        for name, table, cols, ref_table, ref_cols in COMPOSITE_FKS:
            cur.execute(
                f"""
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}') THEN
                        ALTER TABLE {table} ADD CONSTRAINT {name}
                            FOREIGN KEY ({cols}) REFERENCES {ref_table} ({ref_cols})
                            ON DELETE RESTRICT DEFERRABLE INITIALLY IMMEDIATE;
                    END IF;
                END $$;
                """
            )
        cur.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'audit_membership_requires_org') THEN
                    ALTER TABLE audit_logs ADD CONSTRAINT audit_membership_requires_org
                        CHECK (actor_membership_id IS NULL OR organization_id IS NOT NULL);
                END IF;
            END $$;
            """
        )
        # --- RLS ---
        for table, predicate in POLICIES.items():
            cur.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            cur.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            cur.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            cur.execute(
                f"CREATE POLICY tenant_isolation ON {table} "
                f"USING ({predicate}) WITH CHECK ({predicate})"
            )
        # --- grants: least privilege for runtime role ---
        cur.execute(
            """
            REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO task_api_app;
            GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO task_api_app;
            REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM task_api_app;
            REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM PUBLIC;
            GRANT SELECT, INSERT ON audit_logs TO task_api_app;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO task_api_app;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public
                GRANT USAGE, SELECT ON SEQUENCES TO task_api_app;
            """
        )


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cur:
        for table in POLICIES:
            cur.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            cur.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            cur.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        for name, table, *_ in COMPOSITE_FKS:
            cur.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}")
        cur.execute(
            "ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS audit_membership_requires_org"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0001_initial"),
        ("accounts", "0001_initial"),
        ("organizations", "0001_initial"),
        ("memberships", "0001_initial"),
        ("invitations", "0001_initial"),
        ("tasks", "0002_medium_completed"),
        ("audit_logs", "0001_initial"),
        ("notifications", "0001_initial"),
    ]
    operations = [migrations.RunPython(forwards, backwards)]
