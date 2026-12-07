"""
The app's navigation: the bottom bar on phones (templates/app/footer.html) and the
side menu on wide screens (templates/app/sidebar.html).

Items are in screen order (left to right, top to bottom): going to a later item
slides the page to the left, and the other way round. Icon classes must be written
out in full here so Tailwind generates them.
"""
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

NAV_ITEMS = [
    {'url_name': 'home:home', 'icon': 'icon-[solar--home-2-linear]', 'label': _('Home')},
]


def nav_items(path):
    """The navigation items with their URL, whether they are the current page, and the slide direction to them."""
    items = [{**item, 'url': reverse(item['url_name'])} for item in NAV_ITEMS]
    active = next((i for i, item in enumerate(items) if item['url'] == path), None)
    for i, item in enumerate(items):
        item['active'] = i == active
        item['direction'] = 'left' if active is not None and i > active else 'right'
    return items
