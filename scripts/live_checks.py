"""Check the live instance against what the integration promises -- zero BMW quota.

A beta is proven when these pass on the maintainer's Home Assistant, not when
someone remembers to look. Each check is an invariant that holds for every
release (a charge's runs, no overlapping records, no impossible trip, a clean
log), so the list grows with each bug found live instead of living in notes.

    HA_URL=http://<host> HA_TOKEN=<token> python scripts/live_checks.py [--days 7]

The host and token stay out of this repo (it is public): pass them in the
environment. Output names cars ``car1``, ``car2``, never by VIN. Exits 1 on any
FAIL; a WARN is worth a look but can be a real-world oddity.

Only reads: states, the error log, repairs, and the ``get_*`` services, none of
which reach BMW.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "custom_components" / "bavariandata" / "manifest.json"
UPDATE_ENTITY = "update.bavariandata_connect_home_assistant_to_bmw_cardata_update"
LOGGER = "custom_components.bavariandata"
# Warnings and worse; INFO is the startup's ordinary account.
SERIOUS = re.compile(r" (WARNING|ERROR|CRITICAL) \(")

# A drive this fast is a stray position, not a trip (beta.5's jump gate, #407).
MAX_TRIP_KMH = 250.0
# A charge that gained this much and recorded no energy lost its power samples
# (D#180: a MINI's DC charge, 38 -> 100 %, 0 kWh).
SOC_RISE_WITHOUT_ENERGY = 10.0
# Unix seconds and milliseconds from 2001 to 2103: a date shown as a number.
EPOCH_RANGES = ((1e9, 4.2e9), (1e12, 4.2e12))
# An ALL_CAPS token as a state: BMW's raw value, which no label translated.
RAW_TOKEN = re.compile(r"[A-Z][A-Z0-9_\-]{2,}")
UNSET = {"unknown", "unavailable", "None"}
# Entity ids join a VIN to the rest with "_", which \b counts as part of a word.
VIN = re.compile(r"(?<![A-Za-z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Za-z0-9])", re.IGNORECASE)


@dataclass
class Report:
    lines: list[tuple[str, str, str]] = field(default_factory=list)

    def add(self, level: str, check: str, detail: str = "") -> None:
        self.lines.append((level, check, detail))

    @property
    def failed(self) -> bool:
        return any(level == "FAIL" for level, _, _ in self.lines)

    def print(self) -> None:
        for level, check, detail in self.lines:
            print(f"{level:4}  {check}" + (f": {detail}" if detail else ""))
        counts = {
            lvl: sum(1 for x, _, _ in self.lines if x == lvl) for lvl in ("PASS", "WARN", "FAIL")
        }
        print(f"\n{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail")


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _labels(records: list[dict[str, Any]]) -> Callable[[Any], str]:
    order: dict[str, str] = {}
    for record in records:
        vin = str(record.get("vin"))
        order.setdefault(vin, f"car{len(order) + 1}")
    return lambda vin: order.get(str(vin), "car?")


def _per_car(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    cars: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        if _when(record.get("start")) is not None:
            cars.setdefault(str(record.get("vin")), []).append(record)
    for rows in cars.values():
        rows.sort(key=lambda r: _when(r["start"]))  # type: ignore[arg-type, return-value]
    return cars


def _stamp(record: dict[str, Any]) -> str:
    start = _when(record.get("start"))
    return start.strftime("%Y-%m-%d %H:%M") if start else "?"


def check_sessions(report: Report, sessions: list[dict[str, Any]], since: datetime) -> None:
    label = _labels(sessions)
    overlaps, single_run, bad_window, no_energy, mixless = [], [], [], [], []
    for vin, rows in _per_car(sessions).items():
        for before, after in zip(rows, rows[1:], strict=False):
            end = _when(before.get("end"))
            if end is not None and end > _when(after["start"]):  # type: ignore[operator]
                overlaps.append(f"{label(vin)} {_stamp(before)} / {_stamp(after)}")
        recent = [r for r in rows if _when(r["start"]) >= since]  # type: ignore[operator]
        home_mixed = [
            r for r in recent if (r.get("location") or {}).get("zone") and r.get("energy_mix")
        ]
        for row in recent:
            where = f"{label(vin)} {_stamp(row)}"
            # BMW's history gives a charge it never streamed its runs (#484):
            # one is enough, and it has no energy mix to keep.
            imported = row.get("grid_source") == "bmw" and row.get("energy_kwh") is None
            if len(row.get("runs") or []) == 1 and not imported:
                single_run.append(where)
            end = _when(row.get("end"))
            if end is not None and (end < _when(row["start"]) or (row.get("paused_s") or 0) < 0):  # type: ignore[operator]
                bad_window.append(where)
            soc_start, soc_end = row.get("soc_start"), row.get("soc_end")
            energy = (
                row.get("grid_kwh") if row.get("grid_kwh") is not None else row.get("energy_kwh")
            )
            if (
                isinstance(soc_start, int | float)
                and isinstance(soc_end, int | float)
                and soc_end - soc_start >= SOC_RISE_WITHOUT_ENERGY
                and not energy
            ):
                no_energy.append(f"{where} ({soc_start:.0f}->{soc_end:.0f} %)")
            zone = (row.get("location") or {}).get("zone")
            if (
                home_mixed
                and zone
                and not imported
                and len(row.get("runs") or []) > 1
                and not row.get("energy_mix")
            ):
                mixless.append(where)

    _verdict(report, "sessions: no two of one car overlap", overlaps, "FAIL")
    _verdict(report, "sessions: a folded charge has two runs or more", single_run, "FAIL")
    _verdict(report, "sessions: end after start, paused time not negative", bad_window, "FAIL")
    _verdict(report, "sessions: a folded charge at home keeps its energy mix", mixless, "FAIL")
    _verdict(report, "sessions: a charge that gained SoC recorded energy", no_energy, "WARN")


def check_trips(report: Report, trips: list[dict[str, Any]], since: datetime) -> None:
    label = _labels(trips)
    overlaps, too_fast, nothing = [], [], []
    for vin, rows in _per_car(trips).items():
        for before, after in zip(rows, rows[1:], strict=False):
            end = _when(before.get("end"))
            if end is not None and end > _when(after["start"]):  # type: ignore[operator]
                overlaps.append(f"{label(vin)} {_stamp(before)} / {_stamp(after)}")
        for row in rows:
            start, end = _when(row["start"]), _when(row.get("end"))
            if start < since or end is None:  # type: ignore[operator]
                continue
            km = row.get("distance_km") or 0.0
            hours = (end - start).total_seconds() / 3600  # type: ignore[operator]
            where = f"{label(vin)} {_stamp(row)} ({km} km)"
            if km > 1 and (hours <= 0 or km / hours > MAX_TRIP_KMH):
                too_fast.append(where)
            if hours > 0.05 and km <= 0:
                nothing.append(where)

    _verdict(report, "trips: no two of one car overlap", overlaps, "FAIL")
    _verdict(report, f"trips: none faster than {MAX_TRIP_KMH:.0f} km/h", too_fast, "FAIL")
    _verdict(report, "trips: a drive of minutes has a distance", nothing, "WARN")


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def check_states(report: Report, states: list[dict[str, Any]]) -> None:
    """What every entity of ours shows: a state Home Assistant can read as meant.

    Our entities are the ones with a ``descriptor`` attribute; a BMW field's
    descriptor starts with ``vehicle.``, a derived sensor's is its own key.
    Findings name the descriptor, never the entity id (it can hold a VIN).
    """

    epoch, bad_time, off_options, raw, no_cluster = [], [], [], [], []
    for state in states:
        attrs = state.get("attributes") or {}
        descriptor = attrs.get("descriptor")
        value = str(state.get("state"))
        if not isinstance(descriptor, str) or value in UNSET:
            continue
        where = f"{descriptor} = {value[:40]}"
        number = _number(value)
        # BMW's Unix seconds (or milliseconds) shown as a bare number (D#433).
        if (
            number is not None
            and not attrs.get("unit_of_measurement")
            and any(low <= number <= high for low, high in EPOCH_RANGES)
        ):
            epoch.append(where)
        if attrs.get("device_class") == "timestamp" and _when(value) is None:
            bad_time.append(where)
        options = attrs.get("options")
        if isinstance(options, list) and value not in options:
            off_options.append(where)
        # A BMW token nobody translated: an enum the catalogue did not document.
        if RAW_TOKEN.fullmatch(value):
            raw.append(where)
        # The card groups by these; only an unavailable entity may lack them.
        if descriptor.startswith("vehicle.") and not (
            attrs.get("cluster") and attrs.get("category")
        ):
            no_cluster.append(descriptor)

    _verdict(report, "states: no Unix time shown as a bare number", epoch, "FAIL")
    _verdict(report, "states: every timestamp reads as a date", bad_time, "FAIL")
    _verdict(report, "states: every enum state is one of its options", off_options, "FAIL")
    _verdict(report, "states: no raw BMW token left untranslated", raw, "WARN")
    _verdict(report, "states: every BMW field has its cluster and category", no_cluster, "FAIL")


def check_foreign_log(report: Report, log: str, states: list[dict[str, Any]]) -> None:
    """Home Assistant's own warnings about our entities.

    They come from HA's loggers, not ours ("Updating state for sensor.x took",
    an invalid unit, the recorder refusing a state), so the error-log check
    above misses them. The loader's note on every custom integration is not one.
    """

    ours = {
        str(s.get("entity_id"))
        for s in states
        if isinstance((s.get("attributes") or {}).get("descriptor"), str)
    }
    found = []
    for line in log.splitlines():
        if f"[{LOGGER}" in line or not SERIOUS.search(line) or "[homeassistant.loader]" in line:
            continue
        if "bavariandata" in line or any(entity in line for entity in ours):
            found.append(VIN.sub("***", line)[:160])
    _verdict(report, "error log: nothing from Home Assistant about our entities", found, "WARN")


def _verdict(report: Report, check: str, found: list[str], level: str) -> None:
    if found:
        report.add(
            level, check, "; ".join(found[:5]) + (f" (+{len(found) - 5})" if len(found) > 5 else "")
        )
    else:
        report.add("PASS", check)


async def _repairs(session: aiohttp.ClientSession, url: str, token: str) -> list[dict[str, Any]]:
    async with session.ws_connect(url.replace("http", "ws", 1) + "/api/websocket") as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": token})
        await ws.receive_json()
        await ws.send_json({"id": 1, "type": "repairs/list_issues"})
        reply = await ws.receive_json()
    return [
        i for i in reply.get("result", {}).get("issues", []) if i.get("domain") == "bavariandata"
    ]


async def main(days: int) -> int:
    url, token = os.environ.get("HA_URL", "").rstrip("/"), os.environ.get("HA_TOKEN", "")
    if not url or not token:
        print("Set HA_URL and HA_TOKEN (see the docstring).", file=sys.stderr)
        return 2
    since = datetime.now(UTC) - timedelta(days=days)
    report = Report()
    headers = {"Authorization": f"Bearer {token}"}
    async with aiohttp.ClientSession(
        headers=headers, timeout=aiohttp.ClientTimeout(total=60)
    ) as http:

        async def get(path: str) -> Any:
            async with http.get(url + path) as response:
                response.raise_for_status()
                return (
                    await response.json()
                    if "json" in response.content_type
                    else await response.text()
                )

        async def service(name: str) -> dict[str, Any]:
            async with http.post(
                f"{url}/api/services/bavariandata/{name}?return_response", json={}
            ) as response:
                response.raise_for_status()
                return (await response.json()).get("service_response") or {}

        wanted = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
        installed = str(
            (await get(f"/api/states/{UPDATE_ENTITY}"))["attributes"].get("installed_version")
        )
        level = "PASS" if installed.lstrip("v") == wanted else "WARN"
        report.add(
            level, "installed build is this tree's version", f"live {installed}, tree {wanted}"
        )

        # Our own loggers only: HA's loader notes every custom integration.
        log = str(await get("/api/error_log"))
        errors = [
            line for line in log.splitlines() if f"[{LOGGER}" in line and SERIOUS.search(line)
        ]
        _verdict(
            report, "error log: nothing from the integration", [e[:160] for e in errors], "FAIL"
        )
        states = await get("/api/states")
        check_foreign_log(report, log, states)
        check_states(report, states)

        issues = await _repairs(http, url, token)
        report.add(
            "WARN" if issues else "PASS",
            "repairs: none open",
            ", ".join(i.get("translation_key") or i.get("issue_id", "?") for i in issues),
        )

        check_sessions(
            report, (await service("get_charging_sessions")).get("sessions") or [], since
        )
        check_trips(report, (await service("get_trips")).get("trips") or [], since)

    report.print()
    return 1 if report.failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7, help="how far back the record checks look")
    sys.exit(asyncio.run(main(parser.parse_args().days)))
