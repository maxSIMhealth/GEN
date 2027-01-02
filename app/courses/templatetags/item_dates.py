"""
Template tags for an item's start and end dates on section pages (#111): items
outside their dates stay listed, with their dates, but learners can't open them.
"""

from courses.support_methods import date_status, manages_course

from django import template

register = template.Library()


class ItemAvailability:
    def __init__(self, status, closed):
        self.status = status  # "not_started", "ended" or None
        self.closed = closed  # True when this user can't open the item now


@register.simple_tag
def item_availability(item, user, course):
    status = date_status(item)
    return ItemAvailability(status, bool(status) and not manages_course(user, course))


@register.inclusion_tag("partials/item_dates.html")
def item_dates(item, availability):
    return {"item": item, "availability": availability}


@register.inclusion_tag("partials/item_date_badge.html")
def item_date_badge(availability):
    """'Not open yet' or 'Closed', for the item's right-aligned status badges."""
    return {"availability": availability}
