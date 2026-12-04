# Fehlerbehebung: Diagnose & Hilfe

> 🇬🇧 [English version](Troubleshooting-Getting-Help)

Teil von [Fehlerbehebung & FAQ](DE-Troubleshooting-and-FAQ). Diagnosedaten, Debug-Protokollierung, eine Fahrt aufzeichnen, BavarianData vollständig entfernen und wo du fragen kannst.

- [Diagnosedaten herunterladen](#download-diagnostics)
- [Debug-Protokollierung](#debug-logging)
- [Eine Fahrt für die Fahrterkennung aufzeichnen](#capturing-a-drive-for-trip-detection)
- [BavarianData vollständig entfernen](#clean-uninstall)
- [Wo es Hilfe gibt](#where-to-get-help)

## Diagnosedaten herunterladen

<a id="download-diagnostics"></a>

Der schnellste Weg von „es geht nicht“ zu einer Antwort. Gehe zu **Einstellungen →
Geräte & Dienste → BavarianData → ⋮ → Diagnosedaten herunterladen** und hänge die Datei
an dein Issue an.

Das kostet **kein API-Kontingent** — alles darin sind Zustände, die die Integration ohnehin
hat — und die Datei ist so gebaut, dass sie öffentlich gepostet werden kann: **FIN, GCID,
Client-ID, Token, MQTT-Topic und GPS-Koordinaten werden automatisch geschwärzt**,
ebenso die Namen der Entitäten, die du in den Einstellungen gewählt hast (ein Handy,
eine Zone, ein Energiesensor): Die Datei sagt nur, dass eine eingetragen ist.
Enthalten ist ein kurzer Einweg-Fingerabdruck deiner GCID: Er lässt sich nicht in
die ID zurückrechnen und dient allein der Frage, ob zwei Downloads aus demselben
Konto stammen — was zählt, weil BMW pro Konto nur einen laufenden Stream erlaubt.

Übrig bleibt genau das, was die üblichen Fehler voneinander unterscheidet:

| In der Datei | Beantwortet |
| --- | --- |
| Kontingent (verbraucht / übrig / nächstes Zurücksetzen) | Ob du die 50 Anfragen des Tages aufgebraucht hast. |
| Gewählte Datengruppen + Deskriptor-Abdeckung pro Auto | Ob die Datenauswahl wirklich gespeichert wurde und ob das Auto liefert, was du gewählt hast. |
| Ankünfte und letzter Zeitpunkt pro Deskriptor | Ob der Stream liefert, und was. |
| Verbindungsverlauf mit MQTT-`rc`-Codes | Autorisierungsfehler und ein anderer Client, der den einzigen Stream belegt. |
| Bootstrap-Zustand und deine Optionen | Eine nie abgeschlossene Einrichtung; eine Einstellung, die anders steht, als du dachtest. |
| Die Berechtigungen, die BMW erteilt hat (nur ihre Namen, nie ein Token) | Ob dein Client BMWs REST-API überhaupt nutzen darf. Ohne **CarData API** läuft der Stream weiter, aber jeder Abruf wird mit HTTP 403 abgelehnt. |
| Wie BMW seit dem letzten Neustart auf REST-Anfragen geantwortet hat: wie viele geklappt haben, wie viele nicht, und der letzte Fehler (welche Anfrage, der HTTP-Status, BMWs `CU-`-Code) | Ob Abrufe überhaupt funktionieren, auch wenn der Stream läuft. |
| Modell und Antrieb des Autos | Welche Übersicht die Karte zeichnen soll und welche reinen E-Entitäten es geben darf. |
| Wie das Auto meldet, seit dem letzten Neustart (nur Zählungen, keine Werte) | Ob der Ladestand gestreamt wird oder nur mit einem Abruf kommt, ob das Auto während der Fahrt meldet oder einmal nach dem Parken, und welche Felder unverändert wiederkommen. |
| Wie die gespeicherten Fahrten des Autos getaktet sind (nur Zählungen: mit Dauer, in 0 Sekunden, ohne) | Ob das Auto jede Fahrt auf einmal beim Parken meldet, und damit ob die Reparatur *Fahrten, die nicht stimmen können* seine Fahrten überhaupt prüft. |

## Debug-Protokollierung

<a id="debug-logging"></a>

Standardmäßig aus. Schalte sie unter **Konfigurieren → Verbindung → Debug-Protokollierung** ein und lade
neu. Sie ist ausführlich und kann Fahrzeugdaten wie **GPS und die vollständige FIN**
enthalten, lass sie also aus, solange du keinem Problem nachgehst. (Getrennt vom allgemeinen
Log-Level, den Home Assistant pro Integration setzt.)

Normale Log-Zeilen — die ohne Debug geschriebenen — zeigen die FIN bis auf die letzten
vier Zeichen maskiert (`***1234`), was immer noch reicht, um beim Lesen zwei Autos
auseinanderzuhalten.

Nimm beim Melden eines Problems lieber die
[Diagnosedaten](#download-diagnostics): Sie enthalten mehr von dem, was gebraucht wird,
und weniger von dem, was nicht.

## Eine Fahrt für die Fahrterkennung aufzeichnen

<a id="capturing-a-drive-for-trip-detection"></a>

Werden Fahrten verpasst, geteilt oder falsch gemessen, liefert die Aufzeichnung einer
Fahrt uns die Rohdaten, um die Erkennung zu verbessern. Schalte **Fahrt-Diagnoseaufzeichnung**
unter **Konfigurieren → Fahrten** ein (unabhängig von der Debug-Protokollierung), mach eine
normale Fahrt, die das Problem zeigt, und **schalte sie danach wieder aus**.

Für die reichhaltigste Aufzeichnung **wähle vorher so viele Datenfelder wie möglich** in der
Datenauswahl des BMW-Portals ([Daten auswählen](DE-Getting-Started-4-Choose-Data)) —
besonders die Felder zu Navigation/GPS, Geschwindigkeit und Antrieb. Die Aufzeichnung kann
nur zeigen, was das Auto tatsächlich streamt, und ein Teil dessen, was wir suchen, ist,
welche zusätzlichen Signale (GPS-Fixqualität und Satellitenzahl, Richtung,
Geschwindigkeit, Zustand des Hochvoltsystems und von Tür/Schloss) dein Auto während der
Fahrt sendet.

Sie erzeugt zwei Dinge:

- **Log-Zeilen** mit Kennungen zum leichten Filtern — suche im Home-Assistant-Log nach
  `[trip.`:
  - `[trip.gps]` — jeder GPS-Punkt mit Schrittweite, Abstand zum vorigen Punkt,
    Stream-Verzögerung, Kilometerstand, Ladezustand, dem Countdown des Schließ-Timers,
    **und GPS-Fixzustand / Satellitenzahl / Richtung** (damit sich eine Phase ohne Bewegung
    von einem verlorenen Fix unterscheiden lässt).
  - `[trip.timer]` — wann der Stillstands-Timer scharf wird und auslöst.
  - `[trip.door]` — Verfeinerungen von Start und Ende über die Fahrertür (wenn das Auto
    die Tür streamt).
  - `[trip.seg]` — jeder Fahrtsegment-Batch von BMW vollständig, mit Zeitstempeln.
  - `[trip.watch]` — ein ausgewählter Satz möglicher „fährt es?“-Signale
    (Geschwindigkeit, Zustand des Hochvoltsystems, Zündung, Fahrertür, beide
    Deskriptoren der Zentralverriegelung, aktive Navigation), sobald das Auto sie streamt.
  - `[trip.raw]` — jeder andere Deskriptor, den eine Nachricht enthielt.
  - `[trip.post]` — eine Zusammenfassung pro geschlossener Fahrt (Strecken nebeneinander,
    Zahl der Punkte, größte GPS-Lücke).
- **Eine Aufzeichnungsdatei** `bavariandata_trip_capture.ndjson` in deinem
  **Konfigurationsordner** von Home Assistant — ein JSON-Datensatz pro Nachricht, sodass
  sich eine Fahrt beim Testen von Änderungen am Erkenner offline abspielen lässt.

Beides enthält **GPS-Koordinaten und deine FIN**. Schick sie nicht so, wie sie
sind, auch nicht privat. Bereinige die Aufzeichnungsdatei vorher mit
[`anonymize_capture.py`](https://github.com/JustChr/BavarianData/blob/main/tools/anonymize_capture.py)
(einfaches Python, nichts zu installieren):

```
python anonymize_capture.py bavariandata_trip_capture.ndjson trip.ndjson
```

Es ersetzt die FIN, verschiebt alle Positionen und Zeiten (Strecken und Abstände
bleiben exakt) und entfernt Adress- und Zielfelder. Durchsuche `trip.ndjson` nach
deiner FIN, auch nach ihren letzten 7 Zeichen, und nach deiner Straße und deinem
Ort, dann hänge die Datei an dein Issue oder deine Diskussion. Lösche das Original,
wenn du fertig bist; es wächst nicht über ~25 MB. Die Logzeilen bereinigt das
Skript nicht, teile sie also nur, wenn du FIN und Koordinaten von Hand entfernt
hast.

## BavarianData vollständig entfernen

<a id="clean-uninstall"></a>

Das Löschen der Integration unter **Einstellungen → Geräte & Dienste** erledigt das
Wichtige: Es entfernt deine Token *und* löscht den aufgezeichneten Verlauf —
Ladevorgänge, Fahrten, aufgezeichnete Routen — sowie die veröffentlichten
Langzeitstatistiken. Das ist Absicht: Deine Fahr- und Ladehistorie soll die Integration
nicht überleben.

Einiges wird **nicht** automatisch entfernt:

- Das **API-Kontingent-Protokoll**, das **zwischengespeicherte Fahrzeugbild** und,
  falls du das Konfigurator-Bild genutzt hast, der Ordner `bavariandata_renders` in
  `.storage`.
- `bavariandata_trip_capture.ndjson` in deinem Konfigurationsordner, falls du die
  Fahrt-Diagnose je eingeschaltet hattest. **Sie enthält GPS-Koordinaten — lösche sie.**
- Geräte und Entitäten bleiben gelegentlich in den Registern hängen; lösche Reste unter
  **Einstellungen → Geräte & Dienste → Geräte / Entitäten**.

**Testest du eine frische Installation**, zählt eine zusätzliche Prüfung:
Langzeitstatistiken liegen in der Recorder-Datenbank, nicht im Entitätenregister, daher
kann ein *unvollständiges* Entfernen (gelöschter Ordner, Absturz beim Entfernen) Reihen
`bavariandata:…` zurücklassen, die ohne installierte Integration im Energie-Dashboard
wieder auftauchen. Suche unter **Entwicklerwerkzeuge → Statistiken** nach verwaisten IDs
und lösche sie.

Die vollständige Liste der Artefakte und eine Schritt-für-Schritt-Checkliste:
[clean-install.md](https://github.com/JustChr/BavarianData/blob/main/docs/clean-install.md)
(englisch).

> **Umstieg von einer älteren Installation `cardata` / `bmw_cardata`?** Es gibt keine
> Migration zwischen den Domänen — die Umbenennung ist ein Bruch. Entferne die alte
> Integration mit der Checkliste oben und richte BavarianData dann neu ein.

## Wo es Hilfe gibt

<a id="where-to-get-help"></a>

- Fehler in der Integration → [Issues](https://github.com/JustChr/BavarianData/issues).
  Hänge [Diagnosedaten](#download-diagnostics) an — sie sind geschwärzt, kosten kein
  Kontingent und beantworten meist schon die ersten drei Fragen, die wir stellen würden.
- Probleme mit der Registrierung bei BMW, Hilfe bei der Einrichtung oder allgemeine Fragen
  → [Discussions](https://github.com/JustChr/BavarianData/discussions).
- **Nichts hier hat gepasst?** Sag es trotzdem — in den
  [Discussions](https://github.com/JustChr/BavarianData/discussions). Ein Problem, das diese
  Seite nicht beantwortet hat, wollen wir kennen, auch wenn du es umgangen hast — so
  wird die Seite fürs nächste Auto besser. Gern auch auf Deutsch.
