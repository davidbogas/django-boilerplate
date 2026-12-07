"""
Strings from Django and allauth that the app translates itself.

A library's catalogue may not say things the way the app does (formal or informal
"you", "email" or "e-mail"…). Listing a string here puts it in the app's catalogue
when running makemessages, and the app's LOCALE_PATHS take precedence over the
libraries' own catalogues. Nothing imports this module. For example:

    STRINGS = [
        gettext_noop('Forgot your password?'),
        ngettext_lazy('%(count)d day', '%(count)d days', 'count'),
    ]
"""
from django.utils.translation import gettext_noop, ngettext_lazy  # noqa: F401

STRINGS = []
