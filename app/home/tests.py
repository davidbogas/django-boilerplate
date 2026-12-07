from pathlib import Path
from unittest import mock

from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.test import Client, RequestFactory, TestCase
from django.views.defaults import permission_denied, server_error

from config.celery import debug_task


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
    def test_home_renders_in_the_app_shell(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'js/htmx.min.js')
        self.assertContains(response, 'id="app-content"')
        self.assertContains(response, 'id="footer"')
        self.assertContains(response, '<title>App Name</title>', html=False)
        # Every htmx request carries the CSRF token
        self.assertContains(response, 'hx-headers=\'{"X-CSRFToken": "')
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

    def test_htmx_history_is_off(self):
        # scripts.js keeps its own history (pages are swapped back from the server's HTML)
        self.assertContains(self.client.get('/'), '"historyEnabled": false')

    def test_page_navigation_sends_the_content_with_header_and_footer_out_of_band(self):
        response = self.client.get('/', headers={'HX-Request': 'true', 'HX-Target': 'app-content'})
        html = response.content.decode()
        self.assertNotIn('<html', html)
        self.assertNotIn('id="app-content"', html)
        self.assertIn('class="app-frame', html)
        self.assertIn('<title>App Name</title>', html)
        self.assertIn('id="navbar-title" class="flex min-w-0 flex-1 items-center gap-2" hx-swap-oob="true"', html)
        self.assertRegex(html, r'<footer id="footer"[^>]* hx-swap-oob="true"')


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
        self.assertIn("addEventListener('htmx:responseError'", script)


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
