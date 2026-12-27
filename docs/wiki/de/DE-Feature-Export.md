# Export (CSV / HTML-Bericht)

> 🇬🇧 [English version](Feature-Export)

Die Kartenansichten [Ladeverlauf](DE-The-Dashboard-Card#charging-history-view-charging)
und [Fahrten](DE-The-Dashboard-Card#trips--driving-journal-view-trips) haben
eine Schaltfläche **Export**. Sie bietet die **Fahrtenliste** oder **Ladeliste** als
CSV-Datei an, für jeden angezeigten Zeitraum (ein Monat, ein Jahr, die letzten
12 Monate, der gesamte Zeitraum oder eigene Daten), und den **Monatsbericht**, nur für
einen Monat.

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-card-export.png" alt="Das geöffnete Export-Menü der Fahrten-Ansicht: Trip list, eine CSV-Datei, und Month report, Fahrten und Laden zum Lesen oder Drucken (Screenshot englisch)" width="300" />
</p>

Am Computer wird die Datei heruntergeladen. Auf Handy und Tablet öffnet sich das
Teilen-Menü, um die Datei zu sichern, zu mailen oder zu drucken, wenn Home Assistant
über **https** geöffnet ist; über http kann ein Browser keine Dateien teilen, dann wird
sie ebenfalls heruntergeladen.

Beide Dateien kommen vom Dienst
**`bavariandata.export_history`**, den auch Automationen nutzen können. Auf die
Festplatte wird nichts geschrieben — der Dateiinhalt kommt als Antwortdaten des
Dienstes zurück — und es wird **kein API-Kontingent** verbraucht.

## CSV

Eine Zeile pro Ladevorgang oder Fahrt:

- Die **batterieseitige** und die **gemessene Netz**-Energie in getrennten
  Spalten.
- Die Kosten und woher sie stammen, und darin eingetragene Zeit- oder
  Parkgebühren in der letzten Spalte (`cost_fees`).
- Bei Fahrten die Endpunkte als **Ortsnamen** und, mit
  [Wetter entlang der Strecke](DE-Feature-Trips#weather-along-the-route-opt-in), die
  Außentemperatur mit tiefstem und höchstem Wert und woher sie stammt
  (`outside_temp_c`, `outside_temp_min_c`, `outside_temp_max_c`, `weather_source`).
- Bei Fahrten der Kilometerstand beim Losfahren und beim Abstellen
  (`odometer_start_km`, `odometer_end_km`). Leer bei Fahrten, die vor 0.9.34
  aufgezeichnet wurden, und wenn das Auto für diese Fahrt keinen Kilometerstand
  geschickt hat.

Die Spaltenüberschriften sind immer maschinenlesbares Englisch. Öffnet sich
sauber in Excel und Numbers.

## HTML-Bericht

Eine eigenständige HTML-Seite: Monatssummen (geschäftlich, Pendeln und privat
jeweils mit ihrem Anteil an der Monatsstrecke), die Ladetabelle und das
Fahrtenbuch. Das Fahrtenbuch zeigt den Kilometerstand an beiden Enden jeder
Fahrt (in der Einheit des Kontos), sobald eine Fahrt des Monats ihn hat. Drucke sie (**Strg/⌘+P → Als PDF speichern**) für ein ordentliches
A4-Dokument. Die Sprache des Berichts folgt der Sprache von Home Assistant, oder
du legst sie ausdrücklich fest.

> Der Bericht ist ein Fahrtenbuch und eine Hilfe für Spesen, **kein
> Finanzamt-konformes Fahrtenbuch**, und sagt das auch auf der Seite.

## Direkt aufrufen

```yaml
service: bavariandata.export_history
data:
  month: "2026-07"     # Standard: der aktuelle Monat
  type: both           # charging · trips · both
  format: csv          # csv · html
  language: de          # en · de · fr · it · es · nl · pl · pt · cs · sv · hu (nur HTML-Bericht; Standard: Sprache von HA)
```

Statt `month` exportieren `from` und `to` (Daten) jeden Zeitraum als CSV.
Die vollständige Liste der Felder steht unter
[Dienste](DE-Services-Reference#export_history).
