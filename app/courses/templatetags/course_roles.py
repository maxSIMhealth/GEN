from courses.support_methods import edits_course as _edits_course

from django import template

register = template.Library()


@register.filter(name="edits_course")
def edits_course(user, course):
    """True for the course's editors and superusers, who change its content."""
    return _edits_course(user, course)
