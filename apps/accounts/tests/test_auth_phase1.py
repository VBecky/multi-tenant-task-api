import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AccountActionToken
from apps.accounts.services import hash_token

User = get_user_model()
PASSWORD = "Correct-Horse-Battery-42!"


def extract_token():
    match = re.search(r"token=([A-Za-z0-9_\-]+)", mail.outbox[-1].body)
    assert match
    return match.group(1)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def verified_user(db):
    user = User.objects.create_user(
        email="alice@example.com", password=PASSWORD, display_name="Alice"
    )
    user.is_email_verified = True
    user.email_verified_at = timezone.now()
    user.save()
    return user


def login(client, email="alice@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")


@pytest.mark.django_db
def test_register_activate_login_flow(client):
    """TEST-AUTH-001/003/004"""
    response = client.post(
        "/api/v1/auth/register/",
        {"email": "Alice@Example.com", "password": PASSWORD, "display_name": "Alice"},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["email"] == "alice@example.com"
    assert "password" not in response.json()
    token = extract_token()
    stored = AccountActionToken.objects.get()
    assert stored.token_hash == hash_token(token)
    assert token not in stored.token_hash

    assert login(client).status_code == 403
    assert client.post("/api/v1/auth/activate/", {"token": token}, format="json").status_code == 200
    assert client.post("/api/v1/auth/activate/", {"token": token}, format="json").status_code == 400
    response = login(client)
    assert response.status_code == 200
    assert response.json()["token_type"] == "Bearer"
    assert response.json()["expires_in"] == 900


@pytest.mark.django_db
def test_register_duplicate_and_weak_password_rejected(client, verified_user):
    """TEST-AUTH-001-NEG/002-NEG"""
    duplicate = client.post(
        "/api/v1/auth/register/",
        {"email": "ALICE@example.com", "password": PASSWORD},
        format="json",
    )
    assert duplicate.status_code == 400
    weak = client.post(
        "/api/v1/auth/register/",
        {"email": "bob@example.com", "password": "short"},
        format="json",
    )
    assert weak.status_code == 400


@pytest.mark.django_db
def test_resend_activation_supersedes_old_and_no_enumeration(client):
    """TEST-AUTH-003/014"""
    client.post(
        "/api/v1/auth/register/",
        {"email": "sarah@example.com", "password": PASSWORD},
        format="json",
    )
    old_token = extract_token()
    known = client.post(
        "/api/v1/auth/activate/resend/", {"email": "sarah@example.com"}, format="json"
    )
    unknown = client.post(
        "/api/v1/auth/activate/resend/", {"email": "nobody@example.com"}, format="json"
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json()["detail"] == unknown.json()["detail"]
    new_token = extract_token()
    assert (
        client.post("/api/v1/auth/activate/", {"token": old_token}, format="json").status_code
        == 400
    )
    assert (
        client.post("/api/v1/auth/activate/", {"token": new_token}, format="json").status_code
        == 200
    )


@pytest.mark.django_db
def test_login_generic_failure(client, verified_user):
    """TEST-AUTH-004-NEG/014"""
    wrong = login(client, password="Wrong-Password-42!")
    unknown = login(client, email="mallory@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["message"] == unknown.json()["message"]


@pytest.mark.django_db
def test_refresh_rotation_and_logout_blacklist(client, verified_user):
    """TEST-AUTH-006/007"""
    tokens = login(client).json()
    refreshed = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert refreshed.status_code == 200
    reuse = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert reuse.status_code == 401
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {refreshed.json()['access']}")
    logout = client.post(
        "/api/v1/auth/logout/", {"refresh": refreshed.json()["refresh"]}, format="json"
    )
    assert logout.status_code == 204
    after = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": refreshed.json()["refresh"]}, format="json"
    )
    assert after.status_code == 401


@pytest.mark.django_db
def test_password_reset_revokes_refresh_and_no_enumeration(client, verified_user):
    """TEST-AUTH-008/009"""
    tokens = login(client).json()
    known = client.post(
        "/api/v1/auth/password-reset/", {"email": "alice@example.com"}, format="json"
    )
    unknown = client.post(
        "/api/v1/auth/password-reset/", {"email": "nobody@example.com"}, format="json"
    )
    assert known.status_code == unknown.status_code == 202
    assert known.json()["detail"] == unknown.json()["detail"]
    token = extract_token()
    new_password = "New-Correct-Horse-42!"
    confirm = client.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": token, "new_password": new_password},
        format="json",
    )
    assert confirm.status_code == 200
    reuse = client.post(
        "/api/v1/auth/password-reset/confirm/",
        {"token": token, "new_password": new_password},
        format="json",
    )
    assert reuse.status_code == 400
    refresh = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert refresh.status_code == 401
    assert login(client, password=new_password).status_code == 200


@pytest.mark.django_db
def test_expired_activation_token_rejected(client):
    """TEST-AUTH-003-NEG"""
    user = User.objects.create_user(email="expired@example.com", password=PASSWORD)
    token = AccountActionToken.objects.create(
        user=user,
        purpose=AccountActionToken.Purpose.ACTIVATION,
        token_hash=hash_token("expired-token"),
        expires_at=timezone.now() + timedelta(minutes=1),
    )
    AccountActionToken.objects.filter(id=token.id).update(
        created_at=timezone.now() - timedelta(hours=2),
        expires_at=timezone.now() - timedelta(minutes=1),
    )
    response = client.post("/api/v1/auth/activate/", {"token": "expired-token"}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_profile_update_allowlist_and_timezone(client, verified_user):
    """TEST-AUTH-011"""
    tokens = login(client).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    response = client.patch(
        "/api/v1/users/me/",
        {
            "display_name": "Alice A",
            "display_timezone": "Africa/Addis_Ababa",
            "is_platform_admin": True,
            "email": "evil@example.com",
        },
        format="json",
    )
    assert response.status_code == 200
    verified_user.refresh_from_db()
    assert verified_user.display_name == "Alice A"
    assert verified_user.is_platform_admin is False
    assert verified_user.email == "alice@example.com"
    bad = client.patch("/api/v1/users/me/", {"display_timezone": "Mars/Olympus"}, format="json")
    assert bad.status_code == 400


@pytest.mark.django_db
def test_password_change_and_deactivate(client, verified_user):
    """TEST-AUTH-010/012/015"""
    tokens = login(client).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    wrong = client.post(
        "/api/v1/auth/password-change/",
        {"current_password": "wrong-password-42", "new_password": "Changed-Horse-42!"},
        format="json",
    )
    assert wrong.status_code == 400
    changed = client.post(
        "/api/v1/auth/password-change/",
        {"current_password": PASSWORD, "new_password": "Changed-Horse-42!"},
        format="json",
    )
    assert changed.status_code == 200
    tokens = login(client, password="Changed-Horse-42!").json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    deactivated = client.post(
        "/api/v1/users/me/deactivate/",
        {"password": "Changed-Horse-42!", "reason": "test"},
        format="json",
    )
    assert deactivated.status_code == 200
    assert login(client, password="Changed-Horse-42!").status_code == 403
    refresh = client.post(
        "/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert refresh.status_code in {401, 403}


@pytest.mark.django_db
def test_my_organizations_empty_until_phase2(client, verified_user):
    """TEST-AUTH-016 placeholder until memberships land in Phase 2."""
    tokens = login(client).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    response = client.get("/api/v1/users/me/organizations/")
    assert response.status_code == 200
    assert response.json()["count"] == 0
