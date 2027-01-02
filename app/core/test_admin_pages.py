"""Admin pages stay light as courses grow: the quiz page lists its questions
compactly, rows don't repeat the user list, and list pages don't query per row."""

from html.parser import HTMLParser

from core.testing import (
    make_course,
    make_mc_question,
    make_quiz,
    make_section,
    make_user,
)
from courses.models import Status
from quiz.models import Likert, OpenEnded, Question

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse


class AdminForm(HTMLParser):
    """The fields a browser would post back from an admin change form."""

    def __init__(self, html):
        super().__init__()
        self.data, self._select, self._textarea = {}, None, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        name = a.get("name")
        if (
            tag == "input"
            and name
            and a.get("type") not in ("submit", "button", "file")
        ):
            if a.get("type") in ("checkbox", "radio"):
                if "checked" in a:
                    self.data[name] = a.get("value", "on")
            else:
                self.data[name] = a.get("value", "")
        elif tag == "select" and name:
            self._select = name
            self.data.setdefault(name, "")
        elif tag == "option" and self._select and "selected" in a:
            self.data[self._select] = a.get("value", "")
        elif tag == "textarea" and name:
            self._textarea = name
            self.data[name] = ""

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "textarea":
            self._textarea = None

    def handle_data(self, data):
        if self._textarea:
            self.data[self._textarea] += data


def queries(fn):
    with CaptureQueriesContext(connection) as captured:
        fn()
    return len(captured.captured_queries)


class AdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user(superuser=True)
        cls.course = make_course(author=cls.admin)
        cls.section = make_section(cls.course, section_type="Q")
        cls.quiz = make_quiz(cls.section)

    def setUp(self):
        self.client.force_login(self.admin)

    def quiz_url(self, quiz=None):
        return reverse("admin:quiz_quiz_change", args=[(quiz or self.quiz).pk])

    def add_questions(self, quiz, count):
        for _ in range(count):
            make_mc_question(quiz, [("Yes", True), ("No", False)])


class QuizPageTests(AdminTestCase):
    def test_questions_are_listed_without_editors_or_user_lists(self):
        self.add_questions(self.quiz, 3)
        html = self.client.get(self.quiz_url()).content.decode()
        for field in ("content_en", "content_fr", "additional_content_en", "author"):
            self.assertNotIn(f'name="questions-0-{field}"', html)
        question = self.quiz.questions.first()
        self.assertIn(question.content, html)

    def test_preview_decodes_characters_and_the_page_loads_its_stylesheet(self):
        make_mc_question(self.quiz, [("Yes", True)])
        Question.objects.filter(quiz=self.quiz).update(
            content="<p>Salt &amp; pepper</p>", content_en="<p>Salt &amp; pepper</p>"
        )
        html = self.client.get(self.quiz_url()).content.decode()
        preview = html.split('class="field-question_text"', 1)[1].split("</td>", 1)[0]
        self.assertIn("Salt &amp; pepper", preview)
        self.assertNotIn("&amp;amp;", preview)
        self.assertNotIn("&lt;p&gt;", preview)
        self.assertIn("css/admin.css", html)

    def test_each_row_links_to_its_question_type_s_page(self):
        mc, _ = make_mc_question(self.quiz, [("Yes", True)])
        likert = Likert.objects.create(
            quiz=self.quiz, author=self.admin, question_type="L", content="Agree?"
        )
        open_ended = OpenEnded.objects.create(
            quiz=self.quiz, author=self.admin, question_type="O", content="Why?"
        )
        html = self.client.get(self.quiz_url()).content.decode()
        for question, admin_name in (
            (mc, "mcquestion"),
            (likert, "likert"),
            (open_ended, "openended"),
        ):
            url = reverse(f"admin:quiz_{admin_name}_change", args=[question.pk])
            self.assertIn(f'href="{url}?return_to=quiz"', html)

    def test_add_links_open_each_question_type_with_the_quiz_filled_in(self):
        html = self.client.get(self.quiz_url()).content.decode()
        for admin_name in ("mcquestion", "likert", "openended", "questiongroupheader"):
            url = reverse(f"admin:quiz_{admin_name}_add")
            self.assertIn(f'href="{url}?quiz={self.quiz.pk}&amp;return_to=quiz"', html)
        response = self.client.get(
            reverse("admin:quiz_mcquestion_add")
            + f"?quiz={self.quiz.pk}&return_to=quiz"
        )
        self.assertEqual(
            AdminForm(response.content.decode()).data["quiz"], str(self.quiz.pk)
        )

    def test_query_count_does_not_grow_with_the_number_of_questions(self):
        small = make_quiz(self.section)
        self.add_questions(small, 2)
        large = make_quiz(self.section)
        self.add_questions(large, 12)
        self.client.get(self.quiz_url(small))  # warm up caches
        few = queries(lambda: self.client.get(self.quiz_url(small)))
        many = queries(lambda: self.client.get(self.quiz_url(large)))
        self.assertEqual(many, few)

    def test_saving_the_quiz_page_reorders_and_keeps_question_text(self):
        self.add_questions(self.quiz, 3)
        first, second, third = self.quiz.questions.order_by("custom_order")
        form = AdminForm(self.client.get(self.quiz_url()).content.decode()).data
        rows = {
            int(form[f"questions-{i}-id"]): i
            for i in range(int(form["questions-TOTAL_FORMS"]))
        }
        for question, position in ((third, 1), (second, 2), (first, 3)):
            form[f"questions-{rows[question.pk]}-custom_order"] = str(position)
        response = self.client.post(self.quiz_url(), form)
        self.assertEqual(response.status_code, 302, response.content[:2000])
        order = list(self.quiz.questions.order_by("custom_order"))
        self.assertEqual(order, [third, second, first])
        for question in order:
            question.refresh_from_db()
            self.assertTrue(question.content.startswith("Question "))


class QuestionPageTests(AdminTestCase):
    def test_saving_a_question_opened_from_the_quiz_returns_to_the_quiz(self):
        question, _ = make_mc_question(self.quiz, [("Yes", True), ("No", False)])
        url = (
            reverse("admin:quiz_mcquestion_change", args=[question.pk])
            + "?return_to=quiz"
        )
        form = AdminForm(self.client.get(url).content.decode()).data
        form["content_en"] = "Edited question"
        form["_save"] = "Save"
        response = self.client.post(url, form)
        self.assertRedirects(response, self.quiz_url(), fetch_redirect_response=False)
        self.assertEqual(
            Question.objects.get(pk=question.pk).content_en, "Edited question"
        )

    def test_save_and_continue_stays_on_the_question(self):
        question, _ = make_mc_question(self.quiz, [("Yes", True)])
        url = (
            reverse("admin:quiz_mcquestion_change", args=[question.pk])
            + "?return_to=quiz"
        )
        form = AdminForm(self.client.get(url).content.decode()).data
        form["_continue"] = "Save and continue editing"
        response = self.client.post(url, form)
        self.assertNotEqual(response["Location"], self.quiz_url())

    def test_without_return_to_the_question_list_is_unchanged(self):
        question, _ = make_mc_question(self.quiz, [("Yes", True)])
        url = reverse("admin:quiz_mcquestion_change", args=[question.pk])
        form = AdminForm(self.client.get(url).content.decode()).data
        form["_save"] = "Save"
        response = self.client.post(url, form)
        self.assertTrue(
            response["Location"].startswith(reverse("admin:quiz_mcquestion_changelist"))
        )


class CoursePageTests(AdminTestCase):
    def test_section_rows_do_not_repeat_the_user_list(self):
        for _ in range(5):
            make_user()
        for _ in range(3):
            make_section(self.course)
        html = self.client.get(
            reverse("admin:courses_course_change", args=[self.course.pk])
        ).content.decode()
        parser_options = html.split('name="sections-0-author"', 1)[1].split(
            "</select>", 1
        )[0]
        self.assertLessEqual(parser_options.count("<option"), 2)

    def test_section_rows_add_at_most_one_query_each(self):
        # each search box looks up only its selected item (here, the row's
        # author), instead of loading every user, section and quiz
        url = reverse("admin:courses_course_change", args=[self.course.pk])
        make_section(self.course)
        self.client.get(url)
        few = queries(lambda: self.client.get(url))
        for _ in range(8):
            make_section(self.course)
        self.assertLessEqual(queries(lambda: self.client.get(url)) - few, 8)


class StatusListTests(AdminTestCase):
    def test_query_count_does_not_grow_with_rows(self):
        url = reverse("admin:courses_status_changelist")
        learners = [make_user() for _ in range(6)]
        sections = [make_section(self.course) for _ in range(4)]

        def add_rows(users):
            for user in users:
                for section in sections:
                    Status.objects.create(
                        learner=user, course=self.course, section=section
                    )

        add_rows(learners[:1])
        self.client.get(url)
        few = queries(lambda: self.client.get(url))
        add_rows(learners[1:])
        self.assertEqual(queries(lambda: self.client.get(url)), few)
