"""
Uploaded images, made small: resized, compressed and without metadata.

Use OptimizedImageField in models; optimize_image() does the work and can be
called on its own.
"""
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import models
from PIL import Image, ImageOps

# Phone photos can be big: they are accepted and shrunk on save. nginx's
# client_max_body_size (compose/nginx/conf.d/default.conf) is a bit above this.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

EXTENSIONS = {'WEBP': 'webp', 'AVIF': 'avif', 'JPEG': 'jpg', 'PNG': 'png'}


def optimize_image(file, max_size, image_format='WEBP', quality=80, crop=False):
    """
    The image in `file` as a new file in `image_format` (WEBP, AVIF, JPEG or PNG).

    - `max_size`: a number (a square) or (width, height).
    - `crop=False` fits the image inside that box, keeping its shape;
      `crop=True` fills the box and cuts off what sticks out (centred), e.g.
      square avatars.
    - Small images are never enlarged.
    - Applies the camera's rotation (EXIF) and drops the rest of the metadata
      (GPS, camera…); keeps the colour profile.
    - `quality` (1-100) for the lossy formats; PNG is lossless.
    """
    image_format = image_format.upper()
    if image_format not in EXTENSIONS:
        raise ValueError(f'Unsupported image format: {image_format}')
    box = (max_size, max_size) if isinstance(max_size, int) else tuple(max_size)

    file.seek(0)
    with Image.open(file) as original:
        # JPEG: decode at a reduced scale (never below the box), so big photos need little memory
        original.draft(None, (max(box), max(box)))
        icc_profile = original.info.get('icc_profile')
        image = ImageOps.exif_transpose(original)
        image = _crop(image, box) if crop else _fit(image, box)
        image = _convert(image, image_format)
        options = {'quality': quality}
        if image_format == 'WEBP':
            options['method'] = 4
        elif image_format == 'JPEG':
            options.update(optimize=True, progressive=True)
        elif image_format == 'PNG':
            options = {'optimize': True}
        if icc_profile:
            options['icc_profile'] = icc_profile
        output = BytesIO()
        image.save(output, image_format, **options)
    return ContentFile(output.getvalue(), name=f'{Path(file.name).stem}.{EXTENSIONS[image_format]}')


def _fit(image, box):
    image.thumbnail(box, Image.Resampling.LANCZOS)  # Only ever shrinks (exif_transpose gave a copy)
    return image


def _crop(image, box):
    # The largest centred region with the box's shape, scaled down to the box if bigger
    width, height = image.size
    ratio = box[0] / box[1]
    if width / height > ratio:
        region = (round(height * ratio), height)
    else:
        region = (width, round(width / ratio))
    size = (min(box[0], region[0]), min(box[1], region[1]))
    return ImageOps.fit(image, size, Image.Resampling.LANCZOS)


def _convert(image, image_format):
    has_alpha = image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info
    if image_format == 'JPEG':
        if has_alpha:  # No transparency in JPEG: on white
            rgba = image.convert('RGBA')
            background = Image.new('RGB', rgba.size, 'white')
            background.paste(rgba, mask=rgba.getchannel('A'))
            return background
        return image.convert('RGB')
    if image.mode not in ('RGB', 'RGBA'):
        return image.convert('RGBA' if has_alpha else 'RGB')
    return image


class OptimizedImageField(models.ImageField):
    """
    An ImageField that optimizes each new upload with optimize_image() before
    storing it. Files already stored are left as they are.

        avatar = OptimizedImageField(upload_to='avatars/', max_size=512, crop=True, blank=True)
    """

    def __init__(self, *args, max_size=2000, image_format='WEBP', quality=80, crop=False, **kwargs):
        self.max_size = max_size
        self.image_format = image_format
        self.quality = quality
        self.crop = crop
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs.update(max_size=self.max_size, image_format=self.image_format, quality=self.quality, crop=self.crop)
        return name, path, args, kwargs

    def pre_save(self, model_instance, add):
        file = getattr(model_instance, self.attname)
        if file and not file._committed:
            setattr(model_instance, self.attname, optimize_image(
                file, self.max_size, self.image_format, self.quality, self.crop,
            ))
        return super().pre_save(model_instance, add)
