import json
import re
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib import messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.db import OperationalError
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase, override_settings
from django.views.defaults import permission_denied, server_error
from PIL import Image, ImageDraw

from config.celery import debug_task
from home import views
from users.adapter import ONBOARDING_SESSION_KEY
from users.models import User


class CeleryTaskTests(TestCase):
    '''Tests for Celery tasks'''
    
    def test_debug_task(self):
        '''Test that debug_task works correctly'''
        # Execute task directly (without delay)
        result = debug_task()
        
        # Verify it executed without errors
        self.assertIsNone(result)
        
        print('Test debug_task executed successfully')
        print('The debug_task prints request information in the logs')
    
    def test_debug_task_with_delay(self):
        '''Test that the task can be executed with delay (async mode)'''
        # This test requires Celery to be configured in eager mode
        # (CELERY_TASK_ALWAYS_EAGER = True in test settings)
        try:
            result = debug_task.delay()
            print('Test debug_task with .delay() executed successfully')
            print(f'Task result: {result}')
            if hasattr(result, 'id'):
                print(f'Task ID: {result.id}')
            # If we get here, the task executed successfully
            self.assertTrue(True)
        except Exception as e:
            print(f'Error in test_debug_task_with_delay: {e}')
            self.fail(f'The debug_task failed with delay: {e}')




class HomeTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user(email='ana@example.com', password='x', name='Ana'))

    def test_home_renders_in_the_app_shell(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'js/htmx.min.js')
        self.assertContains(response, 'id="app-content"')
        self.assertContains(response, 'id="footer"')
        self.assertContains(response, 'id="sidebar"')  # The navigation on wide screens
        self.assertContains(response, '<title>App Name</title>', html=False)
        # Every htmx request carries the CSRF token
        self.assertContains(response, 'hx-headers:inherited=\'{"X-CSRFToken": "')
        self.assertIn('HX-Request', response['Vary'])

    def test_shell_height_is_measured_and_zoom_is_off(self):
        html = self.client.get('/').content.decode()
        self.assertIn('maximum-scale=1, user-scalable=no', html)
        self.assertIn("setProperty('--app-height'", html)

    def test_every_page_has_the_confirmation_dialog(self):
        # Used by scripts.js for every hx-confirm
        response = self.client.get('/')
        self.assertContains(response, 'id="confirm-modal"')
        self.assertContains(response, 'data-default="Are you sure?"')

    def test_error_responses_are_not_swapped(self):
        # scripts.js loads a page that fails as a whole page, to show the error page
        self.assertContains(self.client.get('/'), '"noSwap": [204, 304, "4xx", "5xx"]')

    def test_websockets_stop_reconnecting_after_a_while(self):
        # A forgotten page must not knock forever on a server that is gone (scripts.js caps
        # the live updates socket itself)
        self.assertContains(self.client.get('/'), '"ws": {"reconnectMaxAttempts": 10}')

    def test_the_shell_is_what_htmx_swaps_on_back_and_forward(self):
        self.assertContains(self.client.get('/'), '<div id="app-shell" class="contents" hx-history-elt>')

    def test_page_navigation_sends_the_content_with_header_and_footer_out_of_band(self):
        response = self.client.get('/', headers={'HX-Request': 'true', 'HX-Target': 'div#app-content'})
        html = response.content.decode()
        self.assertNotIn('<html', html)
        self.assertNotIn('id="app-content"', html)
        self.assertIn('class="app-frame', html)
        self.assertIn('<title>App Name</title>', html)
        self.assertIn('id="navbar-title" class="flex min-w-0 flex-1 items-center gap-2" hx-swap-oob="true"', html)
        self.assertRegex(html, r'<footer id="footer"[^>]* hx-swap-oob="true"')
        self.assertRegex(html, r'<aside id="sidebar"[^>]* hx-swap-oob="true"')

    def test_other_htmx_requests_get_the_whole_page_without_out_of_band_parts(self):
        # e.g. htmx restoring the history into the shell: a page like any other
        response = self.client.get('/', headers={'HX-Request': 'true', 'HX-Target': 'div#app-shell'})
        html = response.content.decode()
        self.assertIn('id="app-content"', html)
        self.assertNotIn('hx-swap-oob', html)


class LandingTests(TestCase):
    def test_visitors_get_the_landing_page_outside_the_app_shell(self):
        response = self.client.get('/')
        self.assertTemplateUsed(response, 'home/landing.html')
        self.assertNotContains(response, 'id="app-content"')
        self.assertNotContains(response, 'data-live-url')
        self.assertContains(response, 'href="/accounts/signup/"')
        self.assertContains(response, 'href="/accounts/login/"')
        self.assertIn('HX-Request', response['Vary'])

    def test_no_sign_up_link_while_sign_ups_are_closed(self):
        from siteconfig.models import SiteConfiguration
        config = SiteConfiguration.get_solo()
        config.signups_open = False
        config.save()
        self.assertNotContains(self.client.get('/'), 'href="/accounts/signup/"')

    def test_htmx_navigation_loads_it_as_a_whole_page(self):
        # e.g. the home link of an app page whose session has expired
        response = self.client.get('/', headers={'HX-Request': 'true', 'HX-Target': 'div#app-content'})
        self.assertEqual(response['HX-Redirect'], '/')
        self.assertEqual(response.content, b'')


class ErrorPagesTests(TestCase):
    def test_not_found(self):
        response = self.client.get('/does-not-exist/')
        self.assertContains(response, 'Page not found', status_code=404)
        self.assertContains(response, '<title>Page not found · App Name</title>', status_code=404, html=False)

    def test_forbidden(self):
        response = permission_denied(RequestFactory().get('/'), PermissionDenied())
        self.assertEqual(response.status_code, 403)
        self.assertIn('Access denied', response.content.decode())

    def test_csrf_failure(self):
        response = Client(enforce_csrf_checks=True).post('/admin/login/', {'username': 'a', 'password': 'b'})
        self.assertContains(response, 'Page expired', status_code=403)

    def test_server_error_renders_without_any_context(self):
        # Django renders 500.html with an empty context: no request, no user
        response = server_error(RequestFactory().get('/'))
        self.assertEqual(response.status_code, 500)
        html = response.content.decode()
        self.assertIn('Something went wrong', html)
        self.assertIn('App Name', html)
        # No user: the theme follows the device
        self.assertIn('<html lang="en">', html)

    def test_failed_page_navigations_reload_as_a_whole_page(self):
        # htmx does not swap error responses: scripts.js loads the page instead
        script = Path(finders.find('js/scripts.js')).read_text()
        self.assertIn("addEventListener('htmx:response:error'", script)


class HealthzTests(TestCase):
    """Polled by the maintenance page (compose/nginx/errors/maintenance.html)."""

    def test_answers_ok_and_is_never_cached(self):
        response = self.client.get('/healthz/')
        self.assertContains(response, 'ok')
        self.assertIn('no-store', response['Cache-Control'])

    def test_unavailable_without_database(self):
        with mock.patch('home.views.connection.ensure_connection', side_effect=OperationalError):
            response = self.client.get('/healthz/')
        self.assertEqual(response.status_code, 503)


class PWATests(TestCase):
    def service_worker(self):
        return self.client.get('/serviceworker.js').content.decode()

    def test_manifest(self):
        response = self.client.get('/manifest.json')
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        data = response.json()
        self.assertEqual(data['name'], 'App Name')
        self.assertEqual(data['lang'], 'en')
        self.assertEqual(data['categories'], ['productivity'])
        self.assertNotIn('description', data)  # Empty in settings.PWA
        self.assertEqual({icon['purpose'] for icon in data['icons']}, {'any', 'maskable', 'monochrome'})
        self.assertEqual(len(data['icons']), 6)
        for icon in data['icons']:
            with self.subTest(icon=icon['src']):
                path = finders.find(icon['src'].removeprefix('/static/'))
                self.assertTrue(path, icon['src'])
                with Image.open(path) as image:
                    self.assertEqual(f'{image.width}x{image.height}', icon['sizes'])

    def test_every_page_links_the_manifest_and_registers_the_service_worker(self):
        html = self.client.get('/').content.decode()
        self.assertIn('<link rel="manifest" href="/manifest.json">', html)
        self.assertIn('navigator.serviceWorker.register("/serviceworker.js"', html)
        self.assertIn('/static/images/icons/apple-touch-icon.png', html)
        self.assertTrue(finders.find('images/icons/apple-touch-icon.png'))

    def test_service_worker(self):
        response = self.client.get('/serviceworker.js')
        self.assertEqual(response['Content-Type'], 'application/javascript')
        self.assertEqual(response['Service-Worker-Allowed'], '/')
        self.assertEqual(response['Cache-Control'], 'no-cache')
        body = response.content.decode()
        self.assertNotIn('{{', body)
        self.assertNotIn('{%', body)
        self.assertRegex(body, r"const VERSION = '[0-9a-f]{12}';")
        self.assertIn("const OFFLINE_URL = '/offline/';", body)
        self.assertIn("const DEBUG = false;", body)
        never_cache = re.search(r'const NEVER_CACHE = \[(.*)\];', body).group(1)
        for path in ('/accounts/', '/admin/', '/__', '/ws/', '/serviceworker.js', '/manifest.json'):
            self.assertIn(f"'{path}'", never_cache)
        self.assertIn("const CLEAR_PAGES = ['/accounts/login/', '/accounts/signup/', '/accounts/logout/', '/impersonate/'];", body)

    def test_precached_files_exist_and_cover_the_offline_page(self):
        precache = json.loads(re.search(r'const PRECACHE = (\[.*?\]);', self.service_worker()).group(1))
        for url in precache:
            with self.subTest(url=url):
                self.assertTrue(finders.find(url.removeprefix('/static/')), url)
        # Everything the offline page needs is there (the home screen icon is not needed)
        offline = self.client.get('/offline/').content.decode()
        used = set(re.findall(r'"(/static/[^"?]+)', offline)) - {'/static/images/icons/apple-touch-icon.png'}
        self.assertTrue(used)
        self.assertLessEqual(used, set(precache))

    def test_version_changes_with_a_precached_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'app.js'
            with mock.patch.object(views, 'PRECACHE_STATIC', ['app.js']), mock.patch.object(views.finders, 'find', return_value=str(path)):
                path.write_text('one')
                first = views.service_worker_version()
                self.assertEqual(views.service_worker_version(), first)
                path.write_text('two')
                self.assertNotEqual(views.service_worker_version(), first)

    @override_settings(DEBUG=True)
    def test_version_ignores_the_css_timestamp_in_debug(self):
        # django-tailwind adds ?v=<time> to the CSS link in DEBUG
        with mock.patch('tailwind.templatetags.tailwind_tags.time.time', return_value=1000):
            first = views.service_worker_version()
            self.assertIn('?v=1000', views.offline_page())
        with mock.patch('tailwind.templatetags.tailwind_tags.time.time', return_value=2000):
            self.assertEqual(views.service_worker_version(), first)

    def test_stored_pages_lose_their_toasts(self):
        # The service worker's regular expression matches templates/toasts.html
        pattern = re.search(r"\.replace\(/(<div hidden data-toasts.*?)/g, ''\)", self.service_worker()).group(1)
        request = RequestFactory().get('/')
        request.session = {}
        request._messages = FallbackStorage(request)
        messages.success(request, 'Saved "it" <b>')
        html = render_to_string('toasts.html', {'messages': messages.get_messages(request)})
        self.assertIn('data-toasts', html)
        self.assertEqual(re.sub(pattern.replace('\\/', '/'), '', html).strip(), '')

    def test_offline_page_carries_no_user_data(self):
        user = User.objects.create_user(email='dark@example.com', password='x', name='Dark', theme='dark')
        self.client.force_login(user)
        response = self.client.get('/offline/')
        self.assertContains(response, 'No connection')
        self.assertContains(response, 'data-offline-page')
        html = response.content.decode()
        self.assertIn('<html lang="en">', html)  # Follows the device, not the user's dark theme
        self.assertIn('"X-CSRFToken": ""', html)
        self.assertNotIn('dark@example.com', html)

    def test_reachable_while_onboarding(self):
        user = User.objects.create_user(email='new@example.com', password='x')
        self.client.force_login(user)
        session = self.client.session
        session[ONBOARDING_SESSION_KEY] = True
        session.save()
        self.assertEqual(self.client.get('/').status_code, 302)
        for url in ('/manifest.json', '/serviceworker.js', '/offline/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_offline_toasts(self):
        script = Path(finders.find('js/scripts.js')).read_text()
        self.assertIn("addEventListener('htmx:error'", script)
        self.assertIn("headers.get('X-Served-From-Cache')", script)
        self.assertIn('id="offline-texts"', self.client.get('/').content.decode())


class GeneratePWAIconsTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        # A dark rounded square (transparent corners) with a light square in the middle
        self.source = self.folder / 'logo.png'
        image = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((0, 0, 511, 511), radius=110, fill=(30, 41, 59, 255))
        draw.rectangle((156, 156, 355, 355), fill=(248, 250, 252, 255))
        image.save(self.source)

    def generate(self, *args):
        output = self.folder / 'icons'
        call_command('generate_pwa_icons', str(self.source), '--output', str(output), *args, stdout=StringIO(), stderr=StringIO())
        return output

    def test_icons(self):
        output = self.generate()
        self.assertEqual(
            sorted(path.name for path in output.iterdir()),
            ['apple-touch-icon.png', 'icon-192x192.png', 'icon-512x512.png', 'icon-maskable-192x192.png',
             'icon-maskable-512x512.png', 'icon-monochrome-192x192.png', 'icon-monochrome-512x512.png'],
        )
        with Image.open(output / 'icon-512x512.png') as icon:
            self.assertEqual(icon.getpixel((0, 0))[3], 0)  # As it is: transparent corners
        with Image.open(output / 'icon-maskable-512x512.png') as icon:
            self.assertEqual(icon.getpixel((0, 0)), (30, 41, 59, 255))  # Corners filled with the background
            self.assertEqual(icon.getpixel((256, 256)), (248, 250, 252, 255))
            # Smaller: the light square ends further from the edge
            self.assertEqual(icon.getpixel((160, 256)), (30, 41, 59, 255))
        with Image.open(output / 'icon-monochrome-512x512.png') as icon:
            self.assertEqual(icon.getpixel((0, 0))[3], 0)
            self.assertEqual(icon.getpixel((100, 100))[3], 0)  # The background is not part of the shape
            self.assertEqual(icon.getpixel((256, 256)), (255, 255, 255, 255))
        with Image.open(output / 'apple-touch-icon.png') as icon:
            self.assertEqual((icon.mode, icon.size), ('RGB', (180, 180)))
            self.assertEqual(icon.getpixel((0, 0)), (30, 41, 59))

    def test_background_can_be_given(self):
        output = self.generate('--background', '#ff0000')
        with Image.open(output / 'icon-maskable-192x192.png') as icon:
            self.assertEqual(icon.getpixel((0, 0)), (255, 0, 0, 255))

    def test_rejects_images_that_are_not_square(self):
        Image.new('RGBA', (512, 300), (30, 41, 59, 255)).save(self.source)
        with self.assertRaisesMessage(CommandError, 'square'):
            self.generate()
