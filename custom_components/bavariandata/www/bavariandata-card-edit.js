/*
 * BavarianData Card: editing the trips: pick some, then merge, delete or separate.
 *
 * One part of the card class. bavariandata-card.js loads it from beside itself
 * (see CARD_PARTS there) and mixes it into BavarianDataCard. The trips view
 * (bavariandata-card-trips.js) draws the list; while `_trpEdit` is set its rows
 * are picked instead of opened and the panel here sits under them.
 */

// Why the picked trips can't be merged, by the service's answer.
const MERGE_REASONS = /** @type {Record<string, string>} */ ({
  merge_not_adjacent: "te_between",
  merge_stop_too_long: "te_stop",
  merge_charged_between: "te_charged",
  trip_in_progress: "te_driving",
});

/**
 * What is picked and what is being asked. `check` is the service's answer for
 * exactly the trips in its `key`: the merged trip, or the reason it can't be.
 * @typedef {{
 *   sel: string[],
 *   ask: "merge" | "delete" | null,
 *   busy: boolean,
 *   check: {key: string, trip?: any, reason?: string | null} | null,
 * }} TripEdit
 */

/** @param {any} Base */
export default (Base) => class EditPart extends Base {
  /** The header's button into edit mode, or out of it.
   * @param {boolean} some whether there are trips to edit */
  _tripEditButton(some) {
    if (this._trpEdit) {
      return `<button class="xbtn xbtn--on" data-trip-edit="off">${this._t("te_done")}</button>`;
    }
    if (!some) return "";
    return `<button class="xbtn" data-trip-edit="on" title="${this._attr(this._t("te_title"))}">
        <ha-icon icon="mdi:pencil-outline"></ha-icon>${this._t("te_edit")}
      </button>`;
  }

  /** The picked trips of the list as it is now, oldest first.
   * @returns {any[]} */
  _pickedTrips() {
    /** @type {TripEdit | null} */
    const edit = this._trpEdit;
    const trips = (this._trp && this._trp.trips) || [];
    if (!edit) return [];
    return trips
      .filter((/** @type {any} */ t) => edit.sel.includes(t.start))
      .sort((/** @type {any} */ a, /** @type {any} */ b) => Date.parse(a.start) - Date.parse(b.start));
  }

  /** What the panel depends on, for the paint signature. */
  _tripEditSig() {
    /** @type {TripEdit | null} */
    const edit = this._trpEdit;
    return edit ? [edit.sel, edit.ask, edit.busy, edit.check] : null;
  }

  /** The panel under the list: what is picked, what can be done with it, and
   * the question before it is done.
   * @param {string} unit */
  _tripEditPanel(unit) {
    /** @type {TripEdit | null} */
    const edit = this._trpEdit;
    if (!edit) return "";
    const picked = this._pickedTrips();
    const n = picked.length;
    const km = this._distance(
      picked.reduce((sum, t) => sum + (Number(t.distance_km) || 0), 0),
      unit,
      1
    );
    const off = edit.busy ? " disabled" : "";
    const cancel = `<button class="te__btn" data-trip-ask=""${off}>${this._t("te_cancel")}</button>`;
    const merged = edit.check && edit.check.key === this._pickKey(picked) ? edit.check : null;

    if (edit.ask === "merge" && merged && merged.trip) {
      return this._tripEditBox(
        this._t("te_merge_q", { n }),
        `<div class="te__preview"><span class="te__hint">${this._t("te_becomes")}</span>${this._tripPreview(
          merged.trip,
          unit
        )}</div><span class="te__hint">${this._t("te_merge_note")}</span>`,
        `${cancel}<button class="te__btn te__btn--go" data-trip-do="merge"${off}>${this._t("te_merge_do")}</button>`
      );
    }
    if (edit.ask === "delete" && n) {
      return this._tripEditBox(
        n === 1 ? this._t("te_delete_one") : this._t("te_delete_many", { n }),
        `<span class="te__hint">${this._t("te_delete_note", { km })}</span>`,
        `${cancel}<button class="te__btn te__btn--del" data-trip-do="delete"${off}>${this._t("te_delete_do")}</button>`
      );
    }

    const parts = n === 1 ? Number(picked[0].merged_from) || 0 : 0;
    const buttons = [
      parts ? `<button class="te__btn" data-trip-do="separate"${off}>${this._t("te_separate")}</button>` : "",
      merged && merged.trip
        ? `<button class="te__btn" data-trip-ask="merge"${off}><ha-icon icon="mdi:call-merge"></ha-icon>${this._t(
            "te_merge"
          )}</button>`
        : "",
      n
        ? `<button class="te__btn te__btn--warn" data-trip-ask="delete"${off}><ha-icon icon="mdi:trash-can-outline"></ha-icon>${this._t(
            "te_delete"
          )}</button>`
        : "",
    ].join("");
    return this._tripEditBox(
      n === 0 ? this._t("te_none") : n === 1 ? this._t("te_one") : this._t("te_many", { n }),
      `<span class="te__hint">${this._tripEditHint(n, parts, merged && merged.reason, km)}</span>`,
      buttons
    );
  }

  /** @param {number} n @param {number} parts @param {string | null | undefined} reason @param {string} km */
  _tripEditHint(n, parts, reason, km) {
    if (n === 0) return this._t("te_none_hint");
    if (parts) return this._t("te_merged_from", { n: parts });
    if (n === 1) return this._t("te_one_hint");
    if (reason && MERGE_REASONS[reason]) return this._t(MERGE_REASONS[reason]);
    return this._t("te_total", { km });
  }

  /** @param {string} title @param {string} body @param {string} buttons */
  _tripEditBox(title, body, buttons) {
    return `
      <div class="te" role="group" aria-label="${this._attr(this._t("te_title"))}">
        <div class="te__text" role="status"><b>${title}</b>${body}</div>
        ${buttons ? `<div class="te__btns">${buttons}</div>` : ""}
      </div>`;
  }

  /** The merged trip in two lines, as its row will read.
   * @param {any} trip @param {string} unit */
  _tripPreview(trip, unit) {
    const cons = trip.consumption_kwh_per_100km;
    const fuel = trip.fuel_l_per_100km;
    const deviceId = this._resolveDeviceId();
    const facts = [
      this._fmtSessionDate(trip.start),
      this._durationLabel(trip),
      this._distance(trip.distance_km, unit, 1),
      cons != null
        ? this._cons(cons, this._consUnit(deviceId))
        : fuel != null
        ? this._esc(this._fuelRate(fuel, this._fuelUnit(deviceId)))
        : "",
    ].filter(Boolean);
    return `<b>${this._esc(this._tripPlace(trip.start_place))} → ${this._esc(
      this._tripPlace(trip.end_place)
    )}</b><span class="te__hint">${facts.join(" · ")}</span>`;
  }

  /** @param {any[]} picked */
  _pickKey(picked) {
    return picked.map((t) => t.start).join("|");
  }

  /** Change the edit state and draw it. @param {Partial<TripEdit> | null} change */
  _setTripEdit(change) {
    /** @type {TripEdit | null} */
    const now = /** @type {any} */ (this)._trpEdit;
    /** @type {TripEdit | null} */
    this._trpEdit = change && { sel: [], ask: null, busy: false, check: null, ...now, ...change };
    /** @type {string | null} */
    this._sig = null;
    this._render();
  }

  /** Pick a trip, or let it go. @param {string} start */
  _pickTrip(start) {
    const edit = this._trpEdit;
    if (!edit || edit.busy) return;
    const sel = edit.sel.includes(start) ? edit.sel.filter((s) => s !== start) : [...edit.sel, start];
    this._setTripEdit({ sel, ask: null });
    this._checkMerge();
  }

  /** Ask the integration what the picked trips would become. The rules live
   * there alone; the card only shows the answer. */
  _checkMerge() {
    const picked = this._pickedTrips();
    if (picked.length < 2) return;
    const key = this._pickKey(picked);
    this._callTripEdit("merge_trips", { trip_ids: this._tripIds(picked), preview: true }, true)
      .then((/** @type {any} */ res) => {
        if (!this._trpEdit || this._pickKey(this._pickedTrips()) !== key) return;
        const { trip, reason } = (res && res.response) || {};
        this._setTripEdit({ check: { key, trip, reason } });
      })
      .catch((/** @type {any} */ err) => this._tripEditFailed(err));
  }

  /** Merge, delete or separate the picked trips, then read the list again.
   * @param {string} what */
  _doTripEdit(what) {
    const picked = this._pickedTrips();
    if (!picked.length || !this._trpEdit || this._trpEdit.busy) return;
    const ids = this._tripIds(picked);
    this._setTripEdit({ busy: true });
    const call =
      what === "separate"
        ? this._callTripEdit("separate_trip", { trip_id: ids[0] })
        : this._callTripEdit(what === "merge" ? "merge_trips" : "delete_trips", { trip_ids: ids });
    call
      .then(() => {
        // Not left to the sensor the list follows: merging moves no figure.
        const { vin, entryId, month } = this._trp || {};
        /** @type {any} */
        this._mapData = null;
        if (vin) this._fetchTrips(vin, entryId, month);
        if (this._trpEdit) this._setTripEdit({ sel: [], ask: null, busy: false, check: null });
      })
      .catch((/** @type {any} */ err) => this._tripEditFailed(err));
  }

  /** @param {any} err */
  _tripEditFailed(err) {
    this._notify((err && err.message) || this._t("te_error"));
    if (this._trpEdit) this._setTripEdit({ ask: null, busy: false });
  }

  /** @param {any[]} picked */
  _tripIds(picked) {
    return picked.map((t) => `${this._trp.vin}-${t.start}`);
  }

  /** @param {string} service @param {Record<string, unknown>} data @param {boolean} [answer] */
  _callTripEdit(service, data, answer = false) {
    const { vin, entryId } = this._trp;
    return this._hass.callService(
      "bavariandata",
      service,
      this._withEntry({ vin, ...data }, entryId),
      undefined,
      false,
      answer
    );
  }

  _wireTripEdit() {
    const root = this.shadowRoot;
    const on = (/** @type {string} */ name, /** @type {(value: string) => void} */ act) =>
      root.querySelectorAll(`[${name}]`).forEach((/** @type {Element} */ el) => {
        el.addEventListener("click", () => act(el.getAttribute(name) || ""));
      });
    on("data-trip-edit", (value) => {
      /** @type {string | null} */
      this._trpExpanded = null;
      /** @type {string | null} */
      this._exMenu = null;
      this._setTripEdit(value === "on" ? {} : null);
    });
    on("data-trip-select", (start) => {
      this._pickTrip(start);
      // The repaint took the focus with the old row; a keyboard needs it back.
      const row = [...root.querySelectorAll("[data-trip-select]")].find(
        (/** @type {Element} */ el) => el.getAttribute("data-trip-select") === start
      );
      if (row) row.focus({ preventScroll: true });
    });
    on("data-trip-ask", (ask) => this._setTripEdit({ ask: /** @type {any} */ (ask || null) }));
    on("data-trip-do", (what) => this._doTripEdit(what));
  }
};
