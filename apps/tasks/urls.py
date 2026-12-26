from django.urls import path

from .views import TaskDetailView, TaskListCreateView, TaskStatusView

urlpatterns = [
    path("organizations/<uuid:organization_id>/tasks/", TaskListCreateView.as_view(), name="tasks"),
    path(
        "organizations/<uuid:organization_id>/tasks/<uuid:task_id>/",
        TaskDetailView.as_view(),
        name="task-detail",
    ),
    path(
        "organizations/<uuid:organization_id>/tasks/<uuid:task_id>/status/",
        TaskStatusView.as_view(),
        name="task-status",
    ),
]
