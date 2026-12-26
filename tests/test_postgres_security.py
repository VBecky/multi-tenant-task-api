import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.audit_logs.models import AuditLog
from apps.common.db_context import set_db_context
from apps.memberships.models import Membership
from apps.organizations.models import Organization
from apps.tasks.models import Task

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL only"),
]
User = get_user_model()


def make_org(email, name):
    user = User.objects.create_user(email=email, password="Correct-Horse-Battery-42!")
    user.is_email_verified = True
    user.email_verified_at = timezone.now()
    user.save()
    set_db_context(user_id=user.id, email=email)
    org = Organization.objects.create(name=name, created_by=user)
    set_db_context(user_id=user.id, organization_id=org.id, email=email)
    membership = Membership.objects.create(organization=org, user=user, role=Membership.Role.OWNER)
    return user, org, membership


def test_rls_policies_roles_and_composite_fks_exist():
    with connection.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_policies WHERE policyname='tenant_isolation'")
        assert {r[0] for r in cur.fetchall()} == {
            "organizations",
            "memberships",
            "invitations",
            "tasks",
            "audit_logs",
            "reminder_deliveries",
        }
        cur.execute(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname IN ('task_api_app','task_api_migration')"
        )
        roles = {r[0]: r[1:] for r in cur.fetchall()}
        assert roles == {"task_api_app": (False, False), "task_api_migration": (False, False)}
        cur.execute("SELECT conname FROM pg_constraint WHERE conname LIKE '%same_org_fk'")
        assert len(cur.fetchall()) == 9
        cur.execute(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relname IN ('tasks','audit_logs','memberships')"
        )
        assert all(r[1] and r[2] for r in cur.fetchall())


def test_composite_fk_blocks_cross_org_assignment_at_db_level():
    _, org_a, alice = make_org("alice-pg@example.com", "Org A PG")
    _, _, mallory = make_org("mallory-pg@example.com", "Org B PG")
    set_db_context(organization_id=org_a.id, system=True)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Task.objects.create(
                organization=org_a, creator=alice, assignee=mallory, title="Cross tenant"
            )


def test_rls_hides_other_tenant_rows_without_context():
    _, org_a, alice = make_org("alice-rls@example.com", "Org A RLS")
    _, org_b, mallory = make_org("mallory-rls@example.com", "Org B RLS")
    set_db_context(organization_id=org_a.id, system=True)
    Task.objects.create(organization=org_a, creator=alice, title="A task")
    set_db_context(organization_id=org_b.id, system=True)
    Task.objects.create(organization=org_b, creator=mallory, title="B task")
    # Drop to the restricted runtime role (superusers bypass RLS).
    with connection.cursor() as cur:
        cur.execute("SET LOCAL ROLE task_api_app")
    set_db_context(organization_id=org_a.id)
    assert list(Task.objects.values_list("title", flat=True)) == ["A task"]
    set_db_context()
    assert Task.objects.count() == 0


def test_audit_is_append_only_for_app_role():
    user, org, membership = make_org("audit-pg@example.com", "Org Audit PG")
    set_db_context(user_id=user.id, organization_id=org.id, email=user.email)
    event = AuditLog.objects.create(
        organization=org,
        actor_user=user,
        actor_membership=membership,
        action="test.event",
        resource_type="organization",
        resource_id=org.id,
    )
    with connection.cursor() as cur:
        cur.execute("SET LOCAL ROLE task_api_app")
    with pytest.raises(Exception, match="permission denied"):
        with transaction.atomic():
            AuditLog.objects.filter(id=event.id).update(action="tampered")
    with pytest.raises(Exception, match="permission denied"):
        with transaction.atomic():
            AuditLog.objects.filter(id=event.id).delete()
