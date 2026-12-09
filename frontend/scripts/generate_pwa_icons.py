import json
from math import hypot
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1] / "public" / "app" / "icons"
SOURCE = ROOT / "pwa-source.png"
RESAMPLING = Image.Resampling.LANCZOS
FAVICON_SIZES = (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256)


def centered_icon(icon: Image.Image, size: int, background=(0, 0, 0, 0)) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), background)
    canvas.alpha_composite(icon, ((size - icon.width) // 2, (size - icon.height) // 2))
    return canvas


def write_favicon(mark: Image.Image) -> None:
    frames = [
        centered_icon(ImageOps.contain(mark, (round(size * 0.91),) * 2, RESAMPLING), size)
        for size in FAVICON_SIZES
    ]
    frames[-1].save(
        ROOT / "favicon.ico",
        sizes=[frame.size for frame in frames],
        append_images=frames[:-1],
    )


def main() -> None:
    with Image.open(SOURCE) as source:
        icon = source.convert("RGBA")
    if icon.width != icon.height or icon.getchannel("A").getextrema() != (0, 255):
        raise ValueError(f"PWA kaynak ikonu kare olmalı ve şeffaf arka plan içermelidir: {SOURCE.name}")

    mark = icon.crop(icon.getchannel("A").getbbox())
    for size in (192, 512):
        icon.resize((size, size), RESAMPLING).save(ROOT / f"pwa-{size}.png")
    write_favicon(mark)

    manifest = json.loads((ROOT.parent / "manifest.webmanifest").read_text(encoding="utf-8"))
    background = manifest["background_color"]
    apple_icon = icon.resize((180, 180), RESAMPLING)
    centered_icon(apple_icon, 180, background).convert("RGB").save(ROOT / "apple-touch-icon.png")

    # Fit the mark's diagonal inside the 80% safe circle with a small resampling margin.
    size = 512
    scale = (size * 0.8 - 6) / hypot(*mark.size)
    maskable_mark = mark.resize((round(mark.width * scale), round(mark.height * scale)), RESAMPLING)
    centered_icon(maskable_mark, size, background).convert("RGB").save(ROOT / "pwa-maskable-512.png")


if __name__ == "__main__":
    main()
