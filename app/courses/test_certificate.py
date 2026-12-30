"""Certificates of completion."""

from core.testing import make_course, make_section, make_user

from django.test import TestCase


class CertificateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user(first_name="Ada", last_name="Lovelace")
        cls.course = make_course(learners=[cls.learner], provide_certificate=True)
        cls.first = make_section(cls.course)
        cls.second = make_section(cls.course)

    def setUp(self):
        self.client.force_login(self.learner)

    def url(self, course=None):
        return f"/courses/{(course or self.course).pk}/certificate"

    def complete(self, section):
        self.client.post(f"/courses/{self.course.pk}/section/{section.pk}/")

    def test_certificate_after_completing_every_section(self):
        self.client.get(f"/courses/{self.course.pk}/")
        self.complete(self.first)
        self.complete(self.second)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))

    def test_no_certificate_before_completing(self):
        self.client.get(f"/courses/{self.course.pk}/")
        self.complete(self.first)
        response = self.client.get(self.url())
        self.assertRedirects(
            response, f"/courses/{self.course.pk}/", fetch_redirect_response=False
        )

    def test_no_certificate_before_ever_opening_the_course(self):
        response = self.client.get(self.url())
        self.assertRedirects(
            response, f"/courses/{self.course.pk}/", fetch_redirect_response=False
        )

    def test_course_without_certificates(self):
        course = make_course(learners=[self.learner], provide_certificate=False)
        response = self.client.get(self.url(course))
        self.assertRedirects(
            response, f"/courses/{course.pk}/", fetch_redirect_response=False
        )

    def test_users_not_enrolled_get_no_certificate(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(self.url()).status_code, 403)
