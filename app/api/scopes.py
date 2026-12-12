"""
What an API token may do: resources and their actions (see "API" in CLAUDE.md).

Each app declares its resources in its api.py with register(Resource(...)). A
resource's scopes are '<key>:<action>', the actions being Django's: view, add,
change and delete. A request is allowed when both agree:

- the user: a resource about other people's objects names the Django permission
  each action needs (`permissions`, e.g. {'view': 'users.view_user'}), the same
  ones the admin uses. A resource about the user's own data (their account, their
  notifications) needs none.
- the token: it carries the scopes chosen when it was made. A token never gives
  more than its user has: permissions are checked on every request, so taking one
  away in the admin takes it from the user's tokens too.

The browser's session (a frontend on the same site) acts with everything the user can do.
"""
from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _

ACTIONS = {
    'view': _('View'),
    'add': _('Add'),
    'change': _('Change'),
    'delete': _('Delete'),
}
READ_ACTIONS = {'view'}

RESOURCES = {}


@dataclass(frozen=True)
class Resource:
    key: str
    label: str  # Shown when making a token (gettext_lazy)
    description: str = ''
    actions: tuple = ('view',)
    # Action -> 'app_label.codename' the user needs; an action left out needs none
    permissions: dict = field(default_factory=dict)

    def __post_init__(self):
        unknown = set(self.actions) - set(ACTIONS) or set(self.permissions) - set(self.actions)
        if unknown:
            raise ValueError(f'Resource {self.key!r}: unknown actions {sorted(unknown)}')

    def scope(self, action):
        if action not in self.actions:
            raise ValueError(f'Resource {self.key!r} has no action {action!r}')
        return f'{self.key}:{action}'

    def allows(self, user, action):
        """The user (not the token) may do `action`: their Django permission, when it needs one."""
        permission = self.permissions.get(action)
        return permission is None or user.has_perm(permission)


def register(resource):
    if resource.key in RESOURCES:
        raise ValueError(f'API resource {resource.key!r} is already registered')
    RESOURCES[resource.key] = resource
    return resource


def parse(scope):
    """(resource, action) for a scope that exists, else None."""
    key, _sep, action = scope.partition(':')
    resource = RESOURCES.get(key)
    if resource is None or action not in resource.actions:
        return None
    return resource, action


def user_can(user, scope):
    parsed = parse(scope)
    return parsed is not None and parsed[0].allows(user, parsed[1])


def grantable(user):
    """[(resource, [action, ...]), ...]: what the user may put in a token, in registration order."""
    result = []
    for resource in RESOURCES.values():
        actions = [action for action in resource.actions if resource.allows(user, action)]
        if actions:
            result.append((resource, actions))
    return result


def all_scopes():
    """[(scope, label), ...]: every scope of every registered resource."""
    return [(resource.scope(action), f'{resource.label}: {ACTIONS[action]}') for resource in RESOURCES.values() for action in resource.actions]


def grantable_scopes(user):
    return {resource.scope(action) for resource, actions in grantable(user) for action in actions}
