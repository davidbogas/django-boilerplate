"""
What the MCP server offers: each app declares its tools, resources and prompts in its
own mcp.py (loaded by McpServerConfig.ready()), with these decorators. They are plain
sync functions that take the user first and call the app's services:

    @tool(description='The notifications of the user, newest first.')
    def list_notifications(user, unread_only: bool = False) -> list[NotificationOut]:
        ...

    @tool(access='write', description='Mark notifications as read.')
    def mark_notifications_read(user, ids: list[int] | None = None) -> int:
        ...

    @resource('users://{user_id}', permission='users.view_user', description='...')
    def user_profile(user, user_id: int) -> dict:
        ...

    @prompt(description='...')
    def summarize_notifications(user) -> str:
        ...

- access: 'read' (the default) or 'write'. Writing is a decision of the developer:
  say access='write' explicitly (and destructive=False when nothing is lost).
- permission: the Django permission the user needs ('app_label.codename'), as in the
  admin; None for the user's own data. Without it the item is hidden and refused.
- Every call runs as the token's user, in their language, after the checks: the token's
  scope (mcp:write for writing), the permission, maintenance mode (staff only) and
  MCP_RATE_LIMIT. What is read only cannot write to the database (ReadOnly).
  ValidationError, PermissionDenied and Http404 / DoesNotExist from a
  service come back to the assistant as errors it can read and correct.

Everything registered is listed in surface.txt, which a test compares: adding to the
MCP server shows in the diff (see "MCP" in CLAUDE.md).
"""
import inspect
from contextlib import ExitStack
from dataclasses import dataclass, field

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import close_old_connections, connections
from django.http import Http404
from django.utils import translation
from django.utils.translation import gettext as _

from .scopes import allows

ACCESS_LEVELS = ('read', 'write')


@dataclass
class Capability:
    kind: str  # 'tool', 'resource' or 'prompt'
    func: object
    name: str  # The tool's or prompt's name; the resource's URI (template)
    access: str = 'read'
    permission: str | None = None
    options: dict = field(default_factory=dict)  # Passed to the SDK's decorator

    def __post_init__(self):
        if self.access not in ACCESS_LEVELS:
            raise ImproperlyConfigured(f'MCP {self.kind} {self.name!r}: access must be one of {ACCESS_LEVELS}')
        params = list(inspect.signature(self.func).parameters)
        if not params or params[0] != 'user':
            raise ImproperlyConfigured(f'MCP {self.kind} {self.name!r}: its first parameter must be `user`')

    @property
    def line(self):
        """Its line in surface.txt."""
        permission = f' {self.permission}' if self.permission else ''
        return f'{self.kind} {self.name} {self.access}{permission}'


REGISTRY = []


def tool(*, access='read', permission=None, destructive=True, name=None, title=None, description=None):
    """
    A tool: something the assistant decides to call (search, read, change). The
    description tells the model when to use it: write it for a small model.
    """
    def decorator(func):
        options = {'title': title, 'description': description or inspect.getdoc(func), 'destructive': destructive}
        REGISTRY.append(Capability('tool', func, name or func.__name__, access, permission, options))
        return func
    return decorator


def resource(uri, *, permission=None, name=None, title=None, description=None, mime_type='application/json'):
    """
    A resource: data the user (or the client) attaches as context, by its URI, e.g.
    'users://me' or a template like 'users://{user_id}'. Always read only.
    """
    def decorator(func):
        options = {'name': name or func.__name__, 'title': title, 'description': description or inspect.getdoc(func),
                   'mime_type': mime_type}
        REGISTRY.append(Capability('resource', func, uri, 'read', permission, options))
        return func
    return decorator


def prompt(*, permission=None, name=None, title=None, description=None):
    """A prompt: a ready-made request the user picks in the client (like a command)."""
    def decorator(func):
        options = {'title': title, 'description': description or inspect.getdoc(func)}
        REGISTRY.append(Capability('prompt', func, name or func.__name__, 'read', permission, options))
        return func
    return decorator


# --- Calls ----------------------------------------------------------------------------

class McpError(Exception):
    """Refused or failed: the message goes back to the assistant (server.py turns it into the SDK's error)."""


def get_user(access_token):
    """The token's user (its subject), if still active."""
    from django.contrib.auth import get_user_model

    if access_token is None or not access_token.subject:
        return None
    return get_user_model().objects.filter(pk=access_token.subject, is_active=True).first()


def visible(capability, access_token, user):
    """The token and the user may use it: listed and callable."""
    return (
        user is not None
        and allows(access_token.scopes, capability.access)
        and (capability.permission is None or user.has_perm(capability.permission))
    )


def check(capability, access_token):
    """The user to run it as, or McpError saying why not."""
    from siteconfig.models import SiteConfiguration

    user = get_user(access_token)
    if user is None:
        raise McpError(_('Not authenticated.'))
    if SiteConfiguration.get_solo().maintenance_mode and not user.is_staff:
        raise McpError(_('The site is down for maintenance. Try again later.'))
    if not allows(access_token.scopes, capability.access):
        raise McpError(_('This connection may only read: changing data needs the “%(scope)s” permission.') % {'scope': 'mcp:write'})
    if capability.permission and not user.has_perm(capability.permission):
        raise McpError(_('You are not allowed to do this.'))
    if not within_rate_limit(user):
        raise McpError(_('Too many requests. Try again in a minute.'))
    return user


def within_rate_limit(user):
    """settings.MCP_RATE_LIMIT calls per user and minute (e.g. '600/m'; None: no limit)."""
    rate = settings.MCP_RATE_LIMIT
    if not rate:
        return True
    limit = int(rate.split('/')[0])
    key = f'mcp-rate:{user.pk}'
    if cache.add(key, 1, timeout=60):
        return True
    try:
        return cache.incr(key) <= limit
    except ValueError:  # Expired meanwhile
        cache.add(key, 1, timeout=60)
        return True


class ReadOnly:
    """Stops a capability declared read only from writing to the database (declare access='write')."""

    WRITES = ('INSERT', 'UPDATE', 'DELETE', 'MERGE', 'TRUNCATE', 'ALTER', 'CREATE', 'DROP')

    def __init__(self, capability):
        self.capability = capability

    def __call__(self, execute, sql, params, many, context):
        if sql.lstrip().split(None, 1)[0].upper() in self.WRITES:
            raise ImproperlyConfigured(
                f'MCP {self.capability.kind} {self.capability.name!r} writes to the database: '
                "declare it with access='write' (only if the developer agrees)."
            )
        return execute(sql, params, many, context)


def in_django(func):
    """
    func as a coroutine function, run in Django's sync thread between two
    close_old_connections(): /mcp never goes through Django's request handling, which
    is what drops broken or stale connections (e.g. after the database restarted).
    """
    def run(*args, **kwargs):
        close_old_connections()
        try:
            return func(*args, **kwargs)
        finally:
            close_old_connections()
    return sync_to_async(run, thread_sensitive=True)


def call(capability, access_token, kwargs):
    """Run a capability as the token's user (sync, in Django's thread: server.py awaits it with in_django())."""
    try:
        user = check(capability, access_token)
        with translation.override(user.notification_language), ExitStack() as stack:
            if capability.access == 'read':
                for connection in connections.all(initialized_only=True):
                    stack.enter_context(connection.execute_wrapper(ReadOnly(capability)))
            return capability.func(user, **kwargs)
    except ValidationError as error:
        raise McpError(' '.join(error.messages)) from error
    except PermissionDenied as error:
        raise McpError(str(error) or _('You are not allowed to do this.')) from error
    except (Http404, ObjectDoesNotExist) as error:
        raise McpError(_('Not found.')) from error


def surface_lines():
    """What surface.txt must say: one line per capability, sorted."""
    return sorted(capability.line for capability in REGISTRY)
