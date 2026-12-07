"""
The app's bottom navigation (templates/app/footer.html).

Items are in screen order: going to an item on the right slides the page to the
left, and the other way round. Icon classes must be written out in full here so
Tailwind generates them.
"""
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

FOOTER_NAV = [
    {'url_name': 'home:home', 'icon': 'icon-[solar--home-2-linear]', 'label': _('Home')},
]


def footer_items(path):
    """The footer items with their URL, whether they are the current page, and the slide direction to them."""
    items = [{**item, 'url': reverse(item['url_name'])} for item in FOOTER_NAV]
    active = next((i for i, item in enumerate(items) if item['url'] == path), None)
    for i, item in enumerate(items):
        item['active'] = i == active
        item['direction'] = 'left' if active is not None and i > active else 'right'
    return items
