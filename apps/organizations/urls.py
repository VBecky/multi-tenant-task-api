from django.urls import path

from .views import (
    LeaveOrganizationView,
    MemberDetailView,
    MemberListView,
    OrganizationDeactivateView,
    OrganizationDetailView,
    OrganizationListCreateView,
    OrganizationReactivateView,
    TransferOwnershipView,
)

urlpatterns = [
    path("organizations/", OrganizationListCreateView.as_view(), name="organizations"),
    path(
        "organizations/<uuid:organization_id>/",
        OrganizationDetailView.as_view(),
        name="organization-detail",
    ),
    path(
        "organizations/<uuid:organization_id>/deactivate/",
        OrganizationDeactivateView.as_view(),
        name="organization-deactivate",
    ),
    path(
        "organizations/<uuid:organization_id>/reactivate/",
        OrganizationReactivateView.as_view(),
        name="organization-reactivate",
    ),
    path(
        "organizations/<uuid:organization_id>/transfer-ownership/",
        TransferOwnershipView.as_view(),
        name="organization-transfer",
    ),
    path(
        "organizations/<uuid:organization_id>/leave/",
        LeaveOrganizationView.as_view(),
        name="organization-leave",
    ),
    path("organizations/<uuid:organization_id>/members/", MemberListView.as_view(), name="members"),
    path(
        "organizations/<uuid:organization_id>/members/<uuid:membership_id>/",
        MemberDetailView.as_view(),
        name="member-detail",
    ),
]
