import warnings

from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

MAX_IMAGE_UPLOAD_SIZE = 5 * 1024 * 1024


def validate_uploaded_image(uploaded_file):
    if uploaded_file.size > MAX_IMAGE_UPLOAD_SIZE:
        raise ValidationError('Image must be 5 MB or smaller.')

    try:
        uploaded_file.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(uploaded_file) as image:
                image.verify()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as exc:
        raise ValidationError('Upload a valid, uncorrupted image file.') from exc
    finally:
        uploaded_file.seek(0)

    return uploaded_file
