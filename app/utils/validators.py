from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat
from django.utils.deconstruct import deconstructible
from django.utils.translation import gettext_lazy as _


@deconstructible
class MaxFileSizeValidator:
    """Rejects uploads bigger than `max_bytes` (usable in model fields: it goes into migrations)."""

    def __init__(self, max_bytes):
        self.max_bytes = max_bytes

    def __call__(self, file):
        if file.size > self.max_bytes:
            raise ValidationError(
                _('The file is too big. The maximum size is %(size)s.'),
                code='file_too_big',
                params={'size': filesizeformat(self.max_bytes)},
            )

    def __eq__(self, other):
        return isinstance(other, MaxFileSizeValidator) and self.max_bytes == other.max_bytes
