from django.http import HttpResponseNotFound


class DevTunnelWebhookOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response


    def __call__(self, request):
        host = request.get_host().split(':', 1)[0].lower()

        tunnel_host = 'svxh915r-8000.inc1.devtunnels.ms'
        allowed_path = '/payment/webhook/'

        if host == tunnel_host and request.path != allowed_path:
            return HttpResponseNotFound()

        return self.get_response(request)