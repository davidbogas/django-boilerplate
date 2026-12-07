import json

TOAST_LEVELS = {'debug', 'info', 'success', 'warning', 'error'}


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
