from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from channels.auth import AuthMiddlewareStack
from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth import get_user_model
from impersonate.helpers import check_allow_for_uri, check_allow_for_user
from impersonate.settings import settings as impersonate_settings


class ImpersonateMiddleware(BaseMiddleware):
    """
    django-impersonate for WebSockets: while a superuser views the site as
    another user, scope['user'] is that user, as request.user is over HTTP
    (impersonate.middleware.ImpersonateMiddleware only sees HTTP requests).
    The same checks decide: who may impersonate whom, URI_EXCLUSIONS and
    MAX_DURATION. Goes inside AuthMiddlewareStack, which gives the session and
    the real user.
    """

    async def __call__(self, scope, receive, send):
        user = await impersonated_user(scope)
        if user is not None:
            scope = dict(scope, user=user, impersonator=scope['user'])
        return await super().__call__(scope, receive, send)


@database_sync_to_async
def impersonated_user(scope):
    real_user, session = scope.get('user'), scope.get('session')
    if real_user is None or not real_user.is_authenticated or session is None:
        return None
    target_id = session.get('_impersonate')
    if target_id is None or not check_allow_for_uri(scope.get('path', '')):
        return None
    if impersonate_settings.MAX_DURATION:
        start = session.get('_impersonate_start')
        if start is None:
            return None
        elapsed = datetime.now(timezone.utc) - datetime.fromtimestamp(start, timezone.utc)
        if elapsed > timedelta(seconds=impersonate_settings.MAX_DURATION):
            return None

    target = get_user_model().objects.filter(pk=target_id).first()
    # check_allow_for_user() only reads request.user
    if target is None or not check_allow_for_user(SimpleNamespace(user=real_user), target):
        return None
    target.is_impersonate = True
    target.impersonator = real_user
    return target


def websocket_auth(inner):
    """The session's user, or the one a superuser is viewing the site as."""
    return AuthMiddlewareStack(ImpersonateMiddleware(inner))
