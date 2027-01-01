"""Show a clear page, not "Server Error", when an email can't be sent."""

import logging

from anymail.exceptions import (
    AnymailConfigurationError,
    AnymailError,
    AnymailWebhookValidationFailure,
)

from django.shortcuts import render

logger = logging.getLogger(__name__)


def is_email_delivery_error(exception):
    """True for anymail's sending errors: the provider refused the message or
    the key, couldn't be reached, or no key is configured."""
    if isinstance(exception, AnymailWebhookValidationFailure):
        return False  # an inbound webhook, not a failed send
    return isinstance(exception, (AnymailError, AnymailConfigurationError))


class EmailDeliveryErrorMiddleware:
    """Catch email delivery errors raised by a view (sign-up confirmation,
    password reset, ...), log them for the admin and show an explanation.

    Whatever the view saved before sending stays saved: a new account exists,
    and signing in later sends a new confirmation email.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not is_email_delivery_error(exception):
            return None
        logger.error(
            "Could not send an email for %s %s: %s",
            request.method,
            request.path,
            exception,
            exc_info=exception,
        )
        # 500, not 503: App Platform's edge may replace 503 pages with its own.
        return render(request, "errors/email_not_sent.html", status=500)
