import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("api.errors")


def error_envelope(request, code, message, fields=None):
    return {
        "code": code,
        "message": message,
        "fields": fields or {},
        "request_id": getattr(request, "request_id", None),
    }


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    request = context.get("request")
    if response is None:
        logger.exception("Unhandled API exception")
        return Response(
            error_envelope(request, "internal_error", "Internal server error."),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    detail = response.data
    fields = {}
    message = "Request failed."
    if isinstance(detail, dict):
        if "detail" in detail:
            message = str(detail["detail"])
        else:
            fields = detail
            message = "Validation failed."
    elif isinstance(detail, list):
        message = "; ".join(str(item) for item in detail)
    code = getattr(exc, "default_code", "error")
    response.data = error_envelope(request, code, message, fields)
    return response
