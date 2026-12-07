import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, Http404


class PrivateMediaStorage(FileSystemStorage):
    """
    Files in PRIVATE_MEDIA_ROOT, outside the public media folder: they have no
    public URL and are served by views that check permissions first
    (serve_private_file). The location is read from settings on every access,
    so tests can override it.
    """

    def __init__(self):
        super().__init__(base_url=None)

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise ValueError('Private files have no public URL: serve them with a view that checks permissions.')


def private_storage():
    """For FileField(storage=private_storage): a callable keeps the storage out of migrations."""
    return PrivateMediaStorage()


def serve_private_file(field_file, filename=None):
    """
    Response with a stored file, for a view that has already checked that the
    user may see it. 404 if there is no file.
    """
    if not field_file:
        raise Http404
    try:
        file = field_file.open('rb')
    except FileNotFoundError:
        raise Http404
    response = FileResponse(file, filename=filename or os.path.basename(field_file.name))
    response['Cache-Control'] = 'private, max-age=3600'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
