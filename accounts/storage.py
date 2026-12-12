import os
import time

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import UploadedFile
from django.utils.deconstruct import deconstructible


if settings.CLOUDINARY_URL:
    import cloudinary
    import cloudinary.uploader
    import requests
    from cloudinary_storage.storage import MediaCloudinaryStorage

    @deconstructible
    class PrivateIdentityDocumentStorage(MediaCloudinaryStorage):
        def _upload(self, name, content):
            options = {
                'use_filename': True,
                'resource_type': 'image',
                'tags': self.TAG,
                'type': 'private',
            }
            folder = os.path.dirname(name)
            if folder:
                options['folder'] = folder
            return cloudinary.uploader.upload(content, **options)

        def _save(self, name, content):
            name = self._normalise_name(name)
            name = self._prepend_prefix(name)
            content = UploadedFile(content, name)
            response = self._upload(name, content)
            return f"{response['public_id']}.{response['format']}"

        def _open(self, name, mode='rb'):
            public_id, extension = os.path.splitext(name)
            if not extension:
                raise ValueError('Private identity document is missing its image format.')
            download_url = cloudinary.utils.private_download_url(
                public_id,
                extension.lstrip('.'),
                type='private',
                resource_type='image',
                expires_at=int(time.time()) + 60,
            )
            response = requests.get(download_url, timeout=30)
            response.raise_for_status()
            file = ContentFile(response.content)
            file.name = name
            file.mode = mode
            return file

        def delete(self, name):
            public_id, _ = os.path.splitext(name)
            response = cloudinary.uploader.destroy(
                public_id,
                invalidate=True,
                resource_type='image',
                type='private',
            )
            return response.get('result') == 'ok'

        def url(self, name):
            raise ValueError('Identity documents must be accessed through the authorized document endpoint.')
else:
    @deconstructible
    class PrivateIdentityDocumentStorage(FileSystemStorage):
        def __init__(self):
            super().__init__(
                location=settings.PRIVATE_MEDIA_ROOT,
                base_url='/private-media/',
            )

        def url(self, name):
            raise ValueError('Identity documents must be accessed through the authorized document endpoint.')
