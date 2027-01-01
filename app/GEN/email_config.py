"""Which email backend GEN uses, chosen from the environment.

Emails (notifications only: sign-up confirmations, password resets, ...) go
through Brevo with django-anymail:

- BREVO_API_KEY set: Brevo.
- DEBUG: emails are printed to the app log, even with a key, unless
  EMAIL_DELIVERY_IN_DEBUG=True. This keeps a local copy of a production
  database from emailing real people.
- production with no key: Brevo without a key. Sending then fails with a
  configuration error, shown as the "email not sent" page, and
  `manage.py check --deploy` warns (core/checks.py).
"""

CONSOLE = "django.core.mail.backends.console.EmailBackend"
BREVO = "anymail.backends.brevo.EmailBackend"


def email_settings(*, debug, brevo_api_key="", deliver_in_debug=False):
    """Return the EMAIL_BACKEND and ANYMAIL settings for this environment."""
    brevo_api_key = (brevo_api_key or "").strip()
    if debug and (not deliver_in_debug or not brevo_api_key):
        return {"EMAIL_BACKEND": CONSOLE, "ANYMAIL": {}}
    if brevo_api_key:
        return {"EMAIL_BACKEND": BREVO, "ANYMAIL": {"BREVO_API_KEY": brevo_api_key}}
    return {"EMAIL_BACKEND": BREVO, "ANYMAIL": {}}
