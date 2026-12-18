# Welche Autos funktionieren

> 🇬🇧 [English version](Supported-Cars)

BavarianData hat keine Modellliste und keinen modellspezifischen Code. Es
funktioniert mit dem, was BMW CarData für dein Auto liefert. Die Frage ist also,
ob **dein Auto CarData hat**, und wie viel es sendet.

## Der schnelle Test

<a id="the-quick-check"></a>

Öffne dein Auto im BMW- oder MINI-Portal (**Meine Fahrzeuge → Fahrzeugübersicht**,
siehe [Schritt 1](DE-Getting-Started-1-BMW-Portal-Setup#open-the-cardata-portal)).
Gibt es dort eine Kachel **BMW CarData** oder **Mini CarData**, funktioniert
BavarianData mit diesem Auto.

**Keine Kachel, weil die Seite deines Landes keine hat?** Schau mit demselben
Login in der UK-Fahrzeugübersicht nach
([so geht's](DE-Getting-Started-1-BMW-Portal-Setup#open-the-cardata-portal)).
Autos in Australien funktionieren so. **Autos aus den USA nicht:** Die europäische
Seite nimmt keinen US-Login an, und ein US-Auto lässt sich dort auch nicht zu einem
neuen Konto hinzufügen
([D#531](https://github.com/JustChr/BavarianData/discussions/531)). Andere Märkte
außerhalb Europas wurden noch nicht gemeldet; wenn deiner funktioniert, schreib es in die
[Diskussionen](https://github.com/JustChr/BavarianData/discussions).

Die einzige Ausnahme ist **BMW Motorrad**: Motorräder werden in CarData geführt,
BMW streamt für sie aber keine Daten
([mehr](DE-Troubleshooting-Values#does-bavariandata-work-with-a-bmw-motorcycle)).

## Was du bekommst, nach Antrieb

<a id="what-you-get-by-drivetrain"></a>

Die Integration erkennt den Antrieb an dem, was das Auto meldet, und passt die
[Dashboard-Karte](DE-The-Dashboard-Card) und die abgeleiteten Sensoren daran an.

| Antrieb | Was funktioniert |
| --- | --- |
| **Elektrisch** | Alles: Ladestand und Reichweite live, [Ladeverlauf und Kosten](DE-Feature-Charging-History-and-Cost), [Batteriezustand](DE-Feature-Battery-Health), [Effizienz und echte Reichweite](DE-Feature-Efficiency-and-Range), die [evcc-Brücke](DE-Feature-evcc-and-Wallbox-Bridge), [Fahrten](DE-Feature-Trips). |
| **Plug-in-Hybrid** | Alles oben außer Verbrauch, echter Reichweite und Ladekosten pro 100 km; das gibt der Kilometerstand bei einem Auto, das auch mit Kraftstoff fährt, nicht her ([warum](DE-Feature-Efficiency-and-Range#plug-in-hybrids)); an ihre Stelle treten BMWs eigene Verbrauchswerte über die Lebensdauer, wo das Auto sie sendet. Dazu Tankstand, kombinierte Reichweite und die [Kraftstoff-Ansicht](DE-The-Dashboard-Card#fuel-view-fuel). |
| **Benzin / Diesel** | Tankstand, Reichweite, Kilometerstand, Türen, Fenster und Schlösser, Reifendruck, Service- und Check-Control-Meldungen, Standort und Fahrten sowie die [Kraftstoff-Ansicht](DE-The-Dashboard-Card#fuel-view-fuel): Tankvorgänge und Verbrauch, abgelesen am Tank. |

## Von Besitzern bestätigte Autos

<a id="cars-owners-have-confirmed"></a>

Diese Modelle laufen laut Berichten in Issues und Diskussionen. Jedes Auto mit
CarData sollte funktionieren; die Liste zeigt nur, was schon gesehen wurde.

| Auto | Antrieb | Gut zu wissen |
| --- | --- | --- |
| BMW i5 eDrive40 | Elektrisch | Das Auto des Maintainers. |
| BMW i4 M60 xDrive, i4 eDrive35 | Elektrisch | — |
| BMW i4 M50 | Elektrisch | Läuft in Australien, eingerichtet über das UK-Portal, weil die australische Seite keine CarData-Kachel hat ([D#293](https://github.com/JustChr/BavarianData/discussions/293)). |
| BMW iX3 (G08) | Elektrisch | BMW streamt zusätzlich zur echten Einstellung immer wieder ein Ladeziel von 100 % ([#52](https://github.com/JustChr/BavarianData/issues/52)); die Integration lernt, es zu ignorieren ([Intelligent laden](DE-Feature-Smart-Charging)). |
| BMW i3s 120 Ah | Elektrisch | — |
| BMW X3 30e xDrive | Plug-in-Hybrid | Streamt den Ladestand nicht; er kommt mit der [täglichen REST-Aktualisierung](DE-Feature-API-Quota#the-daily-refresh). |
| BMW X3 M40d (G01) | Diesel | — |
| BMW M240i xDrive (G42) | Benzin | — |
| BMW 530d Touring (G31, iDrive 6) | Diesel | Sendet Kilometerstand, Tankstand und Position nur am Ende einer Fahrt. Für ein Fahrtenbuch **Fahrterkennung** auf **Berichte am Fahrtende** stellen ([mehr](DE-Feature-Trips#older-cars-that-report-only-at-the-end-of-a-trip)). Keine Reifendiagnose: BMW bietet sie mit iDrive 6 nicht an ([#174](https://github.com/JustChr/BavarianData/issues/174)). |
| MINI (Benziner), auch Countryman JCW (U25) | Benzin | Über das MINI-Portal eingerichtet. Sendet weniger Felder als ein BMW: keine Zähler für den Kraftstoffverbrauch über die Lebensdauer, und die bisher gesehenen Autos senden auch **keinen Tankfüllstand** ([#23](https://github.com/JustChr/BavarianData/issues/23), [#100](https://github.com/JustChr/BavarianData/issues/100)). Ihn in der Datenauswahl anzukreuzen ändert daran nichts. |
| MINI Cooper SE (F56) | Elektro | Über das MINI-Portal eingerichtet. Schläft während des Ladens: Den Ladestand sendet es nur, wenn eine Ladung beginnt und wenn sie endet; jede Ladung wird trotzdem ganz gespeichert ([#180](https://github.com/JustChr/BavarianData/discussions/180)). Das bisher gesehene sendete **keinen Reifendruck**, obwohl die Sensoren verbaut sind. |

## Was sich von Auto zu Auto unterscheidet

<a id="what-differs-from-car-to-car"></a>

- **Welche Felder ankommen.** BMWs Katalog hat [Hunderte Deskriptoren](DE-Reference),
  und kein Auto sendet alle. Mit
  [`get_coverage_report`](DE-Services-Reference#get_coverage_report) siehst du,
  welche der ausgewählten dein Auto tatsächlich liefert, und
  [warum ein gelistetes Feld nie ankommen kann](DE-Troubleshooting-Values#field-never-arrives).
- **Wie oft.** Manche Autos senden einen Wert nur, wenn er sich ändert, andere
  wiederholen im Wachzustand alles etwa alle halbe Minute. Ein geparktes Auto
  kann stundenlang still sein; das ist normal.
- **Während der Fahrt.** Die meisten Autos streamen beim Fahren Position und
  Kilometerstand; daraus entsteht das [Fahrtenbuch](DE-Feature-Trips). Manche
  älteren melden sich erst am Ende.

## Dein Auto fehlt?

<a id="your-car-isnt-listed"></a>

Es funktioniert mit ziemlicher Sicherheit trotzdem. Sobald es läuft, schreib es
in die [Diskussionen](https://github.com/JustChr/BavarianData/discussions), mit
Modell und Antrieb, damit der nächste Besitzer dieses Autos es hier findet. Sieht
etwas falsch aus, eröffne ein [Issue](https://github.com/JustChr/BavarianData/issues)
und hänge einen [Diagnose-Download](DE-Troubleshooting-Getting-Help#download-diagnostics)
an: Er zeigt, was dein Auto sendet.
