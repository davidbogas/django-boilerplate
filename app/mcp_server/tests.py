import ast
import asyncio
import base64
import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlparse

import httpx2
from allauth.idp.oidc.models import Client, Token
from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from api.testing import ApiTestCase
from notifications.models import Notification
from siteconfig.models import SiteConfiguration
from users.models import User

from . import registry, services
from .asgi import with_mcp
from .scopes import READ, WRITE
from .testing import McpTestCase

PASSWORD = 'a-Long-password-42'
APP_DIR = Path(settings.BASE_DIR)


def notify(user, title='Hello', read=False):
    return Notification.objects.create(
        recipient=user, kind='test', title=title, body='Body', url='/notifications/',
        read_at=timezone.now() if read else None,
    )


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return User.objects.get(pk=user.pk)


def text(result):
    return result.content[0].text


class SurfaceTests(TestCase):
    """Everything the MCP server offers is in surface.txt: adding to it shows in the diff."""

    def test_surface_txt_lists_everything_registered(self):
        path = APP_DIR / 'mcp_server' / 'surface.txt'
        listed = sorted(line for line in path.read_text().splitlines() if line and not line.startswith('#'))
        self.assertEqual(
            listed, registry.surface_lines(),
            '\n\nWhat the MCP server offers changed. Tell the developer what was added or changed '
            '(and whether it writes), and once they agree, update mcp_server/surface.txt to:\n\n'
            + '\n'.join(registry.surface_lines()),
        )

    def test_capabilities_take_the_user_first(self):
        with self.assertRaises(ImproperlyConfigured):
            registry.Capability('tool', lambda request: None, 'bad')

    def test_access_is_read_or_write(self):
        with self.assertRaises(ImproperlyConfigured):
            registry.Capability('tool', lambda user: None, 'bad', access='admin')

    def test_writing_is_declared(self):
        """Every tool that writes says so: read only ones cannot write to the database."""
        user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        token = mock.Mock(subject=str(user.pk), scopes=[READ, WRITE])

        def sneaky(user):
            user.name = 'Changed'
            user.save()
        capability = registry.Capability('tool', sneaky, 'sneaky')
        with mock.patch('mcp_server.registry.close_old_connections'), self.assertRaises(ImproperlyConfigured), \
                transaction.atomic():
            registry.call(capability, token, {})
        declared = registry.Capability('tool', sneaky, 'sneaky', access='write')
        with mock.patch('mcp_server.registry.close_old_connections'):
            registry.call(declared, token, {})
        user.refresh_from_db()
        self.assertEqual(user.name, 'Changed')


class IndependenceTests(TestCase):
    """The API and the MCP server never import each other; the common base imports neither."""

    def imports(self, path):
        names = set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split('.')[0])
        return names

    def files(self, *parts):
        path = APP_DIR.joinpath(*parts)
        return [path] if path.is_file() else [p for p in path.rglob('*.py') if 'migrations' not in p.parts]

    def test_they_do_not_import_each_other(self):
        for owner, other in (('api', 'mcp_server'), ('mcp_server', 'api')):
            for path in self.files(owner):
                if path.name in ('tests.py', 'testing.py'):
                    continue  # Tests check the separation from both sides
                self.assertNotIn(other, self.imports(path), path)

    def test_the_common_base_imports_neither(self):
        for path in self.files('utils', 'tokens.py') + self.files('users', 'oidc.py'):
            self.assertFalse({'api', 'mcp_server'} & self.imports(path), path)


class McpOffTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')

    def test_the_server_answers_503(self):
        async def django_app(scope, receive, send):
            raise AssertionError('/mcp never reaches Django')

        async def run():
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=with_mcp(django_app)),
                                          base_url='http://testserver') as http:
                return await http.post('/mcp', json={})
        with mock.patch('mcp_server.registry.close_old_connections'):  # Keeps the test's transaction
            response = async_to_sync(run)()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['error'], 'mcp_disabled')

    def test_no_pages_nor_metadata(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/account/mcp-tokens/').status_code, 404)
        self.assertEqual(self.client.get('/.well-known/oauth-protected-resource/mcp').status_code, 404)
        self.assertNotContains(self.client.get('/account/'), '/account/mcp-tokens/')

    def test_no_oauth_registration(self):
        response = self.client.post('/identity/o/api/clients', json.dumps({
            'client_name': 'Agent', 'redirect_uris': ['http://127.0.0.1:3333/cb'],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Client.objects.exists())


class ServerTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.other = User.objects.create_user('bea@example.com', PASSWORD, name='Bea')

    def lists(self, key):
        async def run(client):
            return (
                [t.name for t in (await client.list_tools()).tools],
                [str(r.uri) for r in (await client.list_resources()).resources],
                [t.uri_template for t in (await client.list_resource_templates()).resource_templates],
                [p.name for p in (await client.list_prompts()).prompts],
            )
        return self.session(key, run)

    def call(self, key, tool, arguments=None, mode='auto'):
        return self.session(key, lambda client: client.call_tool(tool, arguments or {}), mode=mode)

    def test_without_a_token_401_points_to_the_metadata(self):
        response = self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        self.assertEqual(response.status_code, 401)
        self.assertIn('resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"'
                      .replace('http://testserver/', settings.SITE_URL), response.headers['WWW-Authenticate'])

    def test_a_wrong_or_expired_token_is_refused(self):
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, 'tok_nothing').status_code, 401)
        key = self.token(self.user)
        Token.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 401)

    def test_an_inactive_user_is_refused(self):
        key = self.token(self.user)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 401)

    def test_read_only_lists(self):
        tools, resources, templates, prompts = self.lists(self.token(self.user))
        self.assertEqual(tools, ['list_notifications'])
        self.assertEqual(resources, ['users://me'])
        self.assertEqual(templates, [])  # users://{user_id} needs users.view_user
        self.assertEqual(prompts, ['summarize_notifications'])

    def test_write_and_permission_lists(self):
        self.user = grant(self.user, 'view_user')
        tools, _resources, templates, _prompts = self.lists(self.token(self.user, write=True))
        self.assertEqual(sorted(tools), ['list_notifications', 'mark_notifications_read'])
        self.assertEqual(templates, ['users://{user_id}'])

    def test_list_notifications(self):
        notify(self.user, 'Mine')
        notify(self.user, 'Read', read=True)
        notify(self.other, 'Not mine')
        for mode in ('auto', 'legacy'):
            result = self.call(self.token(self.user), 'list_notifications', {'unread_only': True}, mode=mode)
            self.assertFalse(result.is_error)
            data = json.loads(text(result))
            self.assertEqual([item['title'] for item in data['items']], ['Mine'])
            self.assertEqual((data['count'], data['unread']), (1, 1))
            self.assertTrue(data['items'][0]['url'].startswith(settings.SITE_URL))
        self.assertTrue(Notification.objects.filter(title='Mine', read_at__isnull=True).exists())  # Reading marks nothing

    def test_invalid_arguments_come_back_as_errors(self):
        result = self.call(self.token(self.user), 'list_notifications', {'limit': 500})
        self.assertTrue(result.is_error)

    def test_a_read_only_token_cannot_write(self):
        notify(self.user)
        result = self.call(self.token(self.user), 'mark_notifications_read')
        self.assertTrue(result.is_error)
        self.assertIn(WRITE, text(result))
        self.assertEqual(self.user.notifications.unread().count(), 1)

    def test_mark_notifications_read(self):
        mine = notify(self.user)
        notify(self.user)
        theirs = notify(self.other)
        result = self.call(self.token(self.user, write=True), 'mark_notifications_read', {'ids': [mine.pk, theirs.pk]})
        self.assertFalse(result.is_error)
        self.assertEqual(json.loads(text(result)), {'marked': 1, 'unread': 1})
        self.assertEqual(self.other.notifications.unread().count(), 1)

    def test_resources(self):
        key = self.token(self.user)
        result = self.session(key, lambda client: client.read_resource('users://me'))
        self.assertEqual(json.loads(result.contents[0].text)['email'], 'ana@example.com')

        async def other(client):
            return await client.read_resource(f'users://{self.other.pk}')
        with self.assertRaises(Exception):  # Without users.view_user
            self.session(key, other)
        self.user = grant(self.user, 'view_user')
        result = self.session(key, other)
        self.assertEqual(json.loads(result.contents[0].text)['name'], 'Bea')

    def test_prompt(self):
        result = self.session(self.token(self.user), lambda client: client.get_prompt('summarize_notifications'))
        self.assertIn('list_notifications', result.messages[0].content.text)

    def test_maintenance_lets_only_staff_in(self):
        SiteConfiguration.objects.update(maintenance_mode=True)
        result = self.call(self.token(self.user), 'list_notifications')
        self.assertTrue(result.is_error)
        self.assertIn('maintenance', text(result))
        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assertFalse(self.call(self.token(self.user), 'list_notifications').is_error)

    def test_rate_limit(self):
        with self.settings(MCP_RATE_LIMIT='1/m'):
            key = self.token(self.user)
            self.assertFalse(self.call(key, 'list_notifications').is_error)
            result = self.call(key, 'list_notifications')
        self.assertTrue(result.is_error)

    def test_hosts_as_django_accepts_them(self):
        key = self.token(self.user)
        body = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}
        with self.settings(ALLOWED_HOSTS=['.example.com']):  # Any subdomain
            self.assertEqual(self.post(body, key, Host='www.example.com').status_code, 200)
            self.assertEqual(self.post(body, key, Host='example.com:8443').status_code, 200)
            self.assertEqual(self.post(body, key, Host='evil.test').status_code, 400)

    def test_browsers_only_from_the_site(self):
        key = self.token(self.user)
        body = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}
        self.assertEqual(self.post(body, key, Origin='https://evil.test').status_code, 403)
        self.assertEqual(self.post(body, key, Origin=settings.SITE_URL.rstrip('/')).status_code, 200)

    def test_personal_tokens_survive_a_new_site_url(self):
        key = self.token(self.user)
        with self.settings(SITE_URL='https://new.example.com/', ALLOWED_HOSTS=['testserver']):
            self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 200)

    def test_connections_are_cleaned_around_each_call(self):
        key = self.token(self.user)
        with mock.patch('mcp_server.registry.close_old_connections') as close:
            self.call(key, 'list_notifications')
        self.assertGreaterEqual(close.call_count, 4)  # Before and after the token check and the call

    def test_use_is_recorded(self):
        key = self.token(self.user)
        self.call(key, 'list_notifications')
        self.assertIsNotNone(services.user_tokens(self.user)[0].last_used_at)


class SeparationTests(McpTestCase, ApiTestCase):
    """Same kind of token, separate surfaces: each key works only where it was made for."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')

    def test_an_api_token_is_refused_by_the_mcp_server(self):
        key = ApiTestCase.token(self, self.user, 'me:view', 'notifications:view')
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 401)

    def test_an_mcp_token_is_refused_by_the_api(self):
        key = McpTestCase.token(self, self.user, write=True)
        self.assertEqual(self.call('get', '/me', key).status_code, 401)

    def test_each_works_with_the_other_off(self):
        api_key = ApiTestCase.token(self, self.user, 'me:view')
        mcp_key = McpTestCase.token(self, self.user)
        SiteConfiguration.objects.update(api_enabled=False)
        result = self.session(mcp_key, lambda client: client.call_tool('list_notifications', {}))
        self.assertFalse(result.is_error)
        SiteConfiguration.objects.update(api_enabled=True, mcp_enabled=False)
        self.assertEqual(self.call('get', '/me', api_key).status_code, 200)


class MetadataTests(McpTestCase):
    def test_protected_resource_metadata(self):
        response = self.client.get('/.well-known/oauth-protected-resource/mcp')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['resource'], services.surface().resource)
        self.assertEqual(data['authorization_servers'], [settings.SITE_URL.rstrip('/')])
        self.assertEqual(data['scopes_supported'], [READ, WRITE])
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')

    def test_authorization_server_metadata(self):
        for path in ('/.well-known/oauth-authorization-server', '/.well-known/openid-configuration'):
            data = self.client.get(path).json()
            self.assertEqual(data['issuer'], settings.SITE_URL.rstrip('/'))
            self.assertIn('S256', data['code_challenge_methods_supported'])
            self.assertIn('registration_endpoint', data)

    def test_machine_views_skip_maintenance_and_onboarding(self):
        SiteConfiguration.objects.update(maintenance_mode=True)
        self.assertEqual(self.client.get('/.well-known/oauth-protected-resource/mcp').status_code, 200)
        self.assertEqual(self.client.get('/.well-known/oauth-authorization-server').status_code, 200)


class OAuthTests(McpTestCase):
    """A client connects with one click: dynamic registration, authorization with PKCE, a token for /mcp."""

    REDIRECT = 'http://127.0.0.1:3333/callback'

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.verifier = 'v' * 64
        self.challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b'=').decode()

    def register(self):
        response = self.client.post('/identity/o/api/clients', json.dumps({
            'client_name': 'Local agent', 'redirect_uris': [self.REDIRECT],
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'],
            'token_endpoint_auth_method': 'none',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['client_id']

    def authorize_url(self, client_id, resource=None, scope=f'{READ} {WRITE}'):
        return '/identity/o/authorize?' + urlencode({
            'response_type': 'code', 'client_id': client_id, 'redirect_uri': self.REDIRECT, 'scope': scope,
            'state': 'xyz', 'code_challenge': self.challenge, 'code_challenge_method': 'S256',
            'resource': resource or services.surface().resource,
        })

    def consent(self, client_id, scopes, **kwargs):
        """Sign in, open the consent page and grant these scopes: the code."""
        self.client.force_login(self.user)
        url = self.authorize_url(client_id, **kwargs)
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        signed = re.search(r'name="request" value="([^"]+)"', page.content.decode()).group(1)
        response = self.client.post(url, {'request': signed, 'scopes': scopes, 'action': 'grant'})
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response['Location']).query)
        self.assertEqual(query['state'], ['xyz'])
        return query['code'][0]

    def exchange(self, client_id, code):
        return self.client.post('/identity/o/api/token', {
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': self.REDIRECT,
            'client_id': client_id, 'code_verifier': self.verifier, 'resource': services.surface().resource,
        })

    def test_connect_and_use(self):
        client_id = self.register()
        self.assertTrue(Client.objects.get(pk=client_id).data.get('dcr'))
        code = self.consent(client_id, [READ])  # The user only lets it read
        response = self.exchange(client_id, code)
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertIn('refresh_token', data)
        result = self.session(data['access_token'], lambda client: client.list_tools())
        self.assertEqual([t.name for t in result.tools], ['list_notifications'])
        # Listed as a connected app on the MCP page, and the API does not take its token
        self.assertEqual([app.client.pk for app in services.connected_apps(self.user)], [client_id])
        SiteConfiguration.objects.update(api_enabled=True)
        response = self.client_class().get('/api/v1/me', headers={'Authorization': f'Bearer {data["access_token"]}'})
        self.assertEqual(response.status_code, 401)

    def test_a_wrong_verifier_gets_no_token(self):
        client_id = self.register()
        code = self.consent(client_id, [READ])
        self.verifier = 'w' * 64
        self.assertEqual(self.exchange(client_id, code).status_code, 400)

    def test_tokens_only_for_the_mcp_server(self):
        client_id = self.register()
        self.client.force_login(self.user)
        response = self.client.get(self.authorize_url(client_id, resource=settings.SITE_URL + 'api/'))
        self.assertNotContains(response, 'name="request"')  # allauth's error page, no consent form
        self.assertContains(response, 'Unknown resource')
        self.assertFalse(Token.objects.filter(user=self.user).exists())

    def test_no_connections_while_impersonating(self):
        client_id = self.register()
        admin = User.objects.create_superuser('admin@example.com', PASSWORD, name='Admin')
        self.client.force_login(admin)
        self.client.get(f'/impersonate/{self.user.pk}/')
        self.assertEqual(self.client.get(self.authorize_url(client_id)).status_code, 403)

    def test_no_device_flow(self):
        response = self.client.post('/identity/o/api/clients', json.dumps({
            'client_name': 'Device', 'redirect_uris': [self.REDIRECT], 'token_endpoint_auth_method': 'none',
            'grant_types': ['urn:ietf:params:oauth:grant-type:device_code', 'refresh_token'],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'invalid_client_metadata')
        self.assertFalse(Client.objects.exists())
        client_id = self.register()
        response = self.client.post('/identity/o/api/device/code', {'client_id': client_id, 'scope': READ})
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/identity/o/device?code=ABCD-EFGH').status_code, 404)
        self.assertEqual(self.client.post('/identity/o/device', {'code': 'ABCD-EFGH', 'action': 'confirm'}).status_code, 404)
        for path in ('/.well-known/oauth-authorization-server', '/.well-known/openid-configuration'):
            data = self.client.get(path).json()
            self.assertNotIn('device_authorization_endpoint', data)
            self.assertNotIn('urn:ietf:params:oauth:grant-type:device_code', data['grant_types_supported'])
            self.assertIn('authorization_code', data['grant_types_supported'])

    def test_registration_skips_maintenance(self):
        SiteConfiguration.objects.update(maintenance_mode=True)
        self.register()

    def test_a_new_password_cuts_connected_apps_off(self):
        client_id = self.register()
        token = self.exchange(client_id, self.consent(client_id, [READ])).json()['access_token']
        personal = self.token(self.user)
        self.user.set_password('another-Long-password-43')
        self.user.save()
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, token).status_code, 401)
        self.assertEqual(services.connected_apps(self.user), [])
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, personal).status_code, 200)  # Personal ones stay, as API keys

    def test_disconnect(self):
        client_id = self.register()
        token = self.exchange(client_id, self.consent(client_id, [READ, WRITE])).json()['access_token']
        response = self.client.post('/account/mcp-tokens/apps/disconnect/', {'client_id': client_id})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(services.connected_apps(self.user), [])
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, token).status_code, 401)


class PageTests(McpTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.client.force_login(self.user)

    def test_linked_from_the_account(self):
        self.assertContains(self.client.get('/account/'), '/account/mcp-tokens/')

    def test_create_shows_the_key_once(self):
        response = self.client.post('/account/mcp-tokens/new/', {'name': 'Laptop', 'expiration': 30, 'access': 'read'})
        self.assertEqual(response.status_code, 200)
        key = re.search(r'tok_[\w-]+', response.content.decode()).group(0)
        self.assertIn('no-store', response['Cache-Control'])
        [token] = services.user_tokens(self.user)
        self.assertEqual((token.name, token.scopes), ('Laptop', [READ]))
        self.assertNotContains(self.client.get('/account/mcp-tokens/'), key)
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 200)

    def test_write_access(self):
        self.client.post('/account/mcp-tokens/new/', {'name': 'Agent', 'expiration': 0, 'access': 'write'})
        [token] = services.user_tokens(self.user)
        self.assertEqual(sorted(token.scopes), [READ, WRITE])
        self.assertIsNone(token.expires_at)

    def test_revoke(self):
        key = self.token(self.user)
        [token] = services.user_tokens(self.user)
        response = self.client.post(f'/account/mcp-tokens/{token.pk}/revoke/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(services.user_tokens(self.user), [])
        self.assertEqual(self.post({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, key).status_code, 401)

    def test_cannot_revoke_someone_elses(self):
        other = User.objects.create_user('bea@example.com', PASSWORD, name='Bea')
        self.token(other)
        [token] = services.user_tokens(other)
        self.assertEqual(self.client.post(f'/account/mcp-tokens/{token.pk}/revoke/').status_code, 404)
        self.assertEqual(len(services.user_tokens(other)), 1)

    def test_api_tokens_are_not_listed(self):
        ApiTestCase.token(None, self.user, 'me:view')
        self.assertEqual(services.user_tokens(self.user), [])

    def test_no_keys_while_impersonating(self):
        admin = User.objects.create_superuser('admin@example.com', PASSWORD, name='Admin')
        self.client.force_login(admin)
        self.client.get(f'/impersonate/{self.user.pk}/')
        response = self.client.post('/account/mcp-tokens/new/', {'name': 'X', 'expiration': 30, 'access': 'read'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(services.user_tokens(self.user), [])


class LifespanTests(TestCase):
    def test_a_failed_start_is_tried_again(self):
        from .asgi import LifespanStarter

        starts = []

        async def app(scope, receive, send):
            if scope['type'] == 'lifespan':
                await receive()
                starts.append(1)
                if len(starts) == 1:
                    await send({'type': 'lifespan.startup.failed', 'message': 'boom'})
                    return
                await send({'type': 'lifespan.startup.complete'})
                await asyncio.Event().wait()  # Lives on
            else:
                await send({'type': 'http.response.start', 'status': 200, 'headers': []})
                await send({'type': 'http.response.body', 'body': b'ok'})

        starter = LifespanStarter(app)

        async def run():
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=starter), base_url='http://testserver') as http:
                with self.assertRaises(RuntimeError):
                    await http.get('/')
                response = await http.get('/')
            starter.task.cancel()
            return response
        self.assertEqual(async_to_sync(run)().status_code, 200)
        self.assertEqual(len(starts), 2)


class CleanupTests(TestCase):
    def test_unused_self_registered_programs_are_removed(self):
        from users.tasks import clean_oauth

        old = timezone.now() - timedelta(days=31)
        unused = Client.objects.create(id='unused', name='Unused', type='public', data={'dcr': True})
        used = Client.objects.create(id='used', name='Used', type='public', data={'dcr': True})
        Client.objects.filter(pk__in=['unused', 'used']).update(created_at=old)
        user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        Token.objects.create(type='at', hash='a' * 64, client=used, user=user)
        Token.objects.create(type='ia', hash='b' * 64, client=None)  # Without a client: NOT IN would match nothing
        clean_oauth()
        self.assertEqual(list(Client.objects.filter(pk__in=['unused', 'used']).values_list('pk', flat=True)), ['used'])
        self.assertFalse(Client.objects.filter(pk=unused.pk).exists())


class ServiceWorkerTests(TestCase):
    def test_never_stores_the_mcp_server(self):
        self.assertContains(self.client.get('/serviceworker.js'), "'/mcp'")
