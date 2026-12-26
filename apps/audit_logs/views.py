from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.db_context import set_user_context
from apps.common.tenant import get_membership, paginate
from apps.memberships.models import Membership

from .models import AuditLog
from .serializers import AuditLogSerializer


class AuditLogListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AuditLogSerializer

    def get(self, request, organization_id):
        actor = get_membership(
            request, organization_id, roles=[Membership.Role.OWNER, Membership.Role.ADMIN]
        )
        qs = AuditLog.objects.filter(organization=actor.organization).order_by("-created_at")
        for param in ["action", "resource_type"]:
            if request.query_params.get(param):
                qs = qs.filter(**{param: request.query_params[param]})
        return paginate(request, qs, AuditLogSerializer)


class AuditLogDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AuditLogSerializer

    def get(self, request, organization_id, audit_log_id):
        actor = get_membership(
            request, organization_id, roles=[Membership.Role.OWNER, Membership.Role.ADMIN]
        )
        event = get_object_or_404(AuditLog, id=audit_log_id, organization=actor.organization)
        return Response(AuditLogSerializer(event).data)


class MyActivityView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AuditLogSerializer

    def get(self, request):
        set_user_context(request.user)
        qs = AuditLog.objects.filter(actor_user=request.user).order_by("-created_at")
        for param in ["action", "resource_type"]:
            if request.query_params.get(param):
                qs = qs.filter(**{param: request.query_params[param]})
        return paginate(request, qs, AuditLogSerializer)
