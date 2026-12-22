"""Pictures from BMW's configurator: the request, the fallbacks, the spin.

No network: a tiny fake session answers the configurator page, its settings
file, the image service and the frames the way BMW's servers do, including the
wrong-brand trap (links that all return a placeholder with HTTP 404).
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import tarfile

import pytest
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw

from .conftest import load_module

CONF = load_module("configurator")
IMG = load_module("configurator_images")

I5 = {
    "brand": "BMW",
    "modelKey": "71HH",
    "colourCodeRaw": "C4P",
    "constructionDate": "2025-09-26T00:00:00.000+0000",
    "fullSAList": "0230,0248,02PA,0337",
}


def test_spec_from_basic_data_builds_configurator_codes():
    spec = CONF.spec_from_basic_data(I5)
    assert spec.site == "bmw"
    assert spec.brands == ("bmwCar", "bmwi")
    assert spec.model == "71HH"
    assert spec.options == ("P0C4P", "S0230", "S0248", "S02PA", "S0337")
    assert spec.effect_date == "20250926"


def test_bmw_i_and_mini_pick_their_brand_order_and_site():
    assert CONF.spec_from_basic_data({**I5, "brand": "BMWi"}).brands == ("bmwi", "bmwCar")
    mini = CONF.spec_from_basic_data({**I5, "brand": "MINI"})
    assert (mini.site, mini.brands) == ("mini", ("mini",))


def test_junk_codes_are_dropped_not_sent():
    spec = CONF.spec_from_basic_data(
        {**I5, "colourCodeRaw": "", "fullSAList": " 0337 ,,x,TOOLONG,02pa"}
    )
    assert spec.options == ("S0337", "S02PA")


def test_the_older_spelling_of_paint_and_options_is_read_too():
    # A 2021 X3 sends ``colourCodeRAW`` and ``saList`` (#277); read as
    # nothing, the car was drawn in BMW's default paint with no equipment.
    g08 = {k: v for k, v in I5.items() if k not in ("colourCodeRaw", "fullSAList")}
    spec = CONF.spec_from_basic_data(
        {**g08, "modelKey": "7X41", "colourCodeRAW": "A90", "saList": "01VE,02PA"}
    )
    assert spec.options == ("P0A90", "S01VE", "S02PA")


def test_a_code_the_car_lists_twice_is_sent_once_in_the_cars_order():
    spec = CONF.spec_from_basic_data({**I5, "fullSAList": "0337,0258,0337,08S4"})
    assert spec.options == ("P0C4P", "S0337", "S0258", "S08S4")
    assert spec.sorted_options == "P0C4P,S0258,S0337,S08S4"


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ({**I5, "brand": "BMW Motorrad"}, "unsupported"),
        ({**I5, "brand": "Rolls-Royce"}, "unsupported"),
        ({**I5, "brand": None}, "unsupported"),
        ({**I5, "modelKey": None}, "no_data"),
        ({**I5, "constructionDate": ""}, "no_data"),
    ],
)
def test_cars_the_configurator_cannot_draw_say_why(raw, reason):
    with pytest.raises(CONF.ConfiguratorError) as err:
        CONF.spec_from_basic_data(raw)
    assert err.value.reason == reason


def test_settings_file_is_found_in_the_page():
    html = "<link rel=preload href=`${base}/de_DE/settings.bb566ca8.json`>"
    assert CONF.settings_path(html) == "settings.bb566ca8.json"
    assert CONF.settings_path("<html>nothing here</html>") is None


def test_a_changed_settings_file_is_unavailable_not_a_crash():
    with pytest.raises(CONF.ConfiguratorError) as err:
        CONF.cosy_settings({"APP": {"backend": {}}})
    assert err.value.reason == "unavailable"


def _frame(x: int, color=(200, 30, 40)) -> bytes:
    """A 960x540 transparent frame with a 300x100 'car' whose left edge is ``x``."""

    image = Image.new("RGBA", (960, 540), (0, 0, 0, 0))
    image.paste(Image.new("RGBA", (300, 100), (*color, 255)), (x, 300))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _stamped(frame: bytes, comment: str) -> bytes:
    """``frame`` saved again with a PNG comment, as BMW dates each picture it draws."""

    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Comment", comment)
    out = io.BytesIO()
    Image.open(io.BytesIO(frame)).save(out, "PNG", pnginfo=info)
    return out.getvalue()


def _on_studio(frame: bytes, studio=(16, 16, 16)) -> bytes:
    """``frame`` flattened onto BMW's opaque night studio."""

    car = Image.open(io.BytesIO(frame)).convert("RGBA")
    out = Image.new("RGBA", car.size, (*studio, 255))
    out.alpha_composite(car)
    data = io.BytesIO()
    out.save(data, "PNG")
    return data.getvalue()


def _mosaic_frame(seed: int = 0) -> bytes:
    """BMW's stand-in for a car it can't draw: an SUV shape in flat 20 px blocks."""

    rng = __import__("random").Random(seed)
    image = Image.new("RGBA", (960, 540), (0, 0, 0, 0))
    for x in range(100, 500, 20):
        for y in range(160, 340, 20):
            grey = rng.randrange(70, 200)
            tint = (grey, grey + rng.randrange(0, 40), grey + rng.randrange(0, 40), 255)
            image.paste(Image.new("RGBA", (20, 20), tint), (x, y))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _textured_frame() -> bytes:
    """A car in paint with grain and shading, as every real render has."""

    rng = __import__("random").Random(1)
    image = Image.new("RGBA", (960, 540), (0, 0, 0, 0))
    car = Image.new("RGBA", (400, 150))
    car.putdata(
        [
            (240 - y // 3 + rng.randrange(0, 4), 240 - y // 3, 236 - y // 3, 255)
            for y in range(150)
            for _x in range(400)
        ]
    )
    image.paste(car, (200, 250))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_bmws_pixelated_stand_in_is_told_from_a_car():
    # Issue #132: BMW answers some keys it has no car for with HTTP 200 frames
    # of a blocky grey SUV. A flat shape (one colour) and a real car are not it.
    assert IMG.is_mosaic(_mosaic_frame())
    assert not IMG.is_mosaic(_frame(200))
    assert not IMG.is_mosaic(_textured_frame())
    empty = io.BytesIO()
    Image.new("RGBA", (960, 540), (0, 0, 0, 0)).save(empty, "PNG")
    assert not IMG.is_mosaic(empty.getvalue())


def _ext(render) -> str:
    return {"image/avif": "avif", "image/webp": "webp", "image/png": "png"}[render.frame_type]


def test_the_spin_is_a_tar_of_frames_cropped_alike_with_the_paint_and_the_still():
    frames = [_frame(200 + 4 * i) for i in range(36)]
    render = IMG.build_spin(frames)
    width, height = IMG.FRAME_SIZE
    assert render.frames == 36
    assert (render.frame_width, render.frame_height) == (width, height) == (1280, 720)
    with tarfile.open(fileobj=io.BytesIO(render.spin)) as tar:
        members = tar.getmembers()
    ext = _ext(render)
    assert [m.name for m in members] == [f"{i:02d}.{ext}" for i in range(36)]
    spin = IMG.spin_frames(render.spin)
    first, last = (Image.open(io.BytesIO(spin[i])) for i in (0, 35))
    assert first.size == last.size == (width, height)
    assert first.mode == "RGBA"
    # The car fills the frame once cropped, and the corners stay transparent.
    box = first.getchannel("A").getbbox()
    assert box[2] - box[0] > width * 0.5
    assert first.getpixel((2, 2))[3] == 0
    # One box for the whole spin: the car moves across it as BMW drew it.
    assert last.getchannel("A").getbbox()[0] > box[0]
    assert render.paint == "#c81e28"
    still = Image.open(io.BytesIO(render.still))
    # The still is a PNG of one frame at the spin's size, not of BMW's source.
    assert (still.format, still.mode, still.size) == ("PNG", "RGBA", (width, height))


def test_the_spin_tar_is_the_same_bytes_for_the_same_frames():
    frames = [_frame(200 + 4 * i) for i in range(12)]
    first, again = IMG.build_spin(frames), IMG.build_spin(frames)
    assert first.spin == again.spin
    with tarfile.open(fileobj=io.BytesIO(first.spin)) as tar:
        members = tar.getmembers()
    # Plain ustar, no dates or owners: nothing a card's small reader trips on.
    assert all(
        (m.mtime, m.uid, m.gid, m.uname, m.mode) == (0, 0, 0, "", 0o644) and m.isfile()
        for m in members
    )
    assert first.spin[257:262] == b"ustar"


def test_a_spin_is_drawn_one_frame_at_a_time(monkeypatch):
    # The whole turntable as one 7680x4320 image peaked at 1.3 GB on a Pi 4,
    # most of it in the encoder: nothing larger than a frame is ever encoded.
    sizes = []
    save = IMG._save

    def spy(image, **kwargs):
        sizes.append(image.size)
        return save(image, **kwargs)

    monkeypatch.setattr(IMG, "_save", spy)
    IMG.build_spin([_frame(200 + 4 * i) for i in range(36)])
    assert sizes == [IMG.FRAME_SIZE] * 36


def test_the_spin_is_built_from_the_1920_px_frames():
    # BMW answers every size at once, smallest first; the 1280 px frames need
    # the 1920 px source (the car alone is about 1700 px wide there).
    views = {
        size: {"images": [{"viewImage": f"{size}/{i}", "displayOrder": i} for i in (1, 0)]}
        for size in ("mobile", "tablet", "desktop", "desktop_xl")
    }
    assert CONF.frame_urls({"walkaround-360": views}) == ["desktop/0", "desktop/1"]


def _red_line() -> Image.Image:
    # A tail light's thin red line on dark trim: the worst case for halved colour.
    image = Image.new("RGBA", (64, 64), (40, 40, 40, 255))
    ImageDraw.Draw(image).line((31, 0, 31, 63), fill=(220, 20, 20, 255))
    return image


def test_pictures_keep_full_colour_resolution():
    # Lossy WebP halves the colour resolution at any quality (the line comes
    # back near (130, 59, 60)); AVIF 4:4:4 keeps it.
    data, kind = IMG._save(_red_line())
    assert kind == "image/avif" and data[4:12] == b"ftypavif"
    red, green, _blue = Image.open(io.BytesIO(data)).convert("RGB").getpixel((31, 32))
    assert red > 200 and green < 40


def test_pictures_fall_back_to_webp_then_png_without_avif(monkeypatch):
    monkeypatch.delitem(Image.SAVE, "AVIF")
    data, kind = IMG._save(_red_line())
    assert kind == "image/webp" and data[:4] == b"RIFF"
    monkeypatch.delitem(Image.SAVE, "WEBP")
    data, kind = IMG._save(_red_line())
    assert kind == "image/png" and data[:4] == b"\x89PNG"


def test_paint_is_none_without_a_car_in_the_frame():
    empty = Image.new("RGBA", (960, 540), (0, 0, 0, 0))
    assert IMG.paint_color(empty) is None


class _Resp:
    def __init__(self, status: int, body: bytes) -> None:
        self.status, self._body = status, body

    async def read(self) -> bytes:
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeBmw:
    """Answers like configure.bmw.de and prod.cosy.bmw.cloud do."""

    def __init__(
        self, draws: str = "bmwi", key_ok: bool = True, mosaic: str = "", lights: bool = True
    ) -> None:
        self.draws, self.key_ok, self.calls = draws, key_ok, []
        # Whether the lights-on spin differs; some cars BMW draws the same.
        self.lights = lights
        # A brand name whose frames come back as BMW's pixelated stand-in.
        self.mosaic = mosaic

    def get(self, url: str, **kwargs):
        self.calls.append(url)
        if url.endswith("/de_DE/model-ranges"):
            return _Resp(200, b"... /de_DE/settings.abc123.json ...")
        if url.endswith("/de_DE/settings.abc123.json"):
            cosy = {
                "baseUrl": "https://cosy.test",
                "mandator": "connext-bmw",
                "hub": "HUB",
                "headers": {"x-api-key": "k"},
            }
            return _Resp(200, json.dumps({"APP": {"backend": {"settingsCosy": cosy}}}).encode())
        if "/image-urls/" in url:
            if not self.key_ok:
                return _Resp(403, b"{}")
            options = parse_qs(urlsplit(url).query).get("options", [""])[0].split(",")
            if options != sorted(set(options)):
                refused = {
                    "errorCode": "INVALID_PARAMETER_VALUE",
                    "errorMessage": "options is not sorted",
                }
                return _Resp(400, json.dumps(refused).encode())
            brand = re.search(r"/brands/([^/]+)/", url).group(1)
            # Both night scenes come back on an opaque studio, not transparent.
            scene = "night" if "nightview=true" in url or "background=night" in url else "img"
            if scene == "img" and "lightson=true" in url:
                scene = "lights"
            images = [{"viewImage": f"https://cosy.test/{scene}/{brand}/{i}"} for i in range(36)]
            # BMW answers every size at once; only the desktop frames are
            # served here, so a render built from the small ones fails.
            small = [{"viewImage": f"https://cosy.test/small/{brand}/{i}"} for i in range(36)]
            body = {"walkaround-360": {"mobile": {"images": small}, "desktop": {"images": images}}}
            return _Resp(200, json.dumps(body).encode())
        if "/img/" in url or "/night/" in url or "/lights/" in url:
            brand, index = url.rsplit("/", 2)[-2:]
            if brand == self.mosaic:
                return _Resp(200, _mosaic_frame(int(index)))
            if brand != self.draws:
                return _Resp(404, b"placeholder png")
            lit = "/lights/" in url and self.lights
            frame = _frame(200 + int(index), (230, 40, 50) if lit else (200, 30, 40))
            if "/lights/" in url:
                # BMW stamps every PNG with the moment it drew it.
                frame = _stamped(frame, "CREATED:06.12.2026 22:36:35")
            if "/night/" in url:
                frame = _on_studio(frame)
            return _Resp(200, frame)
        return _Resp(404, b"")


def test_render_falls_back_to_the_other_brand_name_like_the_configurator():
    session = _FakeBmw(draws="bmwi")
    render = asyncio.run(CONF.async_render(session, I5))
    assert render.brand == "bmwi"
    assert render.frames == 36
    # The placeholder brand cost one probe, not 36 downloads.
    assert sum("/img/bmwCar/" in c for c in session.calls) == 1
    image_call = next(c for c in session.calls if "/image-urls/" in c)
    assert "background=TRANSPARENT" in image_call
    assert "effectdate=20250926" in image_call
    assert "options=P0C4P%2CS0230" in image_call


def test_render_without_any_drawable_brand_is_no_render():
    with pytest.raises(CONF.ConfiguratorError) as err:
        asyncio.run(CONF.async_render(_FakeBmw(draws="nobody"), I5))
    assert err.value.reason == "no_render"


def test_bmws_stand_in_is_no_picture_so_the_official_one_stays():
    session = _FakeBmw(draws="nobody", mosaic="bmwCar")
    with pytest.raises(CONF.ConfiguratorError) as err:
        asyncio.run(CONF.async_render(session, I5))
    assert err.value.reason == "no_render"
    # Told from its first frame, like the 404 placeholder.
    assert sum("/img/bmwCar/" in c for c in session.calls) == 1


def test_a_car_drawn_under_the_other_brand_name_still_draws_past_a_stand_in():
    render = asyncio.run(CONF.async_render(_FakeBmw(draws="bmwi", mosaic="bmwCar"), I5))
    assert render.brand == "bmwi"


def test_a_car_listing_its_options_out_of_order_still_draws():
    # Issue #130: an F40 118i reports its codes unsorted; BMW refuses that.
    session = _FakeBmw(draws="bmwCar")
    raw = {**I5, "fullSAList": "0710,0258,0337,0258"}
    render = asyncio.run(CONF.async_render(session, raw))
    assert render.brand == "bmwCar"
    image_call = next(c for c in session.calls if "/image-urls/" in c)
    assert "options=P0C4P%2CS0258%2CS0337%2CS0710&" in image_call


def test_a_refused_request_says_why_and_skips_the_other_brand(monkeypatch):
    session = _FakeBmw(draws="bmwi")
    monkeypatch.setattr(CONF.CarSpec, "sorted_options", property(lambda spec: "S0337,S0258"))
    with pytest.raises(CONF.ConfiguratorError) as err:
        asyncio.run(CONF.async_render(session, I5))
    assert err.value.reason == "no_render"
    assert "options is not sorted" in str(err.value)
    assert sum("/image-urls/" in c for c in session.calls) == 1


def test_a_refused_key_is_unavailable():
    with pytest.raises(CONF.ConfiguratorError) as err:
        asyncio.run(CONF.async_render(_FakeBmw(key_ok=False), I5))
    assert err.value.reason == "unavailable"


# --- Everything beyond the plain spin ----------------------------------------

NAMES = {
    "P0C4P": {
        "optionType": "paint",
        "displayTypeId": "1",
        "phrases": {"longDescription": "M Brooklyn Grey metallic"},
    },
    "S0230": {
        "optionType": "other",
        "displayTypeId": "2",
        "phrases": {"longDescription": "EU-specific  equipment"},
    },
    "S0337": {
        "optionType": "package",
        "displayTypeId": "1",
        "phrases": {"longDescription": "M Sport package"},
    },
    "S02PA": {"optionType": "other", "phrases": {}},
}


def test_equipment_keeps_the_cars_order_and_marks_the_technical_codes():
    spec = CONF.spec_from_basic_data(I5)
    items = CONF.equipment_list(NAMES, spec)
    assert [i["code"] for i in items] == ["P0C4P", "S0230", "S0337"]  # S0248 unknown, S02PA unnamed
    assert items[0] == {
        "code": "P0C4P",
        "name": "M Brooklyn Grey metallic",
        "kind": "paint",
        "shown": True,
    }
    assert items[1]["shown"] is False  # displayTypeId 2: BMW's own "technical"
    assert items[1]["name"] == "EU-specific equipment"  # whitespace tidied


def test_interior_faces_are_laid_out_three_by_two():
    faces = []
    for shade in range(6):
        out = io.BytesIO()
        Image.new("RGB", (2000, 2000), (shade * 40, 0, 0)).save(out, "PNG")
        faces.append(out.getvalue())
    sheet = Image.open(io.BytesIO(IMG.build_interior(faces)))
    assert sheet.size == (3 * IMG.FACE_SIZE, 2 * IMG.FACE_SIZE)
    # Face 5 (displayOrder 6) sits bottom right.
    assert abs(sheet.getpixel((int(2.5 * IMG.FACE_SIZE), int(1.5 * IMG.FACE_SIZE)))[0] - 200) < 6
    with pytest.raises(CONF.ConfiguratorError):
        IMG.build_interior(faces[:5])


def test_the_top_view_is_cut_out_and_turned_nose_up():
    # BMW's MINI top view: nose left on a white page, with a white roof stripe
    # inside the car that must stay opaque.
    page = Image.new("RGB", (1920, 1000), (255, 255, 255))
    page.paste(Image.new("RGB", (800, 360), (30, 30, 40)), (500, 320))
    page.paste(Image.new("RGB", (300, 40), (255, 255, 255)), (700, 480))
    page.paste(Image.new("RGB", (40, 360), (200, 0, 0)), (500, 320))  # the nose, red
    out = io.BytesIO()
    page.save(out, "PNG")
    top = Image.open(io.BytesIO(IMG.build_top(out.getvalue()))).convert("RGBA")
    assert top.size == (360, 800)  # cropped to the car, turned upright
    red, green, blue = top.getpixel((180, 5))[:3]
    assert abs(red - 200) < 6 and green < 6 and blue < 6  # nose at the top (lossy)
    assert top.getpixel((180, 400))[3] == 255  # the roof stripe kept
    padded = Image.new("RGBA", (top.width + 2, top.height + 2), (0, 0, 0, 0))
    padded.paste(top, (1, 1))
    assert padded.getpixel((0, 0))[3] == 0


def _tile(color=(20, 60, 160), size=(168, 95)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", size, (*color, 255)).save(out, "PNG")
    return out.getvalue()


class _Timeout:
    async def __aenter__(self):
        raise TimeoutError

    async def __aexit__(self, *exc):
        return False


def _option_links(*codes: str) -> dict:
    """The option-picture answer: two links per code, as BMW sends them."""

    def group(view, code):
        return {
            "distinctionParams": {"VIEW": view},
            "images": [{"viewImage": f"https://cosy.test/opt/{code}/{view}", "imageNumber": 1}],
        }

    block = {
        code: {"imageGroups": [group("tile_wide", code), group("static_wide", code)]}
        for code in codes
    }
    return {"collections": {"unified-sgt-options": {"mobile": block, "desktop": block}}}


# Which link of each code is real: paint is a swatch, packages are photos,
# S0230 has nothing, and S0248's only real picture never answers.
_OPTION_PICTURES = {
    "P0C4P/tile_wide": _tile((90, 90, 100)),
    "S0337/static_wide": _tile((200, 20, 20)),
}


def _refusal(message: str, code: str = "LOC_S_2003") -> _Resp:
    return _Resp(404, json.dumps({"errorCode": code, "errorMessage": message}).encode())


class _Ucp:
    """BMW's option-name service, refusing the way it does (#570).

    ``serves`` lists the markets each source knows; ``models`` maps
    ``(source, market)`` to ``(first date, last date, {language: answer})``.
    BMW checks country, model, date and language in that order.
    """

    def __init__(self, models: dict, serves: dict | None = None) -> None:
        self.models = models
        self.serves = serves or {
            "pcaso": {"nl", "be", "lu", "it", "gb", "ie", "za", "au", "de", "at"},
            "sprint-cus": {"de", "at", "ch", "fr", "es", "pl", "pt", "cz", "se", "mt", "us"},
        }
        self.calls = []

    def answer(self, url: str) -> _Resp:
        source, brand, market, date, application, language = re.search(
            r"/sources/([^/]+)/brands/([^/]+)/countries/([^/]+)/effect-dates/([^/]+)"
            r"/order-dates/[^/]+/applications/([^/]+)/models/[^/]+/options/languages/([^/]+)$",
            url,
        ).groups()
        self.calls.append((source, market, date, language))
        if not re.fullmatch(r"[a-z]{2}", language):
            return _Resp(400, b'{"errorMessage": "Invalid request parameter: language"}')
        if market not in self.serves.get(source, ()):
            return _refusal("Vehicle request failed: The country  does not exist.")
        if (source, market) not in self.models:
            return _refusal(
                "Vehicle request failed: No model with modelCode exists in the datasource."
            )
        first, last, spoken = self.models[source, market]
        if not first <= date <= last:
            return _refusal("Vehicle request failed: Invalid timeslice: Model not available")
        if language not in spoken:
            return _refusal(
                f"No result found in database for (request) parameter(s) country:{market}, "
                f"language:{language}",
                "LOC_B_1013",
            )
        return _Resp(200, json.dumps(spoken[language]).encode())

    def get(self, url: str, **kwargs):
        return self.answer(url)

    def asked(self, source: str, market: str) -> int:
        return sum(1 for s, m, _d, _l in self.calls if (s, m) == (source, market))


_ALWAYS = ("1990-01-01", "2099-12-31")


class _FakeBmwFull(_FakeBmw):
    """Also answers the interior, the top view, the option names and pictures."""

    def __init__(self, names: dict = NAMES, **kwargs) -> None:
        super().__init__(draws="bmwCar", **kwargs)
        # The option-name service: a German-market model, named in German
        # only, in Austria only.
        self.ucp = _Ucp({("sprint-cus", "at"): (*_ALWAYS, {"de": names})})
        self.name_calls = []
        self.option_calls = []

    def get(self, url: str, **kwargs):
        if url.endswith("/de_DE/settings.abc123.json"):
            backend = {
                "settingsCosy": {
                    "baseUrl": "https://cosy.test",
                    "mandator": "connext-bmw",
                    "hub": "HUB",
                    "headers": {"x-api-key": "k"},
                },
                "settingsLocalisation": {
                    "baseUrl": "https://ucp.test",
                    "source": "sprint-cus",
                    "brand": "bmwCar",
                    "application": "connext-sprint",
                    "headers": {"x-api-key": "n"},
                },
            }
            return _Resp(200, json.dumps({"APP": {"backend": backend}}).encode())
        if "/localisations/" in url:
            self.name_calls.append(url)
            return self.ucp.answer(url)
        if "/collections/interior-mixed/" in url:
            faces = [
                {"viewImage": f"https://cosy.test/face/{i}", "displayOrder": 6 - i}
                for i in range(6)
            ]
            return _Resp(
                200, json.dumps({"interior-mixed": {"res_2000x2000": {"images": faces}}}).encode()
            )
        if "/collections/roof-and-mirror-caps/" in url:
            images = [
                {"viewImage": "https://cosy.test/top", "distinctionParameters": {"POV": "TOP"}}
            ]
            body = {
                "roof-and-mirror-caps": {
                    "desktop": {"namedImages": [{"name": "POVS", "images": images}]}
                }
            }
            return _Resp(200, json.dumps(body).encode())
        if url.startswith("https://cosy.test/face/"):
            out = io.BytesIO()
            Image.new("RGB", (100, 100), (90, 90, 90)).save(out, "PNG")
            return _Resp(200, out.getvalue())
        if url == "https://cosy.test/top":
            return _Resp(404, b"placeholder")  # what every BMW gets here
        if "/collections/unified-sgt-options/" in url:
            self.option_calls.append((url, kwargs.get("headers")))
            codes = re.search(r"options=([^&]+)", url).group(1).split("%2C")
            if codes != sorted(codes):
                return _Resp(400, b'{"errorMessage": "options is not sorted"}')
            return _Resp(200, json.dumps(_option_links(*codes)).encode())
        if url.startswith("https://cosy.test/opt/"):
            name = url.removeprefix("https://cosy.test/opt/")
            if name == "S0248/static_wide":
                return _Timeout()
            if name in _OPTION_PICTURES:
                return _Resp(200, _OPTION_PICTURES[name])
            return _Resp(404, _tile((0, 0, 0)))  # the brand logo, with a 404
        return super().get(url, **kwargs)


def test_the_full_fetch_adds_lights_night_interior_and_names():
    session = _FakeBmwFull()
    render = asyncio.run(CONF.async_render(session, {**I5, "countryCode": "AT"}, languages=("en",)))
    assert render.lights and render.night and render.interior
    assert render.top is None  # BMW's placeholder for a BMW
    assert [e["code"] for e in render.equipment] == ["P0C4P", "S0230", "S0337"]
    assert render.equipment_language == "de"
    # Asked in the user's language first, then the market's own.
    languages = [c.rsplit("/", 1)[1] for c in session.name_calls]
    assert languages[0] == "en" and languages[-1] == "de"
    spins = [c for c in session.calls if "/collections/walkaround-360/" in c]
    assert any("lightson=true" in c for c in spins) and any("nightview=true" in c for c in spins)


def test_a_lights_spin_drawn_the_same_as_the_plain_one_is_left_out():
    # BMW ignores lightson for some cars: its first frame, head-on, gives it away
    # (the same pixels, though never the same bytes), so the other 35 are never
    # fetched and the car gets no lights spin.
    session = _FakeBmwFull(lights=False)
    render = asyncio.run(CONF.async_render(session, {**I5, "countryCode": "AT"}, languages=("en",)))
    assert render.lights is None and render.night
    assert sum(c.startswith("https://cosy.test/img/bmwCar/") for c in session.calls) == 36
    assert sum(c.startswith("https://cosy.test/lights/bmwCar/") for c in session.calls) == 1


def test_frames_are_compared_by_their_pixels_not_their_bytes():
    frame = _frame(200)
    assert IMG.same_picture(frame, _stamped(frame, "CREATED:06.12.2026 22:35:55"))
    assert not IMG.same_picture(frame, _frame(201))
    assert not IMG.same_picture(frame, _tile())


_NAMES_SETTINGS = {
    "base_url": "https://ucp.test",
    "source": "sprint-cus",
    "brand": "bmwCar",
    "application": "connext-sprint",
    "headers": {},
}
# The same option, named per language.
DUTCH = {**NAMES, "S0337": {**NAMES["S0337"], "phrases": {"longDescription": "M Sportpakket"}}}
GERMAN = {**NAMES, "S0337": {**NAMES["S0337"], "phrases": {"longDescription": "M Sportpaket"}}}
# A 330i Touring built in September 2019 (#570).
G21 = {
    **I5,
    "modelKey": "6K51",
    "constructionDate": "2019-09-17T00:00:00.000+0000",
    "fullSAList": "0230,0337",  # every code named in NAMES
}


def _equipment(session, raw, country, languages=(), home=None, names=_NAMES_SETTINGS):
    spec = CONF.spec_from_basic_data(raw)
    found, language = asyncio.run(
        CONF.async_fetch_equipment(
            session, spec, names, country, languages, *([home] if home else [])
        )
    )
    return {e["code"]: e["name"] for e in found}, language


def test_a_dutch_car_gets_dutch_names_from_the_source_and_date_that_have_them():
    # Issue #570: the German site's settings name sprint-cus, which has no
    # Dutch market; the Dutch site reads pcaso, which has the model only from
    # December 2020. Before, the car fell through to German names.
    ucp = _Ucp(
        {
            ("pcaso", "nl"): ("2020-12-01", "2022-06-01", {"nl": DUTCH}),
            ("sprint-cus", "de"): (*_ALWAYS, {"de": GERMAN, "en": NAMES}),
        }
    )
    named, language = _equipment(ucp, G21, "NL", ("nl",))
    assert language == "nl" and named["S0337"] == "M Sportpakket"
    assert ucp.asked("sprint-cus", "nl") == 1  # "no such country" holds for every date
    found = [c for c in ucp.calls if c[0] == "pcaso" and c[1] == "nl"][-1]
    assert found[2] == "2021-03-17"  # 18 months on, the nearest date BMW has


def test_hass_regional_language_is_asked_as_bmw_spells_it():
    ucp = _Ucp({("sprint-cus", "de"): (*_ALWAYS, {"de": GERMAN, "en": NAMES})})
    named, language = _equipment(ucp, G21, "DE", ("en-GB",))
    assert language == "en" and named["S0337"] == "M Sport package"
    assert {lang for *_rest, lang in ucp.calls} == {"en"}  # never en-GB, a 400
    assert CONF.bmw_language("pt-BR") == "pt"
    assert CONF.bmw_language("nb") == CONF.bmw_language("nn") == "no"
    assert CONF.bmw_language("") == ""


def test_the_users_language_is_found_in_any_market_that_speaks_it():
    # A car imported from France into the Netherlands: France has the model
    # only in French, the Netherlands names it in Dutch.
    ucp = _Ucp(
        {
            ("sprint-cus", "fr"): (*_ALWAYS, {"fr": NAMES}),
            ("pcaso", "nl"): (*_ALWAYS, {"nl": DUTCH}),
        }
    )
    named, language = _equipment(ucp, G21, "FR", ("nl",))
    assert language == "nl" and named["S0337"] == "M Sportpakket"


def test_after_the_users_language_english_comes_before_the_markets_own():
    ucp = _Ucp({("sprint-cus", "de"): (*_ALWAYS, {"de": GERMAN, "en": NAMES})})
    assert _equipment(ucp, G21, "DE", ("hu",))[1] == "en"
    assert CONF.name_languages(("hu",), "nl") == ["hu", "en", "nl", "de"]
    assert CONF.name_languages((), "") == ["en", "de"]


def test_the_users_home_market_is_asked_right_after_the_cars():
    assert CONF.name_markets("fr", "de", "be")[:3] == ["de", "be", "lu"]
    assert CONF.name_markets("nl", "", "")[:2] == ["nl", "be"]
    # English: first the markets whose own language it is, then the others.
    english = CONF.name_markets("en", "gb", "")
    assert english.index("au") < english.index("de")
    ucp = _Ucp({("pcaso", "be"): (*_ALWAYS, {"fr": NAMES})}, serves={"pcaso": {"be"}})
    _equipment(ucp, G21, "DE", ("fr",), home="BE")
    assert [m for _s, m, _d, _l in ucp.calls][:4] == ["de", "de", "be", "be"]


def test_a_half_named_answer_does_not_end_the_search():
    # pcaso names a German car only partly in English (#570, finding 6).
    partly = {"P0C4P": NAMES["P0C4P"]}
    ucp = _Ucp(
        {
            ("pcaso", "de"): (*_ALWAYS, {"en": partly}),
            ("sprint-cus", "at"): (*_ALWAYS, {"en": NAMES}),
        }
    )
    named, language = _equipment(
        ucp,
        G21,
        "DE",
        ("en",),
        names={**_NAMES_SETTINGS, "source": "pcaso", "application": "connext"},
    )
    assert language == "en" and len(named) == 3


def test_without_a_full_answer_the_most_names_win():
    ucp = _Ucp(
        {
            ("sprint-cus", "de"): (*_ALWAYS, {"de": {"P0C4P": NAMES["P0C4P"]}}),
            ("sprint-cus", "at"): (*_ALWAYS, {"de": {k: NAMES[k] for k in ("P0C4P", "S0337")}}),
        }
    )
    named, language = _equipment(ucp, G21, "DE", ("de",))
    assert language == "de" and set(named) == {"P0C4P", "S0337"}


def test_names_missing_from_the_cars_market_come_from_one_that_speaks_its_language():
    # Issue #130: the UK has no F40 118i (7K32); Malta lists it in English.
    ucp = _Ucp({("sprint-cus", "mt"): (*_ALWAYS, {"en": NAMES})})
    named, language = _equipment(ucp, {**G21, "modelKey": "7K32"}, "GB", ("en",))
    assert list(named) == ["P0C4P", "S0230", "S0337"] and language == "en"
    assert ucp.calls[-1][:2] == ("sprint-cus", "mt")  # stops at the first full answer


def test_a_mini_asks_pcaso_under_its_own_application():
    mini = {**_NAMES_SETTINGS, "brand": "mini"}
    assert CONF.source_pairs(mini) == [("sprint-cus", "connext-sprint"), ("pcaso", "connext-mini")]
    pcaso = {**mini, "source": "pcaso", "application": "connext-mini"}
    assert CONF.source_pairs(pcaso)[0] == ("pcaso", "connext-mini")
    assert len(CONF.source_pairs(pcaso)) == 2


def test_build_dates_move_by_whole_months():
    assert CONF.shifted_date("2019-09-17", 18) == "2021-03-17"
    assert CONF.shifted_date("2019-01-31", -1) == "2018-12-28"
    assert CONF.shifted_date("2019-12-05", 1) == "2020-01-05"


def test_no_market_knowing_the_model_leaves_the_names_out():
    ucp = _Ucp({})
    assert _equipment(ucp, I5, "FR") == ({}, None)
    # Each source and market asked once: "no such country or model" holds for
    # every language, so English, French and German cost nothing more.
    assert len(ucp.calls) == len({(s, m) for s, m, _d, _l in ucp.calls})


def test_a_search_stays_within_its_budget():
    # No date BMW has, anywhere: every market asks its dates until the budget ends.
    ucp = _Ucp(
        {(s, m): ("1990-01-01", "1990-02-01", {}) for s, ms in _Ucp({}).serves.items() for m in ms}
    )
    assert _equipment(ucp, G21, "NL", ("nl",)) == ({}, None)
    assert len(ucp.calls) <= CONF._SEARCH_BUDGET


def test_an_answer_that_is_no_list_of_options_is_skipped():
    class Odd(_Ucp):
        def answer(self, url):
            super().answer(url)
            return _Resp(200, b"not json")

    assert _equipment(Odd({}), G21, "DE", ("de",)) == ({}, None)
    assert CONF.named_share(["no", "dict"], CONF.spec_from_basic_data(G21)) == 0.0
    assert (
        CONF.named_share(
            NAMES, CONF.spec_from_basic_data({**G21, "fullSAList": "", "colourCodeRaw": ""})
        )
        == 1.0
    )


# --- The upholstery the user picks -------------------------------------------

# A model's option names, upholstery included: BMW calls it ``fabric``.
FABRICS = {
    **NAMES,
    "FMAMU": {
        "optionType": "fabric",
        "displayTypeId": "1",
        "phrases": {"longDescription": "Leder Vernasca  Mokka Dekorsteppung (SW)"},
    },
    "FKHKC": {"optionType": "fabric", "phrases": {"longDescription": "Sensatec perf Cognac"}},
    "FEHAT": {
        "optionType": "fabric",
        "phrases": {"shortDescription": "Stoff 'Hevelius' Anthrazit"},
    },
    "FNONE": {"optionType": "fabric", "phrases": {}},
    "S0X12": {"optionType": "fabric", "phrases": {"longDescription": "Not an upholstery code"}},
}


class _Down:
    """A configurator that doesn't answer at all."""

    def __init__(self) -> None:
        self.calls = []

    def get(self, url: str, **kwargs):
        self.calls.append(url)
        return _Resp(503, b"")


def test_the_picked_upholstery_is_sent_with_the_paint_and_options():
    # BMW's basic data has no upholstery, so the configurator draws its default
    # interior unless the user picks the car's own.
    spec = CONF.spec_from_basic_data(I5, "fmamu")
    assert spec.options == ("P0C4P", "FMAMU", "S0230", "S0248", "S02PA", "S0337")
    assert spec.sorted_options == "FMAMU,P0C4P,S0230,S0248,S02PA,S0337"


@pytest.mark.parametrize("junk", [None, "", "default", "MAMU", "FMAMUX", "S0337", "F-AMU"])
def test_anything_but_an_upholstery_code_is_left_out(junk):
    assert CONF.spec_from_basic_data(I5, junk).options == CONF.spec_from_basic_data(I5).options


def test_a_models_upholstery_is_offered_by_name():
    assert CONF.upholstery_choices(FABRICS) == [
        ("FMAMU", "Leder Vernasca Mokka Dekorsteppung (SW)"),  # whitespace tidied
        ("FKHKC", "Sensatec perf Cognac"),
        ("FEHAT", "Stoff 'Hevelius' Anthrazit"),
    ]  # FNONE has no name, S0X12 is no upholstery code
    assert CONF.upholstery_choices(["not", "names"]) == []
    assert CONF.upholstery_choices({"FMAMU": "?", "FKHKC": {"optionType": "fabric"}}) == []


def test_a_car_is_offered_its_models_upholstery_from_its_market():
    session = _FakeBmwFull(names=FABRICS)
    choices = asyncio.run(
        CONF.async_upholstery(session, {**I5, "countryCode": "AT"}, languages=("en",))
    )
    assert [code for code, _name in choices] == ["FMAMU", "FKHKC", "FEHAT"]
    # Asked like the equipment names: the user's language first, then the market's.
    languages = [c.rsplit("/", 1)[1] for c in session.name_calls]
    assert languages[0] == "en" and languages[-1] == "de"


class _Slow(_FakeBmwFull):
    """A name service that answers, but far too late."""

    class _Late(_Resp):
        async def read(self) -> bytes:
            await asyncio.sleep(60)
            return b"{}"

    def get(self, url: str, **kwargs):
        if "/localisations/" in url:
            return self._Late(200, b"")
        return super().get(url, **kwargs)


def test_a_slow_name_service_offers_no_upholstery_in_time():
    # The screen waits for one car's list, never for BMW's 30 s per request.
    found = asyncio.run(
        CONF.async_upholstery(_Slow(names=FABRICS), {**I5, "countryCode": "AT"}, timeout=0.05)
    )
    assert found == []


class _OddSettings(_FakeBmwFull):
    """A settings file in a shape we don't know."""

    def get(self, url: str, **kwargs):
        if url.endswith("/de_DE/settings.abc123.json"):
            return _Resp(200, json.dumps({"APP": {"backend": ["changed"]}}).encode())
        return super().get(url, **kwargs)


def test_an_unknown_answer_offers_no_upholstery_instead_of_failing():
    assert asyncio.run(CONF.async_upholstery(_OddSettings(names=FABRICS), I5)) == []


@pytest.mark.parametrize(
    "raw", [{}, {**I5, "brand": "BMW Motorrad"}, {**I5, "constructionDate": None}]
)
def test_a_car_the_configurator_cannot_draw_is_offered_no_upholstery(raw):
    session = _FakeBmwFull(names=FABRICS)
    assert asyncio.run(CONF.async_upholstery(session, raw)) == []
    assert session.calls == session.name_calls == []


def test_no_upholstery_is_offered_when_bmw_does_not_say():
    # The configurator down, or a settings file without the name service: the
    # choice is an extra, so there is simply nothing to offer.
    assert asyncio.run(CONF.async_upholstery(_Down(), I5)) == []
    assert asyncio.run(CONF.async_upholstery(_FakeBmw(), I5)) == []
    assert asyncio.run(CONF.async_upholstery(_FakeBmwFull(), {**I5, "countryCode": "AT"})) == []


def test_the_picked_upholstery_reaches_every_picture_and_the_equipment():
    session = _FakeBmwFull(names=FABRICS)
    render = asyncio.run(
        CONF.async_render(session, {**I5, "countryCode": "AT"}, upholstery="FMAMU")
    )
    spins = [c for c in session.calls if "/collections/walkaround-360/" in c]
    assert spins and all("options=FMAMU%2CP0C4P%2C" in c for c in spins)
    assert all("options=FMAMU%2CP0C4P%2C" in url for url, _headers in session.option_calls)
    # Listed in the Equipment view after the paint, under BMW's own name.
    assert [e["code"] for e in render.equipment] == ["P0C4P", "FMAMU", "S0230", "S0337"]


def test_the_night_spin_is_cut_out_so_the_card_draws_the_backdrop():
    render = asyncio.run(CONF.async_render(_FakeBmwFull(), I5))
    nights, days = IMG.spin_frames(render.night), IMG.spin_frames(render.spin)
    assert sorted(nights) == sorted(days) == list(range(36))
    night = Image.open(io.BytesIO(nights[0])).convert("RGBA")
    day = Image.open(io.BytesIO(days[0])).convert("RGBA")
    assert night.size == day.size
    # BMW's black studio is gone where the plain spin has no car...
    assert night.getpixel((2, 2))[3] == 0
    # ...and the car itself stays, frame for frame.
    box = day.getchannel("A").getbbox()
    middle = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
    assert night.getpixel(middle)[3] == 255


def test_a_mini_is_asked_for_its_own_night_scene():
    class FakeMini(_FakeBmwFull):
        def __init__(self) -> None:
            super().__init__()
            self.draws = "mini"

    session = FakeMini()
    render = asyncio.run(CONF.async_render(session, {**I5, "brand": "MINI"}))
    assert render.night
    night_calls = [c for c in session.calls if "/walkaround-360/" in c and "night" in c]
    # MINI's configurator lights the car in its night scene; nightview would
    # leave it a dark shadow.
    assert night_calls and all(
        "background=night" in c and "lightson=true" in c and "nightview" not in c
        for c in night_calls
    )


def test_a_stencil_without_transparency_leaves_the_night_spin_alone():
    white = io.BytesIO()
    Image.new("RGBA", (64, 36), (255, 255, 255, 255)).save(white, "PNG")
    night = Image.new("RGBA", (64, 36), (16, 16, 16, 255))
    assert IMG.cut_out(night, white.getvalue()) is night
    assert night.getchannel("A").getextrema() == (255, 255)


def test_the_full_fetch_keeps_only_real_option_pictures():
    session = _FakeBmwFull()
    render = asyncio.run(CONF.async_render(session, {**I5, "countryCode": "GB"}))
    # S0230's links are both placeholders and S0248's never answers: left out.
    assert render.option_codes == ("P0C4P", "S0337")
    sheet = Image.open(io.BytesIO(render.options)).convert("RGBA")
    assert sheet.size == (IMG.OPTION_COLUMNS * 168, 95)

    def near(pixel, rgb):  # WebP is lossy
        return all(abs(a - b) < 8 for a, b in zip(pixel[:3], rgb, strict=True))

    assert near(sheet.getpixel((10, 10)), (90, 90, 100))  # the paint swatch first
    assert near(sheet.getpixel((168 + 10, 10)), (200, 20, 20))
    assert sheet.getpixel((2 * 168 + 10, 10))[3] == 0  # no logo kept
    ((url, headers),) = session.option_calls
    assert "options=P0C4P%2CS0230%2CS0248%2CS02PA%2CS0337" in url  # sorted
    assert "params.market=gb" in url and "imagetype=webp" in url
    assert "/static-images/mandators/connext-bmw/" in url and "/models/71HH/options?" in url
    assert headers == {"x-api-key": "k"}


def test_missing_option_pictures_never_fail_the_render():
    class NoPictures(_FakeBmwFull):
        def get(self, url: str, **kwargs):
            if "/collections/unified-sgt-options/" in url:
                return _Resp(500, b"")
            return super().get(url, **kwargs)

    render = asyncio.run(CONF.async_render(NoPictures(), I5))
    assert render.frames == 36 and render.options is None and render.option_codes == ()


def test_a_bmw_swatch_is_read_from_its_square_tile():
    # BMW names the paint, wheel and trim swatch tile_square; MINI tile_wide.
    answer = {
        "collections": {
            "unified-sgt-options": {
                "desktop": {
                    "P0C4P": {
                        "imageGroups": [
                            {
                                "distinctionParams": {"VIEW": view},
                                "images": [{"viewImage": f"https://cosy.test/opt/P0C4P/{view}"}],
                            }
                            for view in ("tile_square", "static_wide")
                        ]
                    }
                }
            }
        }
    }
    assert CONF.option_image_urls(answer) == {
        "P0C4P": [
            "https://cosy.test/opt/P0C4P/static_wide",
            "https://cosy.test/opt/P0C4P/tile_square",
        ]
    }


def test_option_links_are_read_per_code_photo_first():
    links = CONF.option_image_urls(_option_links("S0337"))
    assert links == {
        "S0337": [
            "https://cosy.test/opt/S0337/static_wide",
            "https://cosy.test/opt/S0337/tile_wide",
        ]
    }
    for junk in (None, {}, {"collections": {}}, {"collections": {"unified-sgt-options": []}}):
        assert CONF.option_image_urls(junk) == {}
    broken = {
        "collections": {
            "unified-sgt-options": {"desktop": {"S1": None, "S2": {"imageGroups": [1]}}}
        }
    }
    assert CONF.option_image_urls(broken) == {}


def test_option_sheet_fits_odd_sizes_and_skips_unreadable_pictures():
    sheet, codes = IMG.build_option_sheet(
        [("A", _tile()), ("B", b"not an image"), ("C", _tile(size=(336, 95)))], columns=2
    )
    assert codes == ["A", "C"]
    image = Image.open(io.BytesIO(sheet)).convert("RGBA")
    assert image.size == (2 * 168, 95)
    assert image.getpixel((168 + 84, 2))[3] == 0  # halved to 168x47, centred
    assert image.getpixel((168 + 84, 47))[3] == 255
    with pytest.raises(CONF.ConfiguratorError):
        IMG.build_option_sheet([("B", b"junk")])


def test_the_quick_fetch_stops_after_the_plain_spin():
    session = _FakeBmwFull()
    render = asyncio.run(CONF.async_render(session, I5, extras=False))
    assert render.frames == 36 and render.lights is None and render.equipment == ()
    assert render.options is None and session.option_calls == []
    assert not any("lightson" in c or "interior" in c for c in session.calls)


def test_variant_spins_reuse_the_plain_spins_crop():
    frames = [_frame(200 + 4 * i) for i in range(36)]
    plain = IMG.build_spin(frames)
    dark = [_frame(200 + 4 * i, color=(10, 10, 10)) for i in range(36)]
    assert IMG.build_spin(dark, crop=plain.crop).crop == plain.crop


# --- What BMW answers when something is off ------------------------------------


class _Scripted(_FakeBmwFull):
    """``_FakeBmwFull``, except where ``answers`` names a URL that answers otherwise."""

    def __init__(self, answers, **kwargs) -> None:
        super().__init__(**kwargs)
        self.answers = answers

    def get(self, url: str, **kwargs):
        for matches, response in self.answers:
            if matches(url):
                self.calls.append(url)
                return response
        return super().get(url, **kwargs)


def _has(part: str):
    return lambda url: part in url


def _ends(part: str):
    return lambda url: url.endswith(part)


@pytest.mark.parametrize(
    ("answers", "reason", "says"),
    [
        pytest.param([(_has("model-ranges"), _Resp(500, b""))], "unavailable", "page", id="page"),
        pytest.param(
            [(_ends("settings.abc123.json"), _Resp(500, b""))],
            "unavailable",
            "settings file",
            id="settings-down",
        ),
        pytest.param(
            [(_ends("settings.abc123.json"), _Resp(200, b"<html>"))],
            "unavailable",
            "not JSON",
            id="settings-not-json",
        ),
        pytest.param(
            [(_has("/image-urls/"), _Resp(200, b"<html>"))],
            "unavailable",
            "not JSON",
            id="links-not-json",
        ),
        pytest.param(
            [(_has("/image-urls/"), _Resp(200, b'{"elsewhere": {}}'))],
            "unavailable",
            "unexpected answer",
            id="links-unexpected",
        ),
        pytest.param(
            [(_has("/image-urls/"), _Resp(400, b"Bad Request"))],
            "no_render",
            "refused",
            id="refused-without-a-reason",
        ),
        pytest.param(
            [(_has("/image-urls/"), _Resp(503, b""))],
            "no_render",
            "",
            id="links-down",
        ),
        pytest.param(
            [(_ends("/img/bmwCar/5"), _Resp(404, b""))],
            "no_render",
            "frames are missing",
            id="a-frame-missing",
        ),
        pytest.param(
            [(_ends("/img/bmwCar/0"), _Resp(200, b"not a picture"))],
            "no_render",
            "unreadable image",
            id="an-unreadable-frame",
        ),
    ],
)
def test_the_plain_spin_says_why_it_could_not_be_drawn(answers, reason, says):
    with pytest.raises(CONF.ConfiguratorError) as err:
        asyncio.run(CONF.async_render(_Scripted(answers), I5, extras=False))
    assert err.value.reason == reason
    assert says in str(err.value)


def test_everything_beyond_the_plain_spin_may_fail_without_failing_the_picture():
    session = _Scripted(
        [
            (_has("lightson=true"), _Resp(400, b'{"errorMessage": "no lights"}')),
            (_has("nightview=true"), _Resp(400, b'{"errorMessage": "no night"}')),
            (_has("/localisations/"), _Resp(200, b"<html>")),
            (_has("/collections/interior-mixed/"), _Resp(200, b'{"interior-mixed": []}')),
            (_ends("cosy.test/top"), _Resp(200, b"not a picture")),
        ]
    )
    render = asyncio.run(CONF.async_render(session, {**I5, "countryCode": "AT"}))

    assert render.frames == 36
    assert render.lights is None and render.night is None
    assert render.interior is None and render.top is None
    assert render.equipment == ()


def test_the_pictures_are_made_off_the_event_loop_when_asked():
    ran: list[str] = []

    async def run_sync(func, *args):
        ran.append(func.__name__)
        return func(*args)

    render = asyncio.run(
        CONF.async_render(_FakeBmw(draws="bmwCar"), I5, run_sync=run_sync, extras=False)
    )
    assert render.frames == 36
    assert "build_spin" in ran
    # Each frame's outline is found as it downloads, all before the spin is built.
    outlined = [i for i, name in enumerate(ran) if name == "frame_box"]
    assert len(outlined) == 36 and max(outlined) < ran.index("build_spin")
