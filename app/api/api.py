"""
The API (Django Ninja), at /api/v1/ (see "API" in CLAUDE.md). Each app keeps its
endpoints in its own api.py, with a `router` added here.
"""
from django.conf import settings
from django.contrib.auth.decorators import login_required
from ninja import NinjaAPI
from ninja.throttling import UserRateThrottle

from .auth import ScopedAuth, SessionAuth, TokenAuth
from .errors import install_handlers


class RateLimit(UserRateThrottle):
    """Requests per user: settings.API_RATE_LIMIT (e.g. '600/m'), read on every request; None: no limit."""

    def __init__(self):
        super().__init__(rate='1/s')  # Replaced by the setting's

    def allow_request(self, request):
        rate = settings.API_RATE_LIMIT
        if not rate:
            return True
        self.rate = rate
        self.num_requests, self.duration = self.parse_rate(rate)
        return super().allow_request(request)


class Api(NinjaAPI):
    def operations(self):
        """(path, method, operation) of every endpoint."""
        for bound_router in self._get_bound_routers():
            for path, path_view in bound_router.path_operations.items():
                for operation in path_view.operations:
                    for method in operation.methods:
                        yield bound_router.prefix + path, method, operation

    def get_openapi_schema(self, *args, **kwargs):
        """Each endpoint's scope, in its security requirements and its description."""
        schema = super().get_openapi_schema(*args, **kwargs)
        scopes = {}
        for _path, _method, operation in self.operations():
            scope = next((auth.scope for auth in operation.auth_callbacks if isinstance(auth, ScopedAuth)), None)
            scopes[operation.operation_id or self.get_openapi_operation_id(operation)] = scope
        for path_item in schema['paths'].values():
            for operation in path_item.values():
                scope = scopes.get(operation.get('operationId'))
                if scope:
                    operation['security'] = [{name: [scope]} for requirement in operation.get('security', []) for name in requirement]
                    operation['description'] = f'Scope: `{scope}`\n\n' + operation.get('description', '')
        return schema


api = Api(
    title=f'{settings.SITE_NAME} API',
    version='1',
    urls_namespace='api',
    description=(
        'Authenticate with a personal API token, made on the account page: `Authorization: Bearer tok_…`. '
        'Each endpoint needs a scope (first line of its description): the token must have it, and the user the permission it needs. '
        'Errors: `{"detail": …, "code": …, "errors": {field: [messages]}}`.'
    ),
    # Every endpoint declares its own (api.auth.requires); one that forgets is closed to everyone
    auth=[TokenAuth(), SessionAuth()],
    throttle=[RateLimit()],
    # Signed-in users (anyone can make a token); not the API's own auth: it is a page
    docs_decorator=login_required,
)
install_handlers(api)

api.add_router('', 'users.api.router')
api.add_router('/notifications', 'notifications.api.router')
