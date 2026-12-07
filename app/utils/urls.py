from django.utils.http import url_has_allowed_host_and_scheme


def safe_referer(request, default=None):
    """
    The HTTP Referer if it points to this site, otherwise `default`.

    For back buttons: never send users to an arbitrary external URL.
    """
    referer = request.META.get('HTTP_REFERER')
    if referer and url_has_allowed_host_and_scheme(
        referer, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return referer
    return default
