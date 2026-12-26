import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.common.pagination import StandardPagination


@pytest.mark.django_db
def test_health_endpoint():
    response = APIClient().get("/health/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"]


@pytest.mark.django_db
def test_readiness_endpoint_database_ok_redis_skipped_in_tests():
    response = APIClient().get("/health/ready/")
    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"


def test_pagination_defaults_match_api_spec():
    paginator = StandardPagination()
    assert paginator.page_size == 20
    assert paginator.max_page_size == 100
    assert settings.REST_FRAMEWORK["PAGE_SIZE"] == 20


def test_jwt_lifetimes_match_security_design():
    assert settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds() == 15 * 60
    assert settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].days == 7
    assert settings.SIMPLE_JWT["ROTATE_REFRESH_TOKENS"] is True
    assert settings.SIMPLE_JWT["BLACKLIST_AFTER_ROTATION"] is True
