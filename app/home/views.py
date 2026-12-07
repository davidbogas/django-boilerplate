from django.db import DatabaseError, connection
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache


def home(request):
    return render(request, 'home/home.html')


@never_cache
def healthz(request):
    """
    The app is up and can reach its database. Polled by the maintenance page
    (compose/nginx/errors/maintenance.html) to reload once the app is back.
    """
    try:
        connection.ensure_connection()
    except DatabaseError:
        return HttpResponse('unavailable', status=503, content_type='text/plain')
    return HttpResponse('ok', content_type='text/plain')
