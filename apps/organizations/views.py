from datetime import timedelta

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
from apps.tasks.models import Task

from .models import Organization
from .serializers import (
    DeleteOrganizationSerializer,
    MembershipSerializer,
    OrganizationPatchSerializer,
    OrganizationSerializer,
    OrganizationWriteSerializer,
    ReasonSerializer,
    RoleChangeSerializer,
    TransferOwnershipSerializer,
)

OWNER_ADMIN = [Membership.Role.OWNER, Membership.Role.ADMIN]


def unassign_open_tasks(membership, reassign_to=None):
    Task.objects.filter(
        organization=membership.organization,
        assignee=membership,
        deleted_at__isnull=True,
    ).exclude(status__in=[Task.Status.COMPLETED, Task.Status.CANCELLED]).update(
        assignee=reassign_to, version=models_version_increment()
    )


def models_version_increment():
    from django.db.models import F

    return F("version") + 1


class OrganizationListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OrganizationSerializer

    def get(self, request):
        set_user_context(request.user)
        memberships = (
            Membership.objects.select_related("organization", "user")
            .filter(user=request.user, status=Membership.Status.ACTIVE)
            .exclude(organization__status=Organization.Status.DELETED)
            .order_by("-created_at")
        )
        return paginate(request, memberships, MembershipSerializer)

    @transaction.atomic
    def post(self, request):
        require_verified(request)
        set_user_context(request.user)
        serializer = OrganizationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = Organization.objects.create(created_by=request.user, **serializer.validated_data)
        set_db_context(user_id=request.user.id, organization_id=org.id, email=request.user.email)
        membership = Membership.objects.create(
            organization=org, user=request.user, role=Membership.Role.OWNER
        )
        record_audit(
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            actor_membership=membership,
            new_values={"name": org.name, "timezone": org.timezone},
            request=request,
        )
        data = OrganizationSerializer(org).data
        data["membership"] = MembershipSerializer(membership).data
        return Response(data, status=status.HTTP_201_CREATED)


class OrganizationDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OrganizationSerializer

    def get(self, request, organization_id):
        membership = get_membership(request, organization_id, allow_deactivated_org=True)
        if (
            membership.organization.status == Organization.Status.DEACTIVATED
            and membership.role != Membership.Role.OWNER
        ):
            from rest_framework.exceptions import NotFound

            raise NotFound()
        data = OrganizationSerializer(membership.organization).data
        data["membership"] = MembershipSerializer(membership).data
        return Response(data)

    @transaction.atomic
    def patch(self, request, organization_id):
        membership = get_membership(request, organization_id, roles=OWNER_ADMIN)
        serializer = OrganizationPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = membership.organization
        old = {k: getattr(org, k) for k in serializer.validated_data}
        for k, v in serializer.validated_data.items():
            setattr(org, k, v)
        org.save(update_fields=[*serializer.validated_data.keys(), "updated_at"])
        record_audit(
            action="organization.updated",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            actor_membership=membership,
            old_values=old,
            new_values=serializer.validated_data,
            request=request,
        )
        return Response(OrganizationSerializer(org).data)

    @transaction.atomic
    def delete(self, request, organization_id):
        membership = get_membership(
            request, organization_id, roles=[Membership.Role.OWNER], allow_deactivated_org=True
        )
        serializer = DeleteOrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = membership.organization
        if serializer.validated_data["confirm_name"] != org.name:
            raise serializers.ValidationError(
                {"confirm_name": ["Organization name does not match."]}
            )
        org.status = Organization.Status.DELETED
        org.deleted_at = timezone.now()
        org.purge_after_at = org.deleted_at + timedelta(days=90)
        org.save(update_fields=["status", "deleted_at", "purge_after_at", "updated_at"])
        record_audit(
            action="organization.deleted",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            actor_membership=membership,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class OrganizationDeactivateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReasonSerializer

    @transaction.atomic
    def post(self, request, organization_id):
        membership = get_membership(request, organization_id, roles=[Membership.Role.OWNER])
        org = membership.organization
        org.status = Organization.Status.DEACTIVATED
        org.deactivated_at = timezone.now()
        org.save(update_fields=["status", "deactivated_at", "updated_at"])
        record_audit(
            action="organization.deactivated",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            actor_membership=membership,
            request=request,
        )
        return Response(OrganizationSerializer(org).data)


class OrganizationReactivateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReasonSerializer

    @transaction.atomic
    def post(self, request, organization_id):
        membership = get_membership(
            request, organization_id, roles=[Membership.Role.OWNER], allow_deactivated_org=True
        )
        org = membership.organization
        if org.status == Organization.Status.DELETED:
            raise serializers.ValidationError(
                {"detail": ["Deleted organization cannot be reactivated."]}
            )
        org.status = Organization.Status.ACTIVE
        org.deactivated_at = None
        org.save(update_fields=["status", "deactivated_at", "updated_at"])
        record_audit(
            action="organization.reactivated",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            actor_membership=membership,
            request=request,
        )
        return Response(OrganizationSerializer(org).data)


class TransferOwnershipView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TransferOwnershipSerializer

    @transaction.atomic
    def post(self, request, organization_id):
        membership = get_membership(request, organization_id)
        replay = replay_if_seen(request, f"transfer-ownership:{organization_id}")
        if replay is not None:
            return replay
        if membership.role != Membership.Role.OWNER:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Only the owner can transfer ownership.")
        serializer = TransferOwnershipSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = get_object_or_404(
            Membership.objects.select_for_update(),
            id=serializer.validated_data["membership_id"],
            organization=membership.organization,
            status=Membership.Status.ACTIVE,
        )
        membership = Membership.objects.select_for_update().get(id=membership.id)
        if target.id == membership.id:
            raise serializers.ValidationError({"membership_id": ["Target is already owner."]})
        if not target.user.is_active or not target.user.is_email_verified:
            raise serializers.ValidationError(
                {"membership_id": ["Target must be active and verified."]}
            )
        membership.role = Membership.Role.ADMIN
        membership.save(update_fields=["role", "updated_at"])
        target.role = Membership.Role.OWNER
        target.save(update_fields=["role", "updated_at"])
        record_audit(
            action="organization.ownership_transferred",
            resource_type="organization",
            resource_id=membership.organization_id,
            organization=membership.organization,
            actor_user=request.user,
            actor_membership=membership,
            old_values={"owner_membership_id": str(membership.id)},
            new_values={"new_owner_membership_id": str(target.id)},
            request=request,
        )
        body = MembershipSerializer(target).data
        store_response(
            request,
            f"transfer-ownership:{organization_id}",
            200,
            body,
            organization=membership.organization,
            resource_id=target.id,
        )
        return Response(body)


class LeaveOrganizationView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReasonSerializer

    @transaction.atomic
    def post(self, request, organization_id):
        membership = get_membership(request, organization_id)
        if membership.role == Membership.Role.OWNER:
            raise serializers.ValidationError(
                {"detail": ["Owner must transfer ownership before leaving."]}
            )
        unassign_open_tasks(membership)
        membership.status = Membership.Status.LEFT
        membership.left_at = timezone.now()
        membership.save(update_fields=["status", "left_at", "updated_at"])
        record_audit(
            action="membership.left",
            resource_type="membership",
            resource_id=membership.id,
            organization=membership.organization,
            actor_user=request.user,
            actor_membership=membership,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MembershipSerializer

    def get(self, request, organization_id):
        membership = get_membership(request, organization_id)
        qs = (
            Membership.objects.select_related("user", "organization")
            .filter(organization=membership.organization)
            .order_by("created_at")
        )
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("role"):
            qs = qs.filter(role=request.query_params["role"])
        if request.query_params.get("search"):
            from django.db.models import Q

            term = request.query_params["search"]
            qs = qs.filter(Q(user__email__icontains=term) | Q(user__display_name__icontains=term))
        return paginate(request, qs, MembershipSerializer)


class MemberDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MembershipSerializer

    @transaction.atomic
    def patch(self, request, organization_id, membership_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        target = get_object_or_404(
            Membership.objects.select_for_update(),
            id=membership_id,
            organization=actor.organization,
            status=Membership.Status.ACTIVE,
        )
        serializer = RoleChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if target.role == Membership.Role.OWNER:
            raise serializers.ValidationError({"detail": ["Owner role cannot be changed here."]})
        if (
            actor.role == Membership.Role.ADMIN
            and serializer.validated_data["role"] == Membership.Role.ADMIN
            and target.user_id == request.user.id
        ):
            raise serializers.ValidationError({"detail": ["Cannot promote yourself."]})
        if target.user_id == request.user.id and serializer.validated_data["role"] != target.role:
            raise serializers.ValidationError({"detail": ["Cannot change your own role."]})
        old = target.role
        target.role = serializer.validated_data["role"]
        target.save(update_fields=["role", "updated_at"])
        record_audit(
            action="membership.role_changed",
            resource_type="membership",
            resource_id=target.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            old_values={"role": old},
            new_values={"role": target.role},
            request=request,
        )
        return Response(MembershipSerializer(target).data)

    @transaction.atomic
    def delete(self, request, organization_id, membership_id):
        actor = get_membership(request, organization_id, roles=OWNER_ADMIN)
        target = get_object_or_404(
            Membership.objects.select_for_update(),
            id=membership_id,
            organization=actor.organization,
            status=Membership.Status.ACTIVE,
        )
        if target.role == Membership.Role.OWNER:
            raise serializers.ValidationError({"detail": ["Owner cannot be removed."]})
        if target.user_id == request.user.id:
            raise serializers.ValidationError(
                {"detail": ["Use leave organization to remove yourself."]}
            )
        reassign_id = (
            request.data.get("reassign_to_membership_id") if hasattr(request, "data") else None
        )
        reassign_to = None
        if reassign_id:
            if str(reassign_id) == str(target.id):
                raise serializers.ValidationError(
                    {"reassign_to_membership_id": ["Cannot reassign to the removed member."]}
                )
            reassign_to = get_object_or_404(
                Membership,
                id=reassign_id,
                organization=actor.organization,
                status=Membership.Status.ACTIVE,
            )
        unassign_open_tasks(target, reassign_to)
        target.status = Membership.Status.REMOVED
        target.removed_at = timezone.now()
        target.save(update_fields=["status", "removed_at", "updated_at"])
        record_audit(
            action="membership.removed",
            resource_type="membership",
            resource_id=target.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
