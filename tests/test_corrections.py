import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.memberships.models import Membership
from apps.tasks.models import Task

User = get_user_model()
PASSWORD = "Correct-Horse-Battery-42!"


def make_user(email):
    user = User.objects.create_user(email=email, password=PASSWORD)
    user.is_email_verified = True
    user.email_verified_at = timezone.now()
    user.save()
    return user


def client(email):
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"email": email, "password": PASSWORD}, format="json")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
    return c


@pytest.fixture
def org_setup(db):
    make_user("owner@example.com")
    make_user("member@example.com")
    owner = client("owner@example.com")
    org = owner.post("/api/v1/organizations/", {"name": "Acme"}, format="json").json()
    owner.post(
        f"/api/v1/organizations/{org['id']}/invitations/",
        {"email": "member@example.com", "intended_role": "member"},
        format="json",
    )
    token = re.search(r"token=([A-Za-z0-9_\-]+)", mail.outbox[-1].body).group(1)
    member = client("member@example.com")
    membership = member.post(
        "/api/v1/invitations/accept/",
        {"token": token},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-1",
    )
    return owner, member, org, membership.json(), token


@pytest.mark.django_db
def test_task_defaults_medium_and_completed_enum(org_setup):
    owner, _, org, _, _ = org_setup
    task = owner.post(
        f"/api/v1/organizations/{org['id']}/tasks/", {"title": "T"}, format="json"
    ).json()
    assert task["priority"] == "medium"
    assert task["status"] == "todo"
    assert Task.Priority.MEDIUM == "medium"
    assert Task.Status.COMPLETED == "completed"
    bad = owner.post(
        f"/api/v1/organizations/{org['id']}/tasks/",
        {"title": "T2", "priority": "normal"},
        format="json",
    )
    assert bad.status_code == 400
    bad2 = owner.post(
        f"/api/v1/organizations/{org['id']}/tasks/",
        {"title": "T3", "status": "completed"},
        format="json",
    )
    assert bad2.status_code == 400


@pytest.mark.django_db
def test_invitation_accept_idempotent_replay_and_no_owner_demotion(org_setup):
    owner, member, org, membership, token = org_setup
    replay = member.post(
        "/api/v1/invitations/accept/",
        {"token": token},
        format="json",
        HTTP_IDEMPOTENCY_KEY="accept-1",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == membership["id"]
    # Transfer to member, then a fresh invitation to the new owner must not demote them.
    owner.post(
        f"/api/v1/organizations/{org['id']}/transfer-ownership/",
        {"membership_id": membership["id"]},
        format="json",
        HTTP_IDEMPOTENCY_KEY="transfer-1",
    )
    replay_transfer = owner.post(
        f"/api/v1/organizations/{org['id']}/transfer-ownership/",
        {"membership_id": membership["id"]},
        format="json",
        HTTP_IDEMPOTENCY_KEY="transfer-1",
    )
    assert replay_transfer.status_code == 200
    member.post(
        f"/api/v1/organizations/{org['id']}/invitations/",
        {"email": "member@example.com", "intended_role": "member"},
        format="json",
    )
    # Already-active member invitation creation is rejected, owner intact.
    assert (
        Membership.objects.filter(organization_id=org["id"], role="owner", status="active").count()
        == 1
    )


@pytest.mark.django_db
def test_member_removal_cannot_reassign_to_removed_member(org_setup):
    owner, _, org, membership, _ = org_setup
    response = owner.delete(
        f"/api/v1/organizations/{org['id']}/members/{membership['id']}/",
        {"reassign_to_membership_id": membership["id"]},
        format="json",
    )
    assert response.status_code == 400
    assert Membership.objects.get(id=membership["id"]).status == "active"


@pytest.mark.django_db
def test_my_organizations_returns_real_memberships(org_setup):
    _, member, org, _, _ = org_setup
    response = member.get("/api/v1/users/me/organizations/")
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["organization"] == org["id"]


@pytest.mark.django_db
def test_invalid_uuid_filter_is_400_not_500(org_setup):
    owner, _, org, _, _ = org_setup
    response = owner.get(
        f"/api/v1/organizations/{org['id']}/tasks/?assignee_membership_id=not-a-uuid"
    )
    assert response.status_code == 400
