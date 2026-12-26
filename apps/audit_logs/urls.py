from django.urls import path

from .views import AuditLogDetailView, AuditLogListView, MyActivityView

urlpatterns = [
    path(
        "organizations/<uuid:organization_id>/audit-logs/",
        AuditLogListView.as_view(),
        name="audit-logs",
    ),
    path(
        "organizations/<uuid:organization_id>/audit-logs/<uuid:audit_log_id>/",
        AuditLogDetailView.as_view(),
        name="audit-log-detail",
    ),
    path("users/me/activity/", MyActivityView.as_view(), name="users-me-activity"),
]
