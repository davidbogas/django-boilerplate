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


@register.inclusion_tag('theme.html', takes_context=True)
def theme_meta(context):
    """theme-color metas for the user's theme (templates/theme.html). Works without context (500.html)."""
    return {'theme': user_theme(context), 'colors': settings.THEME_COLORS}


@register.simple_tag(takes_context=True)
def user_theme(context):
    """The signed-in user's theme (light, dark), or 'system' to follow the device."""
    user = context.get('user')
    return user.theme if user is not None and user.is_authenticated else 'system'


@register.filter
def add_class(field, css_class):
    """A form field rendered with extra CSS classes: {{ field|add_class:'input' }}."""
    classes = field.field.widget.attrs.get('class', '')
    return field.as_widget(attrs={'class': f'{classes} {css_class}'.strip()})


@register.simple_tag(takes_context=True)
def footer_items(context):
    """Items of the bottom navigation for the current page (utils/navigation.py)."""
    from utils.navigation import footer_items as items_for

    request = context.get('request')
    return items_for(request.path if request else '')


@register.simple_tag
def custom_tag(value):
    return value


@register.filter
def custom_filter(value):
    return value
