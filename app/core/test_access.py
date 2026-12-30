"""
Who can open what: course pages, section items, instructor-only pages, the
admin and the API, for anonymous visitors, users not enrolled, learners,
instructors and staff. Also that an item can't be reached through the URL of
a course it doesn't belong to.
"""

from core.testing import (
    make_course,
    make_mc_question,
    make_quiz,
    make_section,
    make_user,
)
from discussions.models import Discussion
from videos.models import VideoFile

from django.test import TestCase


def make_discussion(section, author, **extra):
    return Discussion.objects.create(
        name=extra.pop("name", "Discussion"),
        description="About this",
        author=author,
        course=section.course,
        section=section,
        published=True,
        **extra,
    )


def make_video(section, author, published=True):
    return VideoFile.objects.create(
        name="Video",
        internal_name="video",
        author=author,
        course=section.course,
        section=section,
        published=published,
    )


class AccessTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.other_learner = make_user()
        cls.instructor = make_user()
        cls.outsider = make_user()
        cls.course = make_course(
            learners=[cls.learner, cls.other_learner], instructors=[cls.instructor]
        )
        cls.quiz_section = make_section(cls.course, section_type="Q")
        cls.quiz = make_quiz(cls.quiz_section)
        make_mc_question(cls.quiz, [("right", True)])
        cls.discussion_section = make_section(cls.course, section_type="D")
        cls.discussion = make_discussion(
            cls.discussion_section, author=cls.learner, name="Original"
        )
        cls.video_section = make_section(cls.course, section_type="V")
        cls.video = make_video(cls.video_section, author=cls.course.author)

        # a course the learner is not enrolled in
        cls.other_course = make_course()
        cls.other_section = make_section(cls.other_course)
        cls.other_quiz_section = make_section(cls.other_course, section_type="Q")
        cls.other_quiz = make_quiz(cls.other_quiz_section)
        make_mc_question(cls.other_quiz, [("right", True)])
        cls.other_discussion = make_discussion(
            cls.other_quiz_section, author=cls.other_course.author
        )
        cls.other_video = make_video(
            cls.other_quiz_section, author=cls.other_course.author
        )

    def base(self, section=None):
        url = f"/courses/{self.course.pk}/"
        return url + f"section/{section.pk}/" if section else url

    def course_urls(self):
        return {
            "course": self.base(),
            "section": self.base(self.quiz_section),
            "quiz": self.base(self.quiz_section) + f"quiz/{self.quiz.pk}/",
            "discussion": self.base(self.discussion_section)
            + f"discussion/{self.discussion.pk}/",
            "edit discussion": self.base(self.discussion_section)
            + f"discussion/{self.discussion.pk}/edit/",
            "video": self.base(self.video_section) + f"videos/{self.video.pk}/",
        }


class AnonymousAccessTests(AccessTestCase):
    def test_course_pages_send_anonymous_visitors_to_sign_in(self):
        for name, url in self.course_urls().items():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertRedirects(
                    response, f"/?next={url}", fetch_redirect_response=False
                )

    def test_editing_a_discussion_requires_signing_in(self):
        url = self.course_urls()["edit discussion"]
        self.client.post(url, {"name": "Changed", "description": "Changed"})
        self.discussion.refresh_from_db()
        self.assertEqual(self.discussion.name, "Original")


class NotEnrolledAccessTests(AccessTestCase):
    def test_course_pages_refuse_users_not_enrolled(self):
        self.client.force_login(self.outsider)
        for name, url in self.course_urls().items():
            with self.subTest(page=name):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_users_not_enrolled_cannot_edit_a_discussion(self):
        self.client.force_login(self.outsider)
        url = self.course_urls()["edit discussion"]
        self.client.post(url, {"name": "Changed", "description": "Changed"})
        self.discussion.refresh_from_db()
        self.assertEqual(
            (self.discussion.name, self.discussion.author), ("Original", self.learner)
        )


class CrossCourseAccessTests(AccessTestCase):
    """Items of another course can't be opened through the URL of the learner's own course."""

    def setUp(self):
        self.client.force_login(self.learner)

    def test_section_of_another_course(self):
        self.assertEqual(
            self.client.get(self.base(self.other_section)).status_code, 404
        )

    def test_items_of_another_course(self):
        own = self.base(self.quiz_section)
        urls = {
            "quiz": own + f"quiz/{self.other_quiz.pk}/",
            "quiz result": own + f"quiz/{self.other_quiz.pk}/result/",
            "discussion": own + f"discussion/{self.other_discussion.pk}/",
            "edit discussion": own + f"discussion/{self.other_discussion.pk}/edit/",
            "video": own + f"videos/{self.other_video.pk}/",
        }
        for name, url in urls.items():
            with self.subTest(page=name):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_item_from_another_section_of_the_same_course(self):
        url = self.base(self.discussion_section) + f"quiz/{self.quiz.pk}/"
        self.assertEqual(self.client.get(url).status_code, 404)


class EditDiscussionTests(AccessTestCase):
    def url(self):
        return self.course_urls()["edit discussion"]

    def test_the_author_sees_their_discussion_in_the_form(self):
        self.client.force_login(self.learner)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].instance, self.discussion)

    def test_the_author_can_edit(self):
        self.client.force_login(self.learner)
        response = self.client.post(
            self.url(), {"name": "Renamed", "description": "New text"}
        )
        self.assertRedirects(
            response, self.base(self.discussion_section), fetch_redirect_response=False
        )
        self.discussion.refresh_from_db()
        self.assertEqual(
            (self.discussion.name, self.discussion.description), ("Renamed", "New text")
        )
        self.assertEqual(self.discussion.author, self.learner)

    def test_other_learners_cannot_edit(self):
        self.client.force_login(self.other_learner)
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        response = self.client.post(
            self.url(), {"name": "Hijacked", "description": "Hijacked"}
        )
        self.assertEqual(response.status_code, 403)
        self.discussion.refresh_from_db()
        self.assertEqual(
            (self.discussion.name, self.discussion.author), ("Original", self.learner)
        )


class InstructorPagesTests(AccessTestCase):
    def results_url(self):
        return self.base(self.quiz_section) + f"quiz/{self.quiz.pk}/result_list/"

    def test_learners_cannot_see_everyone_s_quiz_results(self):
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(self.results_url()).status_code, 403)

    def test_instructors_see_quiz_results(self):
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(self.results_url()).status_code, 200)

    def test_the_quiz_author_sees_quiz_results(self):
        self.client.force_login(self.course.author)
        self.assertEqual(self.client.get(self.results_url()).status_code, 200)

    def test_results_of_a_missing_quiz(self):
        self.client.force_login(self.instructor)
        url = self.base(self.quiz_section) + "quiz/999999/result_list/"
        self.assertEqual(self.client.get(url).status_code, 404)


class AdminAccessTests(AccessTestCase):
    def test_only_staff_reach_the_admin(self):
        for user in (self.learner, self.instructor):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get("/en/admin/")
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])
        self.client.force_login(self.course.author)
        self.assertEqual(self.client.get("/en/admin/").status_code, 200)


class ApiAccessTests(AccessTestCase):
    def test_anonymous_requests_are_refused(self):
        for url in (
            "/api/courses/",
            "/api/profile/",
            f"/api/courses/{self.course.pk}/",
        ):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (401, 403))

    def test_course_list_shows_only_the_learner_s_courses(self):
        self.client.force_login(self.learner)
        ids = [course["id"] for course in self.client.get("/api/courses/").json()]
        self.assertIn(self.course.pk, ids)
        self.assertNotIn(self.other_course.pk, ids)

    def test_course_details_of_another_course(self):
        self.client.force_login(self.learner)
        self.assertEqual(
            self.client.get(f"/api/courses/{self.other_course.pk}/").status_code, 404
        )

    def test_section_details_of_own_course(self):
        self.client.force_login(self.learner)
        url = f"/api/courses/{self.course.pk}/section/{self.quiz_section.pk}/"
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_section_details_of_another_course(self):
        self.client.force_login(self.learner)
        for course in (self.course, self.other_course):
            url = f"/api/courses/{course.pk}/section/{self.other_section.pk}/"
            with self.subTest(course_in_url=course.code):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_learners_cannot_change_sections(self):
        self.client.force_login(self.learner)
        url = f"/api/courses/{self.course.pk}/section/{self.quiz_section.pk}/"
        response = self.client.patch(
            url, {"name": "Changed"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 403)

    def test_section_items_are_limited_to_their_author(self):
        self.client.force_login(self.other_learner)
        url = f"/api/courses/{self.course.pk}/section/{self.discussion_section.pk}/item/{self.discussion.pk}/"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertTrue(Discussion.objects.filter(pk=self.discussion.pk).exists())

    def test_user_list_is_for_admins_only(self):
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.client.force_login(self.course.author)
        self.assertEqual(self.client.get("/api/users/").status_code, 200)

    def test_video_upload_refuses_users_not_enrolled(self):
        upload_section = make_section(self.course, section_type="U")
        self.client.force_login(self.outsider)
        url = f"/api/courses/{self.course.pk}/section/{upload_section.pk}/upload/"
        self.assertEqual(self.client.post(url, {}).status_code, 403)
        self.assertFalse(VideoFile.objects.filter(author=self.outsider).exists())

    def test_video_upload_follows_the_upload_page_rules(self):
        self.client.force_login(self.learner)
        # a quiz section accepts no uploads
        url = f"/api/courses/{self.course.pk}/section/{self.quiz_section.pk}/upload/"
        self.assertEqual(self.client.post(url, {}).status_code, 403)
        # a section of another course, through the learner's own course
        url = f"/api/courses/{self.course.pk}/section/{self.other_section.pk}/upload/"
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_video_upload_to_a_missing_course(self):
        self.client.force_login(self.learner)
        url = f"/api/courses/999999/section/{self.quiz_section.pk}/upload/"
        self.assertIn(self.client.post(url, {}).status_code, (403, 404))


class ApiVideoUploadTests(AccessTestCase):
    # smallest file libmagic recognises as video/mp4 (an ftyp box)
    MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64

    def setUp(self):
        self.upload_section = make_section(self.course, section_type="U")
        self.url = (
            f"/api/courses/{self.course.pk}/section/{self.upload_section.pk}/upload/"
        )
        self.client.force_login(self.learner)

    def test_a_learner_uploads_a_video(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        video = SimpleUploadedFile("clip.mp4", self.MP4, content_type="video/mp4")
        response = self.client.post(self.url, {"file": video})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(
            VideoFile.objects.filter(
                author=self.learner, section=self.upload_section
            ).exists()
        )

    def test_an_upload_needs_a_file(self):
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            VideoFile.objects.filter(
                author=self.learner, section=self.upload_section
            ).exists()
        )

    def test_section_item_through_another_section(self):
        url = f"/api/courses/{self.course.pk}/section/{self.quiz_section.pk}/item/{self.discussion.pk}/"
        self.assertEqual(self.client.get(url).status_code, 404)
