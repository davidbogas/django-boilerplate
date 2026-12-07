import tempfile
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.db.models.fields.files import FieldFile
from django.http import Http404
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image, ImageCms

from users.models import User

from .images import optimize_image
from .storage import PrivateMediaStorage, private_storage, serve_private_file
from .validators import MaxFileSizeValidator


def image_file(size=(3000, 2000), image_format='JPEG', mode='RGB', color='red', name='photo.jpg', **save_options):
    output = BytesIO()
    Image.new(mode, size, color).save(output, image_format, **save_options)
    return ContentFile(output.getvalue(), name=name)


def open_image(file):
    file.seek(0)
    image = Image.open(BytesIO(file.read()))
    image.load()
    return image


class OptimizeImageTests(SimpleTestCase):
    def test_fits_inside_the_box_as_webp(self):
        result = optimize_image(image_file(), 1000)
        self.assertEqual(result.name, 'photo.webp')
        image = open_image(result)
        self.assertEqual((image.format, image.size), ('WEBP', (1000, 667)))

    def test_small_images_are_never_enlarged(self):
        self.assertEqual(open_image(optimize_image(image_file((300, 200)), 1000)).size, (300, 200))
        self.assertEqual(open_image(optimize_image(image_file((300, 200)), 512, crop=True)).size, (200, 200))

    def test_crop_fills_the_box(self):
        self.assertEqual(open_image(optimize_image(image_file(), 512, crop=True)).size, (512, 512))
        self.assertEqual(open_image(optimize_image(image_file(), (800, 400), crop=True)).size, (800, 400))

    def test_rotation_is_applied_and_metadata_dropped(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # Orientation: rotate 90° clockwise
        exif[0x010F] = 'Camera maker'
        result = open_image(optimize_image(image_file((400, 200), exif=exif.tobytes()), 1000, image_format='JPEG'))
        self.assertEqual(result.size, (200, 400))
        self.assertEqual(dict(result.getexif()), {})

    def test_colour_profile_is_kept(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
        result = open_image(optimize_image(image_file(icc_profile=profile), 500))
        self.assertEqual(result.info.get('icc_profile'), profile)

    def test_formats(self):
        for image_format, extension in [('JPEG', 'jpg'), ('PNG', 'png'), ('AVIF', 'avif')]:
            with self.subTest(image_format):
                result = optimize_image(image_file(), 100, image_format=image_format)
                self.assertTrue(result.name.endswith(f'.{extension}'))
                self.assertEqual(open_image(result).format, image_format)
        with self.assertRaises(ValueError):
            optimize_image(image_file(), 100, image_format='GIF')

    def test_transparency_becomes_white_in_jpeg_and_stays_in_webp(self):
        transparent = image_file((50, 50), 'PNG', 'RGBA', (0, 0, 0, 0), name='logo.png')
        self.assertEqual(open_image(optimize_image(transparent, 100, image_format='JPEG')).getpixel((25, 25)), (255, 255, 255))
        self.assertEqual(open_image(optimize_image(transparent, 100)).mode, 'RGBA')


class MaxFileSizeValidatorTests(SimpleTestCase):
    def test_rejects_big_files(self):
        validator = MaxFileSizeValidator(1024)
        validator(ContentFile(b'x' * 1024))
        with self.assertRaises(ValidationError) as error:
            validator(ContentFile(b'x' * 1025))
        self.assertIn('1.0\xa0KB', error.exception.messages[0])

    def test_can_go_into_migrations(self):
        path, args, kwargs = MaxFileSizeValidator(10).deconstruct()
        self.assertEqual((path, args), ('utils.validators.MaxFileSizeValidator', (10,)))
        self.assertEqual(MaxFileSizeValidator(10), MaxFileSizeValidator(10))


class AvatarFileTests(TestCase):
    """OptimizedImageField and delete_files_on_change(), on User.avatar."""

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.user = User.objects.create_user('someone@example.com', 'x')

    def upload(self, **kwargs):
        self.user.avatar = SimpleUploadedFile('me.jpg', image_file(**kwargs).read(), 'image/jpeg')
        with self.captureOnCommitCallbacks(execute=True):
            self.user.save()
        return self.user.avatar.name

    def test_new_uploads_are_optimized(self):
        name = self.upload()
        self.assertRegex(name, r'^avatars/me(_\w+)?\.webp$')
        self.assertEqual(open_image(self.user.avatar).size, (512, 512))

    def test_stored_files_are_not_processed_again(self):
        name = self.upload()
        self.user.first_name = 'Ana'
        self.user.save()
        self.assertEqual(self.user.avatar.name, name)

    def test_replaced_and_removed_files_are_deleted(self):
        storage = self.user.avatar.storage
        first = self.upload()
        second = self.upload(color='blue')
        self.assertFalse(storage.exists(first))
        self.assertTrue(storage.exists(second))

        self.user.avatar = None
        with self.captureOnCommitCallbacks(execute=True):
            self.user.save()
        self.assertFalse(storage.exists(second))

    def test_deleting_the_user_deletes_the_file(self):
        name = self.upload()
        with self.captureOnCommitCallbacks(execute=True):
            self.user.delete()
        self.assertFalse(self.user.avatar.storage.exists(name))


class PrivateStorageTests(SimpleTestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(PRIVATE_MEDIA_ROOT=root.name))
        self.field = models.FileField(storage=private_storage)

    def test_files_have_no_public_url(self):
        storage = PrivateMediaStorage()
        name = storage.save('docs/a.txt', ContentFile(b'secret'))
        self.assertTrue(storage.path(name).startswith(storage.location))
        with self.assertRaises(ValueError):
            storage.url(name)

    def test_serve_private_file(self):
        name = self.field.storage.save('docs/a.txt', ContentFile(b'secret'))
        response = serve_private_file(FieldFile(None, self.field, name))
        self.assertEqual(b''.join(response.streaming_content), b'secret')
        self.assertEqual(response['Cache-Control'], 'private, max-age=3600')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('a.txt', response['Content-Disposition'])

    def test_missing_files_are_not_found(self):
        with self.assertRaises(Http404):
            serve_private_file(FieldFile(None, self.field, 'docs/missing.txt'))
        with self.assertRaises(Http404):
            serve_private_file(FieldFile(None, self.field, ''))
