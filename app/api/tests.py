import hashlib
import re
from datetime import timedelta

from allauth.idp.oidc.models import Token

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from siteconfig.models import SiteConfiguration
from users.models import User

from . import services
from .api import api
from .auth import ScopedAuth, TokenAuth
from utils.tokens import KEY_PREFIX, PersonalToken
from .scopes import RESOURCES, grantable_scopes, parse
from .testing import ApiTestCase

PASSWORD = 'a-Long-password-42'


def stored():
    """The API's personal tokens as stored (utils.tokens)."""
    return [PersonalToken(token) for token in Token.objects.filter(client_id='personal-api')]


def find(key):
    """The stored token with this key (whether the API is on or not)."""
    return Token.objects.valid().by_value(key).first()


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return User.objects.get(pk=user.pk)  # Fresh: permissions are cached on the instance


class ApiOffTests(TestCase):
    """Off by default (site configuration)."""

    def setUp(self):
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')

    def test_the_api_answers_503(self):
        for path in ('/api/v1/me', '/api/v1/docs', '/api/v1/openapi.json', '/api/v1/nothing'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 503, path)
            self.assertEqual(response.json()['code'], 'api_disabled')

    def test_no_token_pages(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/account/api-tokens/').status_code, 404)
        self.assertEqual(self.client.get('/account/api-tokens/new/').status_code, 404)
        self.assertNotContains(self.client.get('/account/'), '/account/api-tokens/')

    def test_tokens_are_kept_for_when_it_is_on_again(self):
        key = ApiTestCase.token(None, self.user, 'me:view')
        self.assertEqual(self.client.get('/api/v1/me', headers={'Authorization': f'Bearer {key}'}).status_code, 503)
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.assertEqual(self.client.get('/api/v1/me', headers={'Authorization': f'Bearer {key}'}).status_code, 200)


class TokenAuthTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')

    def assertError(self, response, status, code):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()['code'], code)

    def test_without_credentials(self):
        response = self.call('get', '/me')
        self.assertError(response, 401, 'not_authenticated')
        self.assertEqual(response['WWW-Authenticate'], 'Bearer')

    def test_unknown_key(self):
        self.assertError(self.call('get', '/me', f'{KEY_PREFIX}nope'), 401, 'not_authenticated')
        self.assertError(self.call('get', '/me', 'nope'), 401, 'not_authenticated')

    def test_valid_key(self):
        key = self.token(self.user, 'me:view')
        response = self.call('get', '/me', key)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['email'], 'ana@example.com')
        self.assertIsNotNone(stored()[0].last_used_at)

    def test_last_used_is_written_at_most_once_a_minute(self):
        key = self.token(self.user, 'me:view', last_used_at=timezone.now() - timedelta(seconds=10))
        before = stored()[0].last_used_at
        self.call('get', '/me', key)
        self.assertEqual(stored()[0].last_used_at, before)

    def test_expired(self):
        key = self.token(self.user, 'me:view', expires_at=timezone.now() - timedelta(minutes=1))
        self.assertError(self.call('get', '/me', key), 401, 'not_authenticated')

    def test_not_expired_yet(self):
        key = self.token(self.user, 'me:view', expires_at=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.call('get', '/me', key).status_code, 200)

    def test_inactive_user(self):
        key = self.token(self.user, 'me:view')
        self.user.is_active = False
        self.user.save()
        self.assertError(self.call('get', '/me', key), 401, 'not_authenticated')

    def test_scope_missing_from_the_token(self):
        key = self.token(self.user, 'me:view')
        response = self.call('patch', '/me', key, {'name': 'Bea'})
        self.assertError(response, 403, 'permission_denied')
        self.assertIn('me:change', response.json()['detail'])

    def test_the_user_needs_the_permission_too(self):
        key = self.token(self.user, 'users:view')
        self.assertError(self.call('get', '/users', key), 403, 'permission_denied')
        grant(self.user, 'view_user')
        self.assertEqual(self.call('get', '/users', key).status_code, 200)

    def test_taking_the_permission_away_takes_it_from_the_token(self):
        self.user = grant(self.user, 'view_user')
        key = self.token(self.user, 'users:view')
        self.assertEqual(self.call('get', '/users', key).status_code, 200)
        self.user.user_permissions.clear()
        self.assertError(self.call('get', '/users', key), 403, 'permission_denied')

    def test_maintenance_mode(self):
        SiteConfiguration.objects.filter(pk=1).update(maintenance_mode=True)
        self.assertError(self.call('get', '/me', self.token(self.user, 'me:view')), 503, 'maintenance')
        staff = User.objects.create_user('staff@example.com', PASSWORD, is_staff=True)
        self.assertEqual(self.call('get', '/me', self.token(staff, 'me:view')).status_code, 200)

    @override_settings(API_RATE_LIMIT='2/m')
    def test_rate_limit(self):
        cache.clear()
        self.addCleanup(cache.clear)
        key = self.token(self.user, 'me:view')
        self.assertEqual(self.call('get', '/me', key).status_code, 200)
        self.assertEqual(self.call('get', '/me', key).status_code, 200)
        response = self.call('get', '/me', key)
        self.assertError(response, 429, 'throttled')
        self.assertIn('Retry-After', response)


class SessionAuthTests(ApiTestCase):
    """A frontend on the same site: the browser's session, with Django's CSRF check."""

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)

    def test_reads(self):
        self.assertEqual(self.call('get', '/me').json()['name'], 'Ana')

    def test_writes_need_the_csrf_token(self):
        response = self.call('patch', '/me', data={'name': 'Bea'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'permission_denied')

        self.client.get('/account/')  # Sets the CSRF cookie
        token = self.client.cookies['csrftoken'].value
        response = self.call('patch', '/me', data={'name': 'Bea'}, headers={'X-CSRFToken': token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['name'], 'Bea')

    def test_impersonation_stays_out(self):
        """A superuser viewing the site as someone else still is themselves in the API."""
        admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        client = Client()
        client.force_login(admin)
        client.get(f'/impersonate/{self.user.pk}/')
        self.assertEqual(client.get('/account/').context['request'].user, self.user)
        self.assertEqual(client.get('/api/v1/me').json()['email'], 'admin@example.com')


class ErrorTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.key = self.token(self.user, 'me:view', 'me:change')

    def test_unknown_url(self):
        response = self.call('get', '/nothing/here', self.key)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {'detail': 'Not found.', 'code': 'not_found'})

    def test_method_not_allowed(self):
        response = self.call('put', '/me', self.key, {'name': 'Bea'})
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()['code'], 'method_not_allowed')

    def test_invalid_input(self):
        response = self.call('patch', '/me', self.key, {'theme': 'pink'})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['code'], 'invalid')
        self.assertEqual(list(response.json()['errors']), ['theme'])

    def test_invalid_for_the_service(self):
        response = self.call('patch', '/me', self.key, {'name': '  '})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['errors'], {'name': ['This field is required.']})

    def test_not_json(self):
        response = self.client.patch('/api/v1/me', '{', content_type='application/json', headers={'Authorization': f'Bearer {self.key}'})
        self.assertIn(response.status_code, (400, 422))
        self.assertIn('code', response.json())


class EndpointsTests(TestCase):
    """What every endpoint must have (see "API" in CLAUDE.md)."""

    def test_every_endpoint_declares_its_scope(self):
        operations = list(api.operations())
        self.assertTrue(operations)
        for path, method, operation in operations:
            with self.subTest(f'{method} {path}'):
                auths = operation.auth_callbacks
                self.assertTrue(auths and all(isinstance(auth, ScopedAuth) for auth in auths))
                scopes = {auth.scope for auth in auths}
                self.assertEqual(len(scopes), 1)
                [scope] = scopes
                self.assertIsNotNone(scope, 'auth=requires(RESOURCE, action)')
                self.assertIsNotNone(parse(scope))

    def test_every_resource_has_an_endpoint(self):
        used = {auth.scope.split(':')[0] for _path, _method, operation in api.operations() for auth in operation.auth_callbacks}
        self.assertEqual(used, set(RESOURCES))

    def test_an_endpoint_without_a_scope_lets_nobody_in(self):
        user = User.objects.create_superuser('admin@example.com', PASSWORD)
        request = RequestFactory().get('/api/v1/')
        request.user = user
        with self.assertRaises(PermissionDenied):
            TokenAuth().authorize(request, None)

    def test_schema_lists_every_endpoint_with_its_scope(self):
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        self.client.force_login(User.objects.create_user('ana@example.com', PASSWORD))
        schema = self.client.get('/api/v1/openapi.json').json()
        documented = {(path, method.upper()) for path, item in schema['paths'].items() for method in item}
        for path, method, operation in api.operations():
            path = re.sub(r'{\w+:(\w+)}', r'{\1}', f'/api/v1{path}')
            self.assertIn((path, method), documented)
            self.assertIn('Scope: `', schema['paths'][path][method.lower()]['description'])


class DocsTests(ApiTestCase):
    def test_signed_in_users_only(self):
        response = self.client.get('/api/v1/docs')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_served_from_our_static_files(self):
        self.client.force_login(User.objects.create_user('ana@example.com', PASSWORD))
        response = self.client.get('/api/v1/docs')
        self.assertContains(response, '/static/ninja/swagger-ui-bundle.js')
        self.assertNotContains(response, 'cdn.')


class TokenServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')

    def test_create(self):
        token, key = services.create_token(self.user, name=' Laptop ', scopes=['me:view', 'me:view'], expires_in_days=30)
        self.assertTrue(key.startswith(KEY_PREFIX))
        self.assertEqual((token.name, token.scopes), ('Laptop', ['me:view']))
        self.assertEqual(token.token.hash, hashlib.sha256(key.encode()).hexdigest())
        self.assertNotIn(key, str(Token.objects.values().get()))  # Only its hash is stored
        self.assertTrue(key.startswith(token.key_prefix))
        self.assertAlmostEqual(token.expires_at, timezone.now() + timedelta(days=30), delta=timedelta(minutes=1))
        self.assertEqual(find(key).pk, token.pk)

    def test_never_expires(self):
        token, _key = services.create_token(self.user, name='Script', scopes=['me:view'], expires_in_days=0)
        self.assertIsNone(token.expires_at)

    def test_not_more_than_the_user_can(self):
        with self.assertRaisesMessage(Exception, 'A token cannot have permissions you do not have.'):
            services.create_token(self.user, name='X', scopes=['users:view'])
        with self.assertRaisesMessage(Exception, 'This field is required.'):
            services.create_token(self.user, name='', scopes=['me:view'])
        self.assertFalse(stored())

    def test_grantable(self):
        self.assertEqual(grantable_scopes(self.user), {'me:view', 'me:change', 'notifications:view', 'notifications:change'})
        user = grant(self.user, 'view_user')
        self.assertIn('users:view', grantable_scopes(user))
        self.assertNotIn('users:delete', grantable_scopes(user))
        superuser = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.assertIn('users:delete', grantable_scopes(superuser))

    def test_revoke(self):
        token, key = services.create_token(self.user, name='X', scopes=['me:view'])
        other = User.objects.create_user('bea@example.com', PASSWORD)
        self.assertFalse(services.revoke_token(other, token.pk))
        self.assertTrue(services.revoke_token(self.user, token.pk))
        self.assertIsNone(find(key))


class TokenPagesTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        self.client.force_login(self.user)

    def create(self, **data):
        return self.client.post('/account/api-tokens/new/', {'name': 'Laptop', 'expiration': 30, **data})

    def test_linked_from_the_account_page(self):
        self.assertContains(self.client.get('/account/'), '/account/api-tokens/')

    def test_list(self):
        services.create_token(self.user, name='Laptop', scopes=['me:view'], expires_in_days=0)
        response = self.client.get('/account/api-tokens/')
        self.assertContains(response, 'Laptop')
        self.assertContains(response, 'Never expires')
        self.assertContains(response, 'Never used')

    def test_the_form_offers_what_the_user_can_grant(self):
        response = self.client.get('/account/api-tokens/new/')
        self.assertContains(response, 'value="me:change"')
        self.assertNotContains(response, 'value="users:view"')
        self.client.force_login(grant(self.user, 'view_user'))
        response = self.client.get('/account/api-tokens/new/')
        self.assertContains(response, 'value="users:view"')
        self.assertNotContains(response, 'value="users:add"')

    def test_read_only(self):
        response = self.create(access='read')
        [token] = stored()
        self.assertEqual(token.scopes, ['me:view', 'notifications:view'])
        [key] = re.findall(rf'value="({KEY_PREFIX}[^"]+)"', response.content.decode())
        self.assertIn('no-store', response['Cache-Control'])  # Never stored, not even by the service worker
        self.assertEqual(self.call('get', '/me', key).status_code, 200)

    def test_everything_i_can_do(self):
        self.create(access='all')
        self.assertEqual(set(stored()[0].scopes), grantable_scopes(self.user))

    def test_chosen(self):
        self.create(access='custom', scopes=['notifications:change'])
        self.assertEqual(stored()[0].scopes, ['notifications:change'])

    def test_chosen_needs_one(self):
        response = self.create(access='custom')
        self.assertContains(response, 'Choose at least one permission.')
        self.assertFalse(stored())

    def test_nothing_the_user_cannot_grant(self):
        response = self.create(access='custom', scopes=['users:delete'])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(stored())

    def test_never_expires(self):
        self.create(access='read', expiration=0)
        self.assertIsNone(stored()[0].expires_at)

    def test_revoke(self):
        token, _key = services.create_token(self.user, name='Laptop', scopes=['me:view'])
        response = self.client.post(f'/account/api-tokens/{token.pk}/revoke/')
        self.assertContains(response, 'You have no API tokens.')
        self.assertIn('Token revoked', response['HX-Trigger'])
        self.assertFalse(stored())

    def test_not_someone_elses(self):
        other = User.objects.create_user('bea@example.com', PASSWORD)
        token, _key = services.create_token(other, name='Hers', scopes=['me:view'])
        self.assertEqual(self.client.post(f'/account/api-tokens/{token.pk}/revoke/').status_code, 404)
        self.assertTrue(stored())

    def test_not_while_impersonating(self):
        admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.client.force_login(admin)
        self.client.get(f'/impersonate/{self.user.pk}/')
        self.assertEqual(self.create(access='read').status_code, 403)
        self.assertFalse(stored())


class TokenMigrationTests(TransactionTestCase):
    """Keys made before tokens moved to the OAuth provider (api 0002) keep working."""

    def test_old_keys_still_work(self):
        executor = MigrationExecutor(connection)
        executor.migrate([('api', '0001_initial')])
        state = executor.loader.project_state([('api', '0001_initial')])
        ApiToken = state.apps.get_model('api', 'ApiToken')
        user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        key = 'tok_old-key-made-before'
        ApiToken.objects.create(
            user_id=user.pk, name='Old', key_prefix=key[:12], key_hash=hashlib.sha256(key.encode()).hexdigest(),
            scopes=['me:view'],
        )
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

        [token] = stored()
        self.assertEqual((token.name, token.scopes, token.user), ('Old', ['me:view'], user))
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'api_enabled': True})
        response = self.client.get('/api/v1/me', headers={'Authorization': f'Bearer {key}'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['email'], 'ana@example.com')


class SiteUrlTests(ApiTestCase):
    def test_keys_survive_a_new_site_url(self):
        user = User.objects.create_user('ana@example.com', PASSWORD, name='Ana')
        key = self.token(user, 'me:view')
        with self.settings(SITE_URL='https://new.example.com/'):
            self.assertEqual(self.call('get', '/me', key).status_code, 200)


class ServiceWorkerTests(TestCase):
    def test_never_stores_the_api(self):
        self.assertContains(self.client.get('/serviceworker.js'), "'/api/'")
