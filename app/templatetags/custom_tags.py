from django import template
from django.conf import settings


register = template.Library()


@register.simple_tag
def site_name():
    """The site's name (settings.SITE_NAME). Needs no context, so error pages such as 500.html can use it."""
    return settings.SITE_NAME


@register.simple_tag
def custom_tag(value):
    return value


@register.filter
def custom_filter(value):
    return value
