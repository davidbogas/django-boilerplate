import json

from django.test import TestCase

from siteconfig.models import SiteConfiguration
from utils.tokens import create_personal_token, get_surface


class ApiTestCase(TestCase):
    """
    For tests of API endpoints: turns the API on, makes tokens and calls it.

        key = self.token(user, 'me:view')
        response = self.call('get', '/me', key)
    """

    def setUp(self):
        super().setUp()
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'api_enabled': True})

    def token(self, user, *scopes, expires_at=None, last_used_at=None):
        """
        The key of a new token with these scopes (whatever the user may grant: tests
        check the user's side too), never expiring unless `expires_at` says when.
        """
        token, key = create_personal_token(user, get_surface('api'), name='Test', scopes=scopes, expires_in_days=0)
        token.token.expires_at = expires_at
        if last_used_at:
            token.token.data['last_used_at'] = last_used_at.isoformat()
        token.token.save()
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
