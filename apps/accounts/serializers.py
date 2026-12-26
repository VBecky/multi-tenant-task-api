from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "display_name",
            "display_timezone",
            "is_email_verified",
            "is_platform_admin",
            "is_active",
            "created_at",
        ]
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, min_length=12, max_length=256)
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=120)


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, max_length=256)


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField(max_length=2048)


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)
    new_password = serializers.CharField(write_only=True, min_length=12, max_length=256)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, max_length=256)
    new_password = serializers.CharField(write_only=True, min_length=12, max_length=256)


class ProfileUpdateSerializer(serializers.Serializer):
    display_name = serializers.CharField(required=False, min_length=1, max_length=120)
    display_timezone = serializers.CharField(required=False, max_length=64)

    def validate_display_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Display name must not be blank.")
        return value

    def validate_display_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise serializers.ValidationError("Invalid IANA timezone.") from exc
        return value

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("At least one field is required.")
        return attrs


class DeactivateSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, max_length=256)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)
