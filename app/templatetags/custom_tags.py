import json

from django import template
from django.conf import settings


register = template.Library()


@register.filter
def toasts_json(messages):
    """Django messages as JSON for templates/toasts.html (iterating marks them as shown)."""
    return json.dumps([{'level': message.level_tag, 'message': str(message)} for message in messages])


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
