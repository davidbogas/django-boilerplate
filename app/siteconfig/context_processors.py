from django.utils.functional import SimpleLazyObject

from .models import SiteConfiguration


def site_config(request):
    """`site_config` in templates, read only when one uses it."""
    return {'site_config': SimpleLazyObject(SiteConfiguration.get_solo)}
