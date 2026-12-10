"""Pictures and equipment of the exact car from BMW's online configurator (opt-in).

CarData's own vehicle image is a single side view. BMW's configurator draws any
car it has ever sold from three things the car already reports in its basic
data: the model code (``modelKey``), the paint (``colourCodeRaw``, on older
cars ``colourCodeRAW``) and the factory options (``fullSAList``, or
``saList``). From those this module fetches:

* a 36-frame turntable with a transparent background, three times over: plain,
  with the lights on, and as the night scene (cut out with the plain spin, so
  the card draws the night backdrop);
* a 360-degree interior panorama (six cube faces);
* a true top view, which BMW draws for MINIs only;
* the names of the factory options, i.e. the car's equipment list;
* a small picture of each option that has one (a paint or wheel swatch, a photo
  of the feature), all in one sheet.

None of it is part of CarData: it is the backend of BMW's public configurator
web page, so it is opt-in and may change without notice. Nothing here spends
CarData quota. The keys the services want are the configurator's own browser
keys, read from its published settings file at fetch time, because they change
whenever BMW redeploys the page.

Known traps, found by probing:

* A car renders under one brand name only (an i5 as ``bmwCar``, an i3 as
  ``bmwi``). The other name still answers with image links, but every one of
  them returns a grey "no picture" placeholder with HTTP 404. So each name is
  tried in turn, as the configurator itself does.
* ``effectdate`` is ``YYYYMMDD`` for images and ``YYYY-MM-DD`` for option
  names; it is the build date, which also makes cars no longer sold render.
* ``background=TRANSPARENT`` only works on the ``dynamic-images`` endpoint,
  and not for the night scenes. ``background=night`` is MINI-only: a BMW
  answers it with plain white.
* The exterior camera is always at eye level; only MINIs have a top view.
* Basic data carries no upholstery code, so the interior shows BMW's default
  trim unless the user picks the car's (Configure -> Vehicle image). The
  option-name service lists each model's upholstery as ``optionType``
  ``fabric``, codes ``F`` plus four (``FMAMU``), sent with the other options.
* Option names exist only in the language of the market that sells the model
  (German for Germany and Austria, French for France); other markets use other
  model codes, so a German-market car has no English names. A market can also
  lack a model it sold: the UK has no F40 118i (7K32), which Malta, Cyprus and
  South Africa list in English, so markets of the same language are tried too.
* Every image request refuses an ``options`` list that isn't sorted or names
  a code twice (HTTP 400, ``options is not sorted``). Cars report theirs in
  no particular order, so it is sorted on the way out.
* Option pictures: the service answers every code with two links, a tile and
  ``static_wide``; at most one is real (a swatch for paint, wheels and roof, a
  photo for the rest). The tile is ``tile_wide`` for MINI and ``tile_square``
  for BMW, though both are the same 168 x 95. The other, and both for technical codes, return a brand
  logo with HTTP 404, which must never be kept as the option's picture.
* A model key the service has no car for usually gets links that all 404, but
  some (``ZZZZ``) get HTTP 200 frames of a pixelated grey SUV, a different
  picture for every set of options. Only its blockiness gives it away
  (:func:`is_mosaic`).

No Home Assistant imports: the rules are unit-tested directly.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import tarfile
from dataclasses import dataclass, field, replace
from typing import Any, cast
from collections.abc import Awaitable, Callable, Mapping, Sequence
from urllib.parse import urlencode

import aiohttp

_LOGGER = logging.getLogger(__name__)

DEFAULT_TIMEOUT = aiohttp.ClientTimeout(total=30)

# Each configurator's public page, and the brand names its image service knows,
# in the order to try them. The page names its settings file, which holds the
# services' addresses, account names and keys.
_SITES = {
    "bmw": "https://configure.bmw.de",
    "mini": "https://configure.mini.de",
}
_BRANDS = {
    "BMW": ("bmw", ("bmwCar", "bmwi")),
    "BMWi": ("bmw", ("bmwi", "bmwCar")),
    "MINI": ("mini", ("mini",)),
}
_SETTINGS_RE = re.compile(r"settings\.([0-9a-f]{6,})\.json")
# An upholstery option: ``F`` and the four-character trim code (``FMAMU``).
_UPHOLSTERY_RE = re.compile(r"F[0-9A-Z]{4}")
# How long the Upholstery screen waits for a model's list before offering none.
UPHOLSTERY_TIMEOUT = 20
_SPIN = "walkaround-360"
# The night spin, asked for the way each configurator asks: BMW draws its cars
# at night only as ``nightview`` (a black studio, the car in shadow), while
# MINI's own night scene is ``background=night`` with the lights on (the car
# lit from the front). Both come back on an opaque scene, which ``cut_out``
# replaces with transparency so the card can draw one backdrop for every car.
_NIGHT_SCENE: dict[str, tuple[tuple[tuple[str, str], ...], str]] = {
    "bmw": ((("nightview", "true"),), "TRANSPARENT"),
    "mini": ((("lightson", "true"),), "night"),
}
_INTERIOR = "interior-mixed"
_TOP = "roof-and-mirror-caps"
# The turntable size fetched: BMW's 1920x1080 frames, cropped to the car (about
# 1700 px wide) and scaled down to 1280x720, so the card stays sharp at twice
# its usual width on high-density screens.
_SOURCE_VIEW = "desktop"
FRAME_SIZE = (1280, 720)
# Frames are 10 degrees apart, starting head-on; frame 9 is the side profile the
# paint is sampled from, frame 4 the front three-quarter view used as the still.
SIDE_FRAME = 9
STILL_FRAME = 4
# The interior's six cube faces, scaled from BMW's 2000 px and laid out 3 x 2.
FACE_SIZE = 1024
# The option pictures: BMW's own tile size, laid out in one sheet.
_OPTIONS = "unified-sgt-options"
_OPTION_VIEWS = ("static_wide", "tile_wide", "tile_square")
OPTION_TILE = (168, 95)
OPTION_COLUMNS = 8
_CONCURRENCY = 6
# BMW's mosaic stand-in is drawn in flat blocks: about 93 % of neighbouring
# pixels match exactly, in a couple of hundred colours. Real renders measured
# 41-69 % (flat white and black paints included), in thousands of colours.
_MOSAIC_EQUAL_SHARE = 0.85
_MOSAIC_MIN_COLOURS = 32
# The language an option name is asked for first in a market, after the
# caller's own. A market answers in its own language only.
_MARKET_LANGUAGE = {
    "at": "de",
    "ch": "de",
    "de": "de",
    "li": "de",
    "lu": "fr",
    "be": "fr",
    "fr": "fr",
    "it": "it",
    "es": "es",
    "nl": "nl",
    "pl": "pl",
    "pt": "pt",
    "cz": "cs",
    "se": "sv",
    "dk": "da",
    "no": "no",
    "fi": "fi",
    "gb": "en",
    "ie": "en",
    "mt": "en",
    "cy": "en",
    "za": "en",
    "us": "en",
    "ca": "en",
    "au": "en",
}


class ConfiguratorError(Exception):
    """A picture could not be made. ``reason`` is a short, stable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


@dataclass(frozen=True)
class CarSpec:
    """What the configurator needs to draw one car."""

    site: str
    brands: tuple[str, ...]
    model: str
    options: tuple[str, ...]
    effect_date: str  # YYYYMMDD

    @property
    def iso_date(self) -> str:
        d = self.effect_date
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"

    @property
    def sorted_options(self) -> str:
        """The ``options`` parameter as the image service accepts it."""

        return ",".join(sorted(self.options))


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


def spec_from_basic_data(raw: Mapping[str, Any], upholstery: str | None = None) -> CarSpec:
    """Build the configurator request from a car's raw basic data.

    ``upholstery`` is the code the user picked for the car (basic data has
    none); anything that isn't one is ignored. Raises
    ``ConfiguratorError("unsupported")`` for a brand the configurator does not
    draw (motorcycles, Supra, Rolls-Royce) and ``"no_data"`` when the model code
    or build date is missing.
    """

    brand = str(raw.get("brand") or "").strip()
    if brand not in _BRANDS:
        raise ConfiguratorError("unsupported", brand or "no brand")
    site, brands = _BRANDS[brand]
    model = str(raw.get("modelKey") or "").strip().upper()
    built = str(raw.get("constructionDate") or "")
    date = re.match(r"(\d{4})-(\d{2})-(\d{2})", built)
    if not re.fullmatch(r"[0-9A-Z]{4}", model) or not date:
        raise ConfiguratorError("no_data", "model code or build date missing")
    options: list[str] = []
    # Older cars spell both keys differently: a 2021 X3 sends
    # ``colourCodeRAW`` and ``saList`` (#277).
    paint = str(raw.get("colourCodeRaw") or raw.get("colourCodeRAW") or "").strip().upper()
    if re.fullmatch(r"[0-9A-Z]{3}", paint):
        options.append(f"P0{paint}")
    fabric = str(upholstery or "").strip().upper()
    if _UPHOLSTERY_RE.fullmatch(fabric):
        options.append(fabric)
    for code in str(raw.get("fullSAList") or raw.get("saList") or "").split(","):
        code = code.strip().upper()
        if re.fullmatch(r"[0-9A-Z]{4}", code):
            options.append(f"S{code}")
    # Once each, in the car's order (the equipment list shows them that way).
    return CarSpec(site, brands, model, tuple(dict.fromkeys(options)), "".join(date.groups()))


def settings_path(page_html: str) -> str | None:
    """The settings file a configurator page names, e.g. ``settings.bb566ca8.json``."""

    match = _SETTINGS_RE.search(page_html)
    return match.group(0) if match else None


def cosy_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    """The image service's address, account and key from a settings file."""

    try:
        cosy = settings["APP"]["backend"]["settingsCosy"]
        return {
            "base_url": str(cosy["baseUrl"]).rstrip("/"),
            "mandator": str(cosy["mandator"]),
            "hub": str(cosy.get("hub") or ""),
            "headers": {str(k): str(v) for k, v in (cosy.get("headers") or {}).items()},
        }
    except (KeyError, TypeError) as err:
        raise ConfiguratorError("unavailable", f"settings file changed: {err}") from err


def names_settings(settings: Mapping[str, Any]) -> dict[str, Any] | None:
    """The option-name service's address and key, or None if the file lacks it."""

    try:
        loc = settings["APP"]["backend"]["settingsLocalisation"]
        return {
            "base_url": str(loc["baseUrl"]).rstrip("/"),
            "source": str(loc["source"]),
            "brand": str(loc["brand"]),
            "application": str(loc["application"]),
            "headers": {str(k): str(v) for k, v in (loc.get("headers") or {}).items()},
        }
    except KeyError, TypeError:
        return None


def frame_urls(response: Mapping[str, Any], collection: str = _SPIN) -> list[str]:
    """The image links from the image service's answer, in display order."""

    try:
        views = response[collection]
        block = views.get(_SOURCE_VIEW) or next(iter(views.values()))
        images = sorted(block["images"], key=lambda i: i.get("displayOrder", 0))
        return [str(image["viewImage"]) for image in images]
    except (KeyError, TypeError, StopIteration, AttributeError) as err:
        raise ConfiguratorError("unavailable", f"unexpected answer: {err}") from err


def option_image_urls(response: Any) -> dict[str, list[str]]:
    """Each option code's picture links from the image service, likeliest first.

    Both views are kept, because only fetching tells which one is real. A
    changed or empty answer gives ``{}``: the pictures are an extra.
    """

    try:
        views = response["collections"][_OPTIONS]
        block = views.get("desktop") or next(iter(views.values()))
        entries = block.items()
    except KeyError, TypeError, StopIteration, AttributeError:
        return {}
    out: dict[str, list[str]] = {}
    for code, entry in entries:
        found: dict[str, str] = {}
        groups = entry.get("imageGroups") if isinstance(entry, Mapping) else None
        for group in groups if isinstance(groups, list) else []:
            if not isinstance(group, Mapping):
                continue
            view = (group.get("distinctionParams") or {}).get("VIEW")
            images = group.get("images") or []
            link = images[0].get("viewImage") if images and isinstance(images[0], Mapping) else None
            if view in _OPTION_VIEWS and isinstance(link, str) and link:
                found[view] = link
        links = [found[view] for view in _OPTION_VIEWS if view in found]
        if links:
            out[str(code)] = links
    return out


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


_FRAME_EXT = {"image/avif": ".avif", "image/webp": ".webp", "image/png": ".png"}
_FRAME_NAME = re.compile(r"(\d{2})\.(?:avif|webp|png)")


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


def equipment_list(names: Mapping[str, Any], spec: CarSpec) -> list[dict[str, Any]]:
    """The car's options with names, in the car's own order, paint first.

    ``kind`` is BMW's option type (``paint``, ``rim``, ``trim``, ``package`` or
    ``other``). ``shown`` is False for what BMW itself treats as technical
    (``displayTypeId`` 2 or 3: refrigerant, paperwork language, emission
    controls); the card folds those away. Codes the service doesn't know are
    left out.
    """

    out = []
    for code in spec.options:
        item = names.get(code)
        if not isinstance(item, Mapping):
            continue
        phrases = item.get("phrases") or {}
        name = phrases.get("longDescription") or phrases.get("shortDescription")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            display = int(item.get("displayTypeId") or 1)
        except TypeError, ValueError:
            display = 1
        out.append(
            {
                "code": code,
                "name": " ".join(name.split()),
                "kind": str(item.get("optionType") or "other"),
                "shown": display == 1,
            }
        )
    return out


def upholstery_choices(names: Any) -> list[tuple[str, str]]:
    """The model's upholstery from an option-name answer: ``(code, name)``, by name.

    Each model has its own list (a 2024 320d Touring nine, an i5 eleven, a 2021
    iX3 six). Entries without a name, or whose code isn't an upholstery code,
    are left out.
    """

    if not isinstance(names, Mapping):
        return []
    found = []
    for code, item in names.items():
        if not isinstance(item, Mapping) or item.get("optionType") != "fabric":
            continue
        phrases = item.get("phrases")
        if not _UPHOLSTERY_RE.fullmatch(str(code)) or not isinstance(phrases, Mapping):
            continue
        name = phrases.get("longDescription") or phrases.get("shortDescription")
        if isinstance(name, str) and name.strip():
            found.append((str(code), " ".join(name.split())))
    return sorted(found, key=lambda choice: (choice[1].casefold(), choice[0]))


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


def _why(body: bytes) -> str:
    """The image service's own words for a refused request."""

    try:
        message = json.loads(body).get("errorMessage")
    except ValueError, AttributeError:
        message = None
    return str(message) if message else body[:120].decode("utf-8", "replace")


async def _get(session: aiohttp.ClientSession, url: str, **kwargs: Any) -> tuple[int, bytes]:
    try:
        async with session.get(url, timeout=DEFAULT_TIMEOUT, **kwargs) as resp:
            return resp.status, await resp.read()
    except (TimeoutError, aiohttp.ClientError) as err:
        raise ConfiguratorError("unavailable", f"{type(err).__name__}") from err


async def async_fetch_settings(session: aiohttp.ClientSession, site: str) -> dict[str, Any]:
    """Read the services' current addresses and keys from the configurator.

    Returns ``{"cosy": ..., "names": ... or None}``.
    """

    base = _SITES[site]
    status, body = await _get(session, f"{base}/de_DE/model-ranges")
    path = settings_path(body.decode("utf-8", "replace")) if status == 200 else None
    if not path:
        raise ConfiguratorError("unavailable", f"configurator page answered {status}")
    status, body = await _get(session, f"{base}/de_DE/{path}")
    if status != 200:
        raise ConfiguratorError("unavailable", f"settings file answered {status}")
    try:
        settings = json.loads(body)
    except ValueError as err:
        raise ConfiguratorError("unavailable", "settings file is not JSON") from err
    return {"cosy": cosy_settings(settings), "names": names_settings(settings)}


async def async_fetch_equipment(
    session: aiohttp.ClientSession,
    spec: CarSpec,
    names: Mapping[str, Any],
    country: str | None,
    languages: Sequence[str] = (),
) -> tuple[list[dict[str, Any]], str | None]:
    """Name the car's options in the first language its market answers in.

    Returns ``([], None)`` when no market knows the model (see ``_first_named``).
    """

    return await _first_named(
        session, spec, names, country, languages, lambda answer: equipment_list(answer, spec)
    )


async def async_fetch_upholstery(
    session: aiohttp.ClientSession,
    spec: CarSpec,
    names: Mapping[str, Any],
    country: str | None,
    languages: Sequence[str] = (),
) -> list[tuple[str, str]]:
    """The upholstery the car's model comes in, named by the first market that knows it."""

    found, _language = await _first_named(
        session, spec, names, country, languages, upholstery_choices
    )
    return found


async def async_upholstery(
    session: aiohttp.ClientSession,
    raw_basic_data: Mapping[str, Any],
    languages: Sequence[str] = (),
    timeout: float = UPHOLSTERY_TIMEOUT,
) -> list[tuple[str, str]]:
    """The upholstery to offer for one car: ``(code, name)``, or ``[]`` for none.

    Empty for a car the configurator doesn't draw, one without basic data, or
    when BMW's services don't answer within ``timeout`` seconds or answer in a
    shape we don't know: the choice is an extra, never a reason to fail.
    """

    try:
        async with asyncio.timeout(timeout):
            spec = spec_from_basic_data(raw_basic_data)
            names = (await async_fetch_settings(session, spec.site)).get("names")
            if not names:
                return []
            return await async_fetch_upholstery(
                session, spec, names, raw_basic_data.get("countryCode"), languages
            )
    except ConfiguratorError, TimeoutError, KeyError, TypeError, AttributeError, ValueError:
        _LOGGER.debug("Configurator: no upholstery to offer", exc_info=True)
        return []


async def _first_named[T](
    session: aiohttp.ClientSession,
    spec: CarSpec,
    names: Mapping[str, Any],
    country: str | None,
    languages: Sequence[str],
    pick: Callable[[Any], list[T]],
) -> tuple[list[T], str | None]:
    """The first non-empty ``pick`` from an option-name answer, and its language.

    Tries the car's market (from basic data) with the caller's languages first
    and the market's own language last, then the German market, where the
    configurator lives, then the other markets that speak the car's market's
    language, since a market's data can lack a model it sold. Returns
    ``([], None)`` when no market knows the model.
    """

    own = (country or "").lower()
    spoken = _MARKET_LANGUAGE.get(own)
    kin = [m for m, lang in _MARKET_LANGUAGE.items() if spoken and lang == spoken]
    markets = [c for c in dict.fromkeys([own, "de", *kin]) if c]
    for market in markets:
        wanted = [*languages, _MARKET_LANGUAGE.get(market, "")]
        for language in [lang for lang in dict.fromkeys(wanted) if lang]:
            url = (
                f"{names['base_url']}/localisations/overridden-vehicle-data/sources/{names['source']}"
                f"/brands/{names['brand']}/countries/{market}/effect-dates/{spec.iso_date}"
                f"/order-dates/{spec.iso_date}/applications/{names['application']}"
                f"/models/{spec.model}/options/languages/{language}"
            )
            status, body = await _get(session, url, headers=names["headers"])
            if status != 200:
                continue
            try:
                found = pick(json.loads(body))
            except ValueError:
                continue
            if found:
                return found, language
    return [], None


async def async_render(
    session: aiohttp.ClientSession,
    raw_basic_data: Mapping[str, Any],
    settings: Mapping[str, Any] | None = None,
    run_sync: Callable[..., Awaitable[Any]] | None = None,
    languages: Sequence[str] = (),
    extras: bool = True,
    upholstery: str | None = None,
) -> Render:
    """Fetch everything for one car: spins, interior, top view, equipment, option pictures.

    Only the plain turntable must succeed; the rest is added when BMW has it.
    ``settings`` (from :func:`async_fetch_settings`) can be passed in to share
    one lookup across several cars of the same brand. ``run_sync`` runs the
    image work off the event loop (Home Assistant passes
    ``hass.async_add_executor_job``); without it, it runs inline.
    ``languages`` are tried first for the equipment names. ``extras=False``
    stops after the plain turntable (about 5 s rather than about a minute), for
    a settings screen that shouldn't keep the user waiting. ``upholstery`` is
    the code the user picked for the car; without it BMW draws its default.
    """

    spec = spec_from_basic_data(raw_basic_data, upholstery)
    found = settings or await async_fetch_settings(session, spec.site)
    cosy = found["cosy"]
    semaphore = asyncio.Semaphore(_CONCURRENCY)
    # Outlining a frame decodes it (about 8 MB): two at a time keeps that small
    # while it overlaps the rest of the download.
    outlining = asyncio.Semaphore(2)

    async def run(func: Callable[..., Any], *args: Any) -> Any:
        try:
            if run_sync is not None:
                return await run_sync(func, *args)
            return func(*args)
        except (OSError, ValueError) as err:  # an image Pillow cannot read
            raise ConfiguratorError("no_render", f"unreadable image: {err}") from err

    async def image(url: str) -> bytes | None:
        async with semaphore:
            status, body = await _get(session, url)
        return body if status == 200 else None

    def query(*extra: tuple[str, str]) -> str:
        return urlencode(
            [
                ("options", spec.sorted_options),
                ("effectdate", spec.effect_date),
                ("hub", cosy["hub"]),
                ("imagetype", "PNG"),
                *extra,
            ]
        )

    async def links(
        endpoint: str, collection: str, brand: str, *extra: tuple[str, str]
    ) -> Any | None:
        url = (
            f"{cosy['base_url']}/image-urls/{endpoint}/mandators/{cosy['mandator']}"
            f"/collections/{collection}/brands/{brand}/models/{spec.model}?{query(*extra)}"
        )
        status, body = await _get(session, url, headers=cosy["headers"])
        if status in (401, 403):
            raise ConfiguratorError("unavailable", f"image service refused the key ({status})")
        if status == 400:
            # Our request is wrong, not the brand: the other brand would be too.
            raise ConfiguratorError("no_render", f"image service refused the request: {_why(body)}")
        if status != 200:
            _LOGGER.debug(
                "Configurator: %s %s/%s answered %s", collection, brand, spec.model, status
            )
            return None
        try:
            return json.loads(body)
        except ValueError as err:
            raise ConfiguratorError("unavailable", "image service answer is not JSON") from err

    async def spin(
        brand: str,
        *extra: tuple[str, str],
        background: str = "TRANSPARENT",
        screen: bool = False,
        unless: bytes | None = None,
        outlines: list[Any] | None = None,
    ) -> list[bytes] | None:
        answer = await links("dynamic-images", _SPIN, brand, ("background", background), *extra)
        urls = frame_urls(answer) if answer else []
        # The placeholder brand returns links that all 404: one probe decides it.
        first = await image(urls[0]) if urls else None
        if first is None:
            return None
        if screen and await run(is_mosaic, first):
            return None
        if unless is not None and await run(same_picture, first, unless):
            return None

        async def fetch(url: str, data: bytes | None = None) -> tuple[bytes | None, Any]:
            # With ``outlines``, each frame's outline (for the spin's crop box)
            # is found as soon as it arrives, while the others still download.
            if data is None:
                data = await image(url)
            if data is None or outlines is None:
                return data, None
            async with outlining:
                return data, await run(frame_box, data)

        got = await asyncio.gather(fetch(urls[0], first), *(fetch(u) for u in urls[1:]))
        if any(data is None for data, _outline in got):
            raise ConfiguratorError("no_render", "some frames are missing")
        if outlines is not None:
            outlines.extend(outline for _data, outline in got)
        return [data for data, _outline in got if data is not None]

    for brand in spec.brands:
        outlines: list[Any] = []
        frames = await spin(brand, screen=True, outlines=outlines)
        if frames is None:
            _LOGGER.debug("Configurator: %s/%s draws only placeholders", brand, spec.model)
            continue
        render: Render = await run(build_spin, frames, None, outlines)
        crop = render.crop
        if not extras:
            return replace(render, brand=brand)
        extras_found: dict[str, Any] = {"brand": brand}
        try:
            # BMW draws some cars the same with the lights on (a 2019 330i). The
            # first frame is head-on, lamps in view: when it matches the plain
            # spin's, the rest would too, and the car gets no lights spin.
            variant = await spin(brand, ("lightson", "true"), unless=frames[0])
            if variant is None:
                _LOGGER.debug("Configurator: no lights spin for %s", spec.model)
            else:
                extras_found["lights"] = (await run(build_spin, variant, crop)).spin
        except ConfiguratorError as err:
            _LOGGER.debug("Configurator: no lights spin for %s: %s", spec.model, err)
        try:
            switches, background = _NIGHT_SCENE[spec.site]
            variant = await spin(brand, *switches, background=background)
            if variant:
                night = await run(build_spin, variant, crop, None, render.spin)
                extras_found["night"] = night.spin
        except ConfiguratorError as err:
            _LOGGER.debug("Configurator: no night spin for %s: %s", spec.model, err)
        extras_found.update(await _optional_extras(spec, brand, links, image, run))
        extras_found.update(
            await _option_pictures(
                session, cosy, spec, brand, raw_basic_data.get("countryCode"), image, run
            )
        )
        names = found.get("names")
        if names:
            try:
                equipment, language = await async_fetch_equipment(
                    session, spec, names, raw_basic_data.get("countryCode"), languages
                )
                extras_found.update(equipment=tuple(equipment), equipment_language=language)
            except ConfiguratorError as err:
                _LOGGER.debug("Configurator: no equipment names for %s: %s", spec.model, err)
        return replace(render, **extras_found)
    raise ConfiguratorError("no_render", f"no picture for model {spec.model}")


async def _optional_extras(
    spec: CarSpec,
    brand: str,
    links: Callable[..., Awaitable[Any]],
    image: Callable[[str], Awaitable[bytes | None]],
    run: Callable[..., Awaitable[Any]],
) -> dict[str, Any]:
    """The interior panorama and the top view, when BMW has them for this car."""

    out: dict[str, Any] = {}
    try:
        answer = await links("dynamic-images", _INTERIOR, brand)
        if answer:
            views: dict[str, Any] = answer.get(_INTERIOR) or {}
            block: dict[str, Any] = views.get("res_2000x2000") or {}
            faces_meta = sorted(block.get("images") or [], key=lambda i: i.get("displayOrder", 0))
            faces = [await image(str(f["viewImage"])) for f in faces_meta]
            if len(faces) == 6 and all(faces):
                out["interior"] = await run(build_interior, faces)
    except (ConfiguratorError, KeyError, TypeError, AttributeError) as err:
        _LOGGER.debug("Configurator: no interior for %s: %s", spec.model, err)
    try:
        answer = await links("dynamic-named-images", _TOP, brand)
        views = (answer or {}).get(_TOP) or {}
        block = cast(dict[str, Any], views.get("desktop") or next(iter(views.values()), {}))
        for named in block.get("namedImages") or []:
            for item in named.get("images") or []:
                if (item.get("distinctionParameters") or {}).get("POV") == "TOP":
                    data = await image(str(item["viewImage"]))
                    if data:  # BMWs answer with a placeholder 404 here
                        out["top"] = await run(build_top, data)
    except (ConfiguratorError, KeyError, TypeError, AttributeError) as err:
        _LOGGER.debug("Configurator: no top view for %s: %s", spec.model, err)
    return out


async def _option_pictures(
    session: aiohttp.ClientSession,
    cosy: Mapping[str, Any],
    spec: CarSpec,
    brand: str,
    country: Any,
    image: Callable[[str], Awaitable[bytes | None]],
    run: Callable[..., Awaitable[Any]],
) -> dict[str, Any]:
    """A small picture of each option BMW has one for, laid out in one sheet."""

    market = str(country or "").strip().lower()
    query = urlencode(
        [
            ("effectdate", spec.effect_date),
            ("hub", cosy["hub"]),
            ("imagetype", "webp"),
            ("options", spec.sorted_options),
            *([("params.market", market)] if market else []),
        ]
    )
    url = (
        f"{cosy['base_url']}/image-urls/static-images/mandators/{cosy['mandator']}"
        f"/collections/{_OPTIONS}/brands/{brand}/models/{spec.model}/options?{query}"
    )

    async def first_real(code: str, links: Sequence[str]) -> tuple[str, bytes] | None:
        for link in links:
            try:
                data = await image(link)
            except ConfiguratorError:
                data = None
            if data:  # anything but a 200 is BMW's logo placeholder
                return code, data
        return None

    try:
        status, body = await _get(session, url, headers=cosy["headers"])
        if status != 200:
            _LOGGER.debug("Configurator: option pictures for %s answered %s", spec.model, status)
            return {}
        candidates = option_image_urls(json.loads(body))
        found = await asyncio.gather(
            *(first_real(code, candidates[code]) for code in spec.options if code in candidates)
        )
        pictures = [picture for picture in found if picture]
        if not pictures:
            return {}
        sheet, codes = await run(build_option_sheet, pictures)
    except (ConfiguratorError, ValueError) as err:
        _LOGGER.debug("Configurator: no option pictures for %s: %s", spec.model, err)
        return {}
    return {"options": sheet, "option_codes": tuple(codes)}
