from django.urls import path

from .views import (
    PlatformOrganizationDeactivateView,
    PlatformOrganizationDetailView,
    PlatformOrganizationListView,
    PlatformOrganizationReactivateView,
    PlatformUserDeactivateView,
    PlatformUserListView,
    PlatformUserReactivateView,
)

urlpatterns = [
    path(
        "platform/organizations/",
        PlatformOrganizationListView.as_view(),
        name="platform-organizations",
    ),
    path(
        "platform/organizations/<uuid:organization_id>/",
        PlatformOrganizationDetailView.as_view(),
        name="platform-organization-detail",
    ),
    path(
        "platform/organizations/<uuid:organization_id>/deactivate/",
        PlatformOrganizationDeactivateView.as_view(),
        name="platform-org-deactivate",
    ),
    path(
        "platform/organizations/<uuid:organization_id>/reactivate/",
        PlatformOrganizationReactivateView.as_view(),
        name="platform-org-reactivate",
    ),
    path("platform/users/", PlatformUserListView.as_view(), name="platform-users"),
    path(
        "platform/users/<uuid:user_id>/deactivate/",
        PlatformUserDeactivateView.as_view(),
        name="platform-user-deactivate",
    ),
    path(
        "platform/users/<uuid:user_id>/reactivate/",
        PlatformUserReactivateView.as_view(),
        name="platform-user-reactivate",
    ),
]
