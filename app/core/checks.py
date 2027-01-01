"""System checks for GEN's own settings."""

from django.conf import settings
from django.core.checks import Warning, register


@register("email", deploy=True)
def check_email_provider(app_configs, **kwargs):
    """Warn when emails go to a provider but no key is set (GEN/email_config.py)."""
    if not settings.EMAIL_BACKEND.startswith("anymail."):
        return []  # e.g. printed to the log with DEBUG
    if settings.ANYMAIL.get("BREVO_API_KEY"):
        return []
    return [
        Warning(
            "No email provider key is set, so GEN can't send emails "
            "(sign-up confirmations, password resets, ...).",
            hint="Set BREVO_API_KEY in the environment (SendGrid is no longer supported).",
            id="gen.W001",
        )
    ]
