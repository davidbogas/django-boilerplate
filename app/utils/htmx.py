"""
Helpers for the app's HTMX page pattern (see "Pages and navigation" in CLAUDE.md).

Pages render inside the app shell (templates/app/base.html). Each page template
wraps its content in an `app_content` partial with <c-frame>: page navigations
(<c-link>, <c-redirect>) load only that partial into #app-content, and the frame
sends the header, the footer and the toasts along, out of band.
"""
import json

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string

TOAST_LEVELS = {'debug', 'info', 'success', 'warning', 'error'}


def htmx_target_id(request):
    """
    The id of the element an htmx request swaps into. htmx 4 sends HX-Target as
    `tag#id` (e.g. `div#app-content`); an element without an id gives None.
    Requests that did not go through HtmxMiddleware count as not htmx.
    """
    htmx = getattr(request, 'htmx', None)
    target = htmx.target if htmx else None
    if not target:
        return None
    tag, sep, element_id = target.partition('#')
    if not sep:
        return target  # htmx 2 sends the id alone (until the move to htmx 4)
    return element_id or None


def is_page_swap(request):
    """
    An htmx page navigation, which swaps only the page's content into
    #app-content. Any other htmx request (an in-place update, restoring the
    history) gets the whole page.
    """
    return htmx_target_id(request) == 'app-content'


def render_page(request, template_name, context=None, status=None):
    """
    Render a full page, or only its `app_content` partial for HTMX page
    navigations (into #app-content). With ?live=1, only the page's `live`
    partial: the region that refreshes itself when the server pushes a change.
    """
    if request.GET.get('live'):
        template_name = f'{template_name}#live'
    elif is_page_swap(request):
        template_name = f'{template_name}#app_content'
    return render(request, template_name, context, status=status)


def htmx_redirect(request, url, direction='left'):
    """
    Navigate to `url` with the page transition: a <c-redirect> element that loads
    it into #app-content. It is swapped into the hidden #hx-dummy whatever the
    target of the request was.
    """
    html = render_to_string('redirect.html', {'url': url, 'direction': direction}, request=request)
    response = HttpResponse(html)
    response['HX-Retarget'] = '#hx-dummy'
    response['HX-Reswap'] = 'innerHTML'
    return response


def navigate(request, url, message=None, direction='left', level='success'):
    """
    After a successful POST: go to `url`, with a toast if `message` is given.
    HTMX requests slide to it; others get a redirect, and the message is shown
    on the next page (Django messages).
    """
    if not request.htmx:
        if message:
            messages.add_message(request, getattr(messages, level.upper()), message)
        return redirect(url)
    response = htmx_redirect(request, url, direction)
    if message:
        add_toast(response, message, level)
    return response


def refuse(message):
    """Reject an in-place action without changing the page: 204 with an error toast."""
    return add_toast(HttpResponse(status=204), message, level='error')


def add_trigger(response, event, detail=None):
    """
    Add a client-side event to the response's HX-Trigger header, keeping the
    others (the header may hold JSON or plain comma-separated event names).
    """
    header = response.headers.get('HX-Trigger')
    try:
        triggers = json.loads(header) if header else {}
    except ValueError:
        triggers = None
    if not isinstance(triggers, dict):
        triggers = {name.strip(): None for name in header.split(',') if name.strip()}
    triggers[event] = detail
    response.headers['HX-Trigger'] = json.dumps(triggers)
    return response


def add_toast(response, message, level='success'):
    """
    Ask the client to show a toast (the `toast` listener in scripts.js). Levels
    are those of Django messages: debug, info, success, warning and error.
    """
    if level not in TOAST_LEVELS:
        raise ValueError(f'Unknown toast level: {level!r}')
    return add_trigger(response, 'toast', {'level': level, 'message': str(message)})
