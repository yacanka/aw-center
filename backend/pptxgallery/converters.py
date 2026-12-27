"""Headless presentation rendering and image normalization for the local worker."""

import subprocess
from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image


class PresentationConversionError(RuntimeError):
    """A safe rendering or decoding failure without process arguments or file paths."""

    def __init__(self, detail, code="PRESENTATION_CONVERSION_FAILED"):
        super().__init__(detail)
        self.code = code


def render_pptx_to_images(
    source_path: Path,
    work_directory: Path,
    dpi: int = 150,
) -> list[Path]:
    """Render a PPTX to bounded PNG slide files through LibreOffice/Poppler."""

    _run_converter(_soffice_command(source_path, work_directory), "LibreOffice", "convert the presentation to PDF")
    pdf_path = work_directory / f"{source_path.stem}.pdf"
    if not pdf_path.is_file():
        raise PresentationConversionError(
            "LibreOffice did not produce a PDF. Open the presentation and save a new, unprotected PPTX copy."
        )
    output_base = work_directory / "slide"
    _run_converter(
        [settings.PDFTOPPM_BIN, "-png", "-r", str(dpi), str(pdf_path), str(output_base)],
        "Poppler", "render the PDF pages as slide images",
    )
    images = sorted(work_directory.glob("slide-*.png"))
    if not images:
        raise PresentationConversionError(
            "The PDF produced no slide images. Check that the presentation contains at least one visible slide."
        )
    return images


def normalized_slide_payloads(source) -> tuple[bytes, bytes]:
    """Decode and re-encode one slide and its thumbnail as safe PNG data."""

    try:
        return _encode_slide(source)
    except Image.DecompressionBombError as error:
        raise PresentationConversionError(
            "The slide image exceeds the safe pixel limit.", "SLIDE_IMAGE_TOO_LARGE",
        ) from error
    except (FileNotFoundError, PermissionError, ConnectionError, TimeoutError):
        raise
    except (OSError, ValueError, SyntaxError) as error:
        # Pillow reports invalid/truncated image data as OSError without an OS error number.
        if isinstance(error, OSError) and error.errno is not None:
            raise
        raise PresentationConversionError(
            "The slide image is incomplete or uses an unsupported image encoding.", "SLIDE_IMAGE_INVALID",
        ) from error


def _encode_slide(source):
    with Image.open(source) as image:
        image.load()
        normalized = image.convert("RGB")
        full_output = BytesIO()
        normalized.save(full_output, format="PNG", optimize=True)
        thumbnail = normalized.copy()
        thumbnail.thumbnail((512, 512))
        thumb_output = BytesIO()
        thumbnail.save(thumb_output, format="PNG", optimize=True)
    return full_output.getvalue(), thumb_output.getvalue()


def _soffice_command(source_path: Path, work_directory: Path) -> list[str]:
    return [
        settings.SOFFICE_BIN,
        f"-env:UserInstallation={(work_directory / 'office-profile').resolve().as_uri()}",
        "--headless",
        "--nologo",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        str(work_directory),
        str(source_path),
    ]


def _run_converter(command, tool, operation):
    try:
        _run_command(command)
    except FileNotFoundError as error:
        raise PresentationConversionError(
            f"The worker cannot find an installed copy of {tool} to {operation}.",
            "PRESENTATION_CONVERTER_MISSING",
        ) from error
    except PermissionError as error:
        raise PresentationConversionError(
            f"The worker lacks permission to run {tool} to {operation}.",
            "PRESENTATION_CONVERTER_DENIED",
        ) from error
    except subprocess.TimeoutExpired as error:
        raise PresentationConversionError(
            f"{tool} exceeded the time limit while trying to {operation}.",
            "PRESENTATION_CONVERSION_TIMEOUT",
        ) from error
    except subprocess.CalledProcessError as error:
        raise PresentationConversionError(
            f"{tool} could not {operation}.",
        ) from error


def _run_command(command: list[str]) -> None:
    subprocess.run(
        command,
        check=True,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=settings.PPTX_CONVERSION_TIMEOUT_SECONDS,
    )
