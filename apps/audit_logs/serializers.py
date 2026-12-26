from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "organization",
            "actor_user",
            "actor_membership",
            "action",
            "resource_type",
            "resource_id",
            "old_values",
            "new_values",
            "metadata",
            "request_id",
            "ip_address",
            "created_at",
        ]
        read_only_fields = fields
