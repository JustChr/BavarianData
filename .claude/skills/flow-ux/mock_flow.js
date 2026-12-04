// Shoot a Configure screen in the real HA frontend -- as the live instance shows
// it, or staged as it would look on a two-car account the instance can't be.
//
// Staging answers the options-flow REST calls the way the integration would on
// a two-car account; HA's own dialog renders the result with the installed
// build's translations. The staged submit never reaches Home Assistant, any
// other flow call is aborted, and closing the browser abandons the flow:
// nothing can be saved, in either mode (the real form is never submitted).
// Entity pickers are shown empty: their values are the user's own entity and
// zone names, so they are dropped from the step before HA draws it.
//
// Run from a directory with playwright-core installed (see the shoot skill):
//   HA_URL=http://<host> HA_TOKEN=<token> \
//     node mock_flow.js <screen> <real|staged> <lang> <width> <outdir>
// Screens: the keys of SCREENS below. ``phone`` is staged only: Trips for a car on end-of-trip reports with Record
// route on, and the follow-up Route from a phone screen its submit leads to.
// A new per-car screen: add it to SCREENS, starting from the real step the
// server returns (written to real-<screen>-step.json) so the schema is HA's own.
// A section serializes as {"type": "expandable", "name", "expanded", "schema"}.
const fs = require("fs");
const path = require("path");
const { chromium } = require(require.resolve("playwright-core", { paths: [process.cwd(), __dirname] }));

const URL = process.env.HA_URL;
if (!URL || !process.env.HA_TOKEN) throw new Error("set HA_URL and HA_TOKEN");
const BROWSERS = path.join(process.env.LOCALAPPDATA, "ms-playwright");
const NEWEST = fs.readdirSync(BROWSERS).filter((d) => /^chromium-\d+$/.test(d)).sort().pop();
const EXE = path.join(BROWSERS, NEWEST, "chrome-win64", "chrome.exe");

const SCREENS = {
  trips: {
    menu: { en: "Trips", de: "Fahrten" },
    step: "action_trips",
    picker: "trips_vehicle",
    second: { vin: "WBADEMO0000000002", name: "530d Touring" },
    car: ["trip_work_zone", "trip_default_class", "trip_commute_gap", "trip_detection", "trip_track"],
    expanded: false,
    // The older car: no work zone of its own yet, on end-of-trip reports.
    values: { trip_work_zone: null, trip_default_class: "private", trip_commute_gap: 30, trip_detection: "reports", trip_track: false },
  },
  charging: {
    menu: { en: "Charging costs & history", de: "Ladekosten & Verlauf" },
    step: "action_charging_costs",
    picker: "charging_vehicle",
    second: { vin: "WBADEMO0000000003", name: "iX1 eDrive20" },
    car: ["grid_energy_entity", "charging_loss_percent"],
    expanded: true,
    // Charged elsewhere: no wallbox meter, losses estimated instead.
    values: { grid_energy_entity: null, charging_loss_percent: 10 },
  },
  // Trips as it is, with a field the installed build doesn't have yet put in
  // after another (real only): a new switch, shot before its release.
  trips_new: {
    menu: { en: "Trips", de: "Fahrten" },
    step: "action_trips",
    inject: {
      after: "trip_geocode",
      field: { name: "trip_weather", required: true, default: false, selector: { boolean: {} } },
    },
    translate: "options.step.action_trips",
  },
  // The Configure menu and the submenu, as they are (real only).
  menu: {},
  share: {
    menu: { en: "Share live data", de: "Live-Daten teilen" },
    step: "share_live_data",
  },
  // The two other submenus, as they are (real only; an entry is never picked).
  fetch: {
    menu: { en: "Fetch from BMW now", de: "Jetzt von BMW abrufen" },
    step: "fetch_now",
  },
  connection: {
    menu: { en: "Connection", de: "Verbindung" },
    step: "connection",
  },
  // Your car's menu: Picture source, Car details, Upholstery with the configurator (real only).
  image: {
    menu: { en: "Your car", de: "Dein Auto" },
    step: "vehicle_image",
  },
  // Your car → Picture source, as it is (real only; Submit would fetch, never pressed).
  picture: {
    via: { en: "Your car", de: "Dein Auto" },
    menu: { en: "Picture source", de: "Bildquelle" },
    step: "image_source",
  },
  // Trips as it is (real only); its Home zone picker shows empty.
  trips_real: {
    menu: { en: "Trips", de: "Fahrten" },
    step: "action_trips",
  },
  // Solar & energy sources as it is (real only), the value of own solar a dropdown.
  energy: {
    menu: { en: "Solar & energy sources", de: "Solar & Energiequellen" },
    step: "action_energy_sources",
    // The new choice shown, the user's own feed-in value left out.
    values: { price_solar_mode: "entity" },
    secrets: ["price_solar"],
  },
  // Car details on the live car (real only): an i5 sends everything, so the note.
  car_details: {
    via: { en: "Your car", de: "Dein Auto" },
    menu: { en: "Car details", de: "Fahrzeugdaten" },
    step: "action_car_details",
  },
  // Car details for a plug-in hybrid that sends no battery size, staged only:
  // both fields, built as HA serializes them (see test_flow_snapshots).
  car_details_form: {
    via: { en: "Your car", de: "Dein Auto" },
    menu: { en: "Car details", de: "Fahrzeugdaten" },
    step: "action_car_details",
    build: (base) => {
      const size = (name, min, max, step, unit) => ({
        description: { suggested_value: null },
        name,
        optional: true,
        required: false,
        selector: { number: { max, min, mode: "box", step, unit_of_measurement: unit } },
      });
      return {
        ...base,
        type: "form",
        step_id: "action_car_details",
        data_schema: [size("battery_nominal_kwh", 5, 200, 0.1, "kWh"), size("fuel_tank_l", 10, 150, 1, "L")],
        description_placeholders: { vehicle: "530e" },
        errors: {},
        last_step: null,
      };
    },
  },
  upholstery: {
    via: { en: "Your car", de: "Dein Auto" },
    menu: { en: "Upholstery", de: "Polsterung" },
    step: "action_upholstery",
  },
  abrp: {
    via: { en: "Share live data", de: "Live-Daten teilen" },
    menu: { en: "ABRP (A Better Routeplanner)", de: "ABRP (A Better Routeplanner)" },
    step: "action_abrp",
    // Shown as a newcomer meets it: switched off, no token, no own key.
    values: { abrp_enabled: false, abrp_position: false },
    secrets: ["abrp_token", "abrp_api_key"],
    translate: "options.step.action_abrp",
  },
  bridge: {
    via: { en: "Share live data", de: "Live-Daten teilen" },
    menu: { en: "MQTT bridge (evcc & more)", de: "MQTT-Brücke (evcc & mehr)" },
    step: "action_evcc_bridge",
    picker: "bridge_vehicle",
    second: { vin: "WBADEMO0000000003", name: "iX1 eDrive20" },
    car: ["bridge_enabled", "bridge_stream_enabled"],
    expanded: false,
    values: { bridge_enabled: false, bridge_stream_enabled: false },
  },
  phone: {
    menu: { en: "Trips", de: "Fahrten" },
    step: "action_trips",
    followup: "trips_phone",
    name: "i3 120Ah",
    values: { trip_detection: "reports", trip_track: true },
    fields: {
      trip_phone_tracker: "device_tracker",
      trip_phone_in_car: "binary_sensor",
      trip_phone_tracker_2: "device_tracker",
      trip_phone_in_car_2: "binary_sensor",
    },
    // The installed build may not know a new string yet: take this step's
    // labels from the working tree's translations instead (browser only).
    translate: "options.step.trips_phone",
  },
  // Lease or financing, staged only: the live car's lease is real, so the form
  // is built here (as HA serializes it, see test_flow_snapshots) with a demo
  // lease, the extra/unused section open, and never comes from the server.
  lease: {
    menu: { en: "Mileage allowance", de: "Kilometerkontingent" },
    step: "action_mileage",
    build: (base) => {
      const km = (name, max, value, optional) => ({
        description: { suggested_value: value },
        name,
        ...(optional ? { optional: true, required: false } : { required: true }),
        selector: { number: { max, min: 0, mode: "box", step: 1, unit_of_measurement: "km" } },
      });
      const cents = (name, value) => ({
        description: { suggested_value: value },
        name,
        optional: true,
        required: false,
        selector: { number: { max: 1000, min: 0, mode: "box", step: 0.01, unit_of_measurement: "ct/km" } },
      });
      return {
        ...base,
        type: "form",
        step_id: "mileage_lease",
        data_schema: [
          { description: { suggested_value: "2025-03-01" }, name: "mileage_start", required: true, selector: { date: {} } },
          { description: { suggested_value: "2028-02-29" }, name: "mileage_end", required: true, selector: { date: {} } },
          km("mileage_allowance_km", 200000, 15000),
          km("mileage_start_km", 2000000, 12),
          {
            // HA's dialog seeds a section's fields from its default, not their suggestions.
            default: { mileage_extra_price: 20.06, mileage_unused_refund: 13.38, mileage_tolerance_km: 2500 },
            expanded: true,
            name: "lease_costs",
            optional: true,
            required: false,
            type: "expandable",
            schema: [cents("mileage_extra_price", 20.06), cents("mileage_unused_refund", 13.38), km("mileage_tolerance_km", 100000, 2500, true)],
          },
        ],
        description_placeholders: { vehicle: "i4 eDrive40" },
        errors: {},
        last_step: null,
      };
    },
  },
};

const [screenName, mode, lang, width, outdir] = process.argv.slice(2);
const screen = SCREENS[screenName];
if (!screen || !["real", "staged"].includes(mode) || ((screen.followup || screen.build) && mode !== "staged"))
  throw new Error("usage: <trips|trips_new|charging|bridge|phone|lease|menu|share|fetch|connection|image|upholstery|abrp> <real|staged> <lang> <width> <outdir>");
const NEXT = { en: "Next", de: "Weiter" };

// The working tree's strings for one step, as the frontend keys them.
function treeStrings(stepPath) {
  const file = path.join(__dirname, "..", "..", "..", "custom_components", "bavariandata", "translations", `${lang}.json`);
  const step = stepPath.split(".").reduce((node, key) => node[key], JSON.parse(fs.readFileSync(file, "utf8")));
  const out = {};
  for (const [group, texts] of Object.entries(step)) {
    if (typeof texts === "string") out[`component.bavariandata.${stepPath}.${group}`] = texts;
    else for (const [key, text] of Object.entries(texts)) out[`component.bavariandata.${stepPath}.${group}.${key}`] = text;
  }
  return out;
}

let realStep = null;
let phase = "menu";

// Drop the user's entity choices (zone, meter, price sensor) from a step, in
// sections too, so a picture can be published without them.
function withoutEntities(schema) {
  return schema.map((field) => {
    if (field.type === "expandable") return { ...field, schema: withoutEntities(field.schema) };
    const secret = (screen.secrets || []).includes(field.name);
    const entity = Boolean(field.selector && field.selector.entity);
    // An entity picker always goes empty below: a preset value here would keep
    // its description.suggested_value, the user's own zone name.
    if (!secret && !entity && mode === "real" && field.name in (screen.values || {}))
      return { ...field, default: screen.values[field.name] };
    if (!secret && !entity) return field;
    const copy = { ...field };
    delete copy.description;
    delete copy.default;
    return copy;
  });
}

function pickerStep(base) {
  const first = base.description_placeholders.vehicle;
  return {
    ...base,
    step_id: screen.picker,
    last_step: false,
    data_schema: [
      {
        name: "vehicle",
        required: true,
        default: "WBAREAL0000000001",
        selector: {
          select: {
            options: [
              { value: "WBAREAL0000000001", label: first },
              { value: screen.second.vin, label: screen.second.name },
            ].sort((a, b) => a.label.localeCompare(b.label)),
            mode: "dropdown",
            multiple: false,
            custom_value: false,
            sort: false,
          },
        },
      },
    ],
    description_placeholders: null,
    errors: {},
  };
}

function secondCarForm(base) {
  const own = new Set(screen.car);
  const car = base.data_schema
    .filter((field) => own.has(field.name))
    .map((field) => {
      const copy = { ...field };
      const value = screen.values[field.name];
      delete copy.description; // a suggested value would be the first car's
      if (value === null) delete copy.default;
      else copy.default = value;
      return copy;
    });
  const shared = base.data_schema.filter((field) => !own.has(field.name));
  return {
    ...base,
    data_schema: [
      ...car,
      { type: "expandable", name: "all_vehicles", required: true, expanded: screen.expanded, schema: shared },
    ],
    description_placeholders: { vehicle: screen.second.name },
    errors: {},
  };
}

// The single car's form, set to the values that lead to the follow-up screen.
function followupFirstForm(base) {
  return {
    ...base,
    data_schema: base.data_schema.map((field) =>
      field.name in screen.values ? { ...field, default: screen.values[field.name] } : field
    ),
    description_placeholders: { vehicle: screen.name },
    last_step: false,
    errors: {},
  };
}

// The follow-up step, its entity pickers cloned from the form's own (HA's
// serialization) with only name and domain changed.
function followupStep(base) {
  const template = base.data_schema.find((field) => field.selector && field.selector.entity);
  return {
    ...base,
    step_id: screen.followup,
    data_schema: Object.entries(screen.fields).map(([name, domain]) => ({
      ...template,
      name,
      selector: { entity: { ...template.selector.entity, domain: [domain] } },
    })),
    description_placeholders: { vehicle: screen.name },
    last_step: null,
    errors: {},
  };
}

async function dialogRect(page) {
  return page.evaluate(() => {
    const found = [];
    const walk = (root) => {
      for (const el of root.querySelectorAll("*")) {
        const tag = el.tagName.toLowerCase();
        if (tag === "dialog" || el.getAttribute("role") === "dialog") found.push(el);
        if (el.shadowRoot) walk(el.shadowRoot);
      }
    };
    walk(document);
    const rects = found
      .map((el) => el.getBoundingClientRect())
      .filter((r) => r.width > 200 && r.height > 150)
      .sort((a, b) => a.width * a.height - b.width * b.height);
    const r = rects[0];
    return r ? { x: r.x, y: r.y, width: r.width, height: r.height } : null;
  });
}

// Strings the frontend had already cached slip past the overlay: swap each
// installed text still on screen for the working tree's.
async function retext(page) {
  if (!screen.translate) return;
  await page.evaluate(async ([stepPath, tree]) => {
    const hass = document.querySelector("home-assistant").hass;
    window.__installedStrings = true; // the overlay leaves this answer alone
    const installed = (await hass.callWS({ type: "frontend/get_translations", language: hass.language, category: "options", integration: ["bavariandata"] })).resources;
    window.__installedStrings = false;
    const swaps = Object.entries(tree).filter(([key, text]) => installed[key] && installed[key] !== text).map(([key, text]) => [installed[key], text]);
    const walk = (root) => {
      const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let node = texts.nextNode(); node; node = texts.nextNode())
        for (const [old, text] of swaps) if (node.nodeValue.includes(old)) node.nodeValue = node.nodeValue.replace(old, text);
      for (const el of root.querySelectorAll("*")) if (el.shadowRoot) walk(el.shadowRoot);
    };
    walk(document);
  }, [screen.translate, treeStrings(screen.translate)]);
}

async function shot(page, name) {
  await page.waitForTimeout(1200);
  await retext(page);
  const clip = await dialogRect(page);
  if (!clip) throw new Error("no dialog for " + name);
  const file = path.join(outdir, `${screenName}-${mode}-${lang}-${width}-${name}.png`);
  await page.screenshot({ path: file, clip });
  console.log("saved", file);
}

(async () => {
  const browser = await chromium.launch({ executablePath: EXE });
  const context = await browser.newContext({ viewport: { width: Number(width), height: 1600 }, deviceScaleFactor: 2 });
  await context.addInitScript(
    ([token, url, language]) => {
      localStorage.setItem(
        "hassTokens",
        JSON.stringify({
          access_token: token, token_type: "Bearer", expires_in: 1800, hassUrl: url,
          clientId: url + "/", expires: Date.now() + 10 * 365 * 86400 * 1000, refresh_token: "",
        })
      );
      localStorage.setItem("selectedLanguage", JSON.stringify(language));
    },
    [process.env.HA_TOKEN, URL, lang]
  );
  if (screen.translate) {
    // Overlay the working tree's strings on the frontend's translation answer.
    await context.addInitScript((extra) => {
      const data = Object.getOwnPropertyDescriptor(MessageEvent.prototype, "data");
      Object.defineProperty(MessageEvent.prototype, "data", {
        get() {
          const raw = data.get.call(this);
          if (window.__installedStrings || typeof raw !== "string" || !raw.includes("component.bavariandata.")) return raw;
          try {
            const message = JSON.parse(raw);
            const resources = message.result && message.result.resources;
            if (!resources) return raw;
            Object.assign(resources, extra);
            return JSON.stringify(message);
          } catch {
            return raw;
          }
        },
      });
    }, treeStrings(screen.translate));
  }
  const page = await context.newPage();

  if (screen.build) {
    // The menu click reaches HA (it saves nothing); its answer is replaced by
    // the built step, and every later call is refused.
    await page.route("**/api/config/config_entries/options/flow/*", async (route) => {
      const request = route.request();
      if (request.method() !== "POST") return route.continue();
      const body = JSON.parse(request.postData() || "{}");
      if (phase === "menu" && body.next_step_id === screen.step) {
        const response = await route.fetch();
        phase = "form";
        return route.fulfill({ json: screen.build(await response.json()) });
      }
      // A menu on the way there (``via``) saves nothing.
      if (phase === "menu" && "next_step_id" in body) return route.continue();
      return route.abort();
    });
  } else if (screen.followup) {
    await page.route("**/api/config/config_entries/options/flow/*", async (route) => {
      const request = route.request();
      if (request.method() !== "POST") return route.continue();
      const body = JSON.parse(request.postData() || "{}");
      if (phase === "menu" && body.next_step_id === screen.step) {
        const response = await route.fetch();
        realStep = await response.json();
        realStep.data_schema = withoutEntities(realStep.data_schema);
        phase = "form";
        return route.fulfill({ json: followupFirstForm(realStep) });
      }
      if (phase === "form" && !("next_step_id" in body)) {
        phase = "followup";
        return route.fulfill({ json: followupStep(realStep) });
      }
      return route.abort();
    });
  } else if (mode === "staged") {
    await page.route("**/api/config/config_entries/options/flow/*", async (route) => {
      const request = route.request();
      if (request.method() !== "POST") return route.continue();
      const body = JSON.parse(request.postData() || "{}");
      if (phase === "menu" && body.next_step_id === screen.step) {
        const response = await route.fetch();
        realStep = await response.json();
        realStep.data_schema = withoutEntities(realStep.data_schema);
        fs.writeFileSync(path.join(outdir, `real-${screenName}-step.json`), JSON.stringify(realStep, null, 2));
        phase = "picker";
        return route.fulfill({ json: pickerStep(realStep) });
      }
      if (phase === "picker" && "vehicle" in body) {
        phase = "form";
        return route.fulfill({ json: secondCarForm(realStep) });
      }
      // Anything else would reach the server: refuse it rather than risk a save.
      return route.abort();
    });
  } else {
    // The real form, minus the user's entity choices; never submitted, and a
    // submit is refused all the same.
    await page.route("**/api/config/config_entries/options/flow/*", async (route) => {
      const request = route.request();
      if (request.method() !== "POST") return route.continue();
      const body = JSON.parse(request.postData() || "{}");
      if (!("next_step_id" in body)) return route.abort();
      const response = await route.fetch();
      const step = await response.json();
      if (step.data_schema) step.data_schema = withoutEntities(step.data_schema);
      if (screen.inject && step.data_schema) {
        const at = step.data_schema.findIndex((f) => f.name === screen.inject.after);
        if (at < 0) throw new Error(`no ${screen.inject.after} on ${screen.step} to put the new field after`);
        step.data_schema.splice(at + 1, 0, screen.inject.field);
      }
      return route.fulfill({ json: step });
    });
  }

  await page.goto(URL + "/config/integrations/integration/bavariandata");
  await page.waitForFunction(() => document.querySelector("home-assistant")?.hass?.states, null, { timeout: 60000 });
  await page.waitForTimeout(3000);
  await page.getByRole("button", { name: lang === "de" ? "Konfigurieren" : "Configure" }).first().click();
  await page.waitForTimeout(2000);
  if (screen.via) {
    await page.getByText(screen.via[lang], { exact: true }).first().click();
    await page.waitForTimeout(2000);
  }
  if (screen.menu) {
    await page.getByText(screen.menu[lang], { exact: true }).first().click();
    await page.waitForTimeout(2500);
  }

  if (screen.followup) {
    await shot(page, "1-form");
    await page.getByRole("button", { name: NEXT[lang] }).first().click();
    await page.waitForTimeout(2500);
    await shot(page, "2-followup");
  } else if (mode === "real" || screen.build) {
    await page.mouse.move(0, 0); // a hovered number field shows its spinner
    await shot(page, "form");
  } else {
    await shot(page, "1-picker");
    const dialog = await dialogRect(page);
    const value = page.getByText(realStep.description_placeholders.vehicle, { exact: true }).first();
    const box = await value.boundingBox();
    await page.mouse.click(dialog.x + dialog.width - 70, box.y + box.height / 2 - 8);
    await page.waitForTimeout(1000);
    const option = page.getByRole("option", { name: screen.second.name });
    if (await option.count()) await option.first().click();
    else {
      await page.keyboard.press("ArrowDown");
      await page.keyboard.press("Enter");
    }
    await page.waitForTimeout(800);
    await page.getByRole("button", { name: NEXT[lang] }).first().click();
    await page.waitForTimeout(2500);
    await shot(page, "2-car-form");
    if (!screen.expanded) {
      await page.getByText(lang === "de" ? "Alle Fahrzeuge" : "All vehicles", { exact: true }).first().click();
      await page.waitForTimeout(1000);
      await shot(page, "3-all-vehicles");
    }
  }
  await browser.close(); // abandons the flow; nothing was submitted to HA
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
