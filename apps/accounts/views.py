from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.common.db_context import set_user_context
from apps.common.exceptions import error_envelope
from apps.common.tenant import paginate
from apps.memberships.models import Membership
from apps.organizations.models import Organization
from apps.organizations.serializers import MembershipSerializer

from . import services
from .serializers import (
    DeactivateSerializer,
    EmailSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    ProfileUpdateSerializer,
    RefreshSerializer,
    RegisterSerializer,
    TokenSerializer,
    UserSummarySerializer,
)

User = get_user_model()


def client_ip(request):
    return request.META.get("REMOTE_ADDR")


class AuthAnonThrottle(AnonRateThrottle):
    scope = "auth_anon"


class RegisterView(APIView):
    serializer_class = RegisterSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.register_user(requested_ip=client_ip(request), **serializer.validated_data)
        return Response(UserSummarySerializer(user).data, status=status.HTTP_201_CREATED)


class ActivateView(APIView):
    serializer_class = TokenSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.activate_account(serializer.validated_data["token"])
        return Response({"detail": "Account activated.", "user": UserSummarySerializer(user).data})


class ResendActivationView(APIView):
    serializer_class = EmailSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.resend_activation(serializer.validated_data["email"], client_ip(request))
        return Response({"detail": "If activation is needed, an email will be sent."}, status=202)


class LoginView(APIView):
    serializer_class = LoginSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, error = services.authenticate_user(**serializer.validated_data)
        if error == "invalid":
            return Response(
                error_envelope(request, "invalid_credentials", "Invalid email or password."),
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if error in {"unverified", "deactivated"}:
            message = (
                "Email is not verified." if error == "unverified" else "Account is deactivated."
            )
            return Response(
                error_envelope(request, error, message), status=status.HTTP_403_FORBIDDEN
            )
        data = services.issue_token_pair(user)
        data["user"] = UserSummarySerializer(user).data
        return Response(data)


class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request, *args, **kwargs):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            refresh = RefreshToken(serializer.validated_data["refresh"])
            user = User.objects.get(id=refresh["user_id"])
        except (TokenError, User.DoesNotExist, KeyError):
            return Response(
                error_envelope(request, "invalid_token", "Invalid or expired refresh token."),
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            return Response(
                error_envelope(request, "deactivated", "Account is deactivated."),
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().post(request, *args, **kwargs)


class LogoutView(APIView):
    serializer_class = RefreshSerializer
    permission_classes = [IsAuthenticated]
    throttle_classes = [UserRateThrottle]

    def post(self, request):
        serializer = RefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            refresh = RefreshToken(serializer.validated_data["refresh"])
            if str(refresh["user_id"]) != str(request.user.id):
                raise TokenError("Refresh token does not belong to caller")
            refresh.blacklist()
        except (TokenError, KeyError):
            return Response(
                error_envelope(request, "invalid_token", "Invalid refresh token."),
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetView(APIView):
    serializer_class = EmailSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_password_reset(serializer.validated_data["email"], client_ip(request))
        return Response(
            {"detail": "If the account exists, a reset email will be sent."}, status=202
        )


class PasswordResetConfirmView(APIView):
    serializer_class = PasswordResetConfirmSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [AuthAnonThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.confirm_password_reset(**serializer.validated_data)
        return Response({"detail": "Password reset completed."})


class PasswordChangeView(APIView):
    serializer_class = PasswordChangeSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(request.user, **serializer.validated_data)
        return Response({"detail": "Password changed. Please log in again."})


class MeView(APIView):
    serializer_class = UserSummarySerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSummarySerializer(request.user).data)

    def patch(self, request):
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(request.user, field, value)
        request.user.save(update_fields=[*serializer.validated_data.keys(), "updated_at"])
        return Response(UserSummarySerializer(request.user).data)


class DeactivateView(APIView):
    serializer_class = DeactivateSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request):
        set_user_context(request.user)
        serializer = DeactivateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.deactivate_account(request.user, **serializer.validated_data)
        return Response(UserSummarySerializer(user).data)


class MyOrganizationsView(APIView):
    serializer_class = UserSummarySerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        set_user_context(request.user)
        memberships = (
            Membership.objects.select_related("organization", "user")
            .filter(user=request.user, status=Membership.Status.ACTIVE)
            .exclude(organization__status=Organization.Status.DELETED)
            .order_by("-created_at")
        )
        return paginate(request, memberships, MembershipSerializer)
