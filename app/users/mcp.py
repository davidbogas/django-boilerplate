"""
The accounts on the MCP server (mcp_server/registry.py; "MCP" in CLAUDE.md): the
user's own profile, and anyone's for those who may see users (as in the admin), as
resources the user attaches as context.
"""
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django.shortcuts import get_object_or_404

from mcp_server.registry import resource

from .models import User


def profile(user):
    return {
        'id': user.pk,
        'name': user.display_name,
        'email': user.email,
        'avatar': f'{settings.SITE_URL.rstrip("/")}{user.avatar.url}' if user.avatar else None,
        'date_joined': user.date_joined.isoformat(),
    }


@resource('users://me', title=_('My profile'))
def me(user) -> dict:
    """The signed-in user's own profile: name, email, photo."""
    return profile(user)


@resource('users://{user_id}', permission='users.view_user', title=_('A user’s profile'))
def user_profile(user, user_id: int) -> dict:
    """Someone's profile, for those allowed to see users."""
    return profile(get_object_or_404(User, pk=user_id))
