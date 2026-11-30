from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.text import get_valid_filename
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:  # pragma: no cover - reported clearly when HEIC is uploaded
    register_heif_opener = None
else:
    register_heif_opener(thumbnails=False)


MAX_IMAGE_SOURCE_BYTES = 15 * 1024 * 1024
MAX_STANDARD_IMAGE_SOURCE_BYTES = MAX_IMAGE_SOURCE_BYTES
MAX_IMAGE_SOURCE_PIXELS = 50_000_000
MAX_IMAGE_SOURCE_DIMENSION = 12000
MAX_IMAGE_BATCH_BYTES = 22 * 1024 * 1024
MAX_GALLERY_IMAGES = 10
MAX_IMAGE_OUTPUT_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 2400
SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}
HEIF_EXTENSIONS = {".heic", ".heif", ".hif"}
MIME_IMAGE_FORMATS = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
    "image/heic": "HEIF",
    "image/heif": "HEIF",
}
logger = logging.getLogger(__name__)


def image_upload_config():
    return {
        'sourceBytes': MAX_IMAGE_SOURCE_BYTES, 'outputBytes': MAX_IMAGE_OUTPUT_BYTES,
        'batchBytes': MAX_IMAGE_BATCH_BYTES, 'maxPixels': MAX_IMAGE_SOURCE_PIXELS,
        'maxDimension': MAX_IMAGE_SOURCE_DIMENSION, 'maxGallery': MAX_GALLERY_IMAGES,
        'heif': register_heif_opener is not None,
    }


def _safe_output_name(original_name: str) -> str:
    stem = get_valid_filename(Path(original_name or "photo").stem).strip("._-") or "photo"
    return f"{stem[:80]}.webp"


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def _encode_webp(image: Image.Image) -> bytes:
    working = image

    for _resize_attempt in range(4):
        for quality in (86, 80, 74, 68, 60):
            output = BytesIO()
            working.save(
                output,
                format="WEBP",
                quality=quality,
                method=6,
            )
            if output.tell() <= MAX_IMAGE_OUTPUT_BYTES:
                return output.getvalue()
        next_size = (
            max(1, round(working.width * 0.82)),
            max(1, round(working.height * 0.82)),
        )
        working = working.resize(next_size, Image.Resampling.LANCZOS)

    raise ValidationError(
        _("Не удалось уменьшить фотографию до 2 МБ. Выберите изображение меньшего разрешения.")
    )


def _normalize_uploaded_image(uploaded_file, *, preserve_alpha=False) -> ContentFile:
    """Decode, orient, validate and normalize an uploaded photo to WebP."""
    if not uploaded_file:
        return uploaded_file

    original_name = getattr(uploaded_file, "name", "") or "photo"
    source_size = int(getattr(uploaded_file, "size", 0) or 0)
    suffix = Path(original_name).suffix.lower()
    is_heif = suffix in HEIF_EXTENSIONS or (getattr(uploaded_file, "content_type", "") or "").lower() in {
        "image/heic",
        "image/heif",
    }
    if source_size <= 0:
        raise ValidationError(_("Файл «%(name)s» пустой.") % {"name": original_name})
    source_limit = MAX_IMAGE_SOURCE_BYTES if is_heif else MAX_STANDARD_IMAGE_SOURCE_BYTES
    if source_size > source_limit:
        raise ValidationError(
            _("Файл «%(name)s» слишком большой. Максимальный размер фотографии — 15 МБ.")
            % {"name": original_name}
        )
    if is_heif and register_heif_opener is None:
        raise ValidationError(
            _("HEIC/HEIF временно недоступен на сервере. Сообщите об этом администратору.")
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as probe:
            if probe.width * probe.height > MAX_IMAGE_SOURCE_PIXELS or max(probe.size) > MAX_IMAGE_SOURCE_DIMENSION:
                raise ValidationError(_("Фотография «%(name)s»: максимум 50 Мп и 12000 пикселей по стороне.") % {"name": original_name})
            detected_format = (probe.format or "").upper()
            probe.verify()
        if detected_format not in SUPPORTED_IMAGE_FORMATS:
            raise ValidationError(
                _("Формат файла «%(name)s» не поддерживается. Используйте JPG, PNG, WEBP, HEIC или HEIF.")
                % {"name": original_name}
            )
        declared_mime = (getattr(uploaded_file, "content_type", "") or "").lower()
        declared_format = MIME_IMAGE_FORMATS.get(declared_mime)
        if declared_format and declared_format != detected_format:
            raise ValidationError(
                _("Файл «%(name)s» объявлен как %(mime)s, но внутри имеет формат %(format)s.")
                % {"name": original_name, "mime": declared_mime, "format": detected_format}
            )

        uploaded_file.seek(0)
        with Image.open(uploaded_file) as decoded:
            # thumbnail uses decoder reduction for JPEG before allocating the
            # full raster. Orient/convert only the reduced image.
            decoded.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
            logger.info(
                "Image decoded: name=%s mime=%s format=%s width=%s height=%s mode=%s exif_orientation=%s",
                original_name,
                declared_mime,
                detected_format,
                decoded.width,
                decoded.height,
                decoded.mode,
                decoded.getexif().get(274, 1),
            )
            ImageOps.exif_transpose(decoded, in_place=True)
            transparent = decoded.mode in {"RGBA", "LA"} or "transparency" in decoded.info
            normalized = decoded.convert("RGBA") if preserve_alpha and transparent else _flatten_to_rgb(decoded)
            if normalized.width < 1 or normalized.height < 1:
                raise ValidationError(_("Фотография «%(name)s» имеет некорректный размер.") % {"name": original_name})
            try:
                normalized.info.clear()
                output_bytes = _encode_webp(normalized)
            finally:
                if normalized is not decoded:
                    normalized.close()
    except ValidationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError(
            _("Фотография «%(name)s» имеет слишком большое разрешение.") % {"name": original_name}
        )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ValidationError(
            _("Не удалось прочитать «%(name)s»: файл повреждён или это не поддерживаемое изображение.")
            % {"name": original_name}
        )
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError):
            pass

    normalized_file = ContentFile(output_bytes, name=_safe_output_name(original_name))
    normalized_file.content_type = "image/webp"
    return normalized_file


def normalize_uploaded_image(uploaded_file, *, preserve_alpha=False) -> ContentFile:
    """Normalize one upload and log enough metadata to diagnose every failure."""
    if not uploaded_file:
        return uploaded_file
    metadata = {
        "name": getattr(uploaded_file, "name", "") or "photo",
        "size": int(getattr(uploaded_file, "size", 0) or 0),
        "mime": getattr(uploaded_file, "content_type", "") or "",
    }
    try:
        normalized = _normalize_uploaded_image(uploaded_file, preserve_alpha=preserve_alpha)
    except ValidationError as exc:
        logger.warning("Image upload rejected: %s; reason=%s", metadata, "; ".join(exc.messages))
        raise
    except Exception:
        logger.exception("Image upload processing failed: %s", metadata)
        raise
    logger.info(
        "Image upload normalized: %s; output_name=%s; output_size=%s",
        metadata,
        normalized.name,
        normalized.size,
    )
    return normalized
