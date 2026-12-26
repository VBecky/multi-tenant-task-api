"""Role-by-action permission matrix (RBAC-006 / QA-004)."""

import pytest
from rest_framework.test import APIClient

from apps.common.db_context import set_db_context
from apps.memberships.models import Membership
from tests.factories import MembershipFactory, OrganizationFactory, TaskFactory, UserFactory

PASSWORD = "Correct-Horse-Battery-42!"


def client_for(user):
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"email": user.email, "password": PASSWORD}, format="json")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
    return c


@pytest.fixture
def matrix(db):
    set_db_context(system=True)
    owner = UserFactory()
    org = OrganizationFactory(created_by=owner)
    MembershipFactory(organization=org, user=owner, role=Membership.Role.OWNER)
    actors = {"owner": owner}
    for role in ["admin", "member"]:
        user = UserFactory()
        MembershipFactory(organization=org, user=user, role=role)
        actors[role] = user
    actors["outsider"] = UserFactory()
    platform = UserFactory(is_platform_admin=True)
    actors["platform"] = platform
    task = TaskFactory(
        organization=org,
        creator=Membership.objects.get(organization=org, user=owner),
    )
    return org, task, {name: client_for(u) for name, u in actors.items()}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "actor,expected",
    [("owner", 200), ("admin", 200), ("member", 200), ("outsider", 404), ("platform", 404)],
)
def test_matrix_list_tasks(matrix, actor, expected):
    org, _, clients = matrix
    assert clients[actor].get(f"/api/v1/organizations/{org.id}/tasks/").status_code == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "actor,expected",
    [("owner", 200), ("admin", 200), ("member", 403), ("outsider", 404), ("platform", 404)],
)
def test_matrix_audit_list(matrix, actor, expected):
    org, _, clients = matrix
    assert clients[actor].get(f"/api/v1/organizations/{org.id}/audit-logs/").status_code == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "actor,expected",
    [("owner", 201), ("admin", 201), ("member", 403), ("outsider", 404), ("platform", 404)],
)
def test_matrix_invite(matrix, actor, expected):
    org, _, clients = matrix
    r = clients[actor].post(
        f"/api/v1/organizations/{org.id}/invitations/",
        {"email": f"new-{actor}@example.com", "intended_role": "member"},
        format="json",
    )
    assert r.status_code == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "actor,expected",
    [("owner", 200), ("admin", 200), ("member", 403), ("outsider", 404), ("platform", 404)],
)
def test_matrix_edit_others_task(matrix, actor, expected):
    org, task, clients = matrix
    r = clients[actor].patch(
        f"/api/v1/organizations/{org.id}/tasks/{task.id}/",
        {"title": "Edited", "version": task.version},
        format="json",
    )
    assert r.status_code == expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    "actor,expected",
    [("owner", 403), ("admin", 403), ("member", 403), ("outsider", 403), ("platform", 200)],
)
def test_matrix_platform_orgs(matrix, actor, expected):
    _, _, clients = matrix
    assert clients[actor].get("/api/v1/platform/organizations/").status_code == expected


@pytest.mark.django_db
def test_admin_disabled(matrix):
    _, _, clients = matrix
    assert clients["owner"].get("/admin/").status_code == 404
