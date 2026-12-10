# Datenschutz: was dein Zuhause verlässt

> 🇬🇧 [English](Privacy-and-Your-Data)

BavarianData läuft in deinem Home Assistant. Es hat keinen eigenen Server, kein
Konto bei uns und keine Nutzungsstatistik: Über dich oder dein Auto geht nichts
an das Projekt. Diese Seite nennt jede Stelle, an die Daten **doch** gehen, was
sie bekommt und welcher Schalter das steuert.

## Ab Werk

<a id="out-of-the-box"></a>

Mit den Standardeinstellungen spricht die Integration **nur mit BMW**:

| Wohin | Was dort ankommt | Warum |
| --- | --- | --- |
| **BMW CarData** (`bmwgroup.com`) | Deine Client-ID und die Anmelde-Token; die Abfragen nach den Daten deines Autos | Von dort kommen die Daten. BMW hat sie schon: Es sind die eigenen Daten deines Autos, deren Freigabe du im [Portal](DE-Getting-Started-1-BMW-Portal-Setup) gewählt hast. |

Alles Weitere auf dieser Seite ist **aus**, bis du es einschaltest.

Der [Stream-Aktivator](DE-Getting-Started-4-Choose-Data) läuft in deinem eigenen
Browser auf BMWs Portalseite und übergibt sein Ergebnis an dein Home Assistant,
sonst nirgendwohin.

## Was du einschalten kannst

<a id="what-you-can-switch-on"></a>

| Funktion | Geht an | Was dort ankommt | Standard |
| --- | --- | --- | --- |
| [Adressen auflösen](DE-Feature-Trips#privacy-by-default) | Nominatim von OpenStreetMap | Die Koordinaten von Start oder Ziel einer Fahrt, **nur** wenn der Punkt außerhalb jeder Home-Assistant-Zone liegt. Ein Punkt in einer Zone verlässt das Haus nie. | Aus |
| [Wetter entlang der Strecke](DE-Feature-Trips#weather-along-the-route-opt-in) | Open-Meteo | Nach jeder Fahrt ihre Wegpunkte, auf etwa 1 km gerundet, mit ihren Zeiten. Einmal am Tag die Position jedes geparkten Autos, ebenso gerundet, für Tiefst- und Höchstwert des Tages. | Aus |
| [Bildquelle: BMWs Konfigurator](DE-Settings-Reference#your-car) | BMWs öffentlicher Online-Konfigurator | Modellcode, Lack, Sonderausstattung und Marktland des Autos, wie BMWs Basisdaten sie nennen. **Keine FIN**, keine Position. | Aus (das Bild von BMW CarData) |
| [ABRP](DE-Feature-ABRP) | Iternio (A Better Routeplanner) | Je Auto: Ladestand, lädt, parkt oder fährt, Reichweite, Kilometerstand, Geschwindigkeit. Die **Position** nur mit ihrem eigenen Schalter. | Aus; Position aus |
| [Spritmonitor](DE-Feature-Spritmonitor) | Spritmonitor.de (dein eigenes Fahrzeug dort) | Je Auto, einmal pro Ladevorgang, wenn das Kabel ab ist: Datum, Kilometerstand, Energie, Ladestand am Ende, AC oder DC, Ladeleistung und -dauer, Kosten. **Keine Position**, Adresse oder Energiemix. | Aus |
| [MQTT-Brücke](DE-Feature-evcc-and-Wallbox-Bridge) | **Dein eigener** MQTT-Broker | Der Ladestand für evcc; mit *Ganzen Stream dieses Autos teilen* jedes Feld, das das Auto streamt. Die Position bleibt draußen, solange *Position weglassen* an ist. Wer deinen Broker liest, bestimmst du. | Aus; Position weggelassen |
| [Assist & KI](DE-Feature-Assist-and-AI) | Der Gesprächsagent, den du eingerichtet hast (kann ein Cloud-Dienst sein) | Kurze Antworten zu Ladestand, Reichweite, Laden, Fahren und Kilometern. **Nie** die FIN, Koordinaten, Fahrt-IDs oder Ladekurven. | Nur wenn du die BavarianData-API in deinem Agenten ankreuzt |

## Was gespeichert wird

<a id="what-is-kept-on-disk"></a>

Gespeichert im `.storage`-Ordner von Home Assistant, auf deinem Rechner:

- **Fahrten** behalten Ortsnamen, keine Koordinaten: den Namen einer Zone oder die
  Adresse, wenn *Adressen auflösen* an ist. Koordinaten werden nur mit
  [Route aufzeichnen](DE-Feature-Trips#recording-the-route-opt-in) geschrieben
  (standardmäßig aus).
- **Ladevorgänge** behalten die Zone, nicht den genauen Ort. Die Koordinaten
  bleiben nur mit
  [Ladeorte merken](DE-Feature-Charging-History-and-Cost#remember-charging-locations)
  (standardmäßig aus); wieder ausschalten löscht sie.
- **Wetter** behält Temperaturen und Regen, keine Koordinaten; die Wegpunkte
  werden verworfen, sobald Open-Meteo geantwortet hat.
- **Spritmonitor** behält, wenn eingeschaltet, eine Liste der schon gesendeten
  Ladevorgänge (damit keiner doppelt ankommt) und den Spritmonitor-Token in den
  Einstellungen der Integration. Ein entferntes Auto nimmt seine Liste mit;
  das Löschen der Integration löscht alles. Die Einträge in deinem
  Spritmonitor-Fahrtenbuch gehören dir und bleiben dort.

Home Assistant selbst führt außerdem einen Verlauf jeder Entität, auch der
Position am [Device Tracker](DE-Feature-Entities-and-Devices#device-tracker). Das
ist der Recorder von Home Assistant mit eigener Aufbewahrungsdauer, und er
verlässt deinen Rechner nur, wenn du ihn irgendwohin schickst.

## Wenn du Hilfe suchst

<a id="when-you-ask-for-help"></a>

- **[Diagnosedaten](DE-Troubleshooting-Getting-Help#download-diagnostics)** lassen FIN,
  Token und Positionen weg. Lies die Datei trotzdem, bevor du sie anhängst.
- **[Debug-Protokollierung](DE-Troubleshooting-Getting-Help#debug-logging)** schreibt
  die volle FIN und GPS-Positionen ins Protokoll von Home Assistant, deshalb ist
  sie standardmäßig aus. Schalte sie danach wieder aus und schwärze ein
  Protokoll, bevor du es teilst.
- Niemand, der an BavarianData arbeitet, wird dich nach deiner FIN oder der
  Position deines Autos fragen.

## Nur lesend

<a id="read-only"></a>

BavarianData kann nichts **an** das Auto schicken: BMW CarData hat keine Befehle.
Keine Einstellung hier kann es entriegeln, öffnen oder starten.
