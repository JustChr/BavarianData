# Dienste

> 🇬🇧 [English version](Services-Reference)

Jeder Dienst ist unter **Entwicklerwerkzeuge → Aktionen** verfügbar und (die
meisten) auch als Schaltfläche im Menü **Konfigurieren** der Integration.

Jeder Dienst, der sich auf ein Auto bezieht, hat eine Auswahl **Fahrzeug**
(`device_id`), dazu die älteren Felder `vin` und `entry_id`, die weiter
funktionieren. Mit einem Auto brauchst du keines davon. Wer das Auto wählt,
wählt damit auch sein Konto; bei **zwei Konten** (etwa einem BMW- und einem
MINI-Konto) genügt also die Auswahl.

Bei **zwei Autos** lehnt ein Dienst, der für ein Auto arbeitet (Reifendiagnose,
Kilometerbericht, Export …), **einen Aufruf ohne Auto ab**, und die Fehlermeldung
nennt die Autos zur Auswahl. Dienste, die alle Autos lesen (`fetch_telematic_data`,
`get_charging_sessions`, `get_charging_places`, `get_trips`, `get_coverage_report`,
`import_statistics`), lesen ohne Angabe weiterhin alle. Eine VIN, die kein Auto
des Kontos ist, wird abgelehnt, bevor Kontingent verbraucht wird. Ein Aufruf
ohne Kontingent, ohne gültiges Token oder den BMW ablehnt, schlägt mit dieser
Meldung fehl: Die Automation bricht ab, statt so auszusehen, als hätte sie
funktioniert.

## Abruf-Dienste — verbrauchen API-Kontingent ⚡

Jeder davon verbraucht **eine oder mehrere** deiner
[50 Anfragen pro Tag](DE-Feature-API-Quota). Die ersten beiden laufen einmal am Tag
automatisch als [tägliche Aktualisierung](DE-Feature-API-Quota#the-daily-refresh);
von Hand aufgerufen holen sie nur früher ab und verbrauchen eine Anfrage mehr.

| Dienst | Was er abruft |
| --- | --- |
| `bavariandata.fetch_telematic_data` | Aktueller Inhalt des Telematik-Containers — jedes Feld, das BMW nicht streamen kann, und die streambaren Felder deiner Datengruppen, in einer Anfrage. Ohne `vin` werden **alle Fahrzeuge des Kontos** aktualisiert, je eine Anfrage. |
| `bavariandata.fetch_vehicle_mappings` | Mit dem Konto verknüpfte Fahrzeuge und ihr Status PRIMARY/SECONDARY. Ein primäres Fahrzeug, das dieser Eintrag noch nicht kennt, wird als Gerät angelegt (einmalig eine weitere Anfrage). Das Streaming schaltet das nicht ein — hake die Felder des Fahrzeugs im Portal über **Konfigurieren → Gestreamte Daten auswählen** an. |
| `bavariandata.fetch_basic_data` | Statische Fahrzeugdaten (Modell, Baureihe, …). |
| `bavariandata.fetch_charging_history` | BMWs Ladevorgänge (seitenweise; optional `from`/`to`), in den lokalen Verlauf importiert und um gemessene Netzenergie ergänzt. |
| `bavariandata.fetch_tyre_diagnosis` | Reifendiagnose aus Smart Maintenance — Profiltiefe, Restlaufleistung, Defektstatus pro Rad. Befüllt die Reifen-Sensoren und das Raddiagramm der Karte. |
| `bavariandata.fetch_location_charging_settings` | Standortbasierte Ladeeinstellungen (seitenweise). |
| `bavariandata.fetch_vehicle_image` | Fahrzeugbild (aktualisiert die zwischengespeicherte Bild-Entität). |

## Lokale Dienste — ohne Kontingent

Diese lesen (oder schreiben) den eigenen Speicher der Integration und kosten
**kein** Kontingent.

| Dienst | Was er tut |
| --- | --- |
| `bavariandata.get_charging_sessions` | Gespeicherte Ladevorgänge als Antwortdaten. |
| `bavariandata.get_charging_places` | Die Orte, an denen das Auto geladen hat, mit der Geschwindigkeit an jedem — siehe unten. |
| `bavariandata.get_trips` | Gespeicherte Fahrten als Antwortdaten (Endpunkte als Ortsnamen), dazu eine gerade laufende Fahrt. |
| `bavariandata.get_driving_summary` | Die Monatsübersicht der Fahrten. |
| `bavariandata.get_efficiency` | Gemessener Verbrauch, die daraus folgende reale Reichweite, der Ladeverlust und der Monatsverlauf — siehe unten. |
| `bavariandata.get_mileage_report` | Wie viel das Auto gefahren wird und wie es zu seinem Kilometerkontingent steht — siehe unten. |
| `bavariandata.get_fuel_history` | Tankvorgänge und Kraftstoffverbrauch eines Benziners, Diesels oder Plug-in-Hybrids, abgelesen am Tankinhalt — siehe unten. |
| `bavariandata.get_evcc_config` | Die evcc-Fahrzeugkonfiguration `custom` für ein Auto, dazu die MQTT-Topics der Brücke — siehe unten. |
| `bavariandata.set_trip_class` | Korrigiert die Zuordnung einer Fahrt (geschäftlich/privat/Pendeln). |
| `bavariandata.merge_trips` | Macht eine Fahrt aus mehreren aufeinanderfolgenden — siehe unten. |
| `bavariandata.separate_trip` | Zerlegt eine zusammengefasste Fahrt wieder — siehe unten. |
| `bavariandata.delete_trips` | Löscht Fahrten endgültig — siehe unten. |
| `bavariandata.set_charge_cost` | Trägt ein, was eine Ladung gekostet hat (ein Beleg), oder nimmt es zurück — siehe unten. |
| `bavariandata.set_refuel_cost` | Trägt ein, was ein Tankvorgang gekostet hat, oder nimmt es zurück — siehe unten. |
| `bavariandata.mark_trip_start` | Vermerkt, wann eine Fahrt begann, für ein Auto, das erst nach dem Parken meldet — siehe unten. |
| `bavariandata.export_history` | Liefert einen Monat als CSV oder druckbaren HTML-Bericht. |
| `bavariandata.get_coverage_report` | Selbsttest der Deskriptor-Abdeckung — siehe unten. |
| `bavariandata.import_statistics` | Baut die Langzeitstatistiken aus dem Speicher neu auf. |
| `bavariandata.activate_stream_fields` | Ersetzt, welche Attribute BMW streamt, indem es die Stream-Setup-Anfrage des Portals nachspielt — siehe unten. |

## Details zu den Feldern

### `get_charging_sessions` / `get_trips`

`vin`, `from`, `to`, `limit`. Liefert Datensätze, neueste zuerst, als
**Antwortdaten** (in den Entwicklerwerkzeugen *Antwort zurückgeben* anhaken).

Ein reines Datum steht für den **ganzen Tag** in der Zeitzone von Home
Assistant, egal an welchem Ende: `from: 2026-08-01` beginnt um deine Mitternacht
und `to: 2026-08-31` reicht bis zum Ende des 31., eine Anfrage für einen Monat
verliert also nicht stillschweigend den letzten Tag. Gibst du stattdessen ein Datum mit Uhrzeit an, wird es genau so verwendet.

`get_trips` liefert außerdem **`open_trips`** — eine gerade laufende Fahrt, die noch
nicht im Fahrtenbuch steht: ohne Ende, ohne Zuordnung, mit vorläufiger Strecke und,
bei eingeschalteter Routenaufzeichnung, der bisherigen Route. Sie wird immer dann
mitgeliefert, wenn das angefragte Fenster **den jetzigen Moment enthält** (auch ganz
ohne Fenster): Eine Anfrage für letzten März meint offensichtlich nicht die Fahrt
von gerade eben, eine für diesen Monat offensichtlich schon. Siehe
[Fahrten](DE-Feature-Trips#seeing-the-drive-thats-happening-now).

Jeder Ladevorgang aus `get_charging_sessions` trägt außerdem
**`since_last_charge`**, das Fahren zwischen ihm und der Ladung davor: `km`,
`kwh_per_100km`, `temp_c`, `temp_min_c`, `temp_max_c` und `avg_speed_kmh`. Ein
Wert, der sich nicht bestimmen lässt, ist `null`, ebenso der ganze Block ohne
Kilometerstand bei beiden Ladungen. Siehe
[Seit der letzten Ladung](DE-Feature-Charging-History-and-Cost#seit-der-letzten-ladung).

### `get_charging_places`
`vin`, `from`, `to` (ganze Tage, wie oben). Liefert **`places`**, die
meistbesuchten zuerst, aus den gespeicherten Ladevorgängen berechnet, und
**`locations_remembered`** (ob *Ladeorte merken* an ist). Jeder Ort trägt `zone`,
`address`, `provider`, `latitude`/`longitude` (nur mit gemerkten Orten),
`assumed`, `unnamed`, `kind` (`ac`, `dc` oder `mixed`), `visits`, `first_visit`,
`last_visit`, `energy_kwh`, `typical_minutes`, `avg_kw` mit `power_visits`,
`best_kw`, `minutes_per_10` mit `rate_visits`, `preconditioning` (`on`/`off` oder
null) und `curves`. Ein Wert aus einem Besuch ist der dieses Besuchs, ab zwei ist
es der Median. Siehe [Ladeorte](DE-Feature-Charging-History-and-Cost#charging-places).

### `get_driving_summary`

`vin`, `month` (`YYYY-MM`, Standard: aktueller Monat) oder `from` / `to` (Daten) für
jeden anderen Zeitraum, ein Ende darf offen bleiben. Ein Zeitraum hat keinen Vormonat,
daher sind `mom_delta_km` und `mom_delta_percent` dann `null`, und die Antwort nennt
`from` und `to` statt `month`. Liefert Strecke, die
Aufteilung geschäftlich/privat/Pendeln, Verbrauch, Rekuperation, eine
Fahrstil-Bewertung, die häufigsten Ziele und (mit Tarif) geschätzte Fahrtkosten.

Der Verbrauch kommt als zwei unabhängige Werte, von denen jeder fehlen kann, wenn
seine Eingangswerte keinen tragen:

- **`energy_balance`** — ein Objekt mit `kwh_per_100km` sowie dem Fenster und den
  Eingangswerten. Seine **`source`** sagt, welche Seite des Ladegeräts es
  beschreibt: `"grid"` nur, wenn jeder beteiligte Ladevorgang ein gemessenes
  `grid_kwh` hatte, sonst `"battery"` (BMW streamt die *batterieseitige*
  Ladeleistung, ein geschätzter Ladevorgang hat die Wand also nie gemessen). Lies
  `source`, bevor du die Zahl beschriftest — die beiden unterscheiden sich um die
  Ladeverluste.
- **`avg_consumption_kwh_per_100km`** — batterieseitig, aus den Fahrten.

Die Rekuperation ist `recuperation_kwh_per_100km`, ein nach Strecke gewichtetes
Mittel statt einer Summe. Siehe
[wie der Verbrauch gemessen wird](DE-Feature-Trips#how-consumption-is-measured).

### `get_efficiency`

`vin`. Liefert das gemessene Effizienzprofil: Verbrauch, die daraus folgende reale
Reichweite, den Ladeverlust und einen Verlauf Monat für Monat. Liest den lokalen
Speicher und kostet daher kein BMW-API-Kontingent.

- **`consumption`** — batterieseitiges `kwh_per_100km` plus `window_days` (30, 90,
  365 oder `null`, wenn der ganze Verlauf nötig war) und das Kilometerstand-Fenster,
  über das gemessen wurde. **`grid_consumption`** ist derselbe Wert ab Steckdose, nur
  vorhanden, wenn jede Ladung im selben Fenster ein gemessenes `grid_kwh` hatte.
- **`measured_loss_percent`** — die Differenz der beiden, wenn es beide gibt. Sie ist
  *gemessen* und etwas anderes als die
  [Einstellung Ladeverluste (%)](DE-Settings-Reference#charging-costs--history), die
  eine Annahme für die Kostenrechnung ist.
- **`range`** — `full_km`, `now_km` (mit der aktuellen Ladung skaliert), `bmw_km`
  (die Prognose des Autos) und `vs_bmw_percent`. Fehlt, wenn Kapazität oder
  Verbrauch unbekannt sind.
- **`capacity_kwh` / `capacity_source`** — `measured`, sobald der Batteriezustand
  sicher ist, sonst `bmw`.
- **`trend`** — ein Eintrag pro messbarem Kalendermonat, älteste zuerst; Monate, deren
  Ladungen nicht genug Strecke einschließen konnten, fehlen, statt als null zu
  erscheinen.
- **`cost_per_100km` / `currency` / `energy_mix`** — die laufenden Kosten dieses
  Monats und woher seine Energie kam.
- **`by_temperature`** — Verbrauch je Band der Außentemperatur, aus Fahrten mit
  [Wetter entlang der Strecke](DE-Feature-Trips#weather-along-the-route-opt-in):
  `bands` (je `from_c`, `to_c`, `trips`, `km`, `kwh_per_100km`, Letzteres `null` unter
  30 km), `cold_kwh_per_100km` (unter 5 °C), `mild_kwh_per_100km` (15–25 °C),
  `cold_penalty_percent` und `trips`. Sein `status` ist `ok`, `no_weather` oder
  `plug_in_hybrid`.

- **`bmw_lifetime`** — BMWs eigene Werte über die Lebensdauer aus den OBFCM-Zählern,
  oder `null`, wenn das Auto keine sendet: `fuel_l_per_100km` und `distance_km`, beim
  Plug-in-Hybrid außerdem `electric_kwh_per_100km` (Motor aus), `electric_km`,
  `grid_kwh_per_100km` (alle Fahrten) und `electric_share_percent`.

`status` sagt, warum ein Wert fehlt: `ok`, `not_enough_history`, `no_capacity` oder
`plug_in_hybrid` (Verbrauch, Reichweite, Verlauf und `cost_per_100km` werden bei einem
Hybrid alle zurückgehalten; stattdessen zeigt die Karte `bmw_lifetime`).
Siehe [Effizienz & reale Reichweite](DE-Feature-Efficiency-and-Range).

### `get_mileage_report`

`vin`. Liefert die [Kilometerübersicht](DE-Feature-Mileage) als Antwortdaten, aus
dem täglichen Kilometerprotokoll des Autos, und kostet daher kein
BMW-API-Kontingent. Alle Strecken in km.

- **`odometer_km`**, **`since`** — der neueste Stand und der Tag, an dem das
  Protokoll beginnt.
- **`this_month`**, **`this_year`** — `{km, partial}`; `partial`, wenn der Zeitraum
  vor dem Protokoll begann. Ein unvollständiges `this_year` trägt außerdem
  `estimated_km`, sobald das Tempo bekannt ist: `km` plus die Tage vor dem
  Protokoll in diesem Tempo.
- **`km_per_day`**, **`projected_year_km`** — das 90-Tage-Tempo; `null`, bis die
  Stände vier Wochen abdecken.
- **`months`** — die letzten 12 Kalendermonate, ältester zuerst: `{month:
  "YYYY-MM", km, partial}`, `km` ist `null`, wo das Protokoll nicht hinreicht.
- **`allowance`** — `null` ohne Kontingent. Sonst `kind` (`lease`/`yearly`),
  `start`, `end`, `allowance_km`, `per_year_km` und `status`: `ok`, `ended`,
  `not_started` oder `unknown` (kein Kilometerstand zum Beginn). Bei `ok` oder
  `ended` außerdem `used_km`, `plan_km`, `balance_km` (Plan minus gefahren,
  positiv = unter Plan), `remaining_km`, `days_left`, `km_per_day_left`,
  `projected_km` und `projected_over_km`.

### `get_fuel_history`

`vin`. Liefert die Daten der [Kraftstoff-Ansicht](DE-The-Dashboard-Card#fuel-view-fuel) als
Antwortdaten, abgelesen am Tankinhalt des Autos, und kostet daher kein
BMW-API-Kontingent. Nur ein Auto mit Motor führt ein Tankprotokoll; ein E-Auto
antwortet mit einer leeren Liste.

- **`refuels`** — neueste zuerst: `t`, `km` (der Kilometerstand), `added_l` oder, bei
  einem Auto, das nur Prozent streamt, `added_percent`, der Stand danach und
  `l_per_100km` / `window_km` für die Strecke, die er abgeschlossen hat, wenn sie
  messbar war. Diese Strecke begann bei `window_from`, und `on_the_way` enthält
  ihr `temp_c`, `temp_min_c`, `temp_max_c` und `avg_speed_kmh`. `cost` ist der mit
  [`set_refuel_cost`](#set_refuel_cost) eingetragene Betrag und `cost_per_l`
  dieser Betrag pro Liter; ohne Eintrag sind beide `null`.
- **`currency`** — die Währung, in der ein eingetragener Betrag gilt.
- **`average`** — `{l_per_100km, km, litres, windows}` über die letzten 12 Monate:
  gesamte Liter durch gesamte km aller messbaren Strecken zwischen zwei
  Tankvorgängen. `null`, bis es eine gibt. Eine Strecke zählt ab 150 km und nur,
  wenn sie zwischen 2 und 30 l/100 km ergibt (bei einem Plug-in-Hybrid alles bis
  30).
- **`since_refuel`** — `{km, litres, l_per_100km}` seit dem neuesten Tankvorgang; der
  Wert erst, wenn die Strecke 150 km lang ist.
- **`tank`** — `litres`, `percent` und `range_km` jetzt.
- **`bmw_lifetime`** — wie bei `get_efficiency`, oder `null`.

Ein Tankvorgang ist ein Anstieg um mindestens 5 L (8 % bei einem Auto, das nur
Prozent meldet), während das Auto steht, innerhalb von 25 km Fahrt. Der Tankinhalt ist
auf ein paar Liter genau, eine einzelne Strecke kann also danebenliegen; der
Durchschnitt ist der Wert, auf den man sich verlassen kann.

### `get_evcc_config`

`vin`. Liefert die evcc-Konfiguration für ein Auto, fertig zum Einfügen in
`evcc.yaml`, plus alles, was zur Fehlersuche an der Brücke nötig ist. Liest nur
lokale Zustände und kostet daher kein BMW-API-Kontingent.

- **`yaml`** — der Block `vehicles:`, mit deiner FIN, deinem Topic-Prefix und der
  Akkugröße des Autos schon ausgefüllt. Verwendet werden nur die Felder, die das Auto
  wirklich meldet, und es ist **kein `timeout`** gesetzt (die Brücke sendet
  stattdessen regelmäßig erneut).
- **`enabled`** — ob die Brücke eingeschaltet ist. Das YAML wird in jedem Fall
  erzeugt, veröffentlicht wird aber nichts, solange dies `false` ist.
- **`mqtt_available`** — ob Home Assistant eine geladene MQTT-Integration hat, über
  die veröffentlicht werden kann. `false` ist das Erste, was du prüfst, wenn auf dem
  Broker nichts erscheint.
- **`topic_prefix`**, **`topics`** — das geltende Prefix und jedes Topic, das der
  Brücke gehört.
- **`published_topics`** — die davon gerade veröffentlichten, also das, was dieses
  Auto wirklich meldet. Fehlt `status` in dieser Liste, meldet das Auto keinen
  Steckerstatus — siehe die Fehlerbehebung auf der Seite zur Brücke.

Siehe [MQTT-Brücke (evcc & mehr)](DE-Feature-evcc-and-Wallbox-Bridge).

### `set_trip_class`

`vin`, `trip_id` (wie von `get_trips` geliefert), `classification`
(`business` · `private` · `commute`). Schreibt nur den lokalen Speicher.

### `merge_trips`

`vin`, `trip_ids` (eine Liste, wie von `get_trips` geliefert), `preview` (Standard
`false`). Macht eine Fahrt aus aufeinanderfolgenden Fahrten, mit Stopps von höchstens
2 Stunden und ohne Laden oder Tanken dazwischen; sonst schlägt der Aufruf fehl und
nennt den Grund. Die ursprünglichen Fahrten bleiben erhalten. Mit `preview: true`
ändert sich nichts: Die Antwort enthält die künftige Fahrt (`trip`) oder einen Grund
(`reason`). Eine zusammengefasste Fahrt hat `merged_from`, die Zahl ihrer Fahrten.
Schreibt nur den lokalen Speicher. Siehe
[Fahrten zusammenfassen und löschen](DE-Feature-Trips#fahrten-zusammenfassen-und-löschen).

### `separate_trip`

`vin`, `trip_id` (die einer zusammengefassten Fahrt). Bringt die ursprünglichen
Fahrten zurück. Schreibt nur den lokalen Speicher.

### `delete_trips`

`vin`, `trip_ids` (eine Liste). Entfernt die Fahrten aus dem Verlauf, den
Monatssummen, der Statistik und dem Export. Das lässt sich nicht rückgängig machen.
Schreibt nur den lokalen Speicher.

### `set_charge_cost`

`vin`, `session_id` (die `id` aus `get_charging_sessions` oder die `session_id`
des Ereignisses `bavariandata_charging_stopped`), `amount` (optional), `fees`
(optional). Der Betrag ist die Summe der Ladung in der Währung unter
**Konfigurieren → Ladekosten & Verlauf**; er ersetzt die Kosten von BMW oder aus
dem Tarif, die erhalten bleiben. `fees` ist der Teil dieser Summe, der nicht
Energie war, etwa die Zeit- oder Parkgebühr einer öffentlichen Ladesäule: Die
Summe bleibt der Betrag, und der Export zeigt die Gebühren in einer eigenen
Spalte. Gebühren über dem Betrag werden abgelehnt. Ohne `amount` wird ein
eingetragener Betrag zurückgenommen und diese Kosten kommen zurück. Schreibt nur
den lokalen Speicher. Siehe
[Eintragen, was eine Ladung gekostet hat](DE-Feature-Charging-History-and-Cost#eintragen-was-eine-ladung-gekostet-hat).

### `set_refuel_cost`

`vin`, `refuel` (das `t` des Tankvorgangs aus `get_fuel_history`), `amount`
(optional). Der Betrag ist, was der Tankvorgang insgesamt gekostet hat, in der
Währung unter **Konfigurieren → Ladekosten & Verlauf**. Ohne `amount` wird er
zurückgenommen. Schreibt nur den lokalen Speicher. Siehe
[Kraftstoff-Ansicht](DE-The-Dashboard-Card#fuel-view-fuel).

### `mark_trip_start`

`vin`, `at` (optional; standardmäßig jetzt). Für ein Auto, das erst nach dem Parken
meldet, mit **Fahrterkennung** auf **Berichte am Fahrtende**: Die Fahrt, die der
nächste Bericht des Autos beendet, beginnt zu dieser Zeit. Ruf die Aktion auf, wenn
die Fahrt beginnt, zum Beispiel wenn sich dein Handy mit dem Bluetooth des Autos
verbindet. Im Live-Modus wird sie abgelehnt, weil dort nichts sie liest. Schreibt
nur den lokalen Speicher. Siehe
[Fahrten](DE-Feature-Trips#older-cars-that-report-only-at-the-end-of-a-trip).

### `export_history`

`vin`, `month` (`YYYY-MM`) oder `from` / `to` (Daten, nur CSV) für jeden anderen
Zeitraum, `type` (`charging` · `trips` · `both`), `format`
(`csv` · `html`), `language` (`en` · `de` · `fr` · `it` · `es` · `nl` · `pl` · `pt` · `cs` · `sv` · `hu`, nur HTML-Bericht). Liefert den
Dateiinhalt als Antwortdaten; auf die Festplatte wird nichts geschrieben. Die Dateien
eines Zeitraums tragen seine Daten im Namen (`…-2026-10-01_2026-12-19-trips.csv`);
den HTML-Bericht mit `from` / `to` lehnt der Dienst ab, denn der Bericht gilt einem Monat. Siehe
[Export](DE-Feature-Export).

### `get_coverage_report`

`vin`. Vergleicht für jedes Fahrzeug die Deskriptoren, die deine gewählten
Datengruppen liefern *sollten*, mit denen, die tatsächlich angekommen sind, und
listet die fehlenden auf. Beantwortet *„Ich habe eine Datengruppe aktiviert, aber
keine Entitäten erscheinen — liegt es an meiner Auswahl, meinem Auto oder einem
Fehler?“* Liest nur den lokalen Speicher und den Live-Stream.

Felder, die BMW als nicht streambar kennzeichnet, sind vom Vergleich ausgenommen —
sie können nur per REST kommen, sie mitzuzählen ergäbe also eine dauerhafte Lücke,
die keine Einstellung schließen kann. Siehe
[Gestreamte Daten auswählen](DE-Getting-Started-4-Choose-Data#some-fields-never-arrive-on-the-stream).

**Erwarte bei einem gesunden Auto eine lange Fehlliste.** BMW veröffentlicht einen
Katalog für die ganze Flotte, daher enthält jede Datengruppe Felder, für die dein
Auto keine Hardware hat — eine dritte Sitzreihe, ein Cabrio-Verdeck, ein Tank bei
einem E-Auto. Der Bericht listet sie alle; der Wert `seen` pro Datengruppe ist das,
was du lesen solltest. Jeder Bericht nennt außerdem `not_applicable`-Datengruppen:
*Elektrofahrzeug* und *Fahrzeug-Basisdaten* bei einem Auto, das Kraftstoffdaten und
keine Hochvoltbatterie-Daten gesendet hat.

**Die Reparaturwarnung ist strenger als der Bericht.** Sie erscheint nur, wenn eine
gewählte Datengruppe 7 Tage lang **überhaupt nichts** gesendet hat — das Kennzeichen
einer Datenauswahl, die nicht gespeichert wurde —, und nie für eine teilweise
gefüllte Datengruppe, für *Fahrzeugereignisse* (Teleservice-Anrufe können Monate
auseinanderliegen) oder für eine `not_applicable`-Datengruppe.

**Eine Datengruppe, die dein Auto schlicht nicht hat, gilt nach 30 Tagen nicht mehr
als Lücke.** Ist nach einem Monat genau eine Datengruppe still, während alle anderen
gewählten geliefert haben, wurde die Datenauswahl offensichtlich gespeichert und der
Stream funktioniert — übrig bleibt ein Fahrzeug ohne diese Felder (ein älterer i3
streamt zum Beispiel keinen Reifendruck). Diese Datengruppe wandert zu
`not_applicable`, ihre Felder zählen nicht mehr als `overdue`, und die
Reparaturwarnung verschwindet von selbst. Zwei oder mehr stille Datengruppen warnen
weiterhin, egal wie lange: Dieses Muster deutet nach wie vor auf die Datenauswahl.

### `import_statistics`

`vin`. Baut die Langzeitstatistiken dieser Integration aus dem aufgezeichneten
Verlauf neu auf, sodass Laden und Fahren von vor der Installation (oder aus der Zeit,
in der HA aus war) im Energie-Dashboard erscheinen. Läuft automatisch, sobald
Datensätze entstehen; nutze es nach dem Wiederherstellen eines Backups oder zum
Prüfen der Zeilenzahlen. Siehe
[Energie & Statistiken](DE-Feature-Energy-and-Statistics).

### `activate_stream_fields`

Ersetzt die Auswahl der gestreamten Attribute eines Fahrzeugs, indem es **dieselbe
Anfrage sendet wie das BMW-Portal**, wenn du *Datenauswahl ändern* speicherst — so
kannst du alle Felder mit einem Aufruf aktivieren, statt Häkchen zu setzen. Es
**ersetzt**: Die übergebene Attributliste wird die ganze Auswahl.

Die Stream-Auswahl hat **keine CarData-API**; sie liegt hinter dem Portal deines
Marktes, das über deine **Browser-Sitzung** authentifiziert. Dieser Dienst braucht
daher eine **mitgeschnittene Portal-Sitzung**, und weil diese Sitzung (einschließlich
BMWs Bot-Abwehr-Cookies) kurzlebig ist und sich nicht automatisch erneuern lässt, ist
er ein Werkzeug für **gelegentliche, manuelle** Einsätze, nichts, was unbeaufsichtigt
läuft. Er verbraucht kein API-Kontingent.

**Die vier nötigen Werte** — öffne die **Stream-Setup**-Seite deines Fahrzeugs im
Browser, öffne die Entwicklertools → **Netzwerk**, speichere eine beliebige Änderung
und sieh dir die Anfrage `POST …/utilities/bmw/api/cd/streams/…` an — im
MINI-Portal heißt dieser Pfad `…/utilities/mini/api/cd/streams/…`, denn das
Segment folgt der Seite, auf der du bist:

| Feld | Woher es kommt | Beispiel |
| --- | --- | --- |
| `base_url` | der Ursprung der Anfrage | `https://www.bmw.at` |
| `locale` | erster Pfadabschnitt | `de-at` |
| `mapped_vehicle_id` | die ID in der URL (ein Hash, **nicht** die FIN) | `90d3dd3e0ba0ea99…` |
| `cookie` | der Header **Cookie** der Anfrage (geheim — wird nie protokolliert) | `gcdmToken=…; ak_bmsc=…` |

**Die Attribute wählen** — übergib eine ausdrückliche Liste `attributes` oder
`sections` (Kürzel der Datengruppen wie `electric`, `status`, `tire`). Übergibst du
keins von beiden, werden deine gespeicherten Datengruppen aus **Gestreamte Daten
auswählen** oder der Standard-Satz verwendet. Die Liste wird entdoppelt und sortiert,
und eine unveränderte Auswahl wird erkannt und übersprungen. Liefert
`{requested, accepted, unchanged}` als Antwortdaten.

Meldet der Aufruf, die Sitzung sei **abgelehnt** worden (Authentifizierung), ist das
mitgeschnittene Cookie abgelaufen — hol dir ein frisches und versuche es erneut.
**Läuft er in eine Zeitüberschreitung**, bremst BMWs Bot-Abwehr automatische Aufrufe;
warte etwas und versuche es mit einer **frisch mitgeschnittenen** Sitzung (deshalb ist
es ein Werkzeug für einzelne Aufrufe und nichts für Schleifen). Die Alternative mit
dem Ein-Klick-Lesezeichen steht unter
[Gestreamte Daten auswählen](DE-Getting-Started-4-Choose-Data).

### `fetch_charging_history`

`vin`, `from` (Standard: 30 Tage vor `to`), `to` (Standard: jetzt). Importiert BMWs
Ladevorgänge in den lokalen Verlauf; überlappende live aufgezeichnete Ladevorgänge
werden an Ort und Stelle um BMWs gemessene Netzenergie ergänzt. Ein unlesbares
Datum oder ein `from` nach `to` wird abgelehnt, bevor BMW gefragt wird, und
verbraucht keine Anfrage.
