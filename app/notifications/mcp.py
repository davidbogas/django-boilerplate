"""
The notifications on the MCP server (mcp_server/registry.py; "MCP" in CLAUDE.md): a
tool to read them, one to mark them read (an example of writing, declared as such) and
a prompt that asks for a summary.
"""
from datetime import datetime
from typing import Annotated, Optional
from urllib.parse import urljoin

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from pydantic import BaseModel, Field

from mcp_server.registry import prompt, tool

from .services import mark_read, unread_count


class NotificationOut(BaseModel):
    id: int
    title: str
    body: str
    url: Optional[str] = Field(description='The page it is about, or null')
    created_at: datetime
    read: bool


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    count: int = Field(description='How many there are in all (with these filters)')
    unread: int = Field(description='How many are not read yet, in all')


class MarkedOut(BaseModel):
    marked: int = Field(description='How many were unread and are now read')
    unread: int = Field(description='How many are still not read')


@tool(title=_('List notifications'))
def list_notifications(
    user,
    unread_only: Annotated[bool, Field(description='Only those not read yet')] = False,
    limit: Annotated[int, Field(ge=1, le=50)] = 20,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> NotificationPage:
    """The user's notifications, newest first. Reading them here does not mark them read."""
    notifications = user.notifications.all()
    if unread_only:
        notifications = notifications.unread()
    items = [
        NotificationOut(
            id=n.pk, title=n.title, body=n.body, url=urljoin(settings.SITE_URL, n.url) if n.url else None,
            created_at=n.created_at, read=n.is_read,
        )
        for n in notifications[offset:offset + limit]
    ]
    return NotificationPage(items=items, count=notifications.count(), unread=unread_count(user))


@tool(access='write', destructive=False, title=_('Mark notifications read'))
def mark_notifications_read(
    user,
    ids: Annotated[Optional[list[int]], Field(description='Those to mark; leave it out to mark all of them')] = None,
) -> MarkedOut:
    """Mark the user's notifications read, as opening them in the app does."""
    marked = mark_read(user, None if ids is None else user.notifications.filter(pk__in=ids))
    return MarkedOut(marked=marked, unread=unread_count(user))


@prompt(title=_('Summarize my notifications'))
def summarize_notifications(user) -> str:
    """Ask the assistant for a short summary of the unread notifications."""
    return (
        'Use the list_notifications tool with unread_only=true to get my unread notifications, '
        'then summarize them in a few bullet points, most important first. '
        'Do not mark them read.'
    )
