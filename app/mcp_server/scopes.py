"""
What a token may do on the MCP server: read, or read and write. Two scopes for the
whole server, not one per resource: the user's Django permissions still decide what
each tool, resource or prompt may touch (registry.py).
"""
from django.utils.translation import gettext_lazy as _

READ = 'mcp:read'
WRITE = 'mcp:write'  # Includes READ

ACCESS = {'read': READ, 'write': WRITE}


def scope_choices():
    """[(scope, label), ...], for OAuth's consent page and the token form."""
    return [(READ, _('Read your data')), (WRITE, _('Change your data'))]


def effective(scopes):
    """The scopes a token really has: WRITE brings READ along."""
    scopes = set(scopes) & {READ, WRITE}
    if WRITE in scopes:
        scopes.add(READ)
    return scopes


def allows(scopes, access):
    """A token with these scopes may do something of this access ('read' or 'write')."""
    return ACCESS[access] in effective(scopes)
