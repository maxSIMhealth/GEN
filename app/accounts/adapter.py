from allauth.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

from django.conf import settings
from django.shortcuts import render


class CustomSocialAccountAdapter(DefaultSocialAccountAdapter):
    """
    Restricts social sign-in to the permitted email domains (when
    USE_EMAIL_DOMAINS_WHITELIST is on).

    Signing a social login into an existing local account with the same email
    is done by allauth itself (SOCIALACCOUNT_EMAIL_AUTHENTICATION and
    SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT in settings), which only
    does so when the provider's email counts as verified. This adapter used to
    do it unconditionally, for any matching email.
    """

    def check_social_domain(self, request, social_user):
        """Check if email associated with social account is listed in permitted domains"""
        email = social_user.email or ""
        email_domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""

        if email_domain not in settings.VALID_EMAIL_DOMAINS:
            raise ImmediateHttpResponse(
                render(
                    request,
                    "errors/email_domain_not_allowed.html",
                    {"blocked_domain": email_domain},
                )
            )

    def pre_social_login(self, request, sociallogin):
        if settings.USE_EMAIL_DOMAINS_WHITELIST:
            self.check_social_domain(request, sociallogin.user)
