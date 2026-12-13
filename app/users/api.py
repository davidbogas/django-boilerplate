"""
API: the user's own account (`me`) and everyone's (`users`, for those with the Django
user permissions, as in the admin). The rules are in users/services.py, shared
with the web views.
"""
from datetime import datetime
from typing import Optional

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from ninja import File, Router, Schema
from ninja.files import UploadedFile
from ninja.pagination import paginate
from pydantic import Field

from api.auth import requires
from api.scopes import Resource, register

from . import services
from .models import User

ME = register(Resource(
    key='me', label=_('Your account'),
    description=_('Your name, photo and preferences.'),
    actions=('view', 'change'),
))
USERS = register(Resource(
    key='users', label=_('Users'),
    description=_('Everyone’s accounts, as in the admin. Needs the matching user permissions.'),
    actions=('view', 'add', 'change', 'delete'),
    permissions={action: f'users.{action}_user' for action in ('view', 'add', 'change', 'delete')},
))

router = Router(tags=['Users'])


def avatar_url(user, request):
    return request.build_absolute_uri(user.avatar.url) if user.avatar else None


class UserOut(Schema):
    id: int
    email: str
    name: str
    display_name: str
    avatar: Optional[str] = Field(description='URL of the photo, or null')
    is_active: bool
    is_staff: bool
    is_superuser: bool
    date_joined: datetime
    last_login: Optional[datetime]
    deleted_at: Optional[datetime] = Field(description="When the account was deleted (it stays, anonymized), or null")

    @staticmethod
    def resolve_avatar(user, context):
        return avatar_url(user, context['request'])


class MeOut(Schema):
    id: int
    email: str
    name: str
    display_name: str
    avatar: Optional[str] = Field(description='URL of the photo, or null')
    theme: User.Theme
    language: str = Field(description='A language code, or empty to follow the browser')
    date_joined: datetime

    @staticmethod
    def resolve_avatar(user, context):
        return avatar_url(user, context['request'])


class MeIn(Schema):
    name: Optional[str] = None
    theme: Optional[User.Theme] = None
    language: Optional[str] = None


class UserIn(Schema):
    email: str
    name: str = ''
    password: Optional[str] = Field(None, description='Without one, the user gets an email to choose theirs')
    is_active: bool = True
    is_staff: bool = False
    is_superuser: bool = False


class UserPatch(Schema):
    name: Optional[str] = None
    is_active: Optional[bool] = None
    is_staff: Optional[bool] = None
    is_superuser: Optional[bool] = None


def given(payload):
    """The fields the client sent (PATCH changes only those)."""
    return payload.dict(exclude_unset=True)


# The user's own account

@router.get('/me', response=MeOut, auth=requires(ME, 'view'))
def get_me(request):
    """Your account."""
    return request.user


@router.patch('/me', response=MeOut, auth=requires(ME, 'change'))
def update_me(request, payload: MeIn):
    """Change your name, theme or language (only the fields sent)."""
    return services.update_account(request.user, **given(payload))


@router.post('/me/avatar', response=MeOut, auth=requires(ME, 'change'))
def set_my_avatar(request, file: File[UploadedFile]):
    """A new photo (multipart, field `file`): any image, cropped square and resized."""
    return services.set_avatar(request.user, file)


@router.delete('/me/avatar', response=MeOut, auth=requires(ME, 'change'))
def remove_my_avatar(request):
    """Remove your photo."""
    return services.remove_avatar(request.user)


# Everyone's accounts

@router.get('/users', response=list[UserOut], auth=requires(USERS, 'view'))
@paginate
def list_users(request, q: str = '', is_active: Optional[bool] = None, is_staff: Optional[bool] = None):
    """All users, oldest first. `q` searches the email and the name."""
    users = User.objects.order_by('date_joined', 'id')
    if q:
        users = users.filter(email__icontains=q) | users.filter(name__icontains=q)
    if is_active is not None:
        users = users.filter(is_active=is_active)
    if is_staff is not None:
        users = users.filter(is_staff=is_staff)
    return users


@router.get('/users/{int:user_id}', response=UserOut, auth=requires(USERS, 'view'))
def get_user(request, user_id: int):
    return get_object_or_404(User, pk=user_id)


@router.post('/users', response={201: UserOut}, auth=requires(USERS, 'add'))
def create_user(request, payload: UserIn):
    """
    Create an account for someone (not a sign-up). With `password` they can sign in
    with it; without one they get an email inviting them to choose theirs. Only
    superusers can give staff or superuser status.
    """
    return 201, services.create_user(request.user, request=request, **payload.dict())


@router.patch('/users/{int:user_id}', response=UserOut, auth=requires(USERS, 'change'))
def update_user(request, user_id: int, payload: UserPatch):
    """Change the fields sent. Only superusers can change superusers, or staff and superuser status."""
    return services.update_user(request.user, get_object_or_404(User, pk=user_id), **given(payload))


@router.delete('/users/{int:user_id}', response={204: None}, auth=requires(USERS, 'delete'))
def delete_user(request, user_id: int):
    """
    Delete an account: it is anonymized, as when its user deletes it, and what is only
    theirs goes. Not your own; superusers only by superusers. 422 when it cannot be
    deleted yet (e.g. the last superuser).
    """
    services.delete_user(request.user, get_object_or_404(User, pk=user_id))
    return 204, None
