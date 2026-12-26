from django.urls import path

from .views import (
    ActivateView,
    DeactivateView,
    LoginView,
    LogoutView,
    MeView,
    MyOrganizationsView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetView,
    RefreshView,
    RegisterView,
    ResendActivationView,
)

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/activate/", ActivateView.as_view(), name="auth-activate"),
    path("auth/activate/resend/", ResendActivationView.as_view(), name="auth-activate-resend"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/token/refresh/", RefreshView.as_view(), name="auth-token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/password-reset/", PasswordResetView.as_view(), name="auth-password-reset"),
    path(
        "auth/password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("auth/password-change/", PasswordChangeView.as_view(), name="auth-password-change"),
    path("users/me/", MeView.as_view(), name="users-me"),
    path("users/me/deactivate/", DeactivateView.as_view(), name="users-me-deactivate"),
    path("users/me/organizations/", MyOrganizationsView.as_view(), name="users-me-organizations"),
]
