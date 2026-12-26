import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from .models import AccountActionToken

User = get_user_model()
logger = logging.getLogger("security.auth")


def _audit(action, user=None):
    from apps.audit_logs.services import record_auth_audit

    record_auth_audit(action=action, actor_user=user)


def validate_password_or_400(password, user=None):
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"password": exc.messages}) from exc


ACTIVATION_TTL = timedelta(hours=24)
RESET_TTL = timedelta(hours=1)


def normalize_email(email):
    return email.strip().lower()


def hash_token(raw_token):
    return hashlib.sha256(raw_token.encode()).hexdigest()


def issue_action_token(user, purpose, requested_ip=None):
    ttl = ACTIVATION_TTL if purpose == AccountActionToken.Purpose.ACTIVATION else RESET_TTL
    AccountActionToken.objects.filter(
        user=user, purpose=purpose, status=AccountActionToken.Status.PENDING
    ).update(status=AccountActionToken.Status.SUPERSEDED)
    raw_token = secrets.token_urlsafe(48)
    AccountActionToken.objects.create(
        user=user,
        purpose=purpose,
        token_hash=hash_token(raw_token),
        expires_at=timezone.now() + ttl,
        requested_ip=requested_ip,
    )
    return raw_token


def send_action_email(user, purpose, raw_token):
    # Raw token travels only inside the Fernet-encrypted Celery payload;
    # it is never stored or logged in plaintext.
    from apps.notifications.services import send_email

    path = "activate" if purpose == AccountActionToken.Purpose.ACTIVATION else "password-reset"
    link = f"{settings.PUBLIC_BASE_URL}/{path}?token={raw_token}"
    subject = "Activate your account" if path == "activate" else "Reset your password"
    send_email(
        recipient_email=user.email,
        recipient=user,
        template=path,
        subject=subject,
        body=f"Use this link: {link}",
    )


def queue_action_email(user, purpose, raw_token):
    send_action_email(user, purpose, raw_token)


@transaction.atomic
def register_user(email, password, display_name="", requested_ip=None):
    email = normalize_email(email)
    if User.objects.filter(email__iexact=email).exists():
        raise serializers.ValidationError({"email": ["An account with this email already exists."]})
    user = User(email=email, display_name=display_name.strip())
    validate_password_or_400(password, user=user)
    user.set_password(password)
    user.save()
    raw_token = issue_action_token(user, AccountActionToken.Purpose.ACTIVATION, requested_ip)
    queue_action_email(user, AccountActionToken.Purpose.ACTIVATION, raw_token)
    _audit("auth.registered", user)
    return user


def consume_action_token(raw_token, purpose):
    token = (
        AccountActionToken.objects.select_related("user")
        .filter(token_hash=hash_token(raw_token), purpose=purpose)
        .first()
    )
    if token is None or token.status != AccountActionToken.Status.PENDING:
        raise serializers.ValidationError({"token": ["Invalid or already used token."]})
    if token.expires_at <= timezone.now():
        token.status = AccountActionToken.Status.EXPIRED
        token.save(update_fields=["status"])
        raise serializers.ValidationError({"token": ["Token has expired."]})
    return token


@transaction.atomic
def activate_account(raw_token):
    token = consume_action_token(raw_token, AccountActionToken.Purpose.ACTIVATION)
    user = token.user
    user.is_email_verified = True
    user.email_verified_at = timezone.now()
    user.save(update_fields=["is_email_verified", "email_verified_at", "updated_at"])
    token.status = AccountActionToken.Status.CONSUMED
    token.consumed_at = timezone.now()
    token.save(update_fields=["status", "consumed_at"])
    _audit("auth.email_activated", user)
    return user


@transaction.atomic
def resend_activation(email, requested_ip=None):
    user = User.objects.filter(email__iexact=normalize_email(email)).first()
    if user and user.is_active and not user.is_email_verified:
        raw_token = issue_action_token(user, AccountActionToken.Purpose.ACTIVATION, requested_ip)
        queue_action_email(user, AccountActionToken.Purpose.ACTIVATION, raw_token)
        logger.info("auth.activation_resent user_id=%s", user.id)


def authenticate_user(email, password):
    user = User.objects.filter(email__iexact=normalize_email(email)).first()
    if user is None:
        User().set_password(password)  # timing equalization for unknown email
        logger.info("auth.login_failed")
        return None, "invalid"
    if not user.check_password(password):
        _audit("auth.login_failed", user)
        return None, "invalid"
    if not user.is_active:
        return None, "deactivated"
    if not user.is_email_verified:
        return None, "unverified"
    user.last_login_at = timezone.now()
    user.save(update_fields=["last_login_at", "updated_at"])
    _audit("auth.login_succeeded", user)
    return user, None


def issue_token_pair(user):
    refresh = RefreshToken.for_user(user)
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "token_type": "Bearer",
        "expires_in": int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
    }


def revoke_all_refresh_tokens(user):
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


@transaction.atomic
def request_password_reset(email, requested_ip=None):
    user = User.objects.filter(email__iexact=normalize_email(email), is_active=True).first()
    if user:
        raw_token = issue_action_token(
            user, AccountActionToken.Purpose.PASSWORD_RESET, requested_ip
        )
        queue_action_email(user, AccountActionToken.Purpose.PASSWORD_RESET, raw_token)
        logger.info("auth.password_reset_requested user_id=%s", user.id)


@transaction.atomic
def confirm_password_reset(token, new_password):
    token = consume_action_token(token, AccountActionToken.Purpose.PASSWORD_RESET)
    user = token.user
    validate_password_or_400(new_password, user=user)
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    token.status = AccountActionToken.Status.CONSUMED
    token.consumed_at = timezone.now()
    token.save(update_fields=["status", "consumed_at"])
    revoke_all_refresh_tokens(user)
    _audit("auth.password_reset_completed", user)
    return user


@transaction.atomic
def change_password(user, current_password, new_password):
    if not user.check_password(current_password):
        raise serializers.ValidationError({"current_password": ["Current password is incorrect."]})
    if current_password == new_password:
        raise serializers.ValidationError({"new_password": ["New password must be different."]})
    validate_password_or_400(new_password, user=user)
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])
    revoke_all_refresh_tokens(user)
    _audit("auth.password_changed", user)


@transaction.atomic
def deactivate_account(user, password, reason=""):
    if not user.check_password(password):
        raise serializers.ValidationError({"password": ["Password is incorrect."]})
    from apps.memberships.models import Membership

    if Membership.objects.filter(
        user=user,
        role=Membership.Role.OWNER,
        status=Membership.Status.ACTIVE,
        organization__status="active",
    ).exists():
        raise serializers.ValidationError(
            {"detail": ["Transfer ownership before deactivating your account."]}
        )
    user.is_active = False
    user.deactivated_at = timezone.now()
    user.deactivation_reason = reason or None
    user.save(update_fields=["is_active", "deactivated_at", "deactivation_reason", "updated_at"])
    revoke_all_refresh_tokens(user)
    _audit("auth.account_deactivated", user)
    return user
