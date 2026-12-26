# Troubleshooting: setup, stream & quota

> 🇩🇪 [Deutsch](DE-Troubleshooting-Setup-and-Stream)

Part of [Troubleshooting & FAQ](Troubleshooting-and-FAQ). Setting up, signing in, the live stream, fetches and the daily quota.

- ["Authorization didn't finish": access_denied during setup](#onboarding-fails-with-access-denied)
- ["This BMW account is already set up in Home Assistant"](#setup-says-this-bmw-account-is-already-set-up)
- [A new car shows up as its VIN, with no model](#a-new-car-shows-up-as-its-vin-with-no-model)
- [A Configure screen shows empty lines after an update](#configure-empty-after-update)
- [No data arriving ("No BMW CarData stream data received")](#no-data-arriving)
- ["BMW CarData stream not authorized" (MQTT rc=5, Not authorized)](#stream-authorization-failing)
- [Only one stream per account](#only-one-stream-per-account)
- [A fetch fails with "HTTP 400" or another HTTP error](#a-fetch-fails-with-http-400-or-another-http-error)
- ["BMW CarData API quota exhausted"](#quota-exhausted)

## "Authorization didn't finish": access_denied during setup

<a id="onboarding-fails-with-access-denied"></a>

Home Assistant shows this as **"Authorization didn't finish"**, with *"We
couldn't complete the device authorization"* and `access_denied` in the details.
BMW's device-authorization backend can return `access_denied` ("The user has
declined authorization") **even though you never saw a consent page and the
login clearly worked**. This is flakiness on BMW's side, not the integration —
BMW support has confirmed (in response to a ticket) that the device-code flow is
handled by an internal partner system with "sync problems." There is nothing the
integration can do to fix it.

> **Update, 2026-07-28 — BMW says this is fixed.** BMW notified several projects
> that the partner-system sync problem has been resolved, and confirmed it by
> email to users who had raised tickets. Most affected people got through
> immediately afterwards. **Affected clients are not repaired in place**: BMW's
> instruction is to **delete the CarData client in the portal, create a new one**
> (tick both subscriptions), and run the device flow again with the new client
> ID. If you have been stuck for weeks, do that first — before working through
> the ritual below.

If it still fails, two things outside the flow itself have repeatedly turned out
to be the cause:

- **MyBMW app privacy settings.** Several people only got through after setting
  the profile's privacy/data-sharing settings to **all** in the MyBMW app and
  then **starting the car once** so the change is applied. You can turn them back
  down afterwards.
- **Ad blockers.** AdGuard, Pi-hole and friends can break the portal's approval
  page. Disable them for the attempt.

Beyond that it can take a few attempts. This sequence has worked reliably
(multiple times) for others:

1. Open a **fresh incognito/private browser window**.
2. Go to the My BMW / CarData portal **manually** — do **not** use the
   pre-filled complete link, and strip any `?user_code=…` from the URL.
3. Sign in, open **Authenticate device** ("Gerät authentifizieren"), then
   **type the user code by hand** (make sure no "incorrect code" banner appears)
   and approve. You'll typically land on a "Login successful" / "continue in the
   car" screen — **you don't need to do anything in the car**; that screen is
   just confirmation. Go straight back to Home Assistant and press **Submit**.
4. If the code timed out meanwhile, press **Submit** in Home Assistant for a
   fresh code and repeat.
5. Still failing after several tries? **Delete the client** in the BMW portal,
   create a new one (tick **both** subscriptions), and redo auth with the new
   client ID.

If none of that helps, **stop retrying and wait**. This is genuinely a lottery
on BMW's side. Many users only got through after leaving it alone for several
hours to a couple of days (sometimes it starts working overnight with no further
action); rapid retries don't seem to speed it up. There's no single trick that
works for everyone. For the hardest cases the only lever left is BMW support:
**bmwcardata-b2c-support@bmwgroup.com** (include your reference ID from the
error, if BMW showed one).

## "This BMW account is already set up in Home Assistant"

<a id="setup-says-this-bmw-account-is-already-set-up"></a>

One config entry covers a whole CarData account, **including every car on it** —
there is no need for a second entry per car, and setup refuses one, even when you generated a second Client ID in the BMW portal.

BMW allows only **one stream connection per account**, so two entries for the
same account would lock each other out in turns, and both would count against
the same 50-request daily quota while claiming 50 each. To move the existing entry
to a new Client ID of the same account, use **Reconfigure** on the integration:
it keeps the cars and their history. Two
*different* accounts are fine side by side — see
[Multiple cars & accounts](Feature-Multiple-Cars-and-Accounts).

## A new car shows up as its VIN, with no model

<a id="a-new-car-shows-up-as-its-vin-with-no-model"></a>
Everything that names a car — model, series, software version, the device name
itself — comes from one REST call to BMW. Until it has answered, a car is a bare VIN.

It is fetched automatically the first time a car is seen on the stream, and
again after every Home Assistant start for any car still without it (one
request per such car). To ask right away, run **Configure →
Fetch from BMW now → Fetch basic vehicle info**, which covers every car on the
entry.

The same call tells the integration the drivetrain and which side the driver
sits on, so without it a right-hand-drive car has its doors drawn on the wrong
side of the card. A failed call leaves a warning in the log
(`basic data request failed`) with BMW's status code.

Its streamed fields are a separate matter: BMW's Data Selection is per vehicle
and portal-only, so tick the new car's fields via **Configure → Choose streamed
data**. See [Multiple cars & accounts](Feature-Multiple-Cars-and-Accounts#adding-a-car-later).

## A Configure screen shows empty lines after an update

<a id="configure-empty-after-update"></a>

Symptom: after updating BavarianData, a **Configure** screen opens with rows,
fields or buttons that have no text, and its title is only the integration's
name. It happens on screens the update added (#287).

The browser loads an integration's screen texts once and keeps them until the
page is reloaded. A tab that stayed open across the update and the restart still
has the old texts, so a new screen has nothing to show. **Hard-refresh the
browser** (Ctrl+F5, Cmd+Shift+R on a Mac), or reset the companion app's
frontend cache (see [the mobile-app section](Troubleshooting-The-Card#custom-element-doesnt-exist-app)),
then open the screen again.

## No data arriving ("No BMW CarData stream data received")

<a id="no-data-arriving"></a>

1. Make sure you completed [step 4](Getting-Started-4-Choose-Data) — descriptors
   must be ticked **and saved** in the portal's Data Selection.
2. Trigger a lock/unlock in the MyBMW app to prompt the car to send an update.
3. Run **`bavariandata.get_coverage_report`**
   ([Services](Services-Reference#get_coverage_report)) — it tells you exactly
   which expected descriptors haven't arrived, so you can tell a selection
   problem from a car-doesn't-send-it problem. A cluster with *some* fields
   arriving is healthy; one with none is the selection problem.
4. Still nothing? **Take a real drive** of about ten minutes, then park, lock the
   car and wait 15 minutes. Some older cars send nothing until
   [a trip ends](Feature-Trips#older-cars-that-report-only-at-the-end-of-a-trip).
5. If the drive brings nothing either, **request your data archive** on the BMW
   CarData page in the portal. It comes straight from BMW, without BavarianData.
   If it has no mileage, fuel or charge level and no position, BMW holds no such
   data for your car. Changing settings in Home Assistant can't fix that; ask BMW
   support. Locking, unlocking and finding the car in the MyBMW app can work all
   the same. Don't post the archive: it contains your VIN and can contain positions.

If nothing streams for **48 hours**, a repair issue titled **"No BMW CarData
stream data received"** appears under **Settings → Repairs**, pointing back here.
If the stream works but one cluster you selected has sent nothing at all for
days, the repair is **"A selected data cluster has never streamed"** instead: that
cluster isn't saved in the portal's Data Selection, or your car doesn't produce
that data. Re-activate it under **Configure → Choose streamed data**, or unselect
it.

## "BMW CarData stream not authorized" (MQTT rc=5, Not authorized)

<a id="stream-authorization-failing"></a>

If the stream is rejected as **unauthorized** (`MQTT rc=5`, logged as
`Not authorized`) and stays that way, a repair issue titled **"BMW CarData stream
not authorized"** appears under **Settings → Repairs**. The integration retries and
re-authorizes on its own first; the repair only appears once that hasn't
recovered it for a while.

If a freshly renewed token is refused too, the login isn't the problem, and the
repair is titled **"Another program holds the BMW stream"** instead: see
[one stream per account](#only-one-stream-per-account). Otherwise there are two
usual causes:

1. **Stale tokens.** Run **Configure → Connection → Refresh tokens now**. If it keeps
   failing, **Configure → Connection → Re-authorize with BMW** (the refresh token expires
   roughly every two weeks — see
   [access denied](#onboarding-fails-with-access-denied) if the re-auth itself
   is rejected).
2. **Another client holds the stream.** BMW allows only
   [one stream per account](#only-one-stream-per-account) — disconnect any other
   CarData client, then reload the integration.

## Only one stream per account

<a id="only-one-stream-per-account"></a>

BMW allows a **single concurrent streaming client** per account (GCID). The one
that has the stream keeps it, and BMW refuses every other with *not authorized*
(MQTT rc=5), the answer a wrong login gets too. The stream changes hands only when
its holder lets go, at least once an hour to renew its login, so two programs take
turns locking each other out: values stop for minutes or hours, the connection
sensor shows the stream as not connected for long stretches, and evcc loses the
state of charge.

When a freshly renewed login is refused as well, BavarianData knows another
program holds the stream. It tries again every few minutes and picks the stream
up as soon as it is free; if that takes more than half an hour, the repair
**"Another program holds the BMW stream"** appears under **Settings → Repairs**.

The most common second client is **evcc's own BMW CarData vehicle**; others are
a second CarData integration, an ioBroker or openHAB adapter, a MagicMirror
module or a Garmin widget. You don't have to choose between them: let
BavarianData hold the stream and give it to the others over MQTT with the
[MQTT bridge](Feature-evcc-and-Wallbox-Bridge#one-stream-per-account), which
has a table of what to set for each tool. A second CarData integration in Home
Assistant can't share it; pick one.

## A fetch fails with "HTTP 400" or another HTTP error

<a id="a-fetch-fails-with-http-400-or-another-http-error"></a>
A `fetch_*` call or the daily refresh that BMW refuses logs a line like
`HTTP 400 (CU-105: No permission for specified containerId) for GET …`. The
`CU-` code is BMW's. The ones worth knowing:

| Code | Meaning | What to do |
| --- | --- | --- |
| CU-104 | No permission for this car | The car isn't mapped to your account or isn't telematics-capable. Check it is listed at BMW's CarData portal. |
| CU-105 / CU-121 | The telemetry container is unknown or malformed | Configure → Connection → **Reset telemetry container** ([Settings](Settings-Reference#the-configure-menu)), then fetch again. |
| CU-403 | Forbidden | BMW refuses every request from your account, even the list of its cars, while the stream keeps working. Check the permissions in the [diagnostics](Troubleshooting-Getting-Help#download-diagnostics). Without **CarData API**, delete the client in the portal, create a new one with both subscriptions ticked, and give Home Assistant the new ID with **Reconfigure** ([how](Getting-Started-1-BMW-Portal-Setup#finding-your-client-id-again)). BMW also blocks the API by where the request comes from: it refuses requests from Ukraine and Russia (BMW support, November 2026), whatever country the account belongs to, and only an EU VPN gets around that. If **CarData API** is there and none of that applies, only BMW can say why: write to **bmwcardata-b2c-support@bmwgroup.com** with the log line and its time. |
| CU-400 | Bad request | BMW refuses one field of a container, and with it the whole fetch (it did so for the service items for a week in October 2026). If the daily fetch fails with CU-400, report it in an issue. |
| CU-429 | Too many requests | See [quota exhausted](#quota-exhausted) below. |

The stream is not affected by any of these.

**HTTP 502 (Bad Gateway) or 503** with no `CU-` code means BMW's front server couldn't reach the service behind it: an
outage on BMW's side, not a fault in your setup. If the CarData portal shows
errors for your car at the same time, that confirms it. Each attempt still
spends quota, so don't keep fetching; the daily refresh tries again, and the
stream usually keeps delivering in the meantime. (One such outage hit several
countries from 23 to 26 Oct 2026.)

After such an outage, if the stream stays connected but sends nothing, not
even after a lock or unlock in the app, look at the car's stream setup page in
the portal: the October 2026 outage deleted some cars' Data Selection. Save it
again, or run **Configure → Choose streamed data**, and the stream delivers
within a minute.

If the code is something else, or there's no code, [open an
issue](Troubleshooting-Getting-Help#where-to-get-help) with the line, after replacing the VIN in its path
with `…`.

## "BMW CarData API quota exhausted"

<a id="quota-exhausted"></a>

If you've spent all [50 REST requests](Feature-API-Quota) of the day, a repair
issue titled **"BMW CarData API quota exhausted"** appears under **Settings →
Repairs**, telling you when it resets: at 00:00 UTC, when BMW starts a new day.
**Streaming keeps flowing throughout** — only `fetch_*` calls pause.
