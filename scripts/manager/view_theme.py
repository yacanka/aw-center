"""Reference-shaped ttk controls, without replacing native input behavior.

The RGBA skins are generated locally and tiled by ttk's image element.
Callers must retain the returned images for as long as their widgets exist.
"""

from __future__ import annotations

from itertools import count
import struct
import tkinter as tk
from tkinter import font, ttk
import zlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .view import ManagerWindow


_element_ids = count()


def _rgb(value: str) -> tuple[int, int, int]:
    value = value.removeprefix("#")
    if len(value) == 3:
        value = "".join(character * 2 for character in value)
    if len(value) != 6:
        raise ValueError("Expected a hexadecimal RGB color")
    try:
        return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        raise ValueError("Expected a hexadecimal RGB color") from None


def _shade(value: str, factor: float) -> str:
    return "#" + "".join(f"{round(component * factor):02x}" for component in _rgb(value))


def _rgba_png(size: int, rows: bytes) -> bytes:
    """Encode square RGBA scanlines with no external image dependency."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data)))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _rounded_png(fill: str, border: str, *, radius: int, border_width: int = 1) -> bytes:
    """Make a nine-slice skin with transparent, antialiased rounded corners."""
    fill_rgb, border_rgb = _rgb(fill), _rgb(border)
    # ttk repeats the centre instead of scaling it. A 3px centre caused many
    # expensive native alpha blends per entry/button, especially on Windows.
    size = radius * 2 + 65

    def inside(x, y, inset):
        edge_radius = max(0, radius - inset)
        if not inset <= x <= size - inset or not inset <= y <= size - inset:
            return False
        closest_x = min(max(x, inset + edge_radius), size - inset - edge_radius)
        closest_y = min(max(y, inset + edge_radius), size - inset - edge_radius)
        return (x - closest_x) ** 2 + (y - closest_y) ** 2 <= edge_radius ** 2

    samples = [((x + .5) / 4, (y + .5) / 4) for y in range(4) for x in range(4)]
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG's unfiltered scanline format.
        for x in range(size):
            if radius <= x < size - radius or radius <= y < size - radius:
                edge = x < border_width or y < border_width or x >= size-border_width or y >= size-border_width
                rows.extend((*(border_rgb if edge else fill_rgb), 255))
                continue
            outer, inner = 0, 0
            for offset_x, offset_y in samples:
                outer += inside(x + offset_x, y + offset_y, 0)
                inner += inside(x + offset_x, y + offset_y, border_width)
            if not outer:
                rows.extend((0, 0, 0, 0))
                continue
            rows.extend(round((fill_rgb[index] * inner + border_rgb[index] * (outer - inner)) / outer)
                        for index in range(3))
            rows.append(round(255 * outer / 16))

    return _rgba_png(size, rows)


def _icon_png(name: str, color: str, size: int) -> bytes:
    """Rasterize the three small tab symbols as antialiased line geometry."""
    paths = {
        "play": [((5, 3), (13, 8), (5, 13), (5, 3))],
        "package": [((8, 1.75), (13.5, 4.5), (13.5, 11.5), (8, 14.25),
                     (2.5, 11.5), (2.5, 4.5), (8, 1.75)),
                    ((2.5, 4.5), (8, 7.25), (13.5, 4.5)),
                    ((8, 7.25), (8, 14.25)), ((5.25, 3.125), (10.75, 5.875))],
        "file-text": [((3.5, 1.5), (9, 1.5), (12.5, 5), (12.5, 14.5),
                       (3.5, 14.5), (3.5, 1.5)), ((9, 1.5), (9, 5), (12.5, 5)),
                      ((5.5, 8), (10.5, 8)), ((5.5, 10.5), (10.5, 10.5))],
    }
    if name not in paths or not isinstance(size, int) or size < 1:
        raise ValueError("Expected a supported tab icon and a positive pixel size")
    rgb = _rgb(color)
    segments = [(start, end) for path in paths[name] for start, end in zip(path, path[1:])]

    def painted(x, y):
        for (start_x, start_y), (end_x, end_y) in segments:
            dx, dy = end_x - start_x, end_y - start_y
            fraction = min(1, max(0, ((x - start_x) * dx + (y - start_y) * dy) / (dx * dx + dy * dy)))
            if (x - start_x - fraction * dx) ** 2 + (y - start_y - fraction * dy) ** 2 <= .7 ** 2:
                return True
        return False

    scale = 16 / size
    samples = [((x + .5) / 4, (y + .5) / 4) for y in range(4) for x in range(4)]
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            coverage = sum(painted((x + offset_x) * scale, (y + offset_y) * scale)
                           for offset_x, offset_y in samples)
            rows.extend((*rgb, round(255 * coverage / 16)))
    return _rgba_png(size, rows)


def icon_image(root, name: str, color: str, size: int = 16) -> tk.PhotoImage:
    """Return a transparent play/package/file-text icon; the caller retains it."""
    return tk.PhotoImage(master=root, data=_icon_png(name, color, size))


def apply_control_styles(root, style: ttk.Style, palette: dict, *,
                         body_font: font.Font, medium_font: font.Font) -> list[tk.PhotoImage]:
    """Apply rounded light/dark controls while preserving ttk state semantics.

    ``Manager.Segment.TFrame`` supplies the common profile-control surround.
    Its child ``Manager.TRadiobutton`` widgets retain normal radio selection,
    keyboard navigation, and focus behavior without the circular indicator.
    """
    images, cached = [], {}
    prefix = f"Manager.skin{next(_element_ids)}"
    background, surface = palette["background"], palette["surface"]
    foreground, muted = palette["foreground"], palette["muted"]
    border, accent, soft = palette["border"], palette["accent"], palette["soft"]
    primary, on_primary = palette["primary"], palette["on_primary"]

    def image_for(fill, line, radius, width=1):
        key = fill, line, radius, width
        if key not in cached:
            image = tk.PhotoImage(master=root, data=_rounded_png(fill, line, radius=radius, border_width=width))
            cached[key] = image
            images.append(image)
        return cached[key]

    def element(name, radius, normal, variants, *, padding=1):
        name = f"{prefix}.{name}"
        states = [(*state, image_for(*colors, radius, width)) for state, colors, width in variants]
        style.element_create(name, "image", image_for(*normal, radius), *states,
                             border=radius + 1, padding=padding, sticky="nsew", width=0, height=0)
        return name

    def button_layout(element_name, label="Button"):
        return [(element_name, {"sticky": "nsew", "children": [
            (f"{label}.padding", {"sticky": "nsew", "children": [
                (f"{label}.label", {"sticky": "nsew"})]})]})]

    # The image contributes a 1px content inset. Distribute the remaining
    # padding to make normal text controls 36px high, then grow with large fonts.
    vertical_space = max(14, 34 - body_font.metrics("linespace"))
    padding = (13, vertical_space // 2, 13, vertical_space - vertical_space // 2)
    neutral = element("Button", 7, (surface, border), [
        (("disabled",), (background, border), 1),
        (("pressed", "focus"), (soft, accent), 2),
        (("active", "focus"), (background, accent), 2),
        (("focus",), (surface, accent), 2),
        (("pressed",), (soft, border), 1),
        (("active",), (background, border), 1),
    ])
    for name in ("TButton", "Manager.TButton"):
        style.layout(name, button_layout(neutral))
        style.configure(name, font=body_font, padding=padding, width=0, anchor="center",
                        relief="flat", background=surface, foreground=foreground, bordercolor=border)
        style.map(name, background=[("disabled", background), ("pressed", soft), ("active", background)],
                  foreground=[("disabled", muted)], bordercolor=[("disabled", border), ("focus", accent)])

    hover, pressed = _shade(primary, .94), _shade(primary, .87)
    primary_element = element("Primary", 7, (primary, primary), [
        (("disabled",), (background, border), 1),
        (("pressed", "focus"), (pressed, foreground), 2),
        (("active", "focus"), (hover, foreground), 2),
        (("focus",), (primary, foreground), 2),
        (("pressed",), (pressed, pressed), 1),
        (("active",), (hover, hover), 1),
    ])
    style.layout("Manager.Primary.TButton", button_layout(primary_element))
    style.configure("Manager.Primary.TButton", font=medium_font, padding=padding,
                    foreground=on_primary, background=primary, bordercolor=primary, width=0)
    style.map("Manager.Primary.TButton", foreground=[("disabled", muted)],
              background=[("disabled", background), ("pressed", pressed), ("active", hover)],
              bordercolor=[("disabled", border), ("focus", foreground), ("pressed", pressed), ("active", hover)])

    entry = element("Entry", 6, (surface, border), [
        (("disabled",), (background, border), 1),
        (("readonly", "focus"), (background, accent), 2),
        (("focus",), (surface, accent), 2),
        (("readonly",), (background, border), 1),
    ])
    style.layout("TEntry", [(entry, {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [
            ("Entry.textarea", {"sticky": "nsew"})]})]})])
    # Unlike ttk labels/buttons, Entry has a widget-level font default which
    # wins over the style. Set its option database default before construction.
    root.option_add("*TEntry.font", str(body_font))
    style.configure("TEntry", font=body_font, padding=(10, padding[1], 10, padding[3]),
                    fieldbackground=surface, foreground=foreground, insertcolor=foreground,
                    bordercolor=border, selectbackground=primary, selectforeground=on_primary)
    style.map("TEntry", foreground=[("disabled", muted), ("readonly", foreground)],
              fieldbackground=[("disabled", background), ("readonly", background)],
              bordercolor=[("disabled", border), ("focus", accent)])

    segment = element("Segment", 8, (background, border), [], padding=3)
    style.layout("Manager.Segment.TFrame", [(segment, {"sticky": "nsew"})])
    style.configure("Manager.Segment.TFrame", background=background, bordercolor=border)
    radio = element("Radio", 5, (background, background), [
        (("disabled", "selected"), (surface, border), 1),
        (("disabled",), (background, background), 1),
        (("pressed", "focus"), (soft, accent), 2),
        (("selected", "focus"), (surface, accent), 2),
        (("focus",), (background, accent), 2),
        (("pressed",), (soft, border), 1),
        (("selected",), (surface, border), 1),
        (("active",), (surface, surface), 1),
    ])
    style.layout("Manager.TRadiobutton", button_layout(radio, "Radiobutton"))
    style.configure("Manager.TRadiobutton", font=body_font, padding=(13, 5),
                    foreground=muted, background=background, bordercolor=background)
    style.map("Manager.TRadiobutton", foreground=[("disabled", muted), ("selected", foreground)],
              background=[("disabled", "selected", surface), ("disabled", background),
                          ("pressed", soft), ("selected", surface), ("active", surface)],
              bordercolor=[("disabled", "selected", border), ("disabled", background),
                           ("focus", accent), ("selected", border)])

    link = element("Link", 7, (surface, surface), [
        (("disabled",), (surface, surface), 1),
        (("pressed", "focus"), (soft, accent), 2),
        (("active", "focus"), (background, accent), 2),
        (("focus",), (surface, accent), 2),
        (("pressed",), (soft, soft), 1),
        (("active",), (background, background), 1),
    ])
    style.layout("Manager.Link.TButton", button_layout(link))
    style.configure("Manager.Link.TButton", font=body_font, padding=(0, 4), width=0,
                    foreground=muted, background=surface, bordercolor=surface, anchor="w")
    style.map("Manager.Link.TButton", foreground=[("disabled", muted), ("active", foreground)],
              background=[("disabled", surface), ("pressed", soft), ("active", background)],
              bordercolor=[("disabled", surface), ("focus", accent)])
    quiet = element("Footer", 7, (background, background), [
        (("focus",), (background, accent), 2),
        (("pressed",), (soft, soft), 1),
        (("active",), (surface, surface), 1),
    ])
    style.layout("Manager.Footer.TButton", button_layout(quiet))
    style.configure("Manager.Footer.TButton", font=body_font, padding=(8, 6), width=0,
                    foreground=muted, background=background, bordercolor=background)
    style.map("Manager.Footer.TButton", foreground=[("active", foreground)],
              background=[("pressed", soft), ("active", surface)], bordercolor=[("focus", accent)])
    return images


def configure_manager_styles(window: ManagerWindow):
    """Apply the approved mockup palette, following the native appearance."""
    style = ttk.Style(window.root)
    native_surface = style.lookup("TEntry", "fieldbackground") or window.root.cget("background")
    dark_surface = sum(window.root.winfo_rgb(native_surface)) < 3 * 32768
    background, surface, foreground, muted, border = (
        ("#17191c", "#212428", "#edf0f2", "#aab2ba", "#363b40") if dark_surface else
        ("#f5f6f7", "#ffffff", "#20262c", "#626c76", "#e3e7e9"))
    accent = "#63d8a7" if dark_surface else "#147d53"
    soft = "#1d382c" if dark_surface else "#eaf6f0"
    window._palette = {"background": background, "surface": surface, "foreground": foreground,
                     "muted": muted, "border": border, "accent": accent, "soft": soft,
                     "primary": "#2aa675" if dark_surface else "#147d53",
                     "on_primary": "#071e14" if dark_surface else "#ffffff"}
    chrome = "#1c1f22" if dark_surface else "#fafbfc"
    default_font = font.nametofont("TkDefaultFont")
    # A peer system font is a stable baseline across Tk builds. Assuming a
    # platform-specific point size shrinks the reference on some runtimes.
    baseline = max(1, abs(font.nametofont("TkTextFont").cget("size")))
    scale = max(1, abs(default_font.cget("size")) / baseline) * float(window.root.tk.call("tk", "scaling")) * .75
    window._text_scale = max(.75, scale)

    def role_font(pixels, *, weight="normal", fixed=False):
        result = font.nametofont("TkFixedFont" if fixed else "TkDefaultFont").copy()
        result.configure(size=-round(pixels * window._text_scale), weight=weight)
        return result

    window._body_font = role_font(13)
    window._small_font = role_font(12)
    window._eyebrow_font = role_font(11)
    window._mono_font = role_font(12, fixed=True)
    window._heading_font = role_font(25, weight="bold")
    window._section_font = role_font(16, weight="bold")
    # Clam provides paintable ttk elements on Windows too; native Vista
    # elements otherwise ignore the mockup's surfaces and control colors.
    style.theme_use("clam")
    style.configure("TFrame", background=background)
    style.configure("TLabel", background=background, foreground=foreground, font=window._body_font)
    for name, color in (("Manager.TFrame", background), ("Manager.Panel.TFrame", surface)):
        style.configure(name, background=color)
    style.configure("Manager.Chrome.TFrame", background=chrome)
    style.configure("Manager.Divider.TSeparator", background=border)
    style.configure("Manager.Card.TFrame", background=surface, bordercolor=border)
    style.configure("Manager.TLabel", background=background, foreground=foreground)
    style.configure("Manager.Title.TLabel", background=background, foreground=foreground, font=window._heading_font)
    style.configure("Manager.Panel.TLabel", background=surface, foreground=foreground)
    style.configure("Manager.Muted.TLabel", background=background, foreground=muted)
    style.configure("Manager.PanelMuted.TLabel", background=surface, foreground=muted)
    style.configure("Manager.Eyebrow.TLabel", background=background, foreground=muted, font=window._eyebrow_font)
    style.configure("Manager.Badge.TLabel", background=surface, foreground=muted, font=window._eyebrow_font, padding=(8, 4))
    style.configure("Manager.Endpoint.TLabel", background=surface, foreground=muted, font=window._mono_font)
    style.configure("Manager.Brand.TLabel", background=chrome, foreground=foreground, font=window._body_font)
    style.configure("Manager.Section.TLabel", background=surface, foreground=foreground, font=window._section_font)
    style.configure("Manager.TCheckbutton", background=surface, padding=(0, 4), font=window._body_font)
    style.map("Manager.TCheckbutton", background=[("active", surface)])
    style.configure("Manager.Source.TRadiobutton", background=surface, foreground=foreground,
                    font=window._body_font, padding=(0, 5))
    style.map("Manager.Source.TRadiobutton", background=[("active", surface)], foreground=[("disabled", muted)])
    style.configure("Manager.Treeview", rowheight=max(32, window._body_font.metrics("linespace") + 14), font=window._body_font)
    style.configure("Manager.Treeview.Heading", font=window._small_font)
    style.configure("Manager.Treeview", background=surface, fieldbackground=surface,
                    foreground=foreground, borderwidth=0)
    style.configure("Manager.Treeview.Heading", background=surface, foreground=muted,
                    relief="flat", padding=(10, 8))
    style.map("Manager.Treeview", background=[("selected", soft)], foreground=[("selected", foreground)])
    style.configure("Manager.Vertical.TScrollbar", background=border, troughcolor=background,
                    bordercolor=background, lightcolor=border, darkcolor=border,
                    arrowsize=max(8, round(8 * window._text_scale)), borderwidth=0)
    style.layout("Manager.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": 1, "sticky": "nswe"})]})])
    style.configure("Manager.TNotebook", background=background, borderwidth=0,
                    tabmargins=(30, 0, 0, 0))
    window._tab_images = []
    for selected in (False, True):
        image = tk.PhotoImage(master=window.root, width=256, height=48)
        image.put(background, to=(0, 0, 256, 48))
        if selected:
            image.put(accent, to=(0, 46, 256, 48))
        window._tab_images.append(image)
    tab_element = f"Manager.tab.{id(window)}"
    style.element_create(tab_element, "image", window._tab_images[0],
                         ("selected", window._tab_images[1]), border=(0, 0, 0, 2),
                         width=0, height=0, sticky="nsew")
    spacer = tk.PhotoImage(master=window.root, width=1, height=1)
    window._tab_images.append(spacer)
    spacer_element = f"Manager.tabgap.{id(window)}"
    # ttk tiles image elements; stretching this transparent 1px spacer
    # produced thousands of native redraws for every tab repaint.
    style.element_create(spacer_element, "image", spacer, sticky="",
                         padding=(0, 0, round(25 * window._text_scale), 0))
    style.layout("Manager.TNotebook.Tab", [(spacer_element, {"sticky": "nsew", "children": [
        (tab_element, {"sticky": "nsew", "children": [
            ("Notebook.padding", {"sticky": "nsew", "children": [
                ("Notebook.focus", {"sticky": "nsew", "children": [("Notebook.label", {"sticky": "nsew"})]})]})]})]})])
    style.configure("Manager.TNotebook.Tab", padding=(0, 13, 0, 12), font=window._body_font,
                    foreground=muted, background=background, focuscolor=accent, focusthickness=1)
    style.map("Manager.TNotebook.Tab", foreground=[("selected", accent)])
    window._control_images = apply_control_styles(
        window.root, style, window._palette, body_font=window._body_font, medium_font=window._body_font)
