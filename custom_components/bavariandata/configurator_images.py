"""The configurator's pictures, built with Pillow: spins, interior, top view, options.

``configurator.py`` fetches what BMW's configurator draws; this turns the frames
into what the card shows, and holds the result (:class:`Render`) and the error
both raise. Pillow is imported only inside each builder, so loading the module
costs nothing. Home Assistant-free.
"""

from __future__ import annotations

import io
import re
import tarfile
from dataclasses import dataclass, field
from typing import Any, cast
from collections.abc import Sequence


FRAME_SIZE = (1280, 720)


# Frames are 10 degrees apart, starting head-on; frame 9 is the side profile the
# paint is sampled from, frame 4 the front three-quarter view used as the still.
SIDE_FRAME = 9


STILL_FRAME = 4


# The interior's six cube faces, scaled from BMW's 2000 px and laid out 3 x 2.
FACE_SIZE = 1024


OPTION_TILE = (168, 95)


OPTION_COLUMNS = 8


# BMW's mosaic stand-in is drawn in flat blocks: about 93 % of neighbouring
# pixels match exactly, in a couple of hundred colours. Real renders measured
# 41-69 % (flat white and black paints included), in thousands of colours.
_MOSAIC_EQUAL_SHARE = 0.85


_MOSAIC_MIN_COLOURS = 32


_FRAME_EXT = {"image/avif": ".avif", "image/webp": ".webp", "image/png": ".png"}


_FRAME_NAME = re.compile(r"(\d{2})\.(?:avif|webp|png)")


class ConfiguratorError(Exception):
    """A picture could not be made. ``reason`` is a short, stable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


@dataclass(frozen=True)
class Render:
    """Everything fetched for one car. Only the plain turntable is required."""

    # The turntable: a tar of the frames, as ``build_spin`` writes it.
    spin: bytes
    frame_type: str
    frame_width: int
    frame_height: int
    frames: int
    still: bytes
    paint: str | None
    brand: str
    # The same turntable with the lights on, and as the night scene (tars too).
    lights: bytes | None = None
    night: bytes | None = None
    interior: bytes | None = None
    top: bytes | None = None
    equipment: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    equipment_language: str | None = None
    # The option pictures' sheet, and the code of each tile in sheet order.
    options: bytes | None = None
    option_codes: tuple[str, ...] = ()
    # The spin's crop box, so the lights-on and night spins line up with it.
    crop: tuple[int, int, int, int] | None = None


def _save(image: Any, *, alpha: bool = True) -> tuple[bytes, str]:
    # AVIF with full-resolution colour (4:4:4). Lossy WebP always halves the
    # colour resolution (4:2:0), which dims thin saturated details such as a
    # tail light's red line at any quality. A 36-frame spin is about 1.8 MB at
    # q90, against 2.7 MB as WebP q95.
    out = io.BytesIO()
    try:
        image.save(out, "AVIF", quality=90, subsampling="4:4:4")
        return out.getvalue(), "image/avif"
    except KeyError, OSError:  # a Pillow built without AVIF (wheels have it since 11.3)
        pass
    out = io.BytesIO()
    try:
        # 95, not WebP's usual 80: lower leaves blotches on large smooth areas
        # (a white bonnet) and loses the bumpers' panel lines.
        image.save(out, "WEBP", quality=95, method=4)
        return out.getvalue(), "image/webp"
    except KeyError, OSError:  # a Pillow built without WebP
        out = io.BytesIO()
        (image if alpha else image.convert("RGB")).save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png"


def frame_box(data: bytes) -> tuple[tuple[int, int], tuple[int, int, int, int] | None]:
    """The canvas size of one of BMW's frames and the car's outline on it."""

    from PIL import Image  # noqa: PLC0415 - Pillow is only needed once a picture is made

    with Image.open(io.BytesIO(data)) as image:
        return image.size, image.convert("RGBA").getchannel("A").getbbox()


def spin_frames(spin: bytes) -> dict[int, bytes]:
    """The encoded frames of a turntable ``build_spin`` wrote, by frame index."""

    frames: dict[int, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(spin), mode="r:") as tar:
        for member in tar.getmembers():
            match = _FRAME_NAME.fullmatch(member.name)
            data = tar.extractfile(member) if match and member.isfile() else None
            if match and data is not None:
                frames[int(match.group(1))] = data.read()
    return frames


def build_spin(
    frames: Sequence[bytes],
    crop: tuple[int, int, int, int] | None = None,
    outlines: Sequence[tuple[tuple[int, int], tuple[int, int, int, int] | None]] | None = None,
    stencil: bytes | None = None,
) -> Render:
    """Crop and scale every frame to ``FRAME_SIZE`` and pack them in one tar.

    One frame is decoded, scaled and encoded at a time, so drawing a spin takes
    about one frame's memory, not the whole turntable's (an 8K sprite peaked at
    1.3 GB on a Raspberry Pi 4). The tar holds ``NN.avif`` per frame (``.webp``
    or ``.png`` without AVIF), in frame order: one file and one signed URL for
    the card. It is written the same way every time (ustar, no dates or
    owners), so equal frames give equal bytes.

    ``crop`` reuses another spin's box, so the lights-on and night spins line up
    frame for frame with the plain one (their backgrounds aren't transparent).
    Without it, the box is worked out from ``outlines`` (``frame_box`` of every
    frame, done while they download) or, missing those, from the frames here.
    ``stencil`` is the plain spin: each frame takes the transparency of the
    plain frame at its angle (``cut_out``), which turns the night scene's
    opaque studio into a cut-out the card draws its own backdrop behind.
    """

    from PIL import Image  # noqa: PLC0415 - Pillow is only needed once a picture is made

    if not frames:
        raise ConfiguratorError("no_render", "no frames")
    width, height = FRAME_SIZE
    if crop is None:
        found = outlines if outlines is not None else [frame_box(data) for data in frames]
        box = _spin_box([outline for _size, outline in found], found[0][0], width / height)
    else:
        box = crop
    stencils = spin_frames(stencil) if stencil is not None else {}
    still_index = min(STILL_FRAME, len(frames) - 1)
    side_index = min(SIDE_FRAME, len(frames) - 1)
    still = b""
    paint = None
    frame_type = "image/png"
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for index in range(len(frames)):
            with Image.open(io.BytesIO(frames[index])) as source:
                frame = (
                    source.convert("RGBA").crop(box).resize(FRAME_SIZE, Image.Resampling.LANCZOS)
                )
            if index in stencils:
                frame = cut_out(frame, stencils[index])
            data, frame_type = _save(frame)
            info = tarfile.TarInfo(f"{index:02d}{_FRAME_EXT[frame_type]}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
            if index == still_index:
                # The still is the entity's own picture, shown wherever HA shows
                # it (more-info, other cards, notifications), so it stays PNG;
                # at the spin's frame size, as it goes out on every dashboard
                # open (HA's image proxy can't be cached).
                buffer = io.BytesIO()
                frame.save(buffer, "PNG", optimize=True)
                still = buffer.getvalue()
            if index == side_index:
                paint = paint_color(frame)
    return Render(
        spin=out.getvalue(),
        frame_type=frame_type,
        frame_width=width,
        frame_height=height,
        frames=len(frames),
        still=still,
        paint=paint,
        brand="",
        crop=box,
    )


def same_picture(first: bytes, second: bytes) -> bool:
    """Whether two of BMW's frames show the same pixels.

    Not the same bytes: BMW writes the moment it drew a frame into the PNG's
    comment, so the same picture fetched twice never matches byte for byte.
    """

    from PIL import Image  # noqa: PLC0415 - Pillow is only needed once a picture is made

    if first == second:
        return True
    with Image.open(io.BytesIO(first)) as a, Image.open(io.BytesIO(second)) as b:
        if a.size != b.size:
            return False
        return a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes()


def is_mosaic(frame: bytes) -> bool:
    """Whether a turntable frame is BMW's pixelated stand-in instead of a car.

    Judged on the opaque pixels only, so it suits the plain spin, never a night
    scene (whose flat black studio would read as blocks).
    """

    from PIL import Image, ImageChops  # noqa: PLC0415

    image = Image.open(io.BytesIO(frame)).convert("RGBA")
    width, height = image.size
    if width < 2:
        return False
    opaque = image.getchannel("A").point(lambda a: 255 if a > 250 else 0)
    pairs = ImageChops.multiply(
        opaque.crop((0, 0, width - 1, height)), opaque.crop((1, 0, width, height))
    )
    total = pairs.histogram()[255]
    if not total:
        return False
    rgb = image.convert("RGB")
    diff = ImageChops.difference(
        rgb.crop((0, 0, width - 1, height)), rgb.crop((1, 0, width, height))
    )
    red, green, blue = diff.split()
    same = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(
        lambda v: 255 if v == 0 else 0
    )
    if ImageChops.multiply(same, pairs).histogram()[255] / total < _MOSAIC_EQUAL_SHARE:
        return False
    # Flat, but in many colours: blocks, not one flat shape.
    car = Image.new("RGB", image.size)
    car.paste(rgb, mask=opaque)
    return car.getcolors(_MOSAIC_MIN_COLOURS) is None


def cut_out(frame: Any, stencil: bytes) -> Any:
    """``frame`` with the transparency of ``stencil``, the plain spin's frame.

    The night scenes are drawn on an opaque studio (BMW's with stepped rings
    of floor light), but they share their frames and crop with the plain spin,
    whose car is already cut out. Taking its alpha leaves the night car alone.
    A stencil without any transparency (a car BMW draws on white) would blank
    nothing useful, so the frame is returned as it was.
    """

    from PIL import Image  # noqa: PLC0415 - Pillow is only needed once a picture is made

    with Image.open(io.BytesIO(stencil)) as image:
        mask = image.convert("RGBA").getchannel("A")
    if mask.getextrema()[0] == 255 or mask.size != frame.size:
        return frame
    frame.putalpha(mask)
    return frame


def build_interior(faces: Sequence[bytes]) -> bytes:
    """The six interior cube faces, scaled and laid out 3 x 2 in display order."""

    from PIL import Image  # noqa: PLC0415

    if len(faces) != 6:
        raise ConfiguratorError("no_render", f"{len(faces)} interior faces")
    sheet = Image.new("RGB", (FACE_SIZE * 3, FACE_SIZE * 2))
    for index, data in enumerate(faces):
        face = (
            Image.open(io.BytesIO(data))
            .convert("RGB")
            .resize((FACE_SIZE, FACE_SIZE), Image.Resampling.LANCZOS)
        )
        sheet.paste(face, ((index % 3) * FACE_SIZE, (index // 3) * FACE_SIZE))
    return _save(sheet, alpha=False)[0]


def build_top(data: bytes) -> bytes:
    """A top view on white, cut out, cropped and turned to face up the card.

    BMW draws it nose-left on a white page. The white connected to the edges is
    made transparent (so the roof's own highlights stay), then the car is
    cropped to its outline and turned a quarter so the nose points up, as on
    the card's own top-down drawing.
    """

    from PIL import Image, ImageChops, ImageDraw  # noqa: PLC0415

    image = Image.open(io.BytesIO(data)).convert("RGBA")
    width, height = image.size
    # Flood the page from each white corner with a marker colour, then key the
    # marker out: what's left opaque is the car, roof highlights included.
    marker = (255, 0, 255)
    rgb = image.convert("RGB")
    for corner in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
        if min(cast(tuple[int, ...], rgb.getpixel(corner))) > 240:
            ImageDraw.floodfill(rgb, corner, marker, thresh=18)
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, marker))
    alpha = diff.convert("L").point(lambda v: 255 if v else 0)
    image.putalpha(alpha)
    box = alpha.getbbox()
    if not box:
        raise ConfiguratorError("no_render", "empty top view")
    image = image.crop(box).rotate(-90, expand=True)
    return _save(image)[0]


def build_option_sheet(
    pictures: Sequence[tuple[str, bytes]], columns: int = OPTION_COLUMNS
) -> tuple[bytes, list[str]]:
    """The option pictures in one sheet, in the order given; returns it and the codes.

    One image means the card signs and loads a single URL for the whole list.
    BMW's tiles are all ``OPTION_TILE``; any other size is fitted in, centred.
    A picture Pillow cannot read is left out rather than failing the sheet.
    """

    from PIL import Image  # noqa: PLC0415

    width, height = OPTION_TILE
    tiles = []
    for code, data in pictures:
        try:
            image = Image.open(io.BytesIO(data)).convert("RGBA")
        except OSError, ValueError:
            continue
        if image.size != OPTION_TILE:
            image.thumbnail(OPTION_TILE, Image.Resampling.LANCZOS)
            tile = Image.new("RGBA", OPTION_TILE, (0, 0, 0, 0))
            tile.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
            image = tile
        tiles.append((code, image))
    if not tiles:
        raise ConfiguratorError("no_render", "no option pictures")
    rows = -(-len(tiles) // columns)
    sheet = Image.new("RGBA", (width * columns, height * rows), (0, 0, 0, 0))
    for index, (_code, image) in enumerate(tiles):
        sheet.paste(image, ((index % columns) * width, (index // columns) * height))
    return _save(sheet)[0], [code for code, _image in tiles]


def paint_color(side_view: Any) -> str | None:
    """The car's paint as ``#rrggbb``, sampled from a side-profile frame.

    Takes the opaque pixels of the door band (the middle of the car's outline,
    below the windows and above the sills) and their per-channel median, which
    shrugs off handles, trim and reflections.
    """

    image = side_view.convert("RGBA")
    box = image.getchannel("A").point(lambda a: 255 if a > 250 else 0).getbbox()
    if not box:
        return None
    left, top, right, bottom = box
    car_w, car_h = right - left, bottom - top
    band = image.crop(
        (
            left + int(car_w * 0.30),
            top + int(car_h * 0.52),
            left + int(car_w * 0.70),
            top + int(car_h * 0.72),
        )
    )
    # Raw RGBA bytes rather than getdata(), which Pillow 14 drops and whose
    # replacement older Pillow builds (as HA may ship) do not have.
    raw = band.tobytes()
    pixels = [raw[i : i + 3] for i in range(0, len(raw), 4) if raw[i + 3] > 250]
    if len(pixels) < 50:
        return None
    channels = []
    for i in range(3):
        values = sorted(p[i] for p in pixels)
        channels.append(values[len(values) // 2])
    return "#{:02x}{:02x}{:02x}".format(*channels)


def _spin_box(
    outlines: Sequence[tuple[int, int, int, int] | None], canvas: tuple[int, int], aspect: float
) -> tuple[int, int, int, int]:
    """One crop for every frame: the area the car covers anywhere in the spin.

    BMW's frames leave the car small in a wide empty canvas. A shared box (not
    one per frame) keeps the car from jumping while it turns. It is padded a
    little, widened or heightened to ``aspect`` and kept inside the canvas.
    """

    canvas_w, canvas_h = canvas
    boxes = [b for b in outlines if b]
    if not boxes:
        return (0, 0, canvas_w, canvas_h)
    left = min(b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    right = max(b[2] for b in boxes)
    bottom = max(b[3] for b in boxes)
    pad = 0.06 * max(right - left, bottom - top)
    w, h = right - left + 2 * pad, bottom - top + 2 * pad
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    w, h = min(w, canvas_w), min(h, canvas_h)
    cx, cy = (left + right) / 2, (top + bottom) / 2
    x0 = min(max(cx - w / 2, 0), canvas_w - w)
    y0 = min(max(cy - h / 2, 0), canvas_h - h)
    return (round(x0), round(y0), round(x0 + w), round(y0 + h))
