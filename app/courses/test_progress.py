"""
Course and section progress: Status records, section completion, course
completion and section requirements.
"""

from core.testing import make_course, make_section, make_user
from courses.models import Status

from django.test import TestCase


class SectionLinkTests(TestCase):
    """Opening a section by its link works before the course page was visited."""

    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.course = make_course(learners=[cls.learner])
        cls.section = make_section(cls.course)

    def setUp(self):
        self.client.force_login(self.learner)

    def url(self):
        return f"/courses/{self.course.pk}/section/{self.section.pk}/"

    def test_section_opens_before_course_page(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)

    def test_opening_a_section_creates_the_learner_records(self):
        self.client.get(self.url())
        self.assertTrue(
            Status.objects.filter(
                learner=self.learner, course=self.course, section=None
            ).exists()
        )
        self.assertTrue(
            Status.objects.filter(learner=self.learner, section=self.section).exists()
        )


class SectionCompletionTests(TestCase):
    """A learner marks sections completed; the course completes with the last one."""

    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.course = make_course(learners=[cls.learner])
        cls.first = make_section(cls.course)
        cls.second = make_section(cls.course)

    def setUp(self):
        self.client.force_login(self.learner)
        self.client.get(f"/courses/{self.course.pk}/")

    def complete(self, section):
        url = f"/courses/{self.course.pk}/section/{section.pk}/"
        response = self.client.post(url)
        self.assertRedirects(response, url, fetch_redirect_response=False)

    def status(self, section=None):
        return Status.objects.get(
            learner=self.learner, course=self.course, section=section
        )

    def test_course_page_creates_records_for_each_published_section(self):
        unpublished = make_section(self.course, published=False)
        self.client.get(f"/courses/{self.course.pk}/")
        self.assertFalse(self.status(self.first).completed)
        self.assertFalse(self.status().completed)
        self.assertFalse(
            Status.objects.filter(learner=self.learner, section=unpublished).exists()
        )

    def test_completing_one_section_leaves_the_course_incomplete(self):
        self.complete(self.first)
        self.assertTrue(self.status(self.first).completed)
        self.assertFalse(self.status(self.second).completed)
        self.assertFalse(self.status().completed)

    def test_completing_every_section_completes_the_course(self):
        self.complete(self.first)
        self.complete(self.second)
        self.assertTrue(self.status().completed)
        response = self.client.get(f"/courses/{self.course.pk}/")
        self.assertTrue(response.context["course_completed"])
        self.assertEqual(
            response.context["sections_progress"], {"max": 2, "current": 2}
        )

    def test_progress_counts_completed_sections(self):
        self.complete(self.first)
        response = self.client.get(f"/courses/{self.course.pk}/")
        self.assertEqual(
            response.context["sections_progress"], {"max": 2, "current": 1}
        )
        self.assertFalse(response.context["course_completed"])

    def test_completing_a_section_twice_keeps_it_completed(self):
        self.complete(self.first)
        self.complete(self.first)
        self.assertTrue(self.status(self.first).completed)


class SectionRequirementTests(TestCase):
    """A section with a requirement opens only after that section is completed."""

    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.instructor = make_user()
        cls.course = make_course(learners=[cls.learner], instructors=[cls.instructor])
        cls.first = make_section(cls.course)
        cls.locked = make_section(cls.course, requirement=cls.first)

    def url(self, section):
        return f"/courses/{self.course.pk}/section/{section.pk}/"

    def test_locked_until_requirement_completed(self):
        self.client.force_login(self.learner)
        self.client.get(f"/courses/{self.course.pk}/")
        self.assertEqual(self.client.get(self.url(self.locked)).status_code, 403)
        self.client.post(self.url(self.first))
        self.assertEqual(self.client.get(self.url(self.locked)).status_code, 200)

    def test_locked_section_by_direct_link(self):
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(self.url(self.locked)).status_code, 403)

    def test_instructors_skip_requirements(self):
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(self.url(self.locked)).status_code, 200)


class CourseAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.course = make_course()
        cls.section = make_section(cls.course)

    def test_users_not_enrolled_are_refused(self):
        self.client.force_login(make_user())
        self.assertEqual(
            self.client.get(f"/courses/{self.course.pk}/").status_code, 403
        )
        self.assertEqual(
            self.client.get(
                f"/courses/{self.course.pk}/section/{self.section.pk}/"
            ).status_code,
            403,
        )

    def test_anonymous_users_are_sent_to_login(self):
        response = self.client.get(
            f"/courses/{self.course.pk}/section/{self.section.pk}/"
        )
        # GEN's sign-in page is the site root
        self.assertRedirects(
            response,
            f"/?next=/courses/{self.course.pk}/section/{self.section.pk}/",
            fetch_redirect_response=False,
        )


class CourseCompletionWithoutCoursePageTests(TestCase):
    """Sections the learner never opened still count when the course completion is reviewed."""

    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.course = make_course(learners=[cls.learner])
        cls.first = make_section(cls.course)
        cls.second = make_section(cls.course)

    def test_completing_one_section_by_link_leaves_the_course_incomplete(self):
        self.client.force_login(self.learner)
        url = f"/courses/{self.course.pk}/section/{self.first.pk}/"
        self.client.get(url)
        self.client.post(url)
        self.assertTrue(
            Status.objects.get(learner=self.learner, section=self.first).completed
        )
        self.assertFalse(
            Status.objects.get(
                learner=self.learner, course=self.course, section=None
            ).completed
        )
