"""
Every API error has the same shape:

    {"detail": "A sentence for people", "code": "machine_readable", "errors": {"field": ["...", ...]}}

`errors` only for invalid input (422), by field ("__all__" for the whole input).
Views and services raise ordinary exceptions; install_handlers() turns them into that:

- django.core.exceptions.ValidationError (from services) and invalid input: 422 `invalid`
- django.core.exceptions.PermissionDenied: 403 `permission_denied`
- django.http.Http404 (get_object_or_404): 404 `not_found`
- ApiError(status, code, detail): anything else
"""
import logging

from django.conf import settings
from django.core import signals
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.utils.log import log_response
from django.utils.translation import gettext as _
from ninja.errors import AuthenticationError, HttpError, Throttled
from ninja.errors import ValidationError as NinjaValidationError

logger = logging.getLogger(__name__)

NON_FIELD = '__all__'


class ApiError(Exception):
    def __init__(self, status, code, detail):
        self.status, self.code, self.detail = status, code, detail
        super().__init__(detail)


def error_response(status, code, detail, errors=None):
    data = {'detail': str(detail), 'code': code}
    if errors is not None:
        data['errors'] = errors
    response = JsonResponse(data, status=status)
    if status == 503:
        # API off or maintenance: a state, not a failure. Django logs every 5xx as an
        # error, which emails ADMINS (LOGGING's mail_admins) on every request
        response._has_been_logged = True
    return response


def validation_errors(exc):
    """A Django ValidationError as {field: [messages]}."""
    if hasattr(exc, 'error_dict'):
        return {field: [str(message) for message in messages] for field, messages in exc.message_dict.items()}
    return {NON_FIELD: [str(message) for message in exc.messages]}


def input_errors(exc):
    """
    Ninja's (pydantic's) errors as {field: [messages]}. Their `loc` is the source,
    the parameter and the path within it: ('body', 'payload', 'name') or ('query', 'limit').
    """
    errors = {}
    for error in exc.errors:
        loc = [str(part) for part in error.get('loc', ())]
        if loc[:1] == ['body'] and len(loc) > 2:
            loc = loc[2:]
        else:
            loc = loc[1:] or loc
        errors.setdefault('.'.join(loc) or NON_FIELD, []).append(error.get('msg', ''))
    return errors


def install_handlers(api):
    def handle(exception_class):
        def decorator(func):
            api.add_exception_handler(exception_class, lambda request, exc: func(request, exc))
            return func
        return decorator

    @handle(ApiError)
    def api_error(request, exc):
        return error_response(exc.status, exc.code, exc.detail)

    @handle(AuthenticationError)
    def not_authenticated(request, exc):
        response = error_response(401, 'not_authenticated', _('Send a valid API token (Authorization: Bearer …) or sign in.'))
        response['WWW-Authenticate'] = 'Bearer'
        return response

    @handle(Throttled)
    def throttled(request, exc):
        return error_response(429, 'throttled', _('Too many requests. Try again in a moment.'))

    @handle(HttpError)
    def http_error(request, exc):  # Ninja's own, e.g. the session's CSRF check
        codes = {400: 'bad_request', 403: 'permission_denied', 404: 'not_found', 405: 'method_not_allowed'}
        return error_response(exc.status_code, codes.get(exc.status_code, 'error'), exc.message)

    @handle(NinjaValidationError)
    def invalid_input(request, exc):
        return error_response(422, 'invalid', _('The data sent is not valid.'), input_errors(exc))

    @handle(ValidationError)
    def invalid(request, exc):
        return error_response(422, 'invalid', _('The data sent is not valid.'), validation_errors(exc))

    @handle(PermissionDenied)
    def permission_denied(request, exc):
        return error_response(403, 'permission_denied', str(exc) or _('You are not allowed to do this.'))

    @handle(Http404)
    def not_found(request, exc):
        return error_response(404, 'not_found', _('Not found.'))

    @handle(Exception)
    def server_error(request, exc):
        if settings.DEBUG:
            raise exc  # Django's debug page
        # What Django does with an exception in a view: the signal (the test client re-raises
        # it) and the log, which emails ADMINS (LOGGING's mail_admins)
        signals.got_request_exception.send(sender=None, request=request)
        response = error_response(500, 'server_error', _('Something went wrong on our side.'))
        log_response('%s: %s', 'Internal Server Error', request.path, response=response, request=request, exception=exc)
        return response
