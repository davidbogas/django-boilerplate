"""
Development-only preview of the account emails (at /__emails__/ when DEBUG, staff only).
Renders each email exactly as it is sent, with sample data.
"""
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from .adapter import AccountAdapter, email_context

EMAILS = [
    'email_confirmation_signup', 'email_confirmation', 'password_reset_key', 'password_reset_code',
    'login_code', 'unknown_account', 'account_already_exists', 'password_changed', 'password_set',
    'password_reset', 'email_confirm', 'email_changed', 'email_deleted', 'invitation',
]
# Emails with a code to type instead of a link
CODE_EMAILS = {'password_reset_code', 'login_code'}


def sample_context(request, name):
    site_url = email_context(request)['site_url'].rstrip('/')
    return {
        **email_context(request),
        'user': request.user,
        'email': request.user.email,
        'code': 'T9K-4QX' if name in CODE_EMAILS else None,
        'activate_url': f'{site_url}/accounts/confirm-email/sample-key/',
        'password_reset_url': f'{site_url}/accounts/password/reset/key/sample-key/',
        'signup_url': f'{site_url}/accounts/signup/',
        'from_email': 'old@example.com',
        'to_email': request.user.email,
        'deleted_email': 'old@example.com',
        'ip': '203.0.113.7',
        'user_agent': request.headers.get('User-Agent', ''),
        'timestamp': timezone.now(),
        # The invitation (users.services.send_invitation)
        'invited_by': request.user,
        'password_set_url': f'{site_url}/accounts/password/reset/key/sample-key/',
        'days': 3,
    }


@staff_member_required
def index(request):
    links = format_html_join(
        '', '<li><a href="{}">{}</a> · <a href="{}?format=txt">txt</a></li>',
        ((reverse('email_preview', args=[name]), name, reverse('email_preview', args=[name])) for name in EMAILS),
    )
    return HttpResponse(format_html('<h1>Emails</h1><ul style="line-height:2">{}</ul>', links))


@staff_member_required
def preview(request, name):
    if name not in EMAILS:
        return HttpResponse(status=404)
    message = AccountAdapter().render_mail(f'account/email/{name}', request.user.email, sample_context(request, name))
    if request.GET.get('format') == 'txt':
        return HttpResponse(f'Subject: {message.subject}\n\n{message.body}', content_type='text/plain; charset=utf-8')
    html = next((content for content, mimetype in message.alternatives if mimetype == 'text/html'), message.body)
    return HttpResponse(html)
