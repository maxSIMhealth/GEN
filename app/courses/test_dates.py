"""
Start and end dates: a learner can use an item only while its course, its
section and the item itself are within their dates (issues #111, #157, #185).
Instructors, editors and staff are not limited by dates.
"""

import json
from datetime import timedelta

from core.testing import (
    make_course,
    make_discussion,
    make_mc_question,
    make_quiz,
    make_section,
    make_user,
    make_video,
)
from courses.models import Section
from discussions.models import Comment
from quiz.models import QuizScore

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

PAST = -timedelta(days=1)
FUTURE = timedelta(days=1)


def set_dates(obj, start=None, end=None):
    """Set start and end dates relative to now on a course, section or item."""
    now = timezone.now()
    type(obj).objects.filter(pk=obj.pk).update(
        start_date=now + start if start is not None else None,
        end_date=now + end if end is not None else None,
    )


class DatesTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.instructor = make_user()
        cls.editor = make_user()
        cls.staff = make_user(is_staff=True)
        cls.course = make_course(learners=[cls.learner], instructors=[cls.instructor])
        cls.course.members.add(cls.editor, cls.staff)
        cls.course.editors.add(cls.editor)
        cls.quiz_section = make_section(cls.course, section_type="Q")
        cls.quiz = make_quiz(cls.quiz_section)
        make_mc_question(cls.quiz, [("right", True)])
        cls.discussion_section = make_section(cls.course, section_type="D")
        cls.discussion = make_discussion(cls.discussion_section, author=cls.instructor)
        cls.video_section = make_section(cls.course, section_type="V")
        cls.video = make_video(cls.video_section, author=cls.instructor)
        cls.upload_section = make_section(cls.course, section_type="U")

    def setUp(self):
        self.client.force_login(self.learner)

    def section_url(self, section):
        return f"/courses/{self.course.pk}/section/{section.pk}/"

    def quiz_url(self):
        return self.section_url(self.quiz_section) + f"quiz/{self.quiz.pk}/"

    def discussion_url(self):
        return (
            self.section_url(self.discussion_section)
            + f"discussion/{self.discussion.pk}/"
        )

    def video_url(self):
        return self.section_url(self.video_section) + f"videos/{self.video.pk}/"

    def submit_quiz(self):
        self.client.get(self.quiz_url())
        return self.client.post(self.quiz_url(), {"csrfmiddlewaretoken": "x"})

    def quiz_submitted(self):
        return QuizScore.objects.filter(student=self.learner, quiz=self.quiz).exists()

    def listed_items(self, section):
        response = self.client.get(self.section_url(section))
        self.assertEqual(response.status_code, 200)
        return list(response.context["section_items"])

    def request_upload(self):
        url = reverse("signed_url", args=[self.course.pk, self.upload_section.pk])
        return self.client.post(
            url,
            data=json.dumps({"fileName": "clip.mp4"}),
            content_type="application/json",
        )


class ClosedSectionItemTests(DatesTestCase):
    """The section's own dates also apply to its items' direct links (#111)."""

    def test_quiz_page_sends_learners_to_the_section(self):
        set_dates(self.quiz_section, end=PAST)
        response = self.client.get(self.quiz_url())
        self.assertRedirects(
            response,
            self.section_url(self.quiz_section),
            fetch_redirect_response=False,
        )

    def test_no_quiz_submissions_in_a_closed_section(self):
        set_dates(self.quiz_section, start=FUTURE)
        self.submit_quiz()
        self.assertFalse(self.quiz_submitted())

    def test_video_player_sends_learners_to_the_section(self):
        set_dates(self.video_section, end=PAST)
        response = self.client.get(self.video_url())
        self.assertRedirects(
            response,
            self.section_url(self.video_section),
            fetch_redirect_response=False,
        )

    def test_instructors_still_take_a_closed_section_s_quiz(self):
        set_dates(self.quiz_section, end=PAST)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(self.quiz_url()).status_code, 200)


class ItemDateTests(DatesTestCase):
    """An item's own start and end dates (#111)."""

    def page(self, section):
        response = self.client.get(self.section_url(section))
        self.assertEqual(response.status_code, 200)
        return response

    def assert_badge(self, response, text):
        self.assertInHTML(
            f'<span class="badge rounded-pill bg-secondary">{text}</span>',
            response.content.decode(),
        )

    def test_closed_quiz_is_listed_with_its_dates_and_no_link(self):
        set_dates(self.quiz, start=3 * PAST, end=PAST)
        response = self.page(self.quiz_section)
        self.assertContains(response, self.quiz.name)
        self.assertNotContains(response, f'href="{self.quiz_url()}"')
        self.assertContains(response, "item-dates")
        self.assert_badge(response, "Closed")

    def test_closed_badge_sits_with_the_other_status_badges(self):
        # the right-aligned badge group, not the line with the dates
        set_dates(self.quiz, end=PAST)
        html = self.page(self.quiz_section).content.decode()
        self.assertRegex(
            html,
            r'(?s)<div class="float-end">(?:(?!</div>).)*'
            r'<span class="badge rounded-pill bg-secondary">Closed</span>',
        )

    def test_quiz_not_started_is_listed_with_no_link(self):
        set_dates(self.quiz, start=FUTURE)
        response = self.page(self.quiz_section)
        self.assertContains(response, self.quiz.name)
        self.assertNotContains(response, f'href="{self.quiz_url()}"')
        self.assert_badge(response, "Not open yet")

    def test_open_quiz_shows_its_dates_and_link(self):
        set_dates(self.quiz, start=PAST, end=FUTURE)
        response = self.page(self.quiz_section)
        self.assertContains(response, f'href="{self.quiz_url()}"')
        self.assertContains(response, "item-dates")

    def test_instructors_keep_the_link_to_a_closed_quiz(self):
        set_dates(self.quiz, end=PAST)
        self.client.force_login(self.instructor)
        response = self.page(self.quiz_section)
        self.assertContains(response, f'href="{self.quiz_url()}"')
        self.assert_badge(response, "Closed")

    def test_closed_discussion_is_listed_with_no_link(self):
        set_dates(self.discussion, end=PAST)
        response = self.page(self.discussion_section)
        self.assertContains(response, self.discussion.name)
        self.assertNotContains(response, f'href="{self.discussion_url()}"')
        self.assert_badge(response, "Closed")

    def test_closed_video_is_listed_with_no_link(self):
        set_dates(self.video, end=PAST)
        response = self.page(self.video_section)
        self.assertContains(response, self.video.name)
        self.assertNotContains(response, f'href="{self.video_url()}"')
        self.assert_badge(response, "Closed")

    def test_closed_content_item_shows_its_title_and_dates_only(self):
        from content.models import ContentItem

        section = make_section(self.course, section_type="C")
        item = ContentItem.objects.create(
            name="Reading",
            description="<p>Body of the reading</p>",
            author=self.instructor,
            section=section,
            published=True,
        )
        set_dates(item, end=PAST)
        response = self.page(section)
        self.assertContains(response, "Reading")
        self.assertNotContains(response, "Body of the reading")
        self.assert_badge(response, "Closed")

    def test_section_end_date_is_shown_without_a_start_date(self):
        set_dates(self.quiz_section, end=FUTURE)
        self.assertContains(self.page(self.quiz_section), "<b>End: </b>")

    def test_closed_quiz_page_explains_why(self):
        set_dates(self.quiz, end=PAST)
        response = self.client.get(self.quiz_url(), follow=True)
        self.assertRedirects(response, self.section_url(self.quiz_section))
        self.assertContains(response, "This item is closed")

    def test_no_submissions_to_a_closed_quiz(self):
        set_dates(self.quiz, end=PAST)
        self.submit_quiz()
        self.assertFalse(self.quiz_submitted())

    def test_no_comments_before_a_discussion_starts(self):
        set_dates(self.discussion, start=FUTURE)
        response = self.client.post(
            self.discussion_url(), {"message": "Early"}, follow=True
        )
        self.assertFalse(Comment.objects.filter(author=self.learner).exists())
        self.assertContains(response, "This item isn&#x27;t available yet")

    def test_comments_while_a_discussion_is_open(self):
        set_dates(self.discussion, start=PAST, end=FUTURE)
        self.client.post(self.discussion_url(), {"message": "On time"})
        self.assertTrue(Comment.objects.filter(author=self.learner).exists())


class CourseDateTests(DatesTestCase):
    """A course outside its dates closes all its sections to learners."""

    def test_section_page_hides_items_after_the_course_ends(self):
        set_dates(self.course, end=PAST)
        response = self.client.get(self.section_url(self.quiz_section))
        self.assertEqual(list(response.context["section_items"]), [])
        self.assertContains(response, "This course is closed")

    def test_section_page_hides_items_before_the_course_starts(self):
        set_dates(self.course, start=FUTURE)
        response = self.client.get(self.section_url(self.quiz_section))
        self.assertEqual(list(response.context["section_items"]), [])
        self.assertContains(response, "This course hasn&#x27;t started yet")

    def test_no_quiz_submissions_after_the_course_ends(self):
        set_dates(self.course, end=PAST)
        self.submit_quiz()
        self.assertFalse(self.quiz_submitted())

    def test_no_comments_after_the_course_ends(self):
        set_dates(self.course, end=PAST)
        self.client.post(self.discussion_url(), {"message": "Late"})
        self.assertFalse(Comment.objects.filter(author=self.learner).exists())

    def test_instructors_still_use_a_closed_course(self):
        set_dates(self.course, end=PAST)
        self.client.force_login(self.instructor)
        self.assertEqual(self.client.get(self.quiz_url()).status_code, 200)
        self.assertIn(self.quiz.sectionitem_ptr, self.listed_items(self.quiz_section))


class ManagerTests(DatesTestCase):
    """Editors and staff, like instructors, aren't limited by dates."""

    def test_editors_see_a_closed_section_s_items(self):
        set_dates(self.quiz_section, end=PAST)
        self.client.force_login(self.editor)
        self.assertIn(self.quiz.sectionitem_ptr, self.listed_items(self.quiz_section))

    def test_staff_see_a_closed_course_s_items(self):
        set_dates(self.course, end=PAST)
        self.client.force_login(self.staff)
        self.assertIn(self.quiz.sectionitem_ptr, self.listed_items(self.quiz_section))


class UploadDateTests(DatesTestCase):
    """Uploads check the course and section dates (#157)."""

    def test_no_uploads_after_the_section_ends(self):
        set_dates(self.upload_section, end=PAST)
        self.assertEqual(self.request_upload().status_code, 403)

    def test_no_uploads_before_the_section_starts(self):
        set_dates(self.upload_section, start=FUTURE)
        self.assertEqual(self.request_upload().status_code, 403)

    def test_no_uploads_after_the_course_ends(self):
        set_dates(self.course, end=PAST)
        self.assertEqual(self.request_upload().status_code, 403)

    def test_uploads_while_the_section_is_open(self):
        set_dates(self.upload_section, start=PAST, end=FUTURE)
        self.assertEqual(self.request_upload().status_code, 200)

    def test_upload_page_is_refused_after_the_section_ends(self):
        set_dates(self.upload_section, end=PAST)
        url = reverse("upload_video", args=[self.course.pk, self.upload_section.pk])
        response = self.client.get(url, follow=True)
        self.assertContains(response, "closed")


class SectionAfterEndDateTests(DatesTestCase):
    """Each section chooses whether its contents are hidden or shown disabled
    once its end date has passed."""

    def page(self):
        response = self.client.get(self.section_url(self.quiz_section))
        self.assertEqual(response.status_code, 200)
        return response

    def set_mode(self, mode):
        Section.objects.filter(pk=self.quiz_section.pk).update(after_end_date=mode)

    def test_contents_are_hidden_by_default(self):
        set_dates(self.quiz_section, end=PAST)
        response = self.page()
        self.assertEqual(list(response.context["section_items"]), [])
        self.assertNotContains(response, self.quiz.name)

    def test_disabled_contents_stay_listed_without_links(self):
        self.set_mode(Section.AFTER_END_DATE_DISABLE)
        set_dates(self.quiz_section, end=PAST)
        response = self.page()
        self.assertContains(response, self.quiz.name)
        self.assertNotContains(response, f'href="{self.quiz_url()}"')
        self.assertInHTML(
            '<span class="badge rounded-pill bg-secondary">Closed</span>',
            response.content.decode(),
        )

    def test_disabled_contents_still_block_direct_links(self):
        self.set_mode(Section.AFTER_END_DATE_DISABLE)
        set_dates(self.quiz_section, end=PAST)
        self.submit_quiz()
        self.assertFalse(self.quiz_submitted())

    def test_contents_stay_hidden_before_the_start_date(self):
        self.set_mode(Section.AFTER_END_DATE_DISABLE)
        set_dates(self.quiz_section, start=FUTURE)
        self.assertNotContains(self.page(), self.quiz.name)

    def test_instructors_keep_links_in_a_disabled_section(self):
        self.set_mode(Section.AFTER_END_DATE_DISABLE)
        set_dates(self.quiz_section, end=PAST)
        self.client.force_login(self.instructor)
        self.assertContains(self.page(), f'href="{self.quiz_url()}"')

    def test_the_setting_is_on_the_admin_section_form(self):
        self.client.force_login(make_user(superuser=True))
        url = reverse("admin:courses_section_change", args=[self.quiz_section.pk])
        self.assertContains(self.client.get(url), 'name="after_end_date"')

    def test_hidden_section_message_for_learners(self):
        set_dates(self.quiz_section, end=PAST)
        self.assertContains(
            self.page(),
            "This section is closed: its contents have been hidden because the end "
            "date has passed.",
        )

    def test_section_messages_for_instructors_follow_the_setting(self):
        set_dates(self.quiz_section, end=PAST)
        self.client.force_login(self.instructor)
        self.assertContains(
            self.page(),
            "This section is closed: its contents are hidden from learners because "
            "the end date has passed.",
        )
        self.set_mode(Section.AFTER_END_DATE_DISABLE)
        self.assertContains(
            self.page(),
            "This section is closed: learners can see its contents but can no longer "
            "open them because the end date has passed.",
        )

    def test_section_messages_are_translated_to_french(self):
        from django.utils import translation

        messages = [
            "This section is closed: its contents have been hidden because the end "
            "date has passed.",
            "This section is closed: its contents can no longer be opened because the "
            "end date has passed.",
            "This section is closed: its contents are hidden from learners because "
            "the end date has passed.",
            "This section is closed: learners can see its contents but can no longer "
            "open them because the end date has passed.",
        ]
        with translation.override("fr"):
            for message in messages:
                self.assertNotEqual(translation.gettext(message), message)


class DateTextsTranslationTests(TestCase):
    def test_date_texts_are_translated_to_french(self):
        from courses.support_methods import DATE_MESSAGES

        from django.utils import translation

        field = Section._meta.get_field("after_end_date")
        texts = [str(m) for level in DATE_MESSAGES.values() for m in level.values()]
        texts += [str(field.verbose_name), str(field.help_text)]
        texts += [str(label) for _, label in Section.AFTER_END_DATE_CHOICES]
        texts += ["Not open yet", "Closed", "Start", "End"]
        with translation.override("fr"):
            missing = [t for t in texts if translation.gettext(t) == t]
        self.assertEqual(missing, [])
