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
* Option names come per market, source and language (#570). An option code
  means the same everywhere, so the search picks the language first (the
  user's, English, the car's market's, German) and asks every market that
  names options in it: the car's, the user's home, then the rest. Each market's
  configurator reads one of two sources (``sprint-cus`` or ``pcaso``), and the
  German site's settings name only one, so both are tried. A market keeps a
  model only for the months it sold it ("Invalid timeslice"), so other build
  dates are tried too. The UK has no F40 118i (7K32), which Malta lists in
  English (#130). BMW checks country, model, date and language in that order,
  so a refusal of the first three holds for every language.
* HA's regional tags (``en-GB``, ``pt-BR``) are refused with HTTP 400: only
  the language part is sent, and Norwegian is ``no``.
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
import json
import logging
import re
from dataclasses import dataclass, replace
from typing import Any, cast
from collections.abc import Awaitable, Callable, Mapping, Sequence
from urllib.parse import urlencode

import aiohttp

from .configurator_images import (
    ConfiguratorError,
    Render,
    build_interior,
    build_option_sheet,
    build_spin,
    build_top,
    frame_box,
    is_mosaic,
    same_picture,
)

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
# The option pictures: BMW's own tile size, laid out in one sheet.
_OPTIONS = "unified-sgt-options"
_OPTION_VIEWS = ("static_wide", "tile_wide", "tile_square")
_CONCURRENCY = 6
# The languages each market names options in, its own first. English after
# the own language only where BMW names (nearly) every option in it; a market
# that answers English with few or no names would only cost requests.
_MARKET_LANGUAGES: dict[str, tuple[str, ...]] = {
    "gb": ("en",),
    "ie": ("en",),
    "mt": ("en",),
    "cy": ("en",),
    "za": ("en",),
    "us": ("en",),
    "ca": ("en",),
    "au": ("en",),
    "de": ("de", "en"),
    "at": ("de", "en"),
    "ch": ("de", "fr", "it", "en"),
    "li": ("de",),
    "lu": ("fr", "de"),
    "be": ("fr", "nl", "de"),
    "fr": ("fr",),
    "it": ("it",),
    "es": ("es",),
    "nl": ("nl",),
    "pl": ("pl", "en"),
    "pt": ("pt",),
    "cz": ("cs", "en"),
    "se": ("sv", "en"),
    "dk": ("da",),
    "no": ("no",),
    "fi": ("fi",),
}
# HA language codes BMW spells differently (it has no Bokmål or Nynorsk).
_LANGUAGE_ALIASES = {"nb": "no", "nn": "no"}
# The option-name service keeps its data in more than one source, and each
# market's configurator reads one of them (#570). The German site's settings
# name one pair; the others are tried after it, since a market or a build year
# one source lacks the other may have. The application differs per brand.
_SOURCES: dict[str, tuple[tuple[str, str], ...]] = {
    "bmwCar": (("sprint-cus", "connext-sprint"), ("pcaso", "connext")),
    "bmwi": (("sprint-cus", "connext-sprint"), ("pcaso", "connext")),
    "mini": (("sprint-cus", "connext-sprint"), ("pcaso", "connext-mini")),
}
# An answer naming this share of the car's codes ends the search; below it the
# best one found is kept and the search goes on.
_ENOUGH_NAMED = 0.9
# A market keeps a model only for the months it sold it: on "Invalid
# timeslice" the build date is moved by these months, nearest first.
_DATE_STEPS = (6, -6, 12, -12, 18, -18, 24, -24, 30, -30, 36, -36)
# Requests one search may spend per language, and in all. The services cost
# no quota, but the Upholstery screen waits for the answer.
_LANGUAGE_BUDGET = 24
_SEARCH_BUDGET = 64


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
    home: str | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Name the car's options in the first language BMW names them in.

    ``home`` is the user's own country (HA's), asked right after the car's
    market. Returns ``([], None)`` when no market knows the model (see
    ``_first_named``).
    """

    return await _first_named(
        session,
        spec,
        names,
        country,
        languages,
        lambda answer: equipment_list(answer, spec),
        home,
    )


async def async_fetch_upholstery(
    session: aiohttp.ClientSession,
    spec: CarSpec,
    names: Mapping[str, Any],
    country: str | None,
    languages: Sequence[str] = (),
    home: str | None = None,
) -> list[tuple[str, str]]:
    """The upholstery the car's model comes in, named by the first market that knows it."""

    found, _language = await _first_named(
        session, spec, names, country, languages, upholstery_choices, home
    )
    return found


async def async_upholstery(
    session: aiohttp.ClientSession,
    raw_basic_data: Mapping[str, Any],
    languages: Sequence[str] = (),
    timeout: float = UPHOLSTERY_TIMEOUT,
    home: str | None = None,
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
                session, spec, names, raw_basic_data.get("countryCode"), languages, home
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
    home: str | None = None,
) -> tuple[list[T], str | None]:
    """``pick`` from the best option-name answer, and its language.

    Languages in order (:func:`name_languages`), and for each the markets that
    name options in it (:func:`name_markets`), each in every known source
    (:func:`source_pairs`). The first answer naming at least ``_ENOUGH_NAMED``
    of the car's codes ends the search; otherwise the one naming the most is
    kept. Returns ``([], None)`` when no market knows the model.
    """

    own = (country or "").lower()
    search = _NameSearch(session, spec, names)
    best: tuple[float, list[T], str | None] = (0.0, [], None)
    for language in name_languages(languages, own):
        search.language_spent = 0
        for market in name_markets(language, own, (home or "").lower()):
            for pair in source_pairs(names):
                answer = await search.ask(pair, market, language)
                found = pick(answer) if answer is not None else []
                if not found:
                    continue
                share = named_share(answer, spec)
                if share >= _ENOUGH_NAMED:
                    return found, language
                if share > best[0] or not best[1]:
                    best = (share, found, language)
    return best[1], best[2]


def bmw_language(tag: str) -> str:
    """HA's language tag as BMW's service takes it: ``en-GB`` -> ``en``, ``nb`` -> ``no``."""

    base = re.split(r"[-_]", str(tag or "").strip().lower(), maxsplit=1)[0]
    return _LANGUAGE_ALIASES.get(base, base)


def name_languages(languages: Sequence[str], market: str) -> list[str]:
    """The languages to ask in: the caller's, English, the car's market's, German."""

    own = _MARKET_LANGUAGES.get(market, ())[:1]
    wanted = [*(bmw_language(lang) for lang in languages), "en", *own, "de"]
    return [lang for lang in dict.fromkeys(wanted) if lang]


def name_markets(language: str, own: str, home: str) -> list[str]:
    """The markets to ask in ``language``: the car's, the user's home, then the
    markets whose own language it is, then those that also name options in it."""

    first = [m for m, spoken in _MARKET_LANGUAGES.items() if spoken[0] == language]
    also = [m for m, spoken in _MARKET_LANGUAGES.items() if language in spoken[1:]]
    return [m for m in dict.fromkeys([own, home, *first, *also]) if m]


def source_pairs(names: Mapping[str, Any]) -> list[tuple[str, str]]:
    """``(source, application)`` pairs: the settings file's, then the other known ones."""

    named = (str(names["source"]), str(names["application"]))
    return list(dict.fromkeys([named, *_SOURCES.get(str(names["brand"]), ())]))


def shifted_date(iso: str, months: int) -> str:
    """``YYYY-MM-DD`` moved by whole months (the day kept, at most the 28th)."""

    year, month, day = (int(part) for part in iso.split("-"))
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}-{min(day, 28):02d}"


def named_share(answer: Any, spec: CarSpec) -> float:
    """The share of the car's codes an option-name answer names."""

    if not isinstance(answer, Mapping):
        return 0.0
    if not spec.options:
        return 1.0
    return len(equipment_list(answer, spec)) / len(spec.options)


class _NameSearch:
    """One car's requests to the option-name service, and what BMW said.

    BMW checks country, model, build date and language in that order, so its
    first three refusals hold for every language: a source and market that has
    no such country or model, or no date in reach, is not asked again, and one
    whose date was found is asked at that date.
    """

    def __init__(
        self, session: aiohttp.ClientSession, spec: CarSpec, names: Mapping[str, Any]
    ) -> None:
        self.session, self.spec, self.names = session, spec, names
        self.dead: set[tuple[tuple[str, str], str]] = set()
        self.dates: dict[tuple[tuple[str, str], str], str] = {}
        self.spent = 0
        self.language_spent = 0

    def _url(self, pair: tuple[str, str], market: str, date: str, language: str) -> str:
        source, application = pair
        return (
            f"{self.names['base_url']}/localisations/overridden-vehicle-data/sources/{source}"
            f"/brands/{self.names['brand']}/countries/{market}/effect-dates/{date}"
            f"/order-dates/{date}/applications/{application}"
            f"/models/{self.spec.model}/options/languages/{language}"
        )

    async def ask(self, pair: tuple[str, str], market: str, language: str) -> Any | None:
        """The parsed answer of one source and market in ``language``, or None."""

        key = (pair, market)
        if key in self.dead:
            return None
        build = self.spec.iso_date
        dates = (
            [self.dates[key]]
            if key in self.dates
            else [
                build,
                *(shifted_date(build, months) for months in _DATE_STEPS),
            ]
        )
        for date in dates:
            if self.spent >= _SEARCH_BUDGET or self.language_spent >= _LANGUAGE_BUDGET:
                return None
            self.spent += 1
            self.language_spent += 1
            url = self._url(pair, market, date, language)
            status, body = await _get(self.session, url, headers=self.names["headers"])
            if status == 200:
                self.dates[key] = date
                try:
                    return json.loads(body)
                except ValueError:
                    return None
            why = _why(body).lower()
            if "invalid timeslice" in why:
                continue
            if "no result found" in why:  # the date is right, the language isn't
                self.dates[key] = date
            elif "no model" in why or ("country" in why and "not exist" in why):
                self.dead.add(key)
            return None
        self.dead.add(key)  # no date in reach knows the model here
        return None


async def async_render(
    session: aiohttp.ClientSession,
    raw_basic_data: Mapping[str, Any],
    settings: Mapping[str, Any] | None = None,
    run_sync: Callable[..., Awaitable[Any]] | None = None,
    languages: Sequence[str] = (),
    extras: bool = True,
    upholstery: str | None = None,
    home: str | None = None,
) -> Render:
    """Fetch everything for one car: spins, interior, top view, equipment, option pictures.

    Only the plain turntable must succeed; the rest is added when BMW has it.
    ``settings`` (from :func:`async_fetch_settings`) can be passed in to share
    one lookup across several cars of the same brand. ``run_sync`` runs the
    image work off the event loop (Home Assistant passes
    ``hass.async_add_executor_job``); without it, it runs inline.
    ``languages`` are tried first for the equipment names, ``home`` (the
    user's country) right after the car's own market. ``extras=False``
    stops after the plain turntable (about 5 s rather than about a minute), for
    a settings screen that shouldn't keep the user waiting. ``upholstery`` is
    the code the user picked for the car; without it BMW draws its default.
    """

    spec = spec_from_basic_data(raw_basic_data, upholstery)
    found = settings or await async_fetch_settings(session, spec.site)
    fetch = _Fetch(session, spec, found["cosy"], run_sync)
    for brand in spec.brands:
        outlines: list[Any] = []
        frames = await fetch.spin(brand, screen=True, outlines=outlines)
        if frames is None:
            _LOGGER.debug("Configurator: %s/%s draws only placeholders", brand, spec.model)
            continue
        render: Render = await fetch.run(build_spin, frames, None, outlines)
        if not extras:
            return replace(render, brand=brand)
        country = raw_basic_data.get("countryCode")
        found_extras = await _render_extras(fetch, brand, render, frames[0], country)
        found_extras.update(
            await _named_equipment(fetch, found.get("names"), country, languages, home)
        )
        return replace(render, **found_extras)
    raise ConfiguratorError("no_render", f"no picture for model {spec.model}")


class _Fetch:
    """One render's requests to the image service, and the limits they share."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        spec: CarSpec,
        cosy: Mapping[str, Any],
        run_sync: Callable[..., Awaitable[Any]] | None,
    ) -> None:
        self.session = session
        self.spec = spec
        self.cosy = cosy
        self._run_sync = run_sync
        self._downloads = asyncio.Semaphore(_CONCURRENCY)
        # Outlining a frame decodes it (about 8 MB): two at a time keeps that small
        # while it overlaps the rest of the download.
        self._outlining = asyncio.Semaphore(2)

    async def run(self, func: Callable[..., Any], *args: Any) -> Any:
        """Run image work off the event loop when Home Assistant gave a way to."""

        try:
            if self._run_sync is not None:
                return await self._run_sync(func, *args)
            return func(*args)
        except (OSError, ValueError) as err:  # an image Pillow cannot read
            raise ConfiguratorError("no_render", f"unreadable image: {err}") from err

    async def image(self, url: str) -> bytes | None:
        """One picture, or ``None`` when BMW has none there."""

        async with self._downloads:
            status, body = await _get(self.session, url)
        return body if status == 200 else None

    def _query(self, *extra: tuple[str, str]) -> str:
        return urlencode(
            [
                ("options", self.spec.sorted_options),
                ("effectdate", self.spec.effect_date),
                ("hub", self.cosy["hub"]),
                ("imagetype", "PNG"),
                *extra,
            ]
        )

    async def links(
        self, endpoint: str, collection: str, brand: str, *extra: tuple[str, str]
    ) -> Any | None:
        """The image service's links for one collection, or ``None`` if it has none."""

        cosy, spec = self.cosy, self.spec
        url = (
            f"{cosy['base_url']}/image-urls/{endpoint}/mandators/{cosy['mandator']}"
            f"/collections/{collection}/brands/{brand}/models/{spec.model}?{self._query(*extra)}"
        )
        status, body = await _get(self.session, url, headers=cosy["headers"])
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
        self,
        brand: str,
        *extra: tuple[str, str],
        background: str = "TRANSPARENT",
        screen: bool = False,
        unless: bytes | None = None,
        outlines: list[Any] | None = None,
    ) -> list[bytes] | None:
        """Every frame of one turntable, or ``None`` when BMW draws none for it.

        ``screen`` refuses a mosaic placeholder, ``unless`` a spin whose first
        frame is that picture. With ``outlines``, each frame's outline is added
        to it, in frame order.
        """

        answer = await self.links(
            "dynamic-images", _SPIN, brand, ("background", background), *extra
        )
        urls = frame_urls(answer) if answer else []
        # The placeholder brand returns links that all 404: one probe decides it.
        first = await self.image(urls[0]) if urls else None
        if first is None:
            return None
        if screen and await self.run(is_mosaic, first):
            return None
        if unless is not None and await self.run(same_picture, first, unless):
            return None
        outline = outlines is not None
        got = await asyncio.gather(
            self._frame(urls[0], first, outline), *(self._frame(u, None, outline) for u in urls[1:])
        )
        if any(data is None for data, _outline in got):
            raise ConfiguratorError("no_render", "some frames are missing")
        if outlines is not None:
            outlines.extend(found for _data, found in got)
        return [data for data, _outline in got if data is not None]

    async def _frame(self, url: str, data: bytes | None, outline: bool) -> tuple[bytes | None, Any]:
        """One frame, and with ``outline`` its outline for the spin's crop box.

        The outline is found as soon as the frame arrives, while the others
        still download.
        """

        if data is None:
            data = await self.image(url)
        if data is None or not outline:
            return data, None
        async with self._outlining:
            return data, await self.run(frame_box, data)


async def _render_extras(
    fetch: _Fetch, brand: str, render: Render, head_on: bytes, country: Any
) -> dict[str, Any]:
    """The lights and night spins, interior, top view and option pictures."""

    spec = fetch.spec
    found: dict[str, Any] = {"brand": brand}
    try:
        # BMW draws some cars the same with the lights on (a 2019 330i). The
        # first frame is head-on, lamps in view: when it matches the plain
        # spin's, the rest would too, and the car gets no lights spin.
        variant = await fetch.spin(brand, ("lightson", "true"), unless=head_on)
        if variant is None:
            _LOGGER.debug("Configurator: no lights spin for %s", spec.model)
        else:
            found["lights"] = (await fetch.run(build_spin, variant, render.crop)).spin
    except ConfiguratorError as err:
        _LOGGER.debug("Configurator: no lights spin for %s: %s", spec.model, err)
    try:
        switches, background = _NIGHT_SCENE[spec.site]
        variant = await fetch.spin(brand, *switches, background=background)
        if variant:
            night = await fetch.run(build_spin, variant, render.crop, None, render.spin)
            found["night"] = night.spin
    except ConfiguratorError as err:
        _LOGGER.debug("Configurator: no night spin for %s: %s", spec.model, err)
    found.update(await _optional_extras(spec, brand, fetch.links, fetch.image, fetch.run))
    found.update(
        await _option_pictures(
            fetch.session, fetch.cosy, spec, brand, country, fetch.image, fetch.run
        )
    )
    return found


async def _named_equipment(
    fetch: _Fetch, names: Any, country: Any, languages: Sequence[str], home: str | None = None
) -> dict[str, Any]:
    """The equipment's names, when the configurator's settings carry the way to them."""

    if not names:
        return {}
    try:
        equipment, language = await async_fetch_equipment(
            fetch.session, fetch.spec, names, country, languages, home
        )
    except ConfiguratorError as err:
        _LOGGER.debug("Configurator: no equipment names for %s: %s", fetch.spec.model, err)
        return {}
    return {"equipment": tuple(equipment), "equipment_language": language}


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
