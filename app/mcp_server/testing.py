from unittest import mock

import httpx2
from asgiref.sync import async_to_sync
from django.test import TestCase
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from siteconfig.models import SiteConfiguration

from . import server, services
from .asgi import McpRouter

URL = 'http://testserver/mcp'


class McpTestCase(TestCase):
    """
    For tests of what an app offers on the MCP server: turns it on, makes tokens and
    talks to it in-process with the SDK's client, as an assistant would.

        key = self.token(user)                     # read only; write=True to change data
        result = self.session(key, lambda client: client.call_tool('list_things', {}))
    """

    def setUp(self):
        super().setUp()
        SiteConfiguration.objects.update_or_create(pk=1, defaults={'mcp_enabled': True})
        # The test's transaction must stay open (registry.call() closes stale connections)
        patcher = mock.patch('mcp_server.registry.close_old_connections')
        patcher.start()
        self.addCleanup(patcher.stop)

    def token(self, user, write=False):
        """The key of a new personal MCP token of the user."""
        return services.create_token(user, name='Test', write=write, expires_in_days=0)[1]

    def asgi(self, func):
        """func(http) with an httpx2 client on a fresh MCP app, its lifespan running; returns its result."""
        async def run():
            server.build.cache_clear()
            server.app.cache_clear()
            app = server.app()
            # Through the router, as in production (switch, Host, Origin); its lifespan run here
            router = McpRouter(django_app=None)
            router.mcp_app = app
            async with app.router.lifespan_context(app):
                async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=router), base_url='http://testserver') as http:
                    return await func(http)
        return async_to_sync(run)()

    def session(self, key, func, mode='auto'):
        """await func(client): an SDK client connected with this key."""
        async def run(http):
            http.headers['Authorization'] = f'Bearer {key}'
            async with Client(streamable_http_client(URL, http_client=http), mode=mode) as client:
                return await func(client)
        return self.asgi(run)

    def post(self, body, key=None, **headers):
        """A raw JSON-RPC request; the httpx2 response."""
        if key:
            headers['Authorization'] = f'Bearer {key}'
        headers.setdefault('Accept', 'application/json, text/event-stream')
        host = headers.pop('Host', None)

        async def run(http):
            return await http.post(f'http://{host}/mcp' if host else '/mcp', json=body, headers=headers)
        return self.asgi(run)
