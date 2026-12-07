<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/logo.png" alt="BavarianData-Logo" width="200" />
</p>

# BavarianData — Handbuch

> 🇬🇧 [English version](Home)

> 🌐 Dieses Handbuch gibt es auch auf der Website, mit Suche und einer Live-Demo der Karte: **[justchr.github.io/BavarianData](https://justchr.github.io/BavarianData/de/docs/)**

Verbindet Home Assistant direkt mit **BMW CarData**: über einen Live-MQTT-Stream
und die REST-API, mit deiner eigenen BMW-Client-ID. Keine fremde Cloud
dazwischen, kein Auslesen der MyBMW-App — Home Assistant ist der einzige Client.
Nur lesend: CarData zeigt dir alles, kann das Auto aber nicht steuern.

Dieses Wiki ist das vollständige Handbuch. Einen Überblick auf einer Seite und
die Installation auf einen Blick findest du in der
[README](https://github.com/JustChr/BavarianData#readme) (englisch).

## Hier starten

Du kommst von der alten Integration *BMW Connected Drive*? Dann lies zuerst
[Umstieg von bimmer_connected](DE-Coming-from-bimmer_connected). Ob dein Auto
unterstützt wird, steht unter [Welche Autos funktionieren](DE-Supported-Cars).

Zum ersten Mal dabei? Geh die fünf Schritte der Reihe nach durch:

1. [Einrichtung im BMW-Portal](DE-Getting-Started-1-BMW-Portal-Setup) — deine Client-ID erstellen
2. [Installation aus dem Marketplace](DE-Getting-Started-2-Install)
3. [Integration hinzufügen und autorisieren](DE-Getting-Started-3-Add-and-Authorize)
4. [Gestreamte Daten auswählen](DE-Getting-Started-4-Choose-Data) — die Datengruppen-Auswahl
5. [Karte zu einem Dashboard hinzufügen](DE-The-Dashboard-Card) — von selbst
   taucht nichts in der Seitenleiste auf

## Die Dashboard-Karte

BavarianData bringt eine eigene Lovelace-Karte mit. Ihre *Ressource* wird
automatisch eingetragen, die Karte selbst legst du auf einem Dashboard an. Sie
hat mehrere Ansichten:

- [Übersicht, alle Kartenansichten und die vollständige YAML-Referenz](DE-The-Dashboard-Card)

## Funktionen

### Laden

- [Ladeverlauf & Kosten](DE-Feature-Charging-History-and-Cost) — jede Ladung mit ihrer Energie, und was sie zu deinem Tarif gekostet hat
- [Ladezustand beim Laden](DE-Feature-State-of-Charge) — warum BMWs Wert beim Laden stehen bleibt, und die Schätzung, die weiterzählt
- [Batteriezustand](DE-Feature-Battery-Health) — wie die nutzbare Kapazität gelernt wird
- [Intelligent laden](DE-Feature-Smart-Charging) — Ladezustand und Ladeziel für EV Smart Charging und Predbat

### Fahren

- [Fahrten / Fahrtenbuch](DE-Feature-Trips) — und warum es kein Finanzamt-Fahrtenbuch ist
- [Effizienz & reale Reichweite](DE-Feature-Efficiency-and-Range) — gemessener Verbrauch und wie weit er reicht
- [Kilometer & Kontingent](DE-Feature-Mileage) — gefahrene Kilometer pro Monat, und ob das Leasing im Plan liegt

### Automatisieren & verbinden

- [Ereignisse & Automations-Blueprints](DE-Feature-Automations) — Geräte-Auslöser, Lade-Ereignisse und fertige Automationen
- [Assist & KI nach dem Auto fragen](DE-Feature-Assist-and-AI) — Fragen per Sprache und Chat, dazu MCP für KI-Apps am Rechner
- [Energie-Dashboard & Langzeitstatistiken](DE-Feature-Energy-and-Statistics) — das Laden des Autos im Energie-Dashboard von Home Assistant
- [MQTT-Brücke (evcc & mehr)](DE-Feature-evcc-and-Wallbox-Bridge) — den Ladezustand an evcc und den Live-Stream an jede andere App geben (BMW erlaubt einen Stream pro Konto)
- [ABRP-Live-Daten](DE-Feature-ABRP) — dein echter Akkustand in A Better Routeplanner, mit kostenlosem ABRP-Konto
- [Spritmonitor-Ladelog](DE-Feature-Spritmonitor) — jeder Ladevorgang in deinem Spritmonitor.de-Fahrtenbuch, ohne Abtippen
- [Export (CSV / HTML-Bericht)](DE-Feature-Export)

### Dein Konto

- [Entitäten & Geräte](DE-Feature-Entities-and-Devices) — was angelegt wird und wie es heißt
- [Mehrere Fahrzeuge & Konten](DE-Feature-Multiple-Cars-and-Accounts) — ein Eintrag je Konto, und wie du sagst, welches Auto gemeint ist
- [API-Kontingent](DE-Feature-API-Quota) — die Grenze von 50 Anfragen pro Tag
- [Datenschutz & deine Daten](DE-Privacy-and-Your-Data) — was wohin geht, was gespeichert wird und der Schalter dafür

## Nachschlagen

- [Einstellungen](DE-Settings-Reference) — jeder Konfigurieren-Bildschirm
- [Dienste](DE-Services-Reference) — jeder Dienstaufruf
- [Fehlerbehebung & FAQ](DE-Troubleshooting-and-FAQ)
- [Technische Referenz](DE-Reference) — Katalog der Deskriptoren und Felder

> **Status — in aktiver Entwicklung.** Läuft auf elektrischen, Plug-in-Hybrid-,
> Benzin- und Diesel-BMWs und -MINIs ([welche Autos](DE-Supported-Cars)). Es ist
> bewusst nur lesend (CarData kann das
> Auto nicht steuern): Nimm seine Werte als Information, nicht als Auslöser für
> sicherheitskritische Automationen.
