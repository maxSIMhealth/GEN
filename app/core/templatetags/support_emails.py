import re

from django import template
from django.conf import settings as django_settings
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

register = template.Library()

SUPPORT_EMAILS_PLACEHOLDER = re.compile(r"\{%\s*support_emails\s*%\}")
TAG = re.compile(r"(<[^>]*>)")


@register.inclusion_tag("tags/support_emails.html")
def support_emails():
    support_emails_list = django_settings.SUPPORT_EMAILS

    return {"support_emails": support_emails_list}


@register.filter
def insert_support_emails(html):
    """Replace {% support_emails %} in already-cleaned HTML (e.g. a FAQ answer)
    with this instance's support links, so the same text works on instances
    with different SUPPORT_EMAILS.

    A plain text substitution: the stored content is never rendered as a
    template. Use after |clean_html; the links come from the tag's own
    template, with the addresses escaped.
    """
    if not SUPPORT_EMAILS_PLACEHOLDER.search(str(html)):
        return html
    links = render_to_string("tags/support_emails.html", support_emails()).strip()
    # Only in text, never inside a tag's attributes. Cleaned HTML escapes ">"
    # in attribute values, so splitting on tags is reliable.
    parts = TAG.split(str(html))
    for i in range(0, len(parts), 2):  # even items are text, odd ones are tags
        parts[i] = SUPPORT_EMAILS_PLACEHOLDER.sub(lambda match: links, parts[i])
    return mark_safe("".join(parts))
