from django.utils.cache import add_never_cache_headers


class PortalHeaders:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/assets/"):
            add_never_cache_headers(response)
        response["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; base-uri 'none'"
        )
        response["Referrer-Policy"] = "no-referrer"
        return response
