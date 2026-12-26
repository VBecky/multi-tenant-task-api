from rest_framework import serializers

from .models import Task


class TaskSerializer(serializers.ModelSerializer):
    is_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "organization",
            "creator",
            "assignee",
            "title",
            "description",
            "status",
            "priority",
            "due_at",
            "is_overdue",
            "completed_at",
            "completed_by",
            "deleted_at",
            "version",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class TaskCreateSerializer(serializers.Serializer):
    title = serializers.CharField(min_length=1, max_length=200)
    description = serializers.CharField(
        required=False, allow_blank=True, max_length=10000, default=""
    )
    priority = serializers.ChoiceField(choices=Task.Priority.choices, default=Task.Priority.MEDIUM)
    due_at = serializers.DateTimeField(required=False, allow_null=True)
    assignee_membership_id = serializers.UUIDField(required=False, allow_null=True)
    status = serializers.ChoiceField(
        choices=[Task.Status.TODO], required=False, default=Task.Status.TODO
    )

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Title must not be blank.")
        return value


class TaskPatchSerializer(serializers.Serializer):
    title = serializers.CharField(required=False, min_length=1, max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, max_length=10000)
    priority = serializers.ChoiceField(choices=Task.Priority.choices, required=False)
    due_at = serializers.DateTimeField(required=False, allow_null=True)
    assignee_membership_id = serializers.UUIDField(required=False, allow_null=True)
    version = serializers.IntegerField(min_value=1)

    def validate(self, attrs):
        if len(attrs) <= 1:
            raise serializers.ValidationError("At least one field besides version is required.")
        return attrs


class TaskStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Task.Status.choices)
    version = serializers.IntegerField(min_value=1)
