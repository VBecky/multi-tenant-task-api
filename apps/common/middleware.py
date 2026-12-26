import uuid


class RequestIdMiddleware:
    header_name = "X-Request-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = (request.headers.get(self.header_name) or "")[:64]
        request.request_id = (
            supplied
            if supplied and all(c.isalnum() or c in "-_" for c in supplied)
            else str(uuid.uuid4())
        )
        response = self.get_response(request)
        response[self.header_name] = request.request_id
        return response
