"""Account emails, the settings page, and the API's profile and user endpoints."""

import re

from core.testing import PASSWORD, make_user

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings


class AccountSettingsTests(TestCase):
    def setUp(self):
        self.user = make_user(first_name="Ada", last_name="Lovelace")
        self.client.force_login(self.user)

    def test_settings_page(self):
        response = self.client.get("/accounts/settings/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["object"], self.user)

    def test_updating_own_name(self):
        response = self.client.post(
            "/accounts/settings/", {"first_name": "Grace", "last_name": "Hopper"}
        )
        self.assertRedirects(
            response, "/accounts/settings/", fetch_redirect_response=False
        )
        self.user.refresh_from_db()
        self.assertEqual(
            (self.user.first_name, self.user.last_name), ("Grace", "Hopper")
        )

    def test_names_are_required(self):
        self.client.post("/accounts/settings/", {"first_name": "", "last_name": ""})
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Ada")

    def test_other_fields_cannot_be_changed(self):
        self.client.post(
            "/accounts/settings/",
            {
                "first_name": "Ada",
                "last_name": "Lovelace",
                "is_staff": "on",
                "is_superuser": "on",
                "email": "x@y.z",
            },
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff or self.user.is_superuser)
        self.assertNotEqual(self.user.email, "x@y.z")

    def test_anonymous_visitors_are_sent_to_sign_in(self):
        self.client.logout()
        self.assertEqual(self.client.get("/accounts/settings/").status_code, 302)


class ApiProfileTests(TestCase):
    def test_profile_returns_the_signed_in_user(self):
        user = make_user(first_name="Ada")
        self.client.force_login(user)
        data = self.client.get("/api/profile/").json()
        self.assertEqual(data["username"], user.username)

    def test_only_admins_create_users(self):
        payload = {
            "username": "created",
            "email": "created@example.com",
            "password": "Xy-12345678",
        }
        self.client.force_login(make_user())
        self.assertEqual(self.client.post("/api/users/", payload).status_code, 403)
        self.assertFalse(User.objects.filter(username="created").exists())


class AccountEmailTests(TestCase):
    def setUp(self):
        cache.clear()  # sign-in and reset rate limits

    def test_password_reset_from_email_to_new_sign_in(self):
        user = make_user(email="reset@example.com")
        self.client.post("/accounts/password/reset/", {"email": user.email})
        link = re.search(
            r"https?://[^/\s]+(/accounts/password/reset/key/\S+/)", mail.outbox[0].body
        )
        response = self.client.get(link.group(1), follow=True)
        form_url = (
            response.redirect_chain[-1][0] if response.redirect_chain else link.group(1)
        )
        new_password = "Another#Pass-2026"
        response = self.client.post(
            form_url, {"password1": new_password, "password2": new_password}
        )
        self.assertEqual(response.status_code, 302)
        self.client.logout()
        self.client.post(
            "/accounts/login/", {"login": user.email, "password": new_password}
        )
        self.assertEqual(self.client.get("/home/").status_code, 200)

    def test_reset_link_works_only_once(self):
        user = make_user(email="once@example.com")
        self.client.post("/accounts/password/reset/", {"email": user.email})
        link = re.search(
            r"https?://[^/\s]+(/accounts/password/reset/key/\S+/)", mail.outbox[0].body
        )
        response = self.client.get(link.group(1), follow=True)
        form_url = (
            response.redirect_chain[-1][0] if response.redirect_chain else link.group(1)
        )
        self.client.post(
            form_url, {"password1": "First#Pass-2026", "password2": "First#Pass-2026"}
        )
        self.client.logout()
        self.client.get(link.group(1), follow=True)
        self.client.post(
            form_url, {"password1": "Second#Pass-2026", "password2": "Second#Pass-2026"}
        )
        user.refresh_from_db()
        self.assertTrue(user.check_password("First#Pass-2026"))

    def test_no_sign_in_before_confirming_the_email(self):
        user = User.objects.create_user(
            "unconfirmed", "unconfirmed@example.com", PASSWORD
        )
        user.emailaddress_set.create(email=user.email, verified=False, primary=True)
        self.client.post(
            "/accounts/login/", {"login": user.email, "password": PASSWORD}
        )
        self.assertEqual(self.client.get("/home/").status_code, 302)
        self.assertEqual(len(mail.outbox), 1)  # a new confirmation email

    @override_settings(
        USE_EMAIL_DOMAINS_WHITELIST=True, VALID_EMAIL_DOMAINS=["example.org"]
    )
    def test_sign_up_only_with_an_allowed_domain(self):
        data = {
            "first_name": "Dev",
            "last_name": "Tester",
            "institution": "Local",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        response = self.client.post(
            "/accounts/signup/", {**data, "email": "someone@elsewhere.com"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertFalse(User.objects.filter(email="someone@elsewhere.com").exists())
        self.client.post("/accounts/signup/", {**data, "email": "someone@EXAMPLE.org"})
        self.assertTrue(
            User.objects.filter(email__iexact="someone@example.org").exists()
        )
