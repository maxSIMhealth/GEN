"""FAQ answers on the help page: the {% support_emails %} placeholder.

FAQ text is copied between instances whose support addresses differ, so the
placeholder is replaced with this instance's SUPPORT_EMAILS when shown. It's a
plain text substitution: stored content is never rendered as a template.
"""

import re

from core.models import HelpFaq
from core.testing import make_user

from django.test import TestCase, override_settings
from django.urls import reverse

CONTACT = (
    "<p>You can contact GEN's support by sending an email to {% support_emails %}.</p>"
)


class FaqSupportEmailsTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())

    def shown_answer(self, answer):
        """The FAQ item's answer as the help page shows it (the page has other
        support links, outside the answer)."""
        HelpFaq.objects.create(question_en="How do I get help?", answer_en=answer)
        response = self.client.get(reverse("help"))
        self.assertEqual(response.status_code, 200)
        bodies = re.findall(
            r'<div class="accordion-body pb-0">(.*?)</div>',
            response.content.decode(),
            re.S,
        )
        self.assertEqual(len(bodies), 1)
        return bodies[0].strip()

    @override_settings(SUPPORT_EMAILS=["support@gen.example.org"])
    def test_placeholder_becomes_the_support_link(self):
        shown = self.shown_answer(CONTACT)
        self.assertInHTML(
            '<a class="text-dark" href="mailto:support@gen.example.org">support@gen.example.org</a>',
            shown,
        )
        self.assertNotIn("support_emails", shown)

    @override_settings(SUPPORT_EMAILS=["one@gen.example.org", "two@gen.example.org"])
    def test_several_addresses(self):
        shown = self.shown_answer(CONTACT)
        self.assertIn('href="mailto:one@gen.example.org"', shown)
        self.assertIn('href="mailto:two@gen.example.org"', shown)
        self.assertIn("</a> or", shown)

    @override_settings(SUPPORT_EMAILS=["support@gen.example.org"])
    def test_spacing_inside_the_placeholder_doesnt_matter(self):
        shown = self.shown_answer(
            "<p>Write to {%support_emails%} or {%  support_emails  %}.</p>"
        )
        self.assertEqual(shown.count('href="mailto:support@gen.example.org"'), 2)

    @override_settings(SUPPORT_EMAILS=['x"><script>alert(1)</script>@gen.example.org'])
    def test_addresses_are_escaped(self):
        shown = self.shown_answer(CONTACT)
        self.assertIn("mailto:", shown)  # the placeholder was replaced...
        self.assertNotIn("<script>", shown)  # ...with the address escaped

    @override_settings(SUPPORT_EMAILS=["support@gen.example.org"])
    def test_stored_content_is_not_run_as_a_template(self):
        shown = self.shown_answer("<p>{{ request.user.password }} {% now 'Y' %}</p>")
        self.assertEqual(shown, "<p>{{ request.user.password }} {% now 'Y' %}</p>")

    @override_settings(SUPPORT_EMAILS=["support@gen.example.org"])
    def test_answers_without_the_placeholder_are_unchanged(self):
        answer = "<p>Videos can be up to <strong>1 GB</strong>.</p>"
        self.assertEqual(self.shown_answer(answer), answer)

    @override_settings(SUPPORT_EMAILS=["support@gen.example.org"])
    def test_only_text_is_replaced_not_attributes(self):
        answer = '<p><a href="https://gen.example.org/help" title="{% support_emails %}">Help</a></p>'
        self.assertEqual(
            self.shown_answer(answer),
            answer.replace('">Help', '" rel="noopener noreferrer">Help'),
        )
