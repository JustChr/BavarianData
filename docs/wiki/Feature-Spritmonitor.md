# Spritmonitor: every charge on spritmonitor.de, without typing it in

> 🇩🇪 [Deutsch](DE-Feature-Spritmonitor)

[Spritmonitor.de](https://www.spritmonitor.de) keeps track of a vehicle's
fill-ups and charges: you enter each fill-up or charge, and it works out
consumption and costs over the months and compares your car with others of the same model. Most people
type every charge in by hand. BavarianData already knows each charge, so it can
file it for you: once the cable is out, the charge is added to your vehicle on
Spritmonitor as one entry.

- **Free.** A free Spritmonitor account is enough.
- **No API quota.** It uses the charges BavarianData records from BMW's live
  stream, not the [50 requests a day](Feature-API-Quota).
- **Off by default, per car.** Nothing leaves Home Assistant until you switch it
  on for a car, and charges that ended before that are never sent.

## What an entry holds

| Spritmonitor field | From |
| --- | --- |
| Date | The day the charge ended, in Home Assistant's time zone |
| Odometer | The car's mileage at the end of the charge (in miles if your Spritmonitor vehicle is kept in miles) |
| Energy (kWh) | The wallbox meter's figure when you [bound one](Settings-Reference#charging-costs--history), or BMW's charging history; otherwise what reached the battery. The entry says which (*measured by wallbox* or *by vehicle*), because the battery figure leaves out the charging losses |
| Charge level after charging | The car's SoC at the end. A charge that ends at 100 % is a full one |
| AC or DC, power, duration | What the car said; the duration leaves out the time it waited with the cable in |
| Price | The charge's [cost](Feature-Charging-History-and-Cost) (home tariff, BMW's billed cost or one you entered), in the currency it has. Left empty when there is none, so you can add a public charger's price yourself |

The position, the address and the energy mix are not sent.

**One plug-in, one entry.** A car on a schedule charges, waits, charges again
and warms itself up before you leave; BavarianData keeps all of that as one
charge (the *plug-in*), and so does the entry. It is sent once the cable comes
out, or when the next drive starts if the unplug went unreported. A car that
never reports its plug keeps its runs apart, so there each run becomes an entry
of its own when it ends. A charge that was only the car heating or cooling
itself is not sent.

**A charge seen only in part** (charging had already begun when Home Assistant
noticed it, or Home Assistant restarted during it) holds less energy than went
in. It is filed as a partial charge **without** a charge level and with a note,
so Spritmonitor doesn't work out a consumption from too few kilowatt-hours: it
carries the energy over to the next charge instead.

**Your Spritmonitor vehicle's first entry** is filed as Spritmonitor's *first*
entry, which keeps its charge level as the starting point for the ones after it.

**Set the battery capacity in Spritmonitor.** For an electric car, Spritmonitor
takes a charge level only when the vehicle's battery capacity is filled in
(*My account → Edit vehicle → Battery capacity*). Without it, charges still go in, but without
their charge level, so a partial charge gets no consumption of its own. The log
says so once.

## Set it up

1. **A Spritmonitor account:** if you don't have one yet,
   [register](https://www.spritmonitor.de/en/register.html) on spritmonitor.de
   (**Register**). It is free.
2. **Your car on Spritmonitor:** on **My account**, press **Add vehicle** and
   pick **Electricity** as the **Fuel type**. Fill in the **Battery capacity** too:
   without it, Spritmonitor takes no charge level. A plug-in hybrid needs an
   electricity tank next to its fuel tank. A car that is already there only
   needs the capacity checked (*Edit vehicle*).
3. **The token:** on **My account**, open **Change password**, go to
   **API Access Tokens** and press **Create new token**. Copy it right away:
   Spritmonitor shows it only once.
4. **In Home Assistant:** go to **Settings → Devices & services → BavarianData →
   Configure → Share live data → Spritmonitor (charging log)**. With more than one
   car, pick the car first.
5. Switch on **Log charges in Spritmonitor**, paste the token into **API token**
   and press **Submit**. BavarianData asks Spritmonitor for your vehicles, which
   also checks the token; a token Spritmonitor refuses is said on the screen.
6. Pick the **Spritmonitor vehicle** the charges go to and press **Submit**.

The next charge that ends with the cable out appears on Spritmonitor a few
seconds later.

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-spritmonitor-target.png?v=2026-12-08" alt="The second screen, Spritmonitor vehicle: a dropdown of the account's vehicles with an electricity tank, here BMW i4 (M BD 4711)" width="460" />
</p>

Every field is described in the
[settings reference](Settings-Reference#spritmonitor-charging-log).

## Questions

### Will it send my old charges?

No. Only charges that end after you switch it on are sent. Switching it off and
on again, or picking another Spritmonitor vehicle, starts from that moment too.

### What if I correct an entry in Spritmonitor?

It stays as you corrected it. Each charge is sent once; BavarianData never
changes or deletes an entry afterwards.

### Can a charge end up on Spritmonitor twice?

No. BavarianData remembers what it sent across restarts, and each entry carries
a key Spritmonitor recognises: if an answer gets lost and the entry is sent
again, Spritmonitor updates the entry it already has instead of adding a second.

### A plug-in hybrid

Pick the plug-in hybrid's electricity tank on the second screen. Spritmonitor
lists the tanks by name, such as *BMW X5 xDrive50e, Strom*.

### Two cars

Each car has its own switch, token and Spritmonitor vehicle; a car added later
doesn't inherit them. See [multiple cars](Feature-Multiple-Cars-and-Accounts).

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-spritmonitor-vehicle.png?v=2026-12-08" alt="The vehicle question with two cars: a Vehicle dropdown and a Next button" width="460" />
</p>

### Nothing arrives in Spritmonitor

- The log says *Spritmonitor refused the token*: create a new token, as in
  step 3, and paste it again. Until then that car is tried only every six hours;
  saving its settings tries again at once.
- The log says *Spritmonitor no longer accepts this version of BavarianData*:
  your token is fine, but Spritmonitor refuses the id this version of
  BavarianData identifies itself with. Update BavarianData; the charges wait
  until then.
- The log says *Spritmonitor takes no entries for … Spritmonitor vehicle*: the
  vehicle was deleted on spritmonitor.de, or the token belongs to another
  account. Pick the vehicle again; the charges wait until then.
- The log says *Spritmonitor refused the charge*: the reason follows in the same
  line. That charge is skipped, the ones after it still go.
- The cable is still in: the charge is sent when it comes out.
- Spritmonitor couldn't be reached: the charge is tried again within the hour.
  If Spritmonitor's server fails on one charge three times, the log says so
  and that charge is skipped, so it can't hold back the ones after it.
