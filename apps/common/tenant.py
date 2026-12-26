import logging

from rest_framework.exceptions import NotFound, PermissionDenied

from apps.common.db_context import set_db_context, set_user_context
from apps.memberships.models import Membership
from apps.organizations.models import Organization

logger = logging.getLogger("security.tenant")


def get_membership(request, organization_id, *, roles=None, allow_deactivated_org=False):
    if not request.user.is_authenticated or not request.user.is_active:
        raise NotFound()
    set_user_context(request.user)
    membership = (
        Membership.objects.select_related("organization", "user")
        .filter(organization_id=organization_id, user=request.user, status=Membership.Status.ACTIVE)
        .first()
    )
    if membership is None:
        logger.warning(
            "tenant.access_denied user_id=%s organization_id=%s",
            request.user.id,
            organization_id,
        )
        raise NotFound()
    org = membership.organization
    if org.status == Organization.Status.DELETED:
        raise NotFound()
    if org.status == Organization.Status.DEACTIVATED and not allow_deactivated_org:
        # Owner may view/reactivate via allow_deactivated_org paths; others get generic 404.
        raise NotFound()
    if roles and membership.role not in roles:
        raise PermissionDenied("Insufficient role for this organization.")
    set_db_context(
        user_id=request.user.id,
        organization_id=membership.organization_id,
        email=request.user.email,
        platform=bool(getattr(request.user, "is_platform_admin", False)),
    )
    return membership


def require_verified(request):
    if not request.user.is_email_verified:
        raise PermissionDenied("Email is not verified.")


def paginate(request, queryset, serializer_class):
    from apps.common.pagination import StandardPagination

    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(serializer_class(page, many=True).data)
