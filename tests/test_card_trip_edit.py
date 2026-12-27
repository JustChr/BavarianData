"""The trips view's edit mode and the Export button, driven the way taps drive them.

The rules of a merge live in the integration (``history/trip_edit.py``); here
it is what the card asks, what it shows for the answer, and that nothing is
merged or deleted without the question before it.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .card_source import evaluable_card

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

_CARD = evaluable_card()

_HARNESS = r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};
const src = fs.readFileSync(process.argv[1], "utf8");
const Card = new Function(src + "\nreturn BavarianDataCard;")();
const trip = (start, end, from, to, km, more) => ({
  start: `2026-09-08T${start}:00+00:00`, end: `2026-09-08T${end}:00+00:00`,
  start_place: { label: from }, end_place: { label: to }, distance_km: km, ...more,
});
const calls = [], notes = [], downloads = [], shares = [];
const answers = [];
const card = Object.create(Card.prototype);
card.setConfig({ view: "trips" });
card._hass = {
  states: {}, language: "en", locale: { language: "en" }, devices: {},
  callService: (_d, service, data, _t, _n, answer) => {
    calls.push({ service, data, answer });
    const next = answers.shift();
    if (next instanceof Error) return Promise.reject(next);
    return Promise.resolve({ response: next || {} });
  },
};
card.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
card._styles = () => "";
card._resolveDeviceId = () => "device";
card._deviceEntities = () => [];
card._deviceVin = () => "WBS1";
card._deviceEntry = () => "entry1";
card._notify = (m) => notes.push(m);
card._download = (f) => downloads.push(f.filename);
card._trp = {
  vin: "WBS1", entryId: "entry1", trigger: "", month: "2026-09", loading: false,
  trips: [
    trip("18:00", "18:20", "Shop", "Home", 9, { merged_from: 2 }),
    trip("17:00", "17:30", "Work", "Shop", 21),
    trip("07:00", "07:40", "Home", "Work", 30),
  ],
};
card._render = () => { card._sig = null; card._paintTrips("device", []); };
const [LAST, MID, FIRST] = card._trp.trips.map((t) => t.start);
const tick = () => new Promise((r) => setTimeout(r, 0));
const text = () => card.shadowRoot.innerHTML.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const html = () => card.shadowRoot.innerHTML;
(async () => {
  const out = await (async () => { SCRIPT })();
  process.stdout.write(JSON.stringify({ out, calls, notes, downloads, shares }));
})();
"""


def _run(script: str) -> dict:
    proc = subprocess.run(
        [NODE, "-e", _HARNESS.replace("SCRIPT", script), "--", str(_CARD)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _id(clock: str) -> str:
    return f"WBS1-2026-09-08T{clock}:00+00:00"


def test_a_tap_picks_a_trip_only_while_editing() -> None:
    out = _run(
        """
        card._render();
        const before = html();
        card._setTripEdit({});
        const none = html();
        card._pickTrip(LAST);
        return { before, none, one: html(), text: text() };
        """
    )["out"]
    assert 'data-trip-edit="on"' in out["before"] and "data-trip-select" not in out["before"]
    assert "data-trip-select" in out["none"] and 'data-trip="' not in out["none"]
    assert "data-export-open" not in out["none"], "only Done while editing"
    assert "No trips selected" in out["none"] and "data-trip-ask" not in out["none"]
    assert out["one"].count('aria-checked="true"') == 1
    # A merged trip can be taken apart; one trip alone can't be merged.
    assert "Merged from 2 trips." in out["text"]
    assert 'data-trip-do="separate"' in out["one"] and 'data-trip-ask="merge"' not in out["one"]


def test_merging_shows_what_comes_out_before_it_is_done() -> None:
    result = _run(
        """
        card._setTripEdit({});
        answers.push({ trip: trip("07:00", "17:30", "Home", "Shop", 51,
          { consumption_kwh_per_100km: 18.2 }), reason: null });
        card._pickTrip(MID);
        card._pickTrip(FIRST);
        const asked = html();
        await tick();
        const offered = html();
        card._setTripEdit({ ask: "merge" });
        const question = text();
        card._doTripEdit("merge");
        const busy = html();
        await tick();
        return { asked, offered, question, busy, after: card._trpEdit };
        """
    )
    out = result["out"]
    assert 'data-trip-ask="merge"' not in out["asked"], "not before the integration agrees"
    assert 'data-trip-ask="merge"' in out["offered"] and "51 km in total" in out["offered"]
    assert "Merge these 2 trips?" in out["question"] and "Home → Shop" in out["question"]
    assert "18.2 kWh/100 km" in out["question"]
    assert 'data-trip-do="merge" disabled' in out["busy"]
    assert out["after"] == {"sel": [], "ask": None, "busy": False, "check": None}
    preview, merge, *reload = result["calls"]
    ids = [_id("07:00"), _id("17:00")]
    car = {"vin": "WBS1", "entry_id": "entry1"}
    assert preview == {
        "service": "merge_trips",
        "data": {**car, "trip_ids": ids, "preview": True},
        "answer": True,
    }
    assert merge["service"] == "merge_trips" and merge["data"] == {**car, "trip_ids": ids}
    assert {call["service"] for call in reload} == {"get_trips", "get_driving_summary"}


@pytest.mark.parametrize(
    ("reason", "text"),
    [
        ("merge_not_adjacent", "there is another trip in between"),
        ("merge_stop_too_long", "more than 2 hours"),
        ("merge_charged_between", "charged or refueled"),
        ("trip_in_progress", "still under way"),
    ],
)
def test_the_reason_against_a_merge_is_said(reason: str, text: str) -> None:
    out = _run(
        f"""
        card._setTripEdit({{ sel: [MID] }});
        answers.push({{ trip: null, reason: "{reason}" }});
        card._pickTrip(FIRST);
        await tick();
        return {{ html: html(), text: text() }};
        """
    )["out"]
    assert text in out["text"]
    assert 'data-trip-ask="merge"' not in out["html"] and 'data-trip-ask="delete"' in out["html"]


def test_an_answer_for_other_trips_is_dropped() -> None:
    out = _run(
        """
        card._setTripEdit({ sel: [MID] });
        answers.push({ trip: trip("07:00", "17:30", "Home", "Shop", 51), reason: null });
        card._pickTrip(FIRST);
        card._pickTrip(FIRST);
        await tick();
        return html();
        """
    )["out"]
    assert 'data-trip-ask="merge"' not in out


def test_deleting_asks_first_and_names_what_goes() -> None:
    result = _run(
        """
        card._setTripEdit({ sel: [MID, FIRST], ask: "delete" });
        const many = text();
        card._setTripEdit({ sel: [MID], ask: "delete" });
        const one = text();
        card._doTripEdit("delete");
        await tick();
        return { many, one };
        """
    )
    assert "Delete 2 trips for good?" in result["out"]["many"]
    assert "51 km also leave the monthly totals" in result["out"]["many"]
    assert "Delete this trip for good?" in result["out"]["one"]
    assert result["calls"][0]["service"] == "delete_trips"
    assert result["calls"][0]["data"]["trip_ids"] == [_id("17:00")]


def test_a_refused_edit_says_why_and_keeps_the_picks() -> None:
    result = _run(
        """
        card._setTripEdit({ sel: [LAST] });
        answers.push(new Error("This trip is still under way"));
        card._doTripEdit("separate");
        await tick();
        return card._trpEdit;
        """
    )
    assert result["calls"][0]["data"]["trip_id"] == _id("18:00")
    assert result["notes"] == ["This trip is still under way"]
    assert result["out"]["sel"] == ["2026-09-08T18:00:00+00:00"]
    assert result["out"]["busy"] is False


def test_another_period_forgets_the_picks() -> None:
    out = _run(
        """
        card._setTripEdit({ sel: [MID] });
        const paint = card._render; card._render = () => {};
        card._setPeriod("trips", { mode: "month", key: "2026-08" });
        return card._trpEdit.sel;
        """
    )["out"]
    assert out == []


# --- the Export button -------------------------------------------------------

_SHARE = """
globalThis.matchMedia = () => ({ matches: TOUCH });
globalThis.File = class { constructor(p, name, o) { this.name = name; this.type = o.type; } };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: NAVIGATOR });
await card._handOver([{ content: "a", filename: "trips.csv", mime: "text/csv", rows: 1 }]);
return null;
"""
_CAN = """{ canShare: () => true, share: ({ files }) => {
  shares.push(files.map((f) => [f.name, f.type])); FAIL } }"""


def _share(touch: bool, navigator: str) -> dict:
    script = _SHARE.replace("TOUCH", json.dumps(touch)).replace("NAVIGATOR", navigator)
    return _run(script)


def test_the_menu_offers_the_list_and_the_months_report() -> None:
    out = _run(
        """
        card._exMenu = "trips"; card._render();
        const month = html();
        card._trpPeriod = { mode: "year", key: "2026" }; card._render();
        return { month, year: html() };
        """
    )["out"]
    assert "Trip list" in out["month"] and 'data-export="html"' in out["month"]
    assert 'data-export="csv"' in out["year"] and 'data-export="html"' not in out["year"]


def test_a_phone_that_can_share_opens_its_share_sheet() -> None:
    result = _share(True, _CAN.replace("FAIL", "return Promise.resolve();"))
    assert result["shares"] == [[["trips.csv", "text/csv"]]] and result["downloads"] == []


def test_everything_else_downloads() -> None:
    computer = _share(False, _CAN.replace("FAIL", "return Promise.resolve();"))
    assert computer["downloads"] == ["trips.csv"] and computer["shares"] == []
    # Home Assistant over plain HTTP: the browser has no sharing at all.
    assert _share(True, "{}")["downloads"] == ["trips.csv"]
    assert _share(True, "{ canShare: () => false }")["downloads"] == ["trips.csv"]


def test_a_failed_share_downloads_but_a_closed_sheet_does_not() -> None:
    failed = _CAN.replace("FAIL", 'return Promise.reject({ name: "NotAllowedError" });')
    assert _share(True, failed)["downloads"] == ["trips.csv"]
    closed = _CAN.replace("FAIL", 'return Promise.reject({ name: "AbortError" });')
    assert _share(True, closed)["downloads"] == []
