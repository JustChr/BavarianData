"""Draw a car's configurator pictures with this tree's configurator.py, without Home Assistant.

For working on the hero picture (the 360° spin, the lights-on and night spins,
the interior, the top view, the equipment list) in the site's card demo. It
asks BMW's online configurator, not CarData: no account, no quota. It loads
``custom_components/bavariandata/configurator.py`` of the checkout it lives in
(that module imports nothing from the package), so running it from two
checkouts compares their code.

Everything goes to ``site/public/demo/local/``, which is gitignored (as all of
``public/demo/`` is): a car's pictures and data stay on your machine.

1. Describe the car once, in ``local/car.json``::

       HA_URL=http://<host>:8123 HA_TOKEN=<token> \\
           python site/scripts/render_spin.py --from-ha image.<car>

   reads the car's image entity (its picture; the entity ID follows the car's
   device name, e.g. ``image.car_330i``), takes its ``vehicle_basic_data_raw``
   attribute and keeps
   only the fields ``configurator.py`` reads (no VIN). ``--upholstery FMAH7``
   adds the upholstery picked under Configure (basic data has none). Or write
   it by hand: ``{"basic_data": {"brand": "BMW", "modelKey": "…",
   "constructionDate": "2024-01-31", "colourCodeRaw": "…", "saList": "…,…",
   "countryCode": "DE"}, "upholstery": null}``.

2. Draw::

       python site/scripts/render_spin.py            # everything, ~30 s
       python site/scripts/render_spin.py --quick    # the plain spin only, ~5 s

   It writes the pictures the integration would store, and ``spin.json``: the
   image entity's attributes as ``image.py`` sets them, each path a file next
   to it. ``--name X`` draws under another file prefix and leaves the others;
   ``spin.json`` always describes the newest run. The last line is the
   process's peak resident memory (Linux, macOS), the number to compare when
   changing how the pictures are built.

3. ``cd site && npm run dev``: on the dev server only, the demo car takes the
   attributes in ``spin.json`` (``localPictures`` in ``src/demo/runtime.ts``),
   and the card's ``auth/sign_path`` answers with the local file. The dev
   server also adds an Equipment tab (``CardDemo.astro``). Reload the page
   after a new run; restart the dev server after changing the card (``www/``),
   which ``prepare.mjs`` copies only at start. Without ``spin.json`` the demo
   is the published one.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import resource
import sys
import time
from pathlib import Path
from typing import Any

import aiohttp

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site" / "public" / "demo" / "local"
PARTS = ("lights", "night", "interior", "top", "options")
# The raw basic data fields configurator.py reads (spec_from_basic_data, the
# equipment names' country, the model's name); nothing that names the car.
BASIC_FIELDS = (
    "brand",
    "modelKey",
    "modelName",
    "constructionDate",
    "colourCodeRaw",
    "colourCodeRAW",
    "fullSAList",
    "saList",
    "countryCode",
)


def _configurator() -> Any:
    # configurator.py imports nothing from the package, so it loads on its own.
    path = ROOT / "custom_components" / "bavariandata" / "configurator.py"
    spec = importlib.util.spec_from_file_location("bd_configurator", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _ext(data: bytes) -> str:
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return ".avif"
    if data[:4] == b"RIFF":
        return ".webp"
    return ".png"


def _peak_rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 1024 / (1024 if sys.platform == "darwin" else 1)  # bytes on macOS, KB on Linux


async def _from_ha(entity_id: str, upholstery: str | None, out: Path) -> None:
    url, token = os.environ.get("HA_URL", "").rstrip("/"), os.environ.get("HA_TOKEN", "")
    if not url or not token:
        sys.exit("Set HA_URL and HA_TOKEN (a long-lived access token) for --from-ha.")
    async with (
        aiohttp.ClientSession(headers={"Authorization": f"Bearer {token}"}) as http,
        http.get(f"{url}/api/states/{entity_id}") as response,
    ):
        if response.status == 404:
            sys.exit(f"No entity {entity_id}: look up the car's image.* entity in HA.")
        response.raise_for_status()
        state = await response.json()
    raw = state.get("attributes", {}).get("vehicle_basic_data_raw")
    if not raw:
        sys.exit(
            f"{entity_id} has no vehicle_basic_data_raw attribute: pick the car's image entity."
        )
    car = {
        "basic_data": {k: raw[k] for k in BASIC_FIELDS if raw.get(k) not in (None, "")},
        "upholstery": upholstery,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "car.json").write_text(json.dumps(car, indent=1, ensure_ascii=False))
    print(f"Wrote {out / 'car.json'}: {', '.join(car['basic_data'])}")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=OUT, help="folder of car.json and the output")
    parser.add_argument("--name", default="local", help="file name prefix (default: local)")
    parser.add_argument("--language", default="en", help="tried first for the equipment names")
    parser.add_argument("--quick", action="store_true", help="the plain spin only")
    parser.add_argument(
        "--from-ha",
        metavar="ENTITY",
        help="write car.json from this image entity (HA_URL, HA_TOKEN)",
    )
    parser.add_argument("--upholstery", help="with --from-ha: the upholstery code, e.g. FMAH7")
    args = parser.parse_args()

    if args.from_ha:
        await _from_ha(args.from_ha, args.upholstery, args.out)
        return
    car_file = args.out / "car.json"
    if not car_file.is_file():
        sys.exit(f"No {car_file}: make it first with --from-ha (see --help).")

    cfg = _configurator()
    car = json.loads(car_file.read_text())
    start = time.monotonic()
    async with aiohttp.ClientSession() as session:
        render = await cfg.async_render(
            session,
            car["basic_data"],
            run_sync=asyncio.to_thread,
            languages=(args.language,),
            extras=not args.quick,
            upholstery=car.get("upholstery"),
        )
    took = time.monotonic() - start

    name = args.name
    stems = {name, f"{name}_still", *(f"{name}_{p}" for p in PARTS)}
    for old in args.out.iterdir():
        stem = old.stem.rsplit("_s", 1)[0] if old.stem[-3:-1] == "_s" else old.stem
        if stem in stems and old.suffix in (".avif", ".webp", ".png"):
            old.unlink()

    def sheets(stem: str, data: tuple[bytes, ...]) -> dict[str, bytes]:
        # As image.py names them: the first sheet bare, then _s1, _s2...
        return {stem if n == 0 else f"{stem}_s{n}": sheet for n, sheet in enumerate(data)}

    files = sheets(name, render.sheets)
    for p in PARTS:
        value = getattr(render, p)
        if value:
            files.update(
                sheets(f"{name}_{p}", value) if isinstance(value, tuple) else {f"{name}_{p}": value}
            )
    written = {}
    for stem, data in files.items():
        path = args.out / f"{stem}{_ext(data)}"
        path.write_bytes(data)
        written[stem] = path.name
    (args.out / f"{name}_still.png").write_bytes(render.still)

    # The image entity's attributes as image.py's extra_state_attributes builds
    # them (keep the two in step), each path a file here.
    spin = {
        "path": written[name],
        "columns": render.columns,
        "rows": render.rows,
        "frames": render.frames,
        "frame_width": render.frame_width,
        "frame_height": render.frame_height,
    }
    count = len(render.sheets)

    def paths(stem: str) -> list[str]:
        return [written[stem], *(written[f"{stem}_s{n}"] for n in range(1, count))]

    if count > 1:
        spin["paths"] = paths(name)
        spin["sheet_frames"] = render.sheet_frames
    for part in ("lights", "night"):
        if f"{name}_{part}" in written:
            spin[f"{part}_path"] = written[f"{name}_{part}"]
            if count > 1 and f"{name}_{part}_s{count - 1}" in written:
                spin[f"{part}_paths"] = paths(f"{name}_{part}")
    attrs: dict[str, Any] = {"entity_picture": f"{name}_still.png", "configurator_spin": spin}
    if f"{name}_interior" in written:
        attrs["configurator_interior"] = {
            "path": written[f"{name}_interior"],
            "columns": 3,
            "rows": 2,
            "faces": ["down", "front", "back", "up", "left", "right"],
        }
    if f"{name}_top" in written:
        attrs["configurator_top"] = {"path": written[f"{name}_top"]}
    if render.paint:
        attrs["paint_color"] = render.paint
    if render.equipment:
        attrs["equipment"] = list(render.equipment)
        attrs["equipment_language"] = render.equipment_language
    if render.options and f"{name}_options" in written:
        attrs["configurator_options"] = {
            "path": written[f"{name}_options"],
            "index": {code: n for n, code in enumerate(render.option_codes)},
            "columns": cfg.OPTION_COLUMNS,
            "rows": -(-len(render.option_codes) // cfg.OPTION_COLUMNS),
        }
    (args.out / "spin.json").write_text(json.dumps(attrs, indent=1, ensure_ascii=False))

    print(
        f"{render.brand}: {render.frames} frames of {render.frame_width}x{render.frame_height}"
        f" in {len(render.sheets)} sheets of {render.columns}x{render.rows},"
        f" {render.sprite_type}, {took:.1f} s"
    )
    for file in written.values():
        print(f"  {file:28} {(args.out / file).stat().st_size // 1024:6} KB")
    print(f"  {name + '_still.png':28} {len(render.still) // 1024:6} KB")
    print(f"Peak resident memory: {_peak_rss_mb():.0f} MB")


if __name__ == "__main__":
    asyncio.run(main())
