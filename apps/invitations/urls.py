from django.urls import path

from .views import (
    InvitationAcceptView,
    InvitationCancelView,
    InvitationListCreateView,
    InvitationRejectView,
    InvitationResendView,
)

urlpatterns = [
    path(
        "organizations/<uuid:organization_id>/invitations/",
        InvitationListCreateView.as_view(),
        name="invitations",
    ),
    path(
        "organizations/<uuid:organization_id>/invitations/<uuid:invitation_id>/cancel/",
        InvitationCancelView.as_view(),
        name="invitation-cancel",
    ),
    path(
        "organizations/<uuid:organization_id>/invitations/<uuid:invitation_id>/resend/",
        InvitationResendView.as_view(),
        name="invitation-resend",
    ),
    path("invitations/accept/", InvitationAcceptView.as_view(), name="invitation-accept"),
    path("invitations/reject/", InvitationRejectView.as_view(), name="invitation-reject"),
]
