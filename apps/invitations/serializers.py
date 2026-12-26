from rest_framework import serializers

from .models import Invitation


class InvitationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invitation
        fields = [
            "id",
            "organization",
            "email",
            "intended_role",
            "status",
            "expires_at",
            "invited_by",
            "accepted_by",
            "accepted_membership",
            "responded_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class InvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    intended_role = serializers.ChoiceField(
        choices=Invitation.Role.choices, default=Invitation.Role.MEMBER
    )


class InvitationTokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=512)
