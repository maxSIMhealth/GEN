"""The `clean_html` template filter (see core/html_sanitizer.py).

Registered as a built-in in settings.TEMPLATES, so templates don't need to load it.
"""

from django import template

from core.html_sanitizer import clean_html as _clean_html

register = template.Library()


@register.filter(is_safe=True)
def clean_html(value):
    return _clean_html(value)
