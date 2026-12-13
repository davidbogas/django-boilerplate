import re
import tempfile
from io import BytesIO

from django import forms
from django.contrib.auth.models import Permission
from django.core import mail
from django.template import Context, Template
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from PIL import Image

from . import email_preview
from .adapter import serialize_email
from .models import User
from .tasks import send_email

PASSWORD = 'Sup3r-secret-pass'
HTMX = {'HX-Request': 'true', 'HX-Target': 'div#app-content'}


class SignupTests(TestCase):
    def test_signup_sends_the_confirmation_email_with_celery(self):
        response = self.client.post('/accounts/signup/', {
            'email': 'new@example.com', 'password1': PASSWORD, 'password2': PASSWORD,
        })
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertNotIn('messages', response.cookies)  # "Confirmation sent": the welcome step says it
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

    def test_other_htmx_requests_get_the_whole_page(self):
        headers = {'HX-Request': 'true', 'HX-Target': 'div#app-shell'}  # e.g. restoring the history
        html = self.client.get('/accounts/password/change/', headers=headers).content.decode()
        self.assertIn('id="app-content"', html)
        self.assertNotIn('hx-swap-oob', html)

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


class AvatarViewTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.user = User.objects.create_user('someone@example.com', PASSWORD)
        self.client.force_login(self.user)

    def photo(self):
        output = BytesIO()
        Image.new('RGB', (800, 600), 'green').save(output, 'JPEG')
        return SimpleUploadedFile('me.jpg', output.getvalue(), 'image/jpeg')

    def test_upload(self):
        response = self.client.post('/account/avatar/', {'avatar': self.photo()}, headers=HTMX)
        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar.name.endswith('.webp'))
        html = response.content.decode()
        self.assertIn('id="avatar"', html)
        # The header's avatar too
        self.assertRegex(html, r'id="navbar-user"[^>]*hx-swap-oob="true"')
        self.assertIn(self.user.avatar.url, html)
        self.assertIn('Avatar updated', response['HX-Trigger'])

    def test_invalid_file_keeps_the_saved_avatar(self):
        self.client.post('/account/avatar/', {'avatar': self.photo()}, headers=HTMX)
        self.user.refresh_from_db()
        saved = self.user.avatar.url
        response = self.client.post('/account/avatar/', {
            'avatar': SimpleUploadedFile('notes.jpg', b'not an image', 'image/jpeg'),
        }, headers=HTMX)
        html = response.content.decode()
        self.assertIn('text-error', html)
        self.assertIn(saved, html)  # Not the rejected file
        self.assertNotIn('HX-Trigger', response)

    def test_remove(self):
        self.client.post('/account/avatar/', {'avatar': self.photo()}, headers=HTMX)
        response = self.client.post('/account/avatar/', {'remove': '1'}, headers=HTMX)
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertIn('avatar-placeholder', response.content.decode())

    def test_post_only_and_signed_in(self):
        self.assertEqual(self.client.get('/account/avatar/').status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post('/account/avatar/').status_code, 302)


class OnboardingTests(TestCase):
    def setUp(self):
        self.client.post('/accounts/signup/', {'email': 'new@example.com', 'password1': PASSWORD, 'password2': PASSWORD})
        self.user = User.objects.get(email='new@example.com')

    def test_signing_up_leads_to_the_welcome_step(self):
        self.assertRedirects(self.client.get('/'), '/welcome/?next=%2F')
        self.assertRedirects(self.client.get('/account/'), '/welcome/?next=%2Faccount%2F')
        self.assertEqual(self.client.get('/account/', headers=HTMX)['HX-Redirect'], '/welcome/?next=%2Faccount%2F')

    def test_welcome_page(self):
        response = self.client.get('/welcome/?next=/account/')
        self.assertContains(response, 'Almost there!')
        self.assertContains(response, 'We have also sent an email to new@example.com')
        self.assertContains(response, 'value="/account/"')
        self.assertContains(response, 'hx-post="/account/avatar/"')

    def test_accounts_and_the_photo_stay_reachable(self):
        self.assertEqual(self.client.get('/accounts/password/change/').status_code, 200)
        response = self.client.post('/account/avatar/', {'remove': '1'}, headers={**HTMX, 'HX-Current-URL': 'http://testserver/welcome/'})
        self.assertEqual(response.status_code, 200)
        # No header on the welcome step: nothing to swap there
        self.assertNotIn('navbar-user', response.content.decode())

    def test_a_name_is_needed(self):
        response = self.client.post('/welcome/', {'name': '', 'next': '/account/'})
        self.assertContains(response, 'This field is required.')
        self.assertRedirects(self.client.get('/'), '/welcome/?next=%2F')

    def test_finishing_goes_where_the_user_was_going(self):
        response = self.client.post('/welcome/', {'name': 'Alex', 'next': '/account/'})
        self.assertRedirects(response, '/account/')
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_name, 'Alex')
        self.assertEqual(self.client.get('/').status_code, 200)

    def test_next_must_be_on_this_site(self):
        response = self.client.post('/welcome/', {'name': 'Alex', 'next': 'https://evil.example/'})
        self.assertRedirects(response, '/', fetch_redirect_response=False)

    def test_existing_users_are_not_sent_there(self):
        self.client.logout()
        self.client.force_login(User.objects.create_user('old@example.com', PASSWORD))
        self.assertEqual(self.client.get('/account/').status_code, 200)


class NameTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)
        self.client.force_login(self.user)

    def test_display_name_falls_back_to_the_email(self):
        self.assertEqual(self.user.display_name, 'someone')

    def test_save_name(self):
        response = self.client.post('/account/name/', {'name': 'Bea'}, headers=HTMX)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Bea')
        self.assertIn('Name saved', response['HX-Trigger'])
        # The header's placeholder shows the new initial
        self.assertRegex(response.content.decode(), r'id="navbar-user"[^>]*hx-swap-oob="true"')

    def test_empty_name_is_refused(self):
        response = self.client.post('/account/name/', {'name': ''}, headers=HTMX)
        self.assertContains(response, 'is-invalid')
        self.assertNotIn('HX-Trigger', response)


class ThemeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)

    def test_follows_the_device_by_default(self):
        html = self.client.get('/').content.decode()
        self.assertIn('<html lang="en">', html)
        self.assertIn('data-theme-color="dark" content="#332e3c" media="(prefers-color-scheme: dark)"', html)

    def test_the_users_choice(self):
        self.user.theme = User.Theme.DARK
        self.user.save()
        self.client.force_login(self.user)
        html = self.client.get('/').content.decode()
        self.assertIn('<html lang="en" data-theme="dark">', html)
        self.assertIn('data-theme-color="dark" content="#332e3c" media="all"', html)
        self.assertIn('data-theme-color="light" content="#ffffff" media="not all"', html)

    def test_save_preference(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get('/account/'), 'data-theme-select')
        response = self.client.post('/account/preferences/', {'theme': 'light'}, headers=HTMX)
        self.assertContains(response, 'id="preferences"')
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, 'light')

        self.client.post('/account/preferences/', {'theme': 'purple'}, headers=HTMX)
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, 'light')


@override_settings(LANGUAGES=[('en', 'English'), ('es', 'Español')])
class LanguageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('someone@example.com', PASSWORD)
        self.client.force_login(self.user)

    def test_follows_the_browser_and_remembers_it(self):
        response = self.client.get('/account/', headers={'Accept-Language': 'es'})
        self.assertContains(response, '<html lang="es">', html=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.browser_language, 'es')
        self.assertEqual(self.user.notification_language, 'es')

    def test_the_users_choice_wins(self):
        response = self.client.post('/account/preferences/', {'theme': 'system', 'language': 'es'}, headers=HTMX)
        # A whole reload, so every text changes
        self.assertEqual((response.status_code, response['HX-Refresh']), (204, 'true'))
        response = self.client.get('/account/', headers={'Accept-Language': 'en'})
        self.assertContains(response, '<html lang="es">', html=False)

    def test_choice_offered_with_more_than_one_language(self):
        self.assertContains(self.client.get('/account/'), 'name="language"')
        with self.settings(LANGUAGES=[('en', 'English')]):
            self.assertNotContains(self.client.get('/account/'), 'name="language"')

    def test_unknown_languages_are_refused(self):
        self.client.post('/account/preferences/', {'theme': 'system', 'language': 'xx'}, headers=HTMX)
        self.user.refresh_from_db()
        self.assertEqual(self.user.language, '')


class ImpersonateTests(TestCase):
    """django-impersonate: superusers view the site as another user from the admin's list."""

    def setUp(self):
        self.admin = User.objects.create_superuser(email='root@example.com', password=PASSWORD, name='Root')
        self.user = User.objects.create_user(email='ana@example.com', password=PASSWORD, name='Ana')

    def test_a_superuser_views_the_site_as_the_user_and_stops(self):
        self.client.force_login(self.admin)
        response = self.client.get(f'/impersonate/{self.user.pk}/', HTTP_REFERER='http://testserver/notifications/')
        self.assertEqual(response.status_code, 302)

        response = self.client.get('/')
        self.assertEqual(response.wsgi_request.user, self.user)
        self.assertTrue(response.wsgi_request.user.is_impersonate)
        self.assertContains(response, 'Viewing the site as Ana.')
        self.assertContains(response, 'href="/impersonate/stop/"')

        # The admin stays the superuser's own session
        response = self.client.get('/admin/users/user/')
        self.assertEqual(response.wsgi_request.user, self.admin)

        response = self.client.get('/impersonate/stop/')
        self.assertRedirects(response, 'http://testserver/notifications/', fetch_redirect_response=False)
        response = self.client.get('/')
        self.assertEqual(response.wsgi_request.user, self.admin)
        self.assertNotContains(response, 'Viewing the site as')

    def test_only_superusers_may_and_never_as_another_superuser(self):
        staff = User.objects.create_user(email='staff@example.com', password=PASSWORD, name='Staff', is_staff=True)
        self.client.force_login(staff)
        self.client.get(f'/impersonate/{self.user.pk}/')
        self.assertEqual(self.client.get('/').wsgi_request.user, staff)

        other = User.objects.create_superuser(email='root2@example.com', password=PASSWORD, name='Root 2')
        self.client.force_login(self.admin)
        self.client.get(f'/impersonate/{other.pk}/')
        self.assertEqual(self.client.get('/').wsgi_request.user, self.admin)

    def test_the_admin_list_links_ordinary_users_for_superusers_only(self):
        self.client.force_login(self.admin)
        response = self.client.get('/admin/users/user/')
        self.assertContains(response, f'href="/impersonate/{self.user.pk}/"')
        self.assertNotContains(response, f'href="/impersonate/{self.admin.pk}/"')

        staff = User.objects.create_user(email='staff@example.com', password=PASSWORD, name='Staff', is_staff=True)
        staff.user_permissions.add(*Permission.objects.filter(codename='view_user'))
        self.client.force_login(staff)
        response = self.client.get('/admin/users/user/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '/impersonate/')

    def test_the_browser_language_is_not_stored_while_impersonating(self):
        self.client.force_login(self.admin)
        self.client.get(f'/impersonate/{self.user.pk}/')
        self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        self.user.refresh_from_db()
        self.assertEqual(self.user.browser_language, '')


class SaveWithTests(TestCase):
    """users.views.save_with(): a service's errors go to the form's fields."""

    def test_errors_by_field(self):
        from django.core.exceptions import ValidationError

        from .views import save_with

        def service():
            raise ValidationError({'name': ['Taken.'], 'other': ['Not on the form.']})

        form = forms.Form({'name': 'x'})
        form.fields['name'] = forms.CharField()
        self.assertTrue(form.is_valid())
        self.assertFalse(save_with(form, service))
        self.assertEqual(form.errors['name'], ['Taken.'])
        self.assertEqual(form.non_field_errors(), ['Not on the form.'])
