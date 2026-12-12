<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/logo.png" alt="BavarianData logo" width="240" />
</p>

<h1 align="center">BavarianData: the BMW & MINI integration for Home Assistant</h1>

<p align="center">
  Bring your BMW's or MINI's live data into Home Assistant — straight from BMW
  CarData, no third-party cloud in between.
</p>

<p align="center">
  <a href="https://github.com/JustChr/BavarianData/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/JustChr/BavarianData/test.yml?branch=main&label=tests" alt="Tests" /></a>
  <a href="https://github.com/JustChr/BavarianData/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/JustChr/BavarianData/validate.yml?branch=main&label=hassfest%20%2B%20HACS" alt="hassfest and HACS validation" /></a>
  <a href="https://github.com/JustChr/BavarianData/wiki/Reference#code-quality"><img src="https://img.shields.io/badge/HA%20Quality%20Scale-Platinum%20%28self--assessed%29-E5E4E2" alt="Home Assistant Quality Scale: Platinum, self-assessed" /></a>
  <a href="https://github.com/JustChr/BavarianData/wiki/Reference#code-quality"><img src="https://img.shields.io/badge/coverage-%E2%89%A595%20%25%20every%20module-brightgreen" alt="Test coverage of at least 95 % in every module" /></a>
  <a href="https://github.com/JustChr/BavarianData/wiki/Reference#code-quality"><img src="https://img.shields.io/badge/types-mypy%20----strict-2A6DB2" alt="Type-checked with mypy --strict" /></a>
</p>

<p align="center">
  <a href="https://github.com/JustChr/BavarianData/wiki/Getting-Started-2-Install"><img src="https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5.svg" alt="In the Home Assistant Marketplace" /></a>
  <a href="https://github.com/JustChr/BavarianData/releases/latest"><img src="https://img.shields.io/github/v/release/JustChr/BavarianData" alt="Latest release" /></a>
  <a href="https://github.com/JustChr/BavarianData/wiki/Getting-Started-2-Install"><img src="https://img.shields.io/badge/Home%20Assistant-2026.10%2B-41BDF5.svg" alt="Home Assistant 2026.10 or newer" /></a>
  <a href="https://github.com/JustChr/BavarianData/wiki/Feature-Entities-and-Devices#entity-names-and-your-language"><img src="https://img.shields.io/badge/languages-11-41BDF5" alt="Eleven languages" /></a>
  <a href="https://github.com/JustChr/BavarianData/releases"><img src="https://img.shields.io/endpoint?url=https://justchr.github.io/BavarianData/badges/downloads.json" alt="Downloads" /></a>
  <a href="https://github.com/JustChr/BavarianData/stargazers"><img src="https://img.shields.io/github/stars/JustChr/BavarianData?style=flat" alt="GitHub stars" /></a>
  <a href="https://github.com/JustChr/BavarianData/blob/main/LICENSE"><img src="https://img.shields.io/github/license/JustChr/BavarianData" alt="MIT license" /></a>
  <a href="https://github.com/sponsors/JustChr"><img src="https://img.shields.io/badge/Sponsor-GitHub-EA4AAA?logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub" /></a>
  <a href="https://ko-fi.com/justchr"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=kofi&logoColor=white" alt="Support on Ko-fi" /></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=JustChr&repository=BavarianData&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="Open your Home Assistant instance and open BavarianData in the Marketplace." /></a>
</p>

---

BMW CarData is BMW's own telematics service: an MQTT stream that pushes vehicle
data in real time and a REST API for on-demand snapshots. This integration talks
to both directly, using your personal BMW client ID. There is no intermediate
server and no MyBMW screen-scraping — Home Assistant is the only client, and it's
**read-only** (CarData cannot command the car).

Every descriptor BMW sends becomes a native entity — charge level, doors, tire
pressures, the 12 V battery — each with a proper device class, unit and
translated states. On top of that the integration derives a **charging history &
cost** ledger, **battery-health** learning, a **trip journal**, a **real-range**
figure measured from your own driving rather than predicted, **long-term
statistics** for the Energy dashboard, and **CSV and printable-HTML export**
(the report prints to PDF from any browser) — all from the stream, spending no
API quota. A bundled **Lovelace card** and a cached vehicle image put a
good-looking dashboard one card away — the card registers itself, you just
place it.

It can also hand that live charge level **to your charge controller**: the
[MQTT bridge](https://github.com/JustChr/BavarianData/wiki/Feature-evcc-and-Wallbox-Bridge)
publishes the car's state of charge over MQTT, so evcc or openWB can charge on a
figure that arrives as the car reports it instead of polling a rate-limited
vendor API — and it reads your wallbox's own meter back, to record what each
charge really drew from the grid. BMW allows only **one stream per account**, so
evcc's own BMW vehicle, a MagicMirror or any other CarData app would take it
away from Home Assistant; the bridge can share the car's whole stream with them
instead. The same figure goes
[to ABRP](https://github.com/JustChr/BavarianData/wiki/Feature-ABRP) if you
like, so A Better Routeplanner plans from your real battery.

That charge level keeps counting **while the car charges**, too: BMW often stops
streaming it mid-charge, for hours, and the integration
[estimates it](https://github.com/JustChr/BavarianData/wiki/Feature-State-of-Charge)
from the charging power or your wallbox meter until BMW reports again.

And you can simply **ask**: with an AI conversation agent behind Assist,
*"Do I need to charge before driving to Munich and back?"* or *"Is the car
locked?"* get an answer, by voice, in the chat or from a desktop AI app over
MCP ([Ask Assist & AI](https://github.com/JustChr/BavarianData/wiki/Feature-Assist-and-AI)).

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/card-hub.png" alt="Bundled Lovelace card showing a BMW i5 eDrive40: Ready to go at its 80 % target, the charge bar, range and the real range, tiles for lock, plug, tires and location, and rows for Charging, Trips, Efficiency and Car" width="360" />
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/wattfried-security.png?v=2026-10-10" alt="Security &amp; closures card with a top-down car diagram, anti-theft alarm armed and all closures closed" width="300" />
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/wattfried-tires.png?v=2026-10-10" alt="Tire card with the pressure and wear summary above a top-down car, every tire OK" width="300" />
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/card-trips-days.png" alt="Trips card: the month's distance and average consumption, the private split, top destinations and the trips grouped by day" width="300" />
  &nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/card-efficiency-bars.png" alt="Efficiency and range card: real range now set against the car's own estimate, measured consumption, usable capacity, cost per 100 km and consumption by month" width="300" />
</p>
<p align="center"><sub>The overview, trips and efficiency are from the <a href="https://justchr.github.io/BavarianData/">website's live demo</a>: a real i5's data, made-up places.</sub></p>

> **Status — actively developed.** Runs on electric, plug-in hybrid, petrol and
> diesel BMWs and MINIs ([which cars](https://justchr.github.io/BavarianData/docs/supported-cars/)). It is read-only by
> design — CarData cannot command the car — so treat what it reports as
> informational rather than as the trigger for a safety-critical automation.

## 📖 Full documentation → [justchr.github.io/BavarianData](https://justchr.github.io/BavarianData/)

The complete manual — every screen, card view, setting, service and feature —
lives on the **[website](https://justchr.github.io/BavarianData/docs/)** (also in the
[Wiki](https://github.com/JustChr/BavarianData/wiki); German:
[Handbuch](https://justchr.github.io/BavarianData/de/docs/)). The website also runs the real card on a demo car
and lists [every descriptor BMW CarData can send](https://justchr.github.io/BavarianData/data/). This README is
the quick overview.

- [Getting started](https://justchr.github.io/BavarianData/docs/bmw-portal-setup/) · [The dashboard card](https://justchr.github.io/BavarianData/docs/dashboard-card/) · [Settings](https://justchr.github.io/BavarianData/docs/settings/) · [Services](https://justchr.github.io/BavarianData/docs/services/) · [Troubleshooting](https://justchr.github.io/BavarianData/docs/troubleshooting/)
- **[What's new](https://justchr.github.io/BavarianData/changelog/)** — every stable release, newest first.
- Coming from the old **BMW Connected Drive** integration? → [Switching to BMW CarData](https://justchr.github.io/BavarianData/docs/coming-from-bimmer-connected/)

## Requirements

- A BMW account with a **car** that supports CarData (BMW streams no data for
  BMW Motorrad motorcycles). See [which cars work](https://justchr.github.io/BavarianData/docs/supported-cars/).
- **CarData API** and **CarData Streaming** subscribed in the BMW portal, and a
  **client ID** generated for this integration.
- Home Assistant **2026.10** or newer. From 2026.11 it installs from the
  built-in **Marketplace**; on 2026.10, from [HACS](https://hacs.xyz/).

## Quick start

Five steps — the Wiki has the detail and screenshots for each.

1. **[Set up BMW CarData in the portal](https://github.com/JustChr/BavarianData/wiki/Getting-Started-1-BMW-Portal-Setup)** —
   generate a **client ID** and give it both scopes (`cardata:api:read` and
   `cardata:streaming:read`). Don't touch Data Selection yet.
2. **[Install from the Marketplace](https://github.com/JustChr/BavarianData/wiki/Getting-Started-2-Install)** —
   open **Settings → Marketplace**, search for BavarianData, install, and
   restart Home Assistant (before 2026.11: the same in HACS).
3. **[Add & authorize](https://github.com/JustChr/BavarianData/wiki/Getting-Started-3-Add-and-Authorize)** —
   **Settings → Devices & Services → Add Integration → BavarianData**, paste the
   client ID, and approve the device on BMW's site. If BMW says *access denied*
   even though your login worked, that's a
   [known BMW-side quirk with a workaround](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-Setup-and-Stream#onboarding-fails-with-access-denied).
4. **[Choose which data to stream](https://github.com/JustChr/BavarianData/wiki/Getting-Started-4-Choose-Data)** —
   turn the fields on with the one-click **Activate BMW data** bookmarklet —
   guided and manual setup use the same one, manual after you pick the clusters.
   Then trigger a lock/unlock to prompt the first update.
5. **[Add the card to a dashboard](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card)** —
   the integration doesn't create a dashboard of its own. Open any dashboard,
   **Add card → BavarianData Card**, and it finds your vehicle by itself.

### Activating stream fields in one call (advanced)

Stream selection ("Datenauswahl") has no CarData API. Guided setup and
**Configure → Choose streamed data** hide this behind the one-click **Activate
BMW data** bookmarklet, which flips the fields on for you in the browser. If you
instead want to drive it yourself, the `bavariandata.activate_stream_fields`
service **replays the exact request the portal sends when you save**, replacing
the whole selection in one call. Because that endpoint authenticates with your
**browser session** (not the integration's token, and behind BMW's bot-defense),
you supply a **captured portal session** — a manual, occasional tool that spends
no API quota. See
[Services → activate_stream_fields](https://github.com/JustChr/BavarianData/wiki/Services-Reference#activate_stream_fields).

## Contributing & support

- Bugs in the integration → [Issues](https://github.com/JustChr/BavarianData/issues).
- BMW-side registration trouble, setup help, or general questions →
  [Discussions](https://github.com/JustChr/BavarianData/discussions).
- Enjoying it? BavarianData is a spare-time project: a ⭐ star here, a
  [GitHub Sponsors](https://github.com/sponsors/JustChr) contribution or a coffee
  on [Ko-fi](https://ko-fi.com/justchr) keeps it going.

The descriptor catalogue, metadata, translations and reference docs are all
generated from BMW's exports by the pipeline in [`tools/`](tools/) — see
[tools/README.md](tools/README.md) before hand-editing any generated file.
How the code fits together — diagrams and a map of every module — is in
[docs/architecture.md](https://github.com/JustChr/BavarianData/blob/main/docs/architecture.md).

## Credits & license

Released under the [MIT License](LICENSE). This integration began as a
continuation of the public-domain
[`bmw-cardata-ha`](https://github.com/JjyKsi/bmw-cardata-ha) by **JjyKsi**;
that project carried no licensing restrictions, and the original author is
credited in [`NOTICE`](NOTICE) out of respect for their work.

The MIT License covers the code, not the name "BavarianData" or its logo. A
modified copy published as its own project needs its own name, domain and logo;
see [`NOTICE`](NOTICE).

"BMW", "Mini", "Rolls-Royce", and "CarData" are trademarks of their respective
owners. This is an independent, community-built integration and is **not**
affiliated with, endorsed by, or sponsored by BMW Group. Use at your own risk;
see the warranty disclaimer in the [LICENSE](LICENSE).
