from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import UserSummarySerializer
from apps.accounts.services import revoke_all_refresh_tokens
from apps.audit_logs.services import record_audit
from apps.common.db_context import set_db_context, set_user_context
from apps.common.tenant import paginate
from apps.organizations.models import Organization
from apps.organizations.serializers import OrganizationSerializer, RequiredReasonSerializer

User = get_user_model()


def require_platform(request):
    if not request.user.is_platform_admin:
        raise PermissionDenied("Platform admin only.")
    set_user_context(request.user)


def org_metadata(org):
    set_db_context(organization_id=org.id, platform=True)
    data = OrganizationSerializer(org).data
    data["member_count"] = org.memberships.filter(status="active").count()
    data["task_count"] = org.tasks.filter(deleted_at__isnull=True).count()
    return data


class PlatformOrganizationListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OrganizationSerializer

    def get(self, request):
        require_platform(request)
        qs = Organization.objects.all().order_by("-created_at")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("search"):
            qs = qs.filter(name__icontains=request.query_params["search"])
        return paginate(request, qs, OrganizationSerializer)


class PlatformOrganizationDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OrganizationSerializer

    def get(self, request, organization_id):
        require_platform(request)
        org = get_object_or_404(Organization, id=organization_id)
        return Response(org_metadata(org))


class PlatformOrganizationStateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RequiredReasonSerializer
    target_status = None

    @transaction.atomic
    def post(self, request, organization_id):
        require_platform(request)
        serializer = RequiredReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = get_object_or_404(Organization, id=organization_id)
        if org.status == Organization.Status.DELETED:
            raise serializers.ValidationError(
                {"detail": ["Deleted organization cannot change state."]}
            )
        org.status = self.target_status
        org.deactivated_at = (
            timezone.now() if self.target_status == Organization.Status.DEACTIVATED else None
        )
        org.save(update_fields=["status", "deactivated_at", "updated_at"])
        record_audit(
            action=f"platform.organization_{self.target_status}",
            resource_type="organization",
            resource_id=org.id,
            organization=org,
            actor_user=request.user,
            metadata={"reason": serializer.validated_data.get("reason", "")},
            request=request,
        )
        return Response(org_metadata(org))


class PlatformOrganizationDeactivateView(PlatformOrganizationStateView):
    target_status = Organization.Status.DEACTIVATED


class PlatformOrganizationReactivateView(PlatformOrganizationStateView):
    target_status = Organization.Status.ACTIVE


class PlatformUserListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserSummarySerializer

    def get(self, request):
        require_platform(request)
        qs = User.objects.all().order_by("-created_at")
        if request.query_params.get("search"):
            qs = qs.filter(email__icontains=request.query_params["search"])
        return paginate(request, qs, UserSummarySerializer)


class PlatformUserStateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RequiredReasonSerializer
    active = None

    @transaction.atomic
    def post(self, request, user_id):
        require_platform(request)
        serializer = RequiredReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = get_object_or_404(User, id=user_id)
        if not self.active and (
            user.id == request.user.id or user.is_platform_admin or user.is_superuser
        ):
            raise serializers.ValidationError(
                {"detail": ["Platform admins and superusers cannot be deactivated here."]}
            )
        user.is_active = self.active
        user.deactivated_at = None if self.active else timezone.now()
        user.deactivation_reason = (
            None if self.active else serializer.validated_data.get("reason", "")
        )
        user.save(
            update_fields=["is_active", "deactivated_at", "deactivation_reason", "updated_at"]
        )
        if not self.active:
            revoke_all_refresh_tokens(user)
        record_audit(
            action="platform.user_reactivated" if self.active else "platform.user_deactivated",
            resource_type="user",
            resource_id=user.id,
            actor_user=request.user,
            metadata={"reason": serializer.validated_data.get("reason", "")},
            request=request,
        )
        return Response(UserSummarySerializer(user).data)


class PlatformUserDeactivateView(PlatformUserStateView):
    active = False


class PlatformUserReactivateView(PlatformUserStateView):
    active = True
