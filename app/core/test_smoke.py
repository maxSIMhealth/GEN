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
        self.assertEqual((user.first_name, user.last_name), ("Dev", "Tester"))
        self.assertEqual(user.username, f"user_{user.pk}")
        self.assertEqual(user.profile.institution, "Local")

        self.client.logout()
        response = self.client.post("/accounts/login/", {"login": "new-user@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/home/").status_code, 200)

    def test_signup_with_registered_email_creates_no_account(self):
        User.objects.create_user("existing", "taken@example.com", PASSWORD)
        response = self.client.post(
            "/accounts/signup/",
            {
                "first_name": "Other",
                "last_name": "Person",
                "email": "taken@example.com",
                "institution": "Local",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertIn(response.status_code, (200, 302))
        self.assertEqual(User.objects.filter(email__iexact="taken@example.com").count(), 1)

    def test_password_reset_sends_email(self):
        user = User.objects.create_user("reset-me", "reset-me@example.com", PASSWORD)
        user.emailaddress_set.create(email=user.email, verified=True, primary=True)
        response = self.client.post("/accounts/password/reset/", {"email": user.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/password/reset/key/", mail.outbox[0].body)


class SocialLoginButtonsTests(TestCase):
    """The social sign-in buttons render for the configured providers."""

    def test_provider_buttons_link_to_allauth_login(self):
        from allauth.socialaccount.models import SocialApp

        from django.contrib.sites.models import Site
        from django.template.loader import render_to_string
        from django.test import RequestFactory

        for provider in ("google", "microsoft"):
            app = SocialApp.objects.create(provider=provider, name=provider, client_id="test-id", secret="test-secret")
            app.sites.add(Site.objects.get_current())
        request = RequestFactory().get("/")
        html = render_to_string(
            "socialaccount/snippets/provider_list_buttons.html", {"process": "login"}, request=request
        )
        self.assertIn("/accounts/google/login/", html)
        self.assertIn("/accounts/microsoft/login/", html)


class SocialAdapterDomainTests(TestCase):
    """With the allow-list on, social sign-in from other email domains is refused."""

    def _pre_social_login(self, email):
        from types import SimpleNamespace

        from accounts.adapter import CustomSocialAccountAdapter

        from django.test import RequestFactory

        request = RequestFactory().get("/")
        sociallogin = SimpleNamespace(user=User(email=email))
        CustomSocialAccountAdapter(request).pre_social_login(request, sociallogin)

    def test_allow_list(self):
        from allauth.exceptions import ImmediateHttpResponse

        from django.test import override_settings

        with override_settings(USE_EMAIL_DOMAINS_WHITELIST=True, VALID_EMAIL_DOMAINS=["example.org"]):
            self._pre_social_login("someone@Example.org")  # allowed (case-insensitive)
            with self.assertRaises(ImmediateHttpResponse):
                self._pre_social_login("someone@elsewhere.com")
            with self.assertRaises(ImmediateHttpResponse):
                self._pre_social_login("")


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


class ImportExportAdminTests(TestCase):
    """Admin export (users, FAQs, quiz scores, question attempts) and FAQ import."""

    @classmethod
    def setUpTestData(cls):
        from core.models import HelpFaq
        from quiz.models import MCAnswer, MCQuestion, QuestionAttempt, Quiz, QuizScore
        from videos.models import VideoFile

        cls.admin_user = User.objects.create_superuser("admin", "admin@example.com", PASSWORD)
        learner = User.objects.create_user("learner", "learner@example.com", PASSWORD)
        course = Course.objects.create(name="Export course", code="EXP1", author=cls.admin_user)
        section = Section.objects.create(
            name="Quiz section", author=cls.admin_user, course=course, section_type="Q", published=True
        )
        video = VideoFile.objects.create(
            name="Intro video", internal_name="intro-int", author=cls.admin_user, item_type="VID",
            course=course, section=section,
        )
        quiz = Quiz.objects.create(
            name="Quiz one", author=cls.admin_user, item_type="QUZ", course=course, section=section, video=video
        )
        question = MCQuestion.objects.create(
            question_type="M", author=cls.admin_user, quiz=quiz, content="2+2?", value=3
        )
        answer = MCAnswer.objects.create(question=question, content="Four")
        score = QuizScore.objects.create(student=learner, quiz=quiz, course=course, score=3, max_score=3)
        QuestionAttempt.objects.create(
            question_type="M", student=learner, quiz=quiz, quiz_score=score, course=course, section=section,
            question=question, multiplechoice_answer=answer, video=video, answer_content="Four", correct=True,
        )
        HelpFaq.objects.create(question="How do I log in?", answer="With your email.")

    def setUp(self):
        self.client.force_login(self.admin_user)

    @staticmethod
    def _choice(form, field, label):
        """Index of the import/export format called `label` (e.g. "csv")."""
        return next(value for value, text in form.fields[field].choices if str(text).lower() == label)

    def _export_csv(self, model, expected_header):
        admin_name = f"admin:{model._meta.app_label}_{model._meta.model_name}"
        changelist = reverse(f"{admin_name}_changelist")
        pks = [str(pk) for pk in model.objects.values_list("pk", flat=True)]
        # 1. the changelist action opens the export page for the selected rows
        response = self.client.post(changelist, {"action": "export_admin_action", "_selected_action": pks})
        self.assertEqual(response.status_code, 200, model.__name__)
        form = response.context["form"]
        # 2. submit that page as the browser would: all fields ticked, CSV format
        data = {name: "on" for name, field in form.fields.items() if field.initial is True}
        data.update(format=self._choice(form, "format", "csv"), export_items=pks)
        if "resource" in form.fields:
            data["resource"] = form.fields["resource"].choices[0][0]
        response = self.client.post(reverse(f"{admin_name}_export"), data)
        self.assertEqual(response.status_code, 200, model.__name__)
        self.assertIn("text/csv", response["Content-Type"])
        lines = response.content.decode("utf-8-sig").splitlines()
        self.assertEqual(lines[0], expected_header, model.__name__)
        self.assertEqual(len(lines), 1 + len(pks), model.__name__)
        return lines

    def test_export_users(self):
        self._export_csv(User, "id,username,email,first_name,last_name,date_joined,last_login")

    def test_export_quiz_scores(self):
        from quiz.models import QuizScore

        lines = self._export_csv(
            QuizScore,
            "id,created,student,course_name,course_code,section_name,quiz_name,video_name,"
            "video_internal_name,score,max_score",
        )
        self.assertIn(",Export course,EXP1,Quiz section,Quiz one,Intro video,intro-int,3,3", lines[1])

    def test_export_question_attempts(self):
        from quiz.models import QuestionAttempt

        lines = self._export_csv(
            QuestionAttempt,
            "id,created,participant_id,course_name,course_code,section_name,quiz_name,video_name,"
            "video_internal_name,video_author_id,video_section,question_type,question_content,"
            "multiplechoice_answer__content,answer_content,question_value,correct",
        )
        self.assertIn(",M,2+2?,Four,Four,3,1", lines[1])

    def test_export_and_import_faqs(self):
        from core.models import HelpFaq

        self._export_csv(HelpFaq, "id,question,answer")

        from django.core.files.uploadedfile import SimpleUploadedFile

        import_url = reverse("admin:core_helpfaq_import")
        form = self.client.get(import_url).context["form"]
        csv_file = SimpleUploadedFile("faqs.csv", b"id,question,answer\n,Where are my courses?,On the dashboard.\n")
        data = {"import_file": csv_file, "format": self._choice(form, "format", "csv")}
        if "resource" in form.fields:
            data["resource"] = form.fields["resource"].choices[0][0]
        # 1. upload: shows the preview with a confirm form
        response = self.client.post(import_url, data)
        self.assertEqual(response.status_code, 200)
        confirm = response.context["confirm_form"]
        self.assertFalse(response.context["result"].has_errors())
        # 2. confirm: rows are created
        response = self.client.post(reverse("admin:core_helpfaq_process_import"), confirm.initial)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(HelpFaq.objects.filter(question="Where are my courses?").exists())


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
