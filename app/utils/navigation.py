"""
The app's navigation: the bottom bar on phones (templates/app/footer.html) and the
side menu on wide screens (templates/app/sidebar.html).

Items are in screen order (left to right, top to bottom): going to a later item
slides the page to the left, and the other way round. Icon classes must be written
out in full here so Tailwind generates them.

Optional flags of an item:
- wide_only: only in the side menu, which has room for more; on phones the page is
  reached from elsewhere (e.g. the header).
- bottom: at the foot of the side menu; several go there in their order.
- staff_only: only for staff users (as the header's link to the admin, is_staff).
- external: leads out of the app (e.g. the admin): a plain <a href>, a whole page
  load, not a <c-link>.
- sections: prefixes of view names (e.g. 'users:', 'account_') whose pages belong to
  the item: it is marked there too, still as a link to its own page.
"""
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

NAV_ITEMS = [
    {'url_name': 'home:home', 'icon': 'icon-[solar--home-2-linear]', 'label': _('Home')},
    {'url_name': 'admin:index', 'icon': 'icon-[solar--settings-linear]', 'label': _('Admin'),
     'wide_only': True, 'bottom': True, 'staff_only': True, 'external': True},
    {'url_name': 'users:account', 'icon': 'icon-[solar--user-circle-linear]', 'label': _('Account'),
     'wide_only': True, 'bottom': True,
     'sections': ('users:', 'account_', 'notifications:settings', 'api_tokens:', 'mcp_tokens:')},
]


def nav_items(path, user=None, view_name=''):
    """
    The navigation items the user may see, with their URL, whether they are marked
    (the first whose `sections` match the view's name, else the one whose URL is the
    page's), and the slide direction to them. The first `bottom` item gets `push_down`.
    """
    is_staff = getattr(user, 'is_staff', False)
    items = [
        {**item, 'url': reverse(item['url_name'])}
        for item in NAV_ITEMS
        if is_staff or not item.get('staff_only')
    ]
    first_bottom = next((item for item in items if item.get('bottom')), None)
    if first_bottom:
        first_bottom['push_down'] = True
    active = next((i for i, item in enumerate(items)
                   if view_name and item.get('sections') and view_name.startswith(item['sections'])), None)
    if active is None:
        active = next((i for i, item in enumerate(items) if item['url'] == path), None)
    for i, item in enumerate(items):
        item['active'] = i == active
        item['direction'] = 'left' if active is not None and i > active else 'right'
    return items
