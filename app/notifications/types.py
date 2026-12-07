"""
The notification types the app sends (see registry.py). To add one:

    def _comment(recipient, actor, comment, **context):
        return Content(
            title=_('%(name)s replied to you') % {'name': actor.display_name},
            body=comment.text[:200],
            url=reverse('posts:detail', args=[comment.post_id]),
        )

    COMMENT = register(NotificationType(
        key='comment', label=gettext_lazy('Replies'),
        description=gettext_lazy('Someone replies to one of your posts.'),
        render=_comment, email=True,
    ))

and send it with notify(COMMENT.key, [post.author], actor=request.user, comment=comment).
render() runs with the recipient's language active: use gettext, not gettext_lazy.
"""
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy

from .registry import Content, NotificationType, register


def _test(recipient, **context):
    return Content(
        title=_('Test notification'),
        body=_('If you can read this, notifications work on this device.'),
        url=reverse('notifications:list'),
    )


# Superusers send it to themselves from the notification settings, to check push
TEST = register(NotificationType(
    key='test',
    label=gettext_lazy('Test notification'),
    description=gettext_lazy('Sent when you ask for one in your notification settings.'),
    render=_test,
    configurable=False,
))
