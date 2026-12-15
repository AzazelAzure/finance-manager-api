from django.test import RequestFactory, TestCase, override_settings

from axes.helpers import get_client_ip_address


class AxesClientIpTests(TestCase):
    def _req(self, **meta):
        return RequestFactory().post("/api/token/", **meta)

    @override_settings(OBSERVABILITY_TRUST_PROXY_IP=True)
    def test_uses_proxy_forwarded_ip_when_trusted(self):
        req = self._req(HTTP_CF_CONNECTING_IP="203.0.113.9", REMOTE_ADDR="10.89.0.20")
        self.assertEqual(get_client_ip_address(req), "203.0.113.9")

    @override_settings(OBSERVABILITY_TRUST_PROXY_IP=False)
    def test_ignores_forwarded_headers_when_untrusted(self):
        req = self._req(HTTP_CF_CONNECTING_IP="6.6.6.6", REMOTE_ADDR="10.89.0.20")
        self.assertEqual(get_client_ip_address(req), "10.89.0.20")
