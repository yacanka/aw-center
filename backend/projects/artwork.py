"""Directory-backed project images. Only normalized, non-animated WebP is served."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.http import Http404, HttpResponse
from django.utils.cache import patch_cache_control
from PIL import Image, ImageOps
from rest_framework.exceptions import ValidationError

from awcenter.file_security import IMAGE_POLICY, validate_request_upload
from orgs.project_catalog import ARTWORK_KEY, MAX_ARTWORK_BYTES, is_project_image


def _directory():
    return Path(settings.PRIVATE_MEDIA_ROOT) / "project-artwork"


def _key(name):
    # Preserve Unicode filenames as labels without exposing them as paths or identifiers.
    return "img-" + sha256(name.casefold().encode()).hexdigest()[:28]


def _files():
    return {
        _key(p.stem): p for p in _directory().glob("*.webp")
        if p.is_file() and not p.is_symlink() and p.suffix == ".webp"
    }


def _bundled():
    source = Path(settings.REPOSITORY_DIR) / "frontend/src/features/compliance/assets/aircraft"
    if source.is_dir():
        return {p.stem for p in source.glob("*.webp") if ARTWORK_KEY.fullmatch(p.stem)}
    # Packaged installations may only have the Vite output.
    manifest = Path(settings.FRONTEND_DIST_DIR) / "project-artwork.txt"
    if not manifest.is_file():
        return set()
    return {key for key in manifest.read_text(encoding="utf-8").splitlines() if ARTWORK_KEY.fullmatch(key)}


def catalog():
    labels = {key: key for key in _bundled()}
    labels.update({key: path.stem for key, path in _files().items()})
    return [{"key": key, "label": label} for key, label in sorted(labels.items(), key=lambda pair: pair[1].casefold())]


def validate_artwork(key):
    if key and key not in _bundled() and key not in _files():
        raise ValidationError("Katalogdan bir görsel seçin.")
    return key


def _normalize(upload):
    output = BytesIO()
    try:
        with Image.open(upload, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
                raise ValidationError("Tek kareli, en fazla 16 megapiksel bir görsel seçin.")
            image.thumbnail((1280, 800), Image.Resampling.LANCZOS)
            clean = ImageOps.exif_transpose(image).convert("RGBA")
            clean.info.clear()
            clean.save(output, format="WEBP", quality=85)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise ValidationError("Geçerli bir PNG, JPEG veya WebP görseli seçin.") from error
    data = output.getvalue()
    if not is_project_image(data):
        raise ValidationError("Görsel boyutu çok büyük. Daha küçük bir dosya seçin.")
    return data


def upload_artwork(request):
    upload = validate_request_upload(request, "file", IMAGE_POLICY)
    label = Path(upload.name).stem
    if not label.isprintable() or label.startswith(".") or label != label.strip(" .") or len(label) > 100:
        raise ValidationError("Geçerli bir görsel dosya adı kullanın.")
    key = _key(label)
    if key in _files() or label.casefold() in _bundled():
        raise ValidationError("Bu adla bir görsel zaten var.")
    storage = FileSystemStorage(location=_directory(), file_permissions_mode=0o600)
    stored = storage.save(label + ".webp", ContentFile(_normalize(upload)))
    stem = Path(stored).stem
    return {"key": _key(stem), "label": stem}


def read_artwork(key):
    if not key.startswith("img-"):
        return None
    path = _files().get(key)
    if path:
        with path.open("rb") as stream:
            data = stream.read(MAX_ARTWORK_BYTES + 1)
        if is_project_image(data):
            return data
    return None


def image_response(key):
    data = read_artwork(key)
    if not data:
        raise Http404
    response = HttpResponse(data, content_type="image/webp")
    patch_cache_control(response, private=True, no_store=True)
    return response
