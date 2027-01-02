"""App Platform health checks (#462): they call the container directly, with a
host Django doesn't know and over plain HTTP."""

from unittest import mock

from django.db import OperationalError
from django.test import TestCase, override_settings

PRODUCTION_LIKE = dict(
    ALLOWED_HOSTS=["gen.example.com"], SECURE_SSL_REDIRECT=True, DEBUG=False
)
CONTAINER_HOST = "10.244.3.7:8000"


@override_settings(**PRODUCTION_LIKE)
class HealthCheckTests(TestCase):
    def get(self, path, **extra):
        return self.client.get(path, HTTP_HOST=CONTAINER_HOST, **extra)

    def test_healthz_answers_on_the_container_address(self):
        response = self.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_livez_answers_on_the_container_address(self):
        response = self.get("/livez")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")

    def test_healthz_fails_when_the_database_is_unreachable(self):
        with mock.patch(
            "core.health.connection.cursor", side_effect=OperationalError("down")
        ):
            response = self.get("/healthz")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"down", response.content)

    def test_livez_ignores_the_database(self):
        with mock.patch(
            "core.health.connection.cursor", side_effect=OperationalError("down")
        ):
            self.assertEqual(self.get("/livez").status_code, 200)

    def test_head_works_and_other_methods_are_refused(self):
        self.assertEqual(
            self.client.head("/healthz", HTTP_HOST=CONTAINER_HOST).status_code, 200
        )
        self.assertEqual(
            self.client.post("/healthz", HTTP_HOST=CONTAINER_HOST).status_code, 405
        )

    def test_other_paths_still_reject_unknown_hosts(self):
        self.assertEqual(self.get("/").status_code, 400)
        self.assertEqual(self.get("/healthz/extra").status_code, 400)

    def test_known_hosts_still_redirect_to_https(self):
        response = self.client.get("/", HTTP_HOST="gen.example.com")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].startswith("https://"))
