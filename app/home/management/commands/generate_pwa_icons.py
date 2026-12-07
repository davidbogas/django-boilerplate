"""
The app's icons (PWA manifest, home screens, emails), made from one square PNG:

    python manage.py generate_pwa_icons logo.png

For each size in settings.PWA['icon_sizes'] it writes, to static/images/icons/:
- icon-<size>x<size>.png: the image as it is (purpose "any").
- icon-maskable-<size>x<size>.png: smaller, on its background colour, so that
  Android can crop it to its own shape (circle, squircle...) without cutting it.
- icon-monochrome-<size>x<size>.png: what stands out from the background, in
  white on transparent, for Android to tint (themed icons).
And apple-touch-icon.png (180 px, on its background: iOS rounds the corners).

The background colour is the most common one in the image, unless --background
gives it. The 512 px icon can be the source for later runs.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageChops, ImageColor, UnidentifiedImageError

# Android keeps the central circle of a maskable icon, 80% of its width
# (https://web.dev/articles/maskable-icon): the image is scaled to fit it.
MASKABLE_SCALE = 0.8
# Difference from the background (0-255, per channel) that counts as fully opaque
# in the monochrome icon; smaller ones fade out, which keeps edges smooth.
MONOCHROME_THRESHOLD = 96
APPLE_TOUCH_SIZE = 180


class Command(BaseCommand):
    help = 'Generates the app icons (static/images/icons/) from a square PNG.'

    def add_arguments(self, parser):
        parser.add_argument('source', help='Square PNG, at least as big as the largest icon (512 px).')
        parser.add_argument('--background', help='Background colour, e.g. "#1e293b" (default: the most common one).')
        parser.add_argument('--output', default=settings.BASE_DIR / 'static' / 'images' / 'icons', type=Path,
                            help='Folder for the icons (default: static/images/icons/).')

    def handle(self, *args, source, background, output, **options):
        try:
            with Image.open(source) as file:
                image = file.convert('RGBA')
        except (OSError, UnidentifiedImageError) as error:
            raise CommandError(f'Cannot read {source}: {error}') from error
        if image.width != image.height:
            raise CommandError(f'The image must be square, not {image.width}x{image.height}.')
        sizes = settings.PWA['icon_sizes']
        if image.width < max(sizes):
            self.stderr.write(self.style.WARNING(f'The image ({image.width} px) is enlarged for the {max(sizes)} px icons.'))
        try:
            color = ImageColor.getrgb(background) if background else most_common_color(image)
        except ValueError as error:
            raise CommandError(error) from error

        maskable = on_background(image, color[:3], MASKABLE_SCALE)
        icons = {
            'icon': image,
            'icon-maskable': maskable,
            'icon-monochrome': monochrome(maskable, color[:3]),
        }
        output.mkdir(parents=True, exist_ok=True)
        written = []
        for name, icon in icons.items():
            for size in sizes:
                written.append(save(icon, output / f'{name}-{size}x{size}.png', size))
        written.append(save(on_background(image, color[:3]).convert('RGB'), output / 'apple-touch-icon.png', APPLE_TOUCH_SIZE))
        for path in written:
            self.stdout.write(f'Wrote {path}')


def most_common_color(image):
    opaque = [(count, color) for count, color in image.getcolors(image.width * image.height) if color[3] == 255]
    if not opaque:
        raise CommandError('The image has no opaque pixels: give the colour with --background.')
    return max(opaque)[1]


def on_background(image, color, scale=1.0):
    """The image, scaled and centred, on an opaque square of the colour."""
    canvas = Image.new('RGBA', image.size, (*color, 255))
    size = round(image.width * scale)
    offset = (image.width - size) // 2
    canvas.alpha_composite(image.resize((size, size), Image.Resampling.LANCZOS), (offset, offset))
    return canvas


def monochrome(image, color):
    """White where the (opaque) image differs from the background colour."""
    difference = ImageChops.difference(image.convert('RGB'), Image.new('RGB', image.size, color))
    red, green, blue = difference.split()
    alpha = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    alpha = alpha.point(lambda value: min(255, value * 255 // MONOCHROME_THRESHOLD))
    white = Image.new('RGBA', image.size, (255, 255, 255, 0))
    white.putalpha(alpha)
    return white


def save(image, path, size):
    image.resize((size, size), Image.Resampling.LANCZOS).save(path, optimize=True)
    return path
