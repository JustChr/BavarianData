# 3. Add & authorize the integration

> 🇩🇪 [Deutsch](DE-Getting-Started-3-Add-and-Authorize)

You need the portal prep from [step 1](Getting-Started-1-BMW-Portal-Setup) done
first: a **CarData Client** created and subscribed to **both** CarData API and
CarData Streaming. That applies to **both** setup paths below — the guided path
only saves you copying the client ID by hand, it doesn't skip creating the
client.

Start setup:

1. **Settings → Devices & Services → Add Integration → BavarianData: Connect
   Home Assistant to BMW CarData**.
2. Pick a setup path — **Guided** or **Manual**:

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-setup-chooser.png" alt="First screen: reminder to create a CarData Client subscribed to both services, then a choice between Guided setup (recommended) and 'I'll paste the Client ID myself'" width="520" />
   </p>

## Guided vs Manual — which to pick

Both paths need the same portal client and both end the same way (device
authorization → a live stream). They differ only in **how the client ID gets in**
and **how the stream is switched on**:

| | **Guided** (recommended) | **Manual** |
| --- | --- | --- |
| Client ID | discovered for you | you copy & paste it |
| Switching on the stream | one click — an **Activate BMW data** bookmarklet you run on the portal, before authorizing | the same bookmarklet, after authorizing and picking clusters |
| Which fields turn on | a sensible **default** set (fine-tune later) | **exactly** the clusters you tick |
| Best when | you just want it working with no copying | you want to choose clusters up front |

You can always change the streamed clusters afterwards from
**Configure → Choose streamed data**, which uses the same one-click activator
again — see [step 4](Getting-Started-4-Choose-Data).

## Guided path

1. Choose **Guided setup (recommended)**. Home Assistant serves a small
   activation page. **Drag the *Activate BMW data* button to your bookmarks bar**,
   replacing any older one. Each setup makes a new button, and one kept from an
   earlier try can't reach Home Assistant:

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-setup-bookmarklet.png" alt="The served activation page with a draggable 'Activate BMW data' bookmarklet button, a box to paste the portal's result into, and a console fallback" width="600" />
   </p>

2. Open the **BMW or MINI portal**, sign in, go to a vehicle's **stream setup**
   page (BMW CarData → **Change data selection**), and click the **Activate BMW
   data** bookmark. This is the page it runs on:

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bmw-portal-stream-setup.png" alt="BMW CarData stream-setup page ('Selection of vehicle data') listing the streamable technical descriptors for an i5 eDrive40" width="760" />
   </p>

   The bookmarklet finds your client ID, checks the vehicle, and turns on the
   default data fields — **all in your own browser**, so no password or session
   ever leaves it. You'll see it read the available fields…

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bmw-portal-bookmarklet-running.png" alt="The same portal page with a 'BavarianData — Reading available fields…' progress box in the top-right corner, with a close button" width="760" />
   </p>

   …then report how many are active:

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bmw-portal-bookmarklet-done.png" alt="Portal page with a 'BavarianData — 224 fields active' box showing the result under 'Copy this and paste it into Home Assistant', a Copy button and a close button" width="760" />
   </p>

   Back in Home Assistant, the guided screen waits for that result:

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-setup-guided.png" alt="Guided activation screen: run the bookmarklet on the portal, then Home Assistant continues automatically or you paste the short result" width="520" />
   </p>

   - On an **https** Home Assistant the activator reports back and setup
     **continues on its own**. If the box on the portal shows a **Copy** button
     instead, the report didn't get through: press **Copy**, paste the result
     into the box at the bottom of the BavarianData setup page, and press
     **Send to Home Assistant**. Setup then carries on.
   - On an **http** Home Assistant, press **Copy** in the box the activator shows
     (pictured above) and **paste** the short (non-secret) result into the field.

3. Continue with **device authorization** (below). When it finishes, the default
   clusters are already streaming — fine-tune them any time from
   **Configure → Choose streamed data**.

## Manual path

1. Choose **I'll paste the Client ID myself** and paste the **client ID** you
   copied from the portal.

   <p align="center">
     <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-setup-manual.png" alt="Manual path: a recap of the portal setup and a field to paste the CarData Client ID" width="520" />
   </p>

2. Continue with **device authorization** (below).
3. When authorization succeeds, setup moves straight into the **cluster picker**.
   Choose your clusters, then run the **Activate BMW data** bookmarklet exactly as
   on the [guided path](#guided-path). Continue with
   [step 4](Getting-Started-4-Choose-Data).

## Device authorization (both paths)

Home Assistant shows a **link and a code**. Open the link, sign in, and approve
the device on BMW's site. When BMW accepts the approval, the dialog **continues
on its own** — there is nothing to click in Home Assistant. If the code times
out, press **Submit** for a fresh one and try again.

<!-- screenshot: config-flow-authorize (device link + user code) -->

## If onboarding fails with "access denied"

BMW's authorization backend is sometimes flaky and can report *access denied*
even though your login clearly worked and you never saw a consent page. **This
is a known BMW-side quirk, not a fault in the integration**, and it has a
reliable workaround — see
[Troubleshooting → "access denied"](Troubleshooting-Setup-and-Stream#onboarding-fails-with-access-denied).

## Re-authorizing later

If BMW later invalidates the token, run **Configure → Connection → Re-authorize with BMW**.
Running **Add device** again with the same client ID also works — the existing
entry is re-authorized in place and keeps its history. (Removing the integration
yourself deletes its recorded history.)

**Next:** [4. Choose which data to stream →](Getting-Started-4-Choose-Data)
