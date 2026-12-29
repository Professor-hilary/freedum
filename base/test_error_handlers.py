from django.contrib.auth.models import AnonymousUser
from django.test import Client, SimpleTestCase, override_settings
from django.test.client import RequestFactory
from django.urls import path

from freedum.urls import (
    custom_400_error,
    custom_403_error,
    custom_404_error,
    custom_500_error,
    urlpatterns as project_urlpatterns,
)


def trigger_unhandled_error(request):
    raise RuntimeError("Intentional test exception")


urlpatterns = [
    *project_urlpatterns,
    path("_test/trigger-error/", trigger_unhandled_error),
]

handler500 = custom_500_error


class CustomErrorHandlerTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def make_request(self):
        request = self.factory.get("/")
        request.user = AnonymousUser()
        return request

    def test_400_handler_renders_branded_page(self):
        response = custom_400_error(
            self.make_request(),
            Exception("Invalid request"),
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "400 · BAD REQUEST", status_code=400)

    def test_403_handler_renders_branded_page(self):
        response = custom_403_error(
            self.make_request(),
            Exception("Forbidden"),
        )

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "403 · FORBIDDEN", status_code=403)

    def test_404_handler_renders_branded_page(self):
        response = custom_404_error(
            self.make_request(),
            Exception("Not found"),
        )

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "404 · NOT FOUND", status_code=404)

    def test_500_handler_renders_branded_page(self):
        response = custom_500_error(self.make_request())

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "500 · SERVER ERROR", status_code=500)

    @override_settings(
        DEBUG=False,
        ROOT_URLCONF="base.test_error_handlers",
    )
    def test_unhandled_exception_uses_custom_500_handler(self):
        client = Client(raise_request_exception=False)

        response = client.get("/_test/trigger-error/")

        self.assertEqual(response.status_code, 500)
        self.assertContains(
            response,
            "500 · SERVER ERROR",
            status_code=500,
        )

    @override_settings(DEBUG=False)
    def test_unknown_url_uses_custom_404_handler(self):
        response = Client().get("/this-page-does-not-exist/")

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "404 · NOT FOUND", status_code=404)
