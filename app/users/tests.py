import re

from django import forms
from django.core import mail
from django.template import Context, Template
from django.test import RequestFactory, TestCase

from . import email_preview
from .adapter import serialize_email
from .models import User
from .tasks import send_email

PASSWORD = 'Sup3r-secret-pass'
HTMX = {'HX-Request': 'true', 'HX-Target': 'app-content'}


class SignupTests(TestCase):
    def test_signup_sends_the_confirmation_email_with_celery(self):
        response = self.client.post('/accounts/signup/', {
            'email': 'new@example.com', 'password1': PASSWORD, 'password2': PASSWORD,
        })
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertTrue(User.objects.filter(email='new@example.com', username__startswith='User').exists())

        [message] = mail.outbox
        self.assertEqual(message.to, ['new@example.com'])
        self.assertTrue(message.subject.startswith('[App Name] '))
        html = dict((mimetype, content) for content, mimetype in message.alternatives)['text/html']
        # Links use SITE_URL's scheme and the request's domain
        self.assertRegex(html, r'href="http://testserver/accounts/confirm-email/[^"]+"')
        self.assertIn('/static/images/icons/icon-192x192.png', html)

    def test_email_task_sends_what_the_adapter_serialized(self):
        original = mail.EmailMultiAlternatives('Subject', 'Body', 'from@example.com', ['to@example.com'])
        original.attach_alternative('<p>Body</p>', 'text/html')
        send_email(serialize_email(original))
        [sent] = mail.outbox
        self.assertEqual((sent.subject, sent.body, sent.to), ('Subject', 'Body', ['to@example.com']))
        self.assertEqual(sent.alternatives[0].content, '<p>Body</p>')


class LoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)

    def test_entrance_pages_are_outside_the_app_shell(self):
        response = self.client.get('/accounts/login/')
        self.assertContains(response, '<title>Sign In · App Name</title>', html=False)
        self.assertNotContains(response, 'id="app-content"')

    def test_signing_in_shows_no_message(self):
        response = self.client.post('/accounts/login/', {'login': self.user.email, 'password': PASSWORD}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], '/')
        self.assertNotContains(response, 'data-toasts')

    def test_header_offers_sign_in_or_the_account(self):
        self.assertContains(self.client.get('/'), 'href="/accounts/login/"')
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/'), 'hx-get="/account/"')


class AccountPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)

    def test_needs_a_signed_in_user(self):
        self.assertRedirects(self.client.get('/account/'), '/accounts/login/?next=/account/')

    def test_htmx_requests_load_the_login_page_as_a_whole_page(self):
        response = self.client.get('/account/', headers=HTMX)
        self.assertEqual(response['HX-Redirect'], '/accounts/login/?next=/account/')

    def test_account_page(self):
        self.client.force_login(self.user)
        response = self.client.get('/account/')
        self.assertContains(response, 'someone@example.com')
        self.assertContains(response, 'hx-get="/accounts/email/"')
        self.assertContains(response, 'hx-get="/accounts/password/change/"')
        self.assertContains(response, 'action="/accounts/logout/"')
        self.assertContains(response, '<title>Account · App Name</title>', html=False)


class ManagePagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)
        self.client.force_login(self.user)

    def test_full_page_inside_the_app_shell(self):
        html = self.client.get('/accounts/password/change/').content.decode()
        self.assertIn('<title>Change Password · App Name</title>', html)
        self.assertIn('id="app-content"', html)
        # Back arrow to the account page, with the page title
        self.assertRegex(html, r'<a href="/account/"[^>]*hx-get="/account/"[^>]*data-direction="right"')
        self.assertRegex(html, r'<span class="truncate[^"]*">Change Password</span>')

    def test_htmx_gets_the_framed_content(self):
        html = self.client.get('/accounts/password/change/', headers=HTMX).content.decode()
        self.assertNotIn('<html', html)
        self.assertIn('<title>Change Password · App Name</title>', html)
        self.assertIn('class="app-frame', html)
        self.assertRegex(html, r'<form [^>]*hx-boost="true" hx-target="#app-content"')

    def test_form_errors_come_back_in_the_framed_content(self):
        response = self.client.post('/accounts/password/change/', {
            'oldpassword': 'wrong', 'password1': 'An0ther-pass-word', 'password2': 'An0ther-pass-word',
        }, headers=HTMX)
        html = response.content.decode()
        self.assertNotIn('<html', html)
        self.assertIn('is-invalid', html)

    def test_email_page(self):
        response = self.client.get('/accounts/email/')
        self.assertContains(response, 'someone@example.com')
        self.assertContains(response, 'class="input')


class EmailPreviewTests(TestCase):
    def test_every_email_renders(self):
        request = RequestFactory().get('/__emails__/')
        request.user = User.objects.create_user('staff@example.com', PASSWORD, is_staff=True)
        for name in email_preview.EMAILS:
            with self.subTest(name):
                response = email_preview.preview(request, name)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                self.assertIn('App Name', html)
                self.assertEqual('T9K-4QX' in html, name in email_preview.CODE_EMAILS)

    def test_staff_only(self):
        request = RequestFactory().get('/__emails__/')
        request.user = User.objects.create_user('someone@example.com', PASSWORD)
        self.assertEqual(email_preview.index(request).status_code, 302)


class AddClassTests(TestCase):
    def test_adds_to_the_widget_classes(self):
        class Form(forms.Form):
            name = forms.CharField(widget=forms.TextInput(attrs={'class': 'grow'}))

        html = Template("{% load custom_tags %}{{ form.name|add_class:'input' }}").render(Context({'form': Form()}))
        self.assertTrue(re.search(r'class="grow input"', html), html)
