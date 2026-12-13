import json
import zlib

from django import template
from django.conf import settings
from django.forms.utils import flatatt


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


@register.inclusion_tag('pwa.html')
def pwa_meta():
    """Manifest, home screen metas and service worker (templates/pwa.html)."""
    return {'pwa': settings.PWA}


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


@register.filter
def widget_attrs(field, given=()):
    """
    A form field's HTML attributes (required, maxlength, min, step, placeholder,
    aria-invalid…) for an input written by hand (cotton/input.html), leaving out
    the ones the template writes itself and those `given` (the component's attrs).
    """
    attrs = field.build_widget_attrs(dict(field.field.widget.attrs))
    if field.errors:
        attrs['aria-invalid'] = 'true'
    skip = {'class', 'type', 'value', 'name', 'id', *given}
    return flatatt({name: value for name, value in attrs.items() if name not in skip})


@register.filter
def widget_value(field):
    """A form field's value as its widget writes it (e.g. dates in DATE_INPUT_FORMATS)."""
    value = field.field.widget.format_value(field.value())
    return '' if value is None else value


@register.simple_tag(takes_context=True)
def nav_items(context):
    """Items of the navigation (bottom bar, side menu) for the current page (utils/navigation.py)."""
    from utils.navigation import nav_items as items_for

    request = context.get('request')
    match = getattr(request, 'resolver_match', None)
    return items_for(request.path if request else '', getattr(request, 'user', None), match.view_name if match else '')


# Full class names, so Tailwind generates them.
AVATAR_COLORS = [
    'bg-primary/15 text-primary',
    'bg-success/15 text-success',
    'bg-info/15 text-info',
    'bg-warning/20 text-warning',
    'bg-error/15 text-error',
    'bg-secondary/15 text-secondary',
    'bg-accent/15 text-accent',
]


@register.filter
def avatar_color(user):
    """Colour classes for the initial of a user without avatar: stable per user (by id, or by name when unsaved)."""
    key = getattr(user, 'pk', None) or zlib.crc32(str(getattr(user, 'display_name', '')).encode())
    return AVATAR_COLORS[key % len(AVATAR_COLORS)]


@register.simple_tag
def custom_tag(value):
    return value


@register.filter
def custom_filter(value):
    return value
