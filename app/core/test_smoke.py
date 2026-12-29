"""
Smoke tests: the main user flows and every admin page load without errors.

They exist to catch breakage from framework/dependency upgrades (Django,
django-allauth, DRF, django-import-export, admin plugins), not to test
business rules. Run with:

    docker compose exec gen python manage.py test core.test_smoke
"""

import re

from courses.models import Course, Section

from django.contrib import admin
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

PASSWORD = "Corr3ct-Horse-Battery"


class PublicPagesTests(TestCase):
    def test_public_pages(self):
        for url in ["/", "/accounts/signup/", "/accounts/password/reset/", "/robots.txt", "/en/jsi18n/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_login_required_pages_redirect_anonymous_users(self):
        response = self.client.get("/home/")
        self.assertEqual(response.status_code, 302)


class AccountFlowTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_signup_confirm_email_and_login(self):
        response = self.client.post(
            "/accounts/signup/",
            {
                "first_name": "Dev",
                "last_name": "Tester",
                "email": "new-user@example.com",
                "institution": "Local",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context.get("form") and response.context["form"].errors)
        self.assertEqual(len(mail.outbox), 1)

        link = re.search(r"https?://[^/\s]+(/\S*confirm-email/\S+?/)", mail.outbox[0].body)
        self.assertIsNotNone(link, mail.outbox[0].body)
        confirm_url = link.group(1)
        self.assertEqual(self.client.get(confirm_url).status_code, 200)
        self.assertEqual(self.client.post(confirm_url).status_code, 302)

        user = User.objects.get(email="new-user@example.com")
        self.assertTrue(user.emailaddress_set.get(email="new-user@example.com").verified)

        self.client.logout()
        response = self.client.post("/accounts/login/", {"login": "new-user@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/home/").status_code, 200)

    def test_password_reset_sends_email(self):
        user = User.objects.create_user("reset-me", "reset-me@example.com", PASSWORD)
        user.emailaddress_set.create(email=user.email, verified=True, primary=True)
        response = self.client.post("/accounts/password/reset/", {"email": user.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/password/reset/key/", mail.outbox[0].body)


class CoursePagesTests(TestCase):
    # SCORM sections call the SCORM Cloud API, so they are not covered here.
    SECTION_TYPES = ["C", "D", "Q", "V", "U"]

    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_superuser("author", "author@example.com", PASSWORD)
        cls.learner = User.objects.create_user("learner", "learner@example.com", PASSWORD)
        cls.learner.emailaddress_set.create(email=cls.learner.email, verified=True, primary=True)
        cls.course = Course.objects.create(name="Smoke course", code="SMOKE1", author=cls.author)
        cls.course.members.add(cls.learner)
        cls.course.learners.add(cls.learner)
        cls.sections = {
            t: Section.objects.create(
                name=f"Section {t}", author=cls.author, course=cls.course, section_type=t, published=True
            )
            for t in cls.SECTION_TYPES
        }

    def setUp(self):
        self.client.force_login(self.learner)

    def test_dashboard(self):
        response = self.client.get("/home/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Smoke course")

    def test_course_page(self):
        self.assertEqual(self.client.get(f"/courses/{self.course.pk}/").status_code, 200)

    def test_section_pages(self):
        # The course page creates the learner's completion records; opening a
        # section directly before that currently fails (pre-existing bug).
        self.client.get(f"/courses/{self.course.pk}/")
        for section_type, section in self.sections.items():
            with self.subTest(section_type=section_type):
                response = self.client.get(f"/courses/{self.course.pk}/section/{section.pk}/")
                self.assertEqual(response.status_code, 200)


class AdminPagesTests(TestCase):
    """Every registered admin model: the changelist and the add page render."""

    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser("admin", "admin@example.com", PASSWORD)

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_admin_index(self):
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_every_changelist_and_add_page(self):
        for model, model_admin in admin.site._registry.items():
            opts = model._meta
            for view in ("changelist", "add"):
                try:
                    url = reverse(f"admin:{opts.app_label}_{opts.model_name}_{view}")
                except NoReverseMatch:
                    continue
                with self.subTest(model=opts.label, view=view):
                    response = self.client.get(url)
                    # 403: the admin class disallows adding this model
                    self.assertIn(response.status_code, (200, 403), f"{url} -> {response.status_code}")


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("api-user", "api@example.com", PASSWORD)

    def setUp(self):
        cache.clear()

    def test_token_auth_and_authenticated_requests(self):
        response = self.client.post("/api-token-auth/", {"username": "api-user", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        self.assertEqual(self.client.get("/api/profile/", **auth).status_code, 200)
        self.assertEqual(self.client.get("/api/courses/", **auth).status_code, 200)

    def test_anonymous_api_requests_are_rejected(self):
        self.assertIn(self.client.get("/api/courses/").status_code, (401, 403))

    def test_token_auth_is_rate_limited(self):
        codes = [
            self.client.post("/api-token-auth/", {"username": "api-user", "password": "wrong"}).status_code
            for _ in range(6)
        ]
        self.assertEqual(codes[:5], [400] * 5)
        self.assertEqual(codes[5], 429)
