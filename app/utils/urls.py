from django.utils.http import url_has_allowed_host_and_scheme


def safe_url(request, url, default=None):
    """`url` if it points to this site (e.g. a ?next= parameter), otherwise `default`."""
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return url
    return default


def safe_referer(request, default=None):
    """
    The HTTP Referer if it points to this site, otherwise `default`.

    For back buttons: never send users to an arbitrary external URL.
    """
    return safe_url(request, request.META.get('HTTP_REFERER'), default)
