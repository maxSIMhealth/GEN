from allauth.account.forms import SignupForm as AllauthSignupForm

from django import forms
from django.conf import settings as django_settings
from django.utils.translation import gettext_lazy as _


class SignUpForm(AllauthSignupForm):
    """
    Sign-up form used by django-allauth (ACCOUNT_FORMS["signup"]).

    Adds first/last name and institution to allauth's form (email + passwords)
    and enforces the optional email-domain allow-list. Duplicate emails are
    handled by allauth itself: with ACCOUNT_PREVENT_ENUMERATION (default on)
    the sign-up looks the same as a new one and the owner of the existing
    account gets an email, so the form doesn't reveal which emails are registered.
    """

    first_name = forms.CharField(max_length=30, required=True, label=_("First name"))
    last_name = forms.CharField(max_length=30, required=True, label=_("Last name"))
    institution = forms.CharField(max_length=50, required=True, label=_("Institution"))

    field_order = ["first_name", "last_name", "email", "institution", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].label = _("E-mail")

    def clean_email(self):
        """Checks that the email domain is in the permitted list (if enabled)."""
        email = super().clean_email()
        if django_settings.USE_EMAIL_DOMAINS_WHITELIST:
            permitted_domains = django_settings.VALID_EMAIL_DOMAINS
            if email.split("@")[1].lower() not in permitted_domains:
                raise forms.ValidationError(
                    _("E-mail address must be from one of the allowed domains: ")
                    + ", ".join(permitted_domains)
                )
        return email

    def save(self, request):
        # allauth's adapter saves email, first_name and last_name from cleaned_data
        user = super().save(request)
        if user is None:
            # email already registered: allauth handled it (see class docstring)
            return user
        # username based on id/pk, as before
        user.username = f"user_{user.id}"
        user.save()
        # load the profile instance created by the signal and set the institution
        user.refresh_from_db()
        user.profile.institution = self.cleaned_data.get("institution")
        user.save()
        return user
