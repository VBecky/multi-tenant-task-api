import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from apps.common.db_context import set_db_context, set_user_context
from apps.common.idempotency import replay_if_seen, store_response
from apps.common.tenant import get_membership, paginate, require_verified
from apps.memberships.models import Membership
from apps.notifications.services import send_email
from apps.organizations.models import Organization
from apps.organizations.serializers import MembershipSerializer

from .models import Invitation
from .serializers import InvitationCreateSerializer, InvitationSerializer, InvitationTokenSerializer

OWNER_ADMIN = [Membership.Role.OWNER, Membership.Role.ADMIN]


def hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def create_invitation(actor, email, role):
    email = email.strip().lower()
    if Membership.objects.filter(
        organization=actor.organization, user__email__iexact=email, status=Membership.Status.ACTIVE
    ).exists():
        raise serializers.ValidationError({"email": ["User is already an active member."]})
    Invitation.objects.filter(
        organization=actor.organization, email__iexact=email, status=Invitation.Status.PENDING
    ).update(status=Invitation.Status.SUPERSEDED)
    raw = secrets.token_urlsafe(48)
    invitation = Invitation.objects.create(
        organization=actor.organization,
        email=email,
        intended_role=role,
        token_hash=hash_token(raw),
        expires_at=timezone.now() + timedelta(days=7),
        invited_by=actor,
    )
    link = f"{settings.PUBLIC_BASE_URL}/invitations/accept?token={raw}"
    send_email(
        recipient_email=email,
        organization=actor.organization,
        template="invitation",
        subject=f"Invitation to {actor.organization.name}",
        body=f"You were invited to {actor.organization.name}. Accept: {link}",
    )
    return invitation


class InvitationListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationSerializer

    def get(self, request, organization_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        qs = Invitation.objects.filter(organization=actor.organization).order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return paginate(request, qs, InvitationSerializer)

    @transaction.atomic
    def post(self, request, organization_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        serializer = InvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = create_invitation(
            actor, serializer.validated_data["email"], serializer.validated_data["intended_role"]
        )
        record_audit(
            action="invitation.created",
            resource_type="invitation",
            resource_id=invitation.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            new_values={"email": invitation.email, "intended_role": invitation.intended_role},
            request=request,
        )
        return Response(InvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


class InvitationCancelView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationSerializer

    @transaction.atomic
    def post(self, request, organization_id, invitation_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        invitation = get_object_or_404(
            Invitation, id=invitation_id, organization=actor.organization
        )
        if invitation.status != Invitation.Status.PENDING:
            raise serializers.ValidationError(
                {"detail": ["Only pending invitations can be cancelled."]}
            )
        invitation.status = Invitation.Status.CANCELLED
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=["status", "responded_at", "updated_at"])
        record_audit(
            action="invitation.cancelled",
            resource_type="invitation",
            resource_id=invitation.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            request=request,
        )
        return Response(InvitationSerializer(invitation).data)


class InvitationResendView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationSerializer

    @transaction.atomic
    def post(self, request, organization_id, invitation_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        old = get_object_or_404(Invitation, id=invitation_id, organization=actor.organization)
        if old.status not in {Invitation.Status.PENDING, Invitation.Status.EXPIRED}:
            raise serializers.ValidationError(
                {"detail": ["Only pending/expired invitations can be resent."]}
            )
        invitation = create_invitation(actor, old.email, old.intended_role)
        record_audit(
            action="invitation.resent",
            resource_type="invitation",
            resource_id=invitation.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            request=request,
        )
        return Response(InvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


def get_pending_invitation(raw, user=None):
    if user is not None:
        set_user_context(user)
    invitation = Invitation.objects.select_for_update().filter(token_hash=hash_token(raw)).first()
    if invitation is None or invitation.status != Invitation.Status.PENDING:
        raise serializers.ValidationError({"token": ["Invalid or already used invitation."]})
    if user is not None:
        set_db_context(
            user_id=user.id, organization_id=invitation.organization_id, email=user.email
        )
    if invitation.expires_at <= timezone.now():
        invitation.status = Invitation.Status.EXPIRED
        invitation.save(update_fields=["status", "updated_at"])
        raise serializers.ValidationError({"token": ["Invitation has expired."]})
    return invitation


class InvitationAcceptView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationTokenSerializer

    @transaction.atomic
    def post(self, request):
        require_verified(request)
        set_user_context(request.user)
        replay = replay_if_seen(request, "invitation-accept")
        if replay is not None:
            return replay
        serializer = InvitationTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = get_pending_invitation(serializer.validated_data["token"], request.user)
        if invitation.organization.status != Organization.Status.ACTIVE:
            raise serializers.ValidationError({"token": ["Organization is not active."]})
        existing = Membership.objects.filter(
            organization=invitation.organization, user=request.user
        ).first()
        if existing is not None and existing.status == Membership.Status.ACTIVE:
            raise serializers.ValidationError(
                {"token": ["You are already an active member of this organization."]}
            )
        if invitation.email.lower() != request.user.email.lower():
            raise serializers.ValidationError(
                {"token": ["Invitation email does not match your verified email."]}
            )
        membership, created = Membership.objects.get_or_create(
            organization=invitation.organization,
            user=request.user,
            defaults={"role": invitation.intended_role, "status": Membership.Status.ACTIVE},
        )
        if not created:
            membership.role = invitation.intended_role
            membership.status = Membership.Status.ACTIVE
            membership.removed_at = None
            membership.left_at = None
            membership.save(update_fields=["role", "status", "removed_at", "left_at", "updated_at"])
        invitation.status = Invitation.Status.ACCEPTED
        invitation.accepted_by = request.user
        invitation.accepted_membership = membership
        invitation.responded_at = timezone.now()
        invitation.save(
            update_fields=[
                "status",
                "accepted_by",
                "accepted_membership",
                "responded_at",
                "updated_at",
            ]
        )
        record_audit(
            action="invitation.accepted",
            resource_type="invitation",
            resource_id=invitation.id,
            organization=invitation.organization,
            actor_user=request.user,
            actor_membership=membership,
            request=request,
        )
        body = MembershipSerializer(membership).data
        store_response(
            request,
            "invitation-accept",
            201,
            body,
            organization=invitation.organization,
            resource_id=membership.id,
        )
        return Response(body, status=status.HTTP_201_CREATED)


class InvitationRejectView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationTokenSerializer

    @transaction.atomic
    def post(self, request):
        serializer = InvitationTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = get_pending_invitation(serializer.validated_data["token"], request.user)
        if invitation.email.lower() != request.user.email.lower():
            raise serializers.ValidationError(
                {"token": ["Invitation email does not match your email."]}
            )
        invitation.status = Invitation.Status.REJECTED
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=["status", "responded_at", "updated_at"])
        record_audit(
            action="invitation.rejected",
            resource_type="invitation",
            resource_id=invitation.id,
            organization=invitation.organization,
            actor_user=request.user,
            request=request,
        )
        return Response(InvitationSerializer(invitation).data)
