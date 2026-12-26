import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit_logs.models import AuditLog
from apps.memberships.models import Membership
from apps.notifications.models import ReminderDelivery
from apps.notifications.tasks import send_deadline_reminders
from apps.tasks.models import Task

User = get_user_model()
PASSWORD = "Correct-Horse-Battery-42!"


def make_user(email, name, platform=False):
    user = User.objects.create_user(email=email, password=PASSWORD, display_name=name)
    user.is_email_verified = True
    user.email_verified_at = timezone.now()
    user.is_platform_admin = platform
    user.save()
    return user


def auth_client(email):
    client = APIClient()
    response = client.post(
        "/api/v1/auth/login/", {"email": email, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 200, response.content
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
    return client


def extract_invite_token():
    match = re.search(r"token=([A-Za-z0-9_\-]+)", mail.outbox[-1].body)
    assert match
    return match.group(1)


@pytest.fixture
def people(db):
    return {
        "alice": make_user("alice@example.com", "Alice"),
        "bob": make_user("bob@example.com", "Bob"),
        "sarah": make_user("sarah@example.com", "Sarah"),
        "mallory": make_user("mallory@example.com", "Mallory"),
        "platform": make_user("platform@example.com", "Platform", platform=True),
    }


@pytest.mark.django_db
def test_alice_bob_sarah_mallory_acceptance(people):
    alice = auth_client("alice@example.com")
    bob = auth_client("bob@example.com")
    sarah = auth_client("sarah@example.com")
    mallory = auth_client("mallory@example.com")
    platform = auth_client("platform@example.com")

    org_a = alice.post(
        "/api/v1/organizations/",
        {"name": "Organization A", "timezone": "Africa/Addis_Ababa"},
        format="json",
    )
    assert org_a.status_code == 201
    org_a_id = org_a.json()["id"]
    alice_membership = org_a.json()["membership"]["id"]

    org_b = mallory.post("/api/v1/organizations/", {"name": "Organization B"}, format="json")
    org_b_id = org_b.json()["id"]
    mallory_membership = org_b.json()["membership"]["id"]

    # Invite Bob admin and Sarah member to A; wrong-email acceptance fails.
    invite_bob = alice.post(
        f"/api/v1/organizations/{org_a_id}/invitations/",
        {"email": "bob@example.com", "intended_role": "admin"},
        format="json",
    )
    assert invite_bob.status_code == 201
    bob_token = extract_invite_token()
    assert (
        sarah.post("/api/v1/invitations/accept/", {"token": bob_token}, format="json").status_code
        == 400
    )
    bob_membership = bob.post("/api/v1/invitations/accept/", {"token": bob_token}, format="json")
    assert bob_membership.status_code == 201
    bob_membership_id = bob_membership.json()["id"]

    alice.post(
        f"/api/v1/organizations/{org_a_id}/invitations/",
        {"email": "sarah@example.com", "intended_role": "member"},
        format="json",
    )
    sarah_token = extract_invite_token()
    sarah_membership = sarah.post(
        "/api/v1/invitations/accept/", {"token": sarah_token}, format="json"
    )
    assert sarah_membership.status_code == 201
    sarah_membership_id = sarah_membership.json()["id"]

    # Tenant isolation: Mallory cannot see A; Sarah cannot list invitations/audit (403).
    assert mallory.get(f"/api/v1/organizations/{org_a_id}/").status_code == 404
    assert mallory.get(f"/api/v1/organizations/{org_a_id}/tasks/").status_code == 404
    assert sarah.get(f"/api/v1/organizations/{org_a_id}/invitations/").status_code == 403
    assert sarah.get(f"/api/v1/organizations/{org_a_id}/audit-logs/").status_code == 403
    assert alice.get(f"/api/v1/organizations/{org_a_id}/audit-logs/").status_code == 200

    # Task create + TASK-015 cross-tenant assignment rejection + idempotency.
    task = sarah.post(
        f"/api/v1/organizations/{org_a_id}/tasks/",
        {"title": "Prepare report", "assignee_membership_id": sarah_membership_id},
        format="json",
        HTTP_IDEMPOTENCY_KEY="task-1",
    )
    assert task.status_code == 201
    task_id = task.json()["id"]
    replay = sarah.post(
        f"/api/v1/organizations/{org_a_id}/tasks/",
        {"title": "Prepare report", "assignee_membership_id": sarah_membership_id},
        format="json",
        HTTP_IDEMPOTENCY_KEY="task-1",
    )
    assert replay.json()["id"] == task_id
    assert Task.objects.filter(organization_id=org_a_id).count() == 1

    cross = alice.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/",
        {"assignee_membership_id": mallory_membership, "version": 1},
        format="json",
    )
    assert cross.status_code == 404

    # Member cannot edit another member's task; owner/admin can.
    other_task = bob.post(
        f"/api/v1/organizations/{org_a_id}/tasks/", {"title": "Bob task"}, format="json"
    ).json()
    assert (
        sarah.patch(
            f"/api/v1/organizations/{org_a_id}/tasks/{other_task['id']}/",
            {"title": "Hijack", "version": 1},
            format="json",
        ).status_code
        == 403
    )

    # Status machine, same-status no-op, stale version, invalid transition.
    moved = sarah.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/status/",
        {"status": "in_progress", "version": 1},
        format="json",
    )
    assert moved.status_code == 200 and moved.json()["version"] == 2
    noop = sarah.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/status/",
        {"status": "in_progress", "version": 2},
        format="json",
    )
    assert noop.status_code == 200 and noop.json()["version"] == 2
    stale = sarah.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/status/",
        {"status": "in_review", "version": 1},
        format="json",
    )
    assert stale.status_code == 409
    invalid = sarah.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/status/",
        {"status": "todo", "version": 2},
        format="json",
    )
    assert invalid.status_code == 200  # in_progress -> todo is allowed
    invalid2 = sarah.patch(
        f"/api/v1/organizations/{org_a_id}/tasks/{task_id}/status/",
        {"status": "completed", "version": 3},
        format="json",
    )
    assert invalid2.status_code == 400  # todo -> completed not allowed

    # Reminder idempotency.
    Task.objects.filter(id=task_id).update(due_at=timezone.now() + timedelta(hours=2))
    assert send_deadline_reminders() == 1
    assert send_deadline_reminders() == 0
    assert ReminderDelivery.objects.count() == 1

    # Audit completeness and secret absence.
    actions = set(
        AuditLog.objects.filter(organization_id=org_a_id).values_list("action", flat=True)
    )
    assert {
        "organization.created",
        "invitation.created",
        "invitation.accepted",
        "task.created",
    } <= actions
    assert not AuditLog.objects.filter(new_values__icontains="token").exists()

    # Platform metadata only; non-platform denied; platform cannot use tenant endpoints as member.
    assert platform.get("/api/v1/platform/organizations/").status_code == 200
    assert alice.get("/api/v1/platform/organizations/").status_code == 403
    assert platform.get(f"/api/v1/organizations/{org_a_id}/tasks/").status_code == 404
    detail = platform.get(f"/api/v1/platform/organizations/{org_a_id}/")
    assert detail.status_code == 200 and "member_count" in detail.json()

    # Ownership transfer, then former owner can leave; exactly one owner.
    transfer = alice.post(
        f"/api/v1/organizations/{org_a_id}/transfer-ownership/",
        {"membership_id": bob_membership_id},
        format="json",
    )
    assert transfer.status_code == 200
    assert (
        Membership.objects.filter(organization_id=org_a_id, role="owner", status="active").count()
        == 1
    )
    assert (
        alice.post(f"/api/v1/organizations/{org_a_id}/leave/", {}, format="json").status_code == 204
    )
    assert alice.get(f"/api/v1/organizations/{org_a_id}/").status_code == 404

    # Member removal unassigns open tasks and blocks access.
    removed = bob.delete(f"/api/v1/organizations/{org_a_id}/members/{sarah_membership_id}/")
    assert removed.status_code == 204
    assert Task.objects.get(id=task_id).assignee is None
    assert sarah.get(f"/api/v1/organizations/{org_a_id}/tasks/").status_code == 404

    # Organization deactivation/reactivation/delete confirmation.
    assert (
        bob.post(f"/api/v1/organizations/{org_a_id}/deactivate/", {}, format="json").status_code
        == 200
    )
    assert bob.get(f"/api/v1/organizations/{org_a_id}/tasks/").status_code == 404
    assert (
        bob.post(f"/api/v1/organizations/{org_a_id}/reactivate/", {}, format="json").status_code
        == 200
    )
    bad_delete = bob.delete(
        f"/api/v1/organizations/{org_a_id}/", {"confirm_name": "Wrong"}, format="json"
    )
    assert bad_delete.status_code == 400
    assert (
        bob.delete(
            f"/api/v1/organizations/{org_a_id}/", {"confirm_name": "Organization A"}, format="json"
        ).status_code
        == 204
    )
    assert bob.get(f"/api/v1/organizations/{org_a_id}/").status_code == 404
    assert org_b_id != org_a_id
    assert alice_membership != bob_membership_id
