from django.contrib.auth.decorators import login_required
from django.utils.translation import gettext as _

from utils.decorators import htmx_view
from utils.htmx import render_page


@login_required
@htmx_view
def account(request):
    return render_page(request, 'users/account.html', {'title': _('Account')})
