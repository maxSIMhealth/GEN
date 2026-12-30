"""Stored HTML is cleaned before it is shown (Phase 3).

Learners can write some of the fields that pages display as HTML (discussion
descriptions, descriptions of videos they upload), and staff write the rest with
TinyMCE. Everything goes through the `clean_html` filter, which keeps the markup
TinyMCE produces and drops scripts, event handlers, unsafe URLs, frames from
unknown hosts, and arbitrary classes and styles.
"""

from core.html_sanitizer import clean_html
from courses.models import Course, Section
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

PASSWORD = "Corr3ct-Horse-Battery"
ATTACK = (
    '<img src="x" onerror="alert(1)">'
    "<script>alert(2)</script>"
    '<a href="javascript:alert(3)">link</a>'
    '<iframe src="https://evil.example/phish"></iframe>'
    '<p style="position:fixed;top:0">overlay</p>'
)


def assert_attack_neutralised(test, html):
    for needle in ("onerror", "<script>alert", "alert(2)", "javascript:alert", "evil.example", "position:fixed"):
        test.assertNotIn(needle, html)


class LearnerHtmlTests(TestCase):
    """
    HTML written outside the admin that other users see: discussion
    descriptions (course editors) and video descriptions (learners).
    """

    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_superuser("author", "author@example.com", PASSWORD)
        cls.learner = User.objects.create_user("learner", "learner@example.com", PASSWORD)
        cls.course = Course.objects.create(name="HTML course", code="HTML1", author=cls.author)
        cls.course.members.add(cls.learner)
        cls.course.learners.add(cls.learner)
        cls.editor = User.objects.create_user("editor", "editor@example.com", PASSWORD)
        cls.course.members.add(cls.editor)
        cls.course.editors.add(cls.editor)

    def setUp(self):
        self.client.force_login(self.learner)
        # Creates the learner's completion records (see CoursePagesTests.test_section_pages)
        self.client.get(f"/courses/{self.course.pk}/")

    def _section(self, section_type):
        return Section.objects.create(
            name=f"Section {section_type}", author=self.author, course=self.course,
            section_type=section_type, published=True,
        )

    def test_discussion_description(self):
        from discussions.models import Discussion

        section = self._section("D")
        # only course editors create discussions; the learner then reads it
        self.client.force_login(self.editor)
        response = self.client.post(
            f"/courses/{self.course.pk}/section/{section.pk}/discussion/new/",
            {"name": "Hello", "description": ATTACK, "submit": "Submit"},
        )
        self.assertEqual(response.status_code, 302)
        discussion = Discussion.objects.get(name="Hello")

        self.client.force_login(self.learner)
        for url in (
            f"/courses/{self.course.pk}/section/{section.pk}/",
            f"/courses/{self.course.pk}/section/{section.pk}/discussion/{discussion.pk}/",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                assert_attack_neutralised(self, response.content.decode())
                self.assertContains(response, "overlay")  # the text itself stays

    def test_video_description(self):
        from videos.models import VideoFile

        section = self._section("V")
        self.client.get(f"/courses/{self.course.pk}/")
        VideoFile.objects.create(
            name="Clip", description=ATTACK, author=self.learner, item_type="VID",
            course=self.course, section=section, published=True,
        )
        response = self.client.get(f"/courses/{self.course.pk}/section/{section.pk}/")
        self.assertEqual(response.status_code, 200)
        assert_attack_neutralised(self, response.content.decode())


@override_settings(HTML_EMBED_ORIGINS=["https://media.example.org", "https://www.youtube.com"])
class CleanHtmlTests(TestCase):
    def test_keeps_tinymce_markup(self):
        html = (
            '<h2>Title</h2><p class="mb-3"><strong>Bold</strong> <em>it</em> <u>u</u> '
            '<span style="text-decoration: underline; color: #e03e2d;">styled</span></p>'
            '<ol type="a"><li>one</li></ol><ul><li>two</li></ul>'
            '<table><tbody><tr><td colspan="2">cell</td></tr></tbody></table>'
            '<a href="mailto:help@example.com">mail</a>'
        )
        cleaned = clean_html(html)
        for kept in ("<h2>Title</h2>", 'class="mb-3"', "<strong>Bold</strong>", "<em>it</em>", "<u>u</u>",
                     'type="a"', "<li>two</li>", 'colspan="2"', 'href="mailto:help@example.com"'):
            self.assertIn(kept, cleaned)
        compact = cleaned.replace(" ", "")
        self.assertIn("text-decoration:underline", compact)
        self.assertIn("color:#e03e2d", compact)

    def test_embeds_from_allowed_hosts_only(self):
        allowed = clean_html(
            '<div class="ratio ratio-16x9 pt-5"><iframe class="embed-responsive-item" '
            'src="https://media.example.org/item/index.html" allowfullscreen="allowfullscreen"></iframe></div>'
        )
        self.assertIn('src="https://media.example.org/item/index.html"', allowed)
        self.assertIn('class="ratio ratio-16x9 pt-5"', allowed)
        self.assertIn('class="embed-responsive-item"', allowed)
        self.assertIn("allowfullscreen", allowed)

        for src in ("https://evil.example/x", "http://media.example.org/x", "https://media.example.org.evil.example/x"):
            with self.subTest(src=src):
                self.assertNotIn("src=", clean_html(f'<iframe src="{src}"></iframe>'))

    def test_drops_unknown_classes_and_styles(self):
        cleaned = clean_html(
            '<p class="mb-3 position-fixed top-0 w-100" style="color: red; position: fixed; background-image: url(x)">t</p>'
        )
        self.assertIn('class="mb-3"', cleaned)
        self.assertNotIn("position", cleaned)
        self.assertNotIn("background-image", cleaned)
        self.assertIn("color:red", cleaned.replace(" ", ""))

    def test_links_open_safely(self):
        cleaned = clean_html('<a href="https://example.com" target="_blank">x</a>')
        self.assertIn('rel="noopener noreferrer"', cleaned)

    def test_plain_text_is_escaped(self):
        self.assertEqual(clean_html("a < b & c"), "a &lt; b &amp; c")

    def test_empty_values(self):
        self.assertEqual(clean_html(None), "")
        self.assertEqual(clean_html(""), "")
