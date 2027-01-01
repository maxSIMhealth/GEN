"""Email delivery: choosing the provider, the deploy check, sending through
Brevo's API, and the page shown when an email can't be sent.

Brevo's API itself is faked at the HTTP layer (requests.Session.request), so
these tests run anymail's real Brevo backend without network access.
"""

import json
from unittest.mock import patch

import requests
from anymail.exceptions import AnymailWebhookValidationFailure
from core.middleware import EmailDeliveryErrorMiddleware
from core.testing import PASSWORD, make_user

from django.contrib.auth.models import User
from django.core import checks
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from GEN.email_config import BREVO, CONSOLE, email_settings

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"
SENDER = "donotreply@gen.example.org"

use_brevo = override_settings(
    EMAIL_BACKEND=BREVO,
    ANYMAIL={"BREVO_API_KEY": "test-key"},
    DEFAULT_FROM_EMAIL=f"GEN <{SENDER}>",
)

SIGN_UP = {
    "email": "new.learner@example.com",
    "first_name": "New",
    "last_name": "Learner",
    "institution": "Local",
    "password1": PASSWORD,
    "password2": PASSWORD,
}


def brevo_response(status, body):
    response = requests.Response()
    response.status_code = status
    response.reason = {201: "Created", 401: "Unauthorized"}.get(status, "")
    response._content = json.dumps(body).encode()
    response.headers["Content-Type"] = "application/json"
    response.encoding = "utf-8"
    return response


class EmailSettingsTests(SimpleTestCase):
    def test_a_brevo_key_selects_brevo(self):
        chosen = email_settings(debug=False, brevo_api_key="brevo-key")
        self.assertEqual(chosen["EMAIL_BACKEND"], BREVO)
        self.assertEqual(chosen["ANYMAIL"], {"BREVO_API_KEY": "brevo-key"})

    def test_keys_are_trimmed(self):
        chosen = email_settings(debug=False, brevo_api_key="  brevo-key\n")
        self.assertEqual(chosen["ANYMAIL"], {"BREVO_API_KEY": "brevo-key"})
        blank = email_settings(debug=False, brevo_api_key="   ")
        self.assertEqual(blank, {"EMAIL_BACKEND": BREVO, "ANYMAIL": {}})

    def test_debug_prints_emails_even_with_a_key(self):
        chosen = email_settings(debug=True, brevo_api_key="brevo-key")
        self.assertEqual(chosen, {"EMAIL_BACKEND": CONSOLE, "ANYMAIL": {}})

    def test_debug_delivers_only_when_asked(self):
        chosen = email_settings(
            debug=True, brevo_api_key="brevo-key", deliver_in_debug=True
        )
        self.assertEqual(chosen["EMAIL_BACKEND"], BREVO)
        no_key = email_settings(debug=True, deliver_in_debug=True)
        self.assertEqual(no_key["EMAIL_BACKEND"], CONSOLE)

    def test_production_without_a_key_uses_brevo_and_fails_clearly(self):
        # Sending then raises a configuration error (shown as the "email not
        # sent" page), and `check --deploy` warns.
        chosen = email_settings(debug=False)
        self.assertEqual(chosen, {"EMAIL_BACKEND": BREVO, "ANYMAIL": {}})


class EmailProviderCheckTests(SimpleTestCase):
    def deploy_warnings(self):
        return [
            message.id
            for message in checks.run_checks(include_deployment_checks=True)
            if message.id == "gen.W001"
        ]

    @override_settings(EMAIL_BACKEND=BREVO, ANYMAIL={})
    def test_warns_when_no_key_is_set(self):
        self.assertEqual(self.deploy_warnings(), ["gen.W001"])

    @override_settings(EMAIL_BACKEND=BREVO, ANYMAIL={"SENDGRID_API_KEY": "sg-key"})
    def test_a_sendgrid_key_no_longer_counts(self):
        self.assertEqual(self.deploy_warnings(), ["gen.W001"])

    @override_settings(EMAIL_BACKEND=BREVO, ANYMAIL={})
    def test_only_a_deploy_check(self):
        ids = [message.id for message in checks.run_checks()]
        self.assertNotIn("gen.W001", ids)

    @override_settings(EMAIL_BACKEND=BREVO, ANYMAIL={"BREVO_API_KEY": "key"})
    def test_quiet_with_a_key(self):
        self.assertEqual(self.deploy_warnings(), [])

    @override_settings(EMAIL_BACKEND=CONSOLE, ANYMAIL={})
    def test_quiet_when_emails_are_printed(self):
        self.assertEqual(self.deploy_warnings(), [])


@use_brevo
class BrevoDeliveryTests(TestCase):
    def setUp(self):
        cache.clear()  # password reset rate limits

    def test_password_reset_email_is_sent_through_brevo(self):
        user = make_user(email="reset@example.com")
        with patch(
            "requests.Session.request",
            return_value=brevo_response(201, {"messageId": "<1@smtp-relay.brevo>"}),
        ) as brevo:
            response = self.client.post(
                "/accounts/password/reset/", {"email": user.email}
            )
        self.assertEqual(response.status_code, 302)
        brevo.assert_called_once()
        call = brevo.call_args.kwargs
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], BREVO_SEND_URL)
        self.assertEqual(call["headers"]["api-key"], "test-key")
        sent = json.loads(call["data"])
        self.assertEqual(sent["sender"]["email"], SENDER)
        self.assertEqual(sent["to"], [{"email": user.email}])
        self.assertIn("/accounts/password/reset/key/", sent["textContent"])


@use_brevo
class EmailNotSentTests(TestCase):
    def setUp(self):
        cache.clear()

    def assert_email_not_sent_page(self, response):
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, "errors/email_not_sent.html")
        self.assertContains(response, "We couldn't send the email", status_code=500)

    def test_sign_up_when_brevo_refuses_the_key(self):
        with patch(
            "requests.Session.request",
            return_value=brevo_response(
                401, {"code": "unauthorized", "message": "Key not found"}
            ),
        ):
            with self.assertLogs("core.middleware", "ERROR") as logs:
                response = self.client.post("/accounts/signup/", SIGN_UP)
        self.assert_email_not_sent_page(response)
        self.assertIn("/accounts/signup/", logs.output[0])
        self.assertIn("Key not found", logs.output[0])  # Brevo's reason, for the admin
        # The page says the account exists, so it must.
        self.assertTrue(User.objects.filter(email=SIGN_UP["email"]).exists())

    @override_settings(ANYMAIL={})
    def test_password_reset_without_a_key(self):
        user = make_user(email="nokey@example.com")
        with patch("requests.Session.request") as brevo:
            with self.assertLogs("core.middleware", "ERROR"):
                response = self.client.post(
                    "/accounts/password/reset/", {"email": user.email}
                )
        self.assert_email_not_sent_page(response)
        brevo.assert_not_called()

    def test_password_reset_when_brevo_cant_be_reached(self):
        user = make_user(email="offline@example.com")
        with patch(
            "requests.Session.request", side_effect=requests.ConnectionError("down")
        ):
            with self.assertLogs("core.middleware", "ERROR"):
                response = self.client.post(
                    "/accounts/password/reset/", {"email": user.email}
                )
        self.assert_email_not_sent_page(response)


class EmailErrorMiddlewareScopeTests(SimpleTestCase):
    def test_other_errors_are_left_alone(self):
        middleware = EmailDeliveryErrorMiddleware(lambda request: None)
        request = RequestFactory().get("/")
        self.assertIsNone(middleware.process_exception(request, ValueError("boom")))
        self.assertIsNone(
            middleware.process_exception(
                request, AnymailWebhookValidationFailure("bad")
            )
        )
