import hashlib
import json
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.services import record_audit
from apps.common.models import IdempotencyKey
from apps.common.tenant import get_membership, paginate
from apps.memberships.models import Membership
from apps.notifications.services import send_email

from .models import Task
from .serializers import (
    TaskCreateSerializer,
    TaskPatchSerializer,
    TaskSerializer,
    TaskStatusSerializer,
)

TRANSITIONS = {
    Task.Status.TODO: {Task.Status.IN_PROGRESS, Task.Status.CANCELLED},
    Task.Status.IN_PROGRESS: {
        Task.Status.TODO,
        Task.Status.IN_REVIEW,
        Task.Status.COMPLETED,
        Task.Status.CANCELLED,
    },
    Task.Status.IN_REVIEW: {Task.Status.IN_PROGRESS, Task.Status.COMPLETED, Task.Status.CANCELLED},
    Task.Status.COMPLETED: {Task.Status.IN_PROGRESS},
    Task.Status.CANCELLED: {Task.Status.TODO},
}


def can_edit(actor, task):
    return (
        actor.role in {Membership.Role.OWNER, Membership.Role.ADMIN}
        or task.creator_id == actor.id
        or task.assignee_id == actor.id
    )


def resolve_assignee(actor, assignee_id):
    if assignee_id is None:
        return None
    # TASK-015: assignee must be active membership in same organization.
    return get_object_or_404(
        Membership, id=assignee_id, organization=actor.organization, status=Membership.Status.ACTIVE
    )


def notify_assignee(task, actor):
    if task.assignee and task.assignee.user_id != actor.user_id:
        send_email(
            recipient_email=task.assignee.user.email,
            recipient=task.assignee.user,
            organization=task.organization,
            template="task_assigned",
            subject=f"Task assigned: {task.title}",
            body=f"You were assigned task '{task.title}' in {task.organization.name}.",
        )


class TaskListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TaskSerializer

    def get(self, request, organization_id):
        actor = get_membership(request, organization_id)
        qs = Task.objects.select_related("organization", "creator", "assignee").filter(
            organization=actor.organization, deleted_at__isnull=True
        )
        import uuid as _uuid

        for param in ["assignee_membership_id", "creator_membership_id"]:
            value = request.query_params.get(param)
            if value:
                try:
                    _uuid.UUID(value)
                except ValueError:
                    raise serializers.ValidationError({param: ["Invalid UUID."]}) from None
        for param, field in [
            ("status", "status"),
            ("priority", "priority"),
            ("assignee_membership_id", "assignee_id"),
            ("creator_membership_id", "creator_id"),
        ]:
            if request.query_params.get(param):
                qs = qs.filter(**{field: request.query_params[param]})
        if request.query_params.get("overdue") in {"true", "1"}:
            qs = qs.filter(due_at__lt=timezone.now()).exclude(
                status__in=[Task.Status.COMPLETED, Task.Status.CANCELLED]
            )
        search = request.query_params.get("search")
        if search:
            from django.db.models import Q

            qs = qs.filter(Q(title__icontains=search) | Q(description__icontains=search))
        if request.query_params.get("due_after"):
            qs = qs.filter(due_at__gte=request.query_params["due_after"])
        if request.query_params.get("due_before"):
            qs = qs.filter(due_at__lte=request.query_params["due_before"])
        ordering = request.query_params.get("ordering", "-created_at")
        if ordering not in {
            "created_at",
            "-created_at",
            "due_at",
            "-due_at",
            "priority",
            "-priority",
            "title",
            "-title",
        }:
            raise serializers.ValidationError({"ordering": ["Invalid ordering."]})
        return paginate(request, qs.order_by(ordering), TaskSerializer)

    @transaction.atomic
    def post(self, request, organization_id):
        actor = get_membership(request, organization_id)
        serializer = TaskCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        idem_key = request.headers.get("Idempotency-Key")
        scope = f"task-create:{organization_id}"
        request_hash = hashlib.sha256(
            json.dumps(request.data, sort_keys=True, default=str).encode()
        ).hexdigest()
        if idem_key:
            existing = IdempotencyKey.objects.filter(
                actor=request.user, scope=scope, key=idem_key
            ).first()
            if existing:
                if existing.request_hash != request_hash:
                    return Response(
                        {
                            "code": "idempotency_conflict",
                            "message": "Idempotency key reused with different payload.",
                            "fields": {},
                            "request_id": getattr(request, "request_id", None),
                        },
                        status=status.HTTP_409_CONFLICT,
                    )
                return Response(existing.response_body, status=existing.response_status or 201)
        assignee = resolve_assignee(actor, data.pop("assignee_membership_id", None))
        task = Task.objects.create(
            organization=actor.organization, creator=actor, assignee=assignee, **data
        )
        if task.status == Task.Status.COMPLETED:
            task.completed_at = timezone.now()
            task.completed_by = actor
            task.save(update_fields=["completed_at", "completed_by", "updated_at"])
        record_audit(
            action="task.created",
            resource_type="task",
            resource_id=task.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            new_values={"title": task.title, "status": task.status, "priority": task.priority},
            request=request,
        )
        notify_assignee(task, actor)
        body = TaskSerializer(task).data
        if idem_key:
            IdempotencyKey.objects.create(
                actor=request.user,
                organization=actor.organization,
                scope=scope,
                key=idem_key,
                request_hash=request_hash,
                response_status=201,
                response_body=json.loads(json.dumps(body, default=str)),
                resource_id=task.id,
                expires_at=timezone.now() + timedelta(hours=24),
            )
        return Response(body, status=status.HTTP_201_CREATED)


class TaskDetailView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TaskSerializer

    def get_task(self, request, organization_id, task_id):
        actor = get_membership(request, organization_id)
        task = get_object_or_404(
            Task.objects.select_for_update(),
            id=task_id,
            organization=actor.organization,
            deleted_at__isnull=True,
        )
        return actor, task

    def get(self, request, organization_id, task_id):
        actor, task = self.get_task(request, organization_id, task_id)
        return Response(TaskSerializer(task).data)

    @transaction.atomic
    def patch(self, request, organization_id, task_id):
        actor, task = self.get_task(request, organization_id, task_id)
        if not can_edit(actor, task):
            raise PermissionDenied("Members can edit only tasks they created or are assigned to.")
        serializer = TaskPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        version = data.pop("version")
        if version != task.version:
            return Response(
                {
                    "code": "version_conflict",
                    "message": "Task was modified by someone else.",
                    "fields": {"version": ["Stale version."]},
                    "request_id": getattr(request, "request_id", None),
                },
                status=status.HTTP_409_CONFLICT,
            )
        old = {k: getattr(task, k) for k in data if k != "assignee_membership_id"}
        old_assignee_id = task.assignee_id
        if "assignee_membership_id" in data:
            task.assignee = resolve_assignee(actor, data.pop("assignee_membership_id"))
            old["assignee_membership_id"] = str(old_assignee_id) if old_assignee_id else None
            data["assignee_membership_id"] = str(task.assignee_id) if task.assignee_id else None
        for k, v in data.items():
            setattr(task, k, v)
        task.version += 1
        task.save()
        record_audit(
            action="task.updated",
            resource_type="task",
            resource_id=task.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            old_values={k: str(v) for k, v in old.items()},
            new_values={k: str(v) for k, v in data.items()},
            request=request,
        )
        if task.assignee_id != old_assignee_id:
            notify_assignee(task, actor)
        return Response(TaskSerializer(task).data)

    @transaction.atomic
    def delete(self, request, organization_id, task_id):
        actor, task = self.get_task(request, organization_id, task_id)
        if actor.role == Membership.Role.MEMBER and task.creator_id != actor.id:
            raise PermissionDenied("Members can delete only tasks they created.")
        task.deleted_at = timezone.now()
        task.deleted_by = actor
        task.version += 1
        task.save(update_fields=["deleted_at", "deleted_by", "version", "updated_at"])
        record_audit(
            action="task.deleted",
            resource_type="task",
            resource_id=task.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaskStatusView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TaskStatusSerializer

    @transaction.atomic
    def patch(self, request, organization_id, task_id):
        actor = get_membership(request, organization_id)
        task = get_object_or_404(
            Task.objects.select_for_update(),
            id=task_id,
            organization=actor.organization,
            deleted_at__isnull=True,
        )
        if not can_edit(actor, task):
            raise PermissionDenied(
                "Members can change status only on tasks they created or are assigned to."
            )
        serializer = TaskStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]
        version = serializer.validated_data["version"]
        if version != task.version:
            return Response(
                {
                    "code": "version_conflict",
                    "message": "Task was modified by someone else.",
                    "fields": {"version": ["Stale version."]},
                    "request_id": getattr(request, "request_id", None),
                },
                status=status.HTTP_409_CONFLICT,
            )
        if new_status == task.status:
            return Response(TaskSerializer(task).data)  # OI-07 no-op
        if new_status not in TRANSITIONS[task.status]:
            raise serializers.ValidationError(
                {"status": [f"Cannot move from {task.status} to {new_status}."]}
            )
        old = task.status
        task.status = new_status
        task.version += 1
        if new_status == Task.Status.COMPLETED:
            task.completed_at = timezone.now()
            task.completed_by = actor
        elif old == Task.Status.COMPLETED:
            task.completed_at = None
            task.completed_by = None
        task.save()
        record_audit(
            action="task.status_changed",
            resource_type="task",
            resource_id=task.id,
            organization=actor.organization,
            actor_user=request.user,
            actor_membership=actor,
            old_values={"status": old},
            new_values={"status": new_status},
            request=request,
        )
        return Response(TaskSerializer(task).data)
