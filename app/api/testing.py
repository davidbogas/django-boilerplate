import json

from django.test import TestCase

from siteconfig.models import SiteConfiguration

from .models import ApiToken


class ApiTestCase(TestCase):
    """
    For tests of API endpoints: turns the API on, makes tokens and calls it.

        key = self.token(user, 'me:view')
        response = self.call('get', '/me', key)
    """

    def setUp(self):
        super().setUp()
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'api_enabled': True})

    def token(self, user, *scopes, **fields):
        """The key of a new token with these scopes (whatever the user may grant: tests check the user's side too)."""
        key = ApiToken.generate_key()
        token = ApiToken(user=user, name='Test', scopes=list(scopes), **fields)
        token.set_key(key)
        token.save()
        return key

    def call(self, method, path, key=None, data=None, **extra):
        """`data` is sent as JSON (POST, PUT, PATCH) or as the query string (GET, DELETE)."""
        if key:
            extra.setdefault('headers', {})['Authorization'] = f'Bearer {key}'
        if data is not None and method in ('post', 'put', 'patch'):
            extra.update(data=json.dumps(data), content_type='application/json')
        elif data is not None:
            extra['data'] = data
        return getattr(self.client, method)(f'/api/v1{path}', **extra)
