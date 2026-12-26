from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from apps.memberships.models import Membership

from .models import Organization


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "timezone", "status", "created_by", "created_at", "updated_at"]
        read_only_fields = fields


class OrganizationWriteSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=120)
    timezone = serializers.CharField(required=False, default="UTC", max_length=64)

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError("Name must be at least 2 characters.")
        return value

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise serializers.ValidationError("Invalid IANA timezone.") from exc
        return value


class OrganizationPatchSerializer(OrganizationWriteSerializer):
    name = serializers.CharField(required=False, min_length=2, max_length=120)
    timezone = serializers.CharField(required=False, max_length=64)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs


class MembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    organization_name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = Membership
        fields = [
            "id",
            "organization",
            "organization_name",
            "user",
            "email",
            "display_name",
            "role",
            "status",
            "joined_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class RoleChangeSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[Membership.Role.ADMIN, Membership.Role.MEMBER])


class TransferOwnershipSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField()


class DeleteOrganizationSerializer(serializers.Serializer):
    confirm_name = serializers.CharField(max_length=120)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class RequiredReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=True, allow_blank=False, min_length=3, max_length=1000)
