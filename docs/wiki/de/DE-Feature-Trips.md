# Fahrten / Fahrtenbuch

> 🇬🇧 [English version](Feature-Trips)

Jede Fahrt wird aus dem Stream rekonstruiert und gespeichert: Strecke, Dauer,
Start- und Zielort, verbrauchter Ladezustand sowie BMWs eigene Werte je Fahrt zu
Verbrauch, Rekuperation und Fahrstil. Ohne REST-Kontingent.

> **Kein Finanzamt-konformes Fahrtenbuch.** Das hier ist ein Fahrtenbuch und eine
> Hilfe für Spesen; es ist rechtlich nicht manipulationssicher.

## Wie Fahrten erkannt werden

Fahrten werden aus dem **Live-GPS** im Stream rekonstruiert (die Integration
verfolgt die Strecke entlang der GPS-Spur), eine Konfiguration ist nicht nötig.
Achte darauf, dass die Datengruppe **Elektrofahrzeug** und die Standort-Deskriptoren
in [Schritt 4](DE-Getting-Started-4-Choose-Data) aktiviert sind.

### Die Zeiten einer Fahrt

Eine Fahrt wird später *bemerkt*, als sie beginnt, und später *geschlossen*, als sie
endet — BMWs Positions-Stream kann minutenlang schweigen, und eine Fahrt schließt
erst, wenn das Auto fünf Minuten stillstand. Start und Ende werden dafür korrigiert,
sie zeigen also Fahrzeiten und keine Erkennungszeiten:

- **Start** — wann das Auto zuletzt geparkt gesehen wurde, sofern dein Auto die
  Fahrertür streamt (die Tür schließt sich, weil der Fahrer eingestiegen ist) und
  sie sich in den letzten fünf Minuten geschlossen hat. Sonst der erste GPS-Punkt,
  der Bewegung zeigte.
- **Ende** — der letzte GPS-Punkt, der Bewegung zeigte, nicht der Moment, in dem der
  Fünf-Minuten-Timer ablief. Beendet stattdessen das Öffnen der Fahrertür die Fahrt,
  ist das die Ankunft.

Strecke und Start-Ladestand zählen immer ab dem geparkten Auto. Manche Autos, etwa
der i4, melden sich während der Fahrt nur alle paar Minuten, die erste Meldung in
Bewegung kommt also erst nach ein paar Kilometern. Diese Kilometer gehören trotzdem
zur Fahrt. Auch der letzte Kilometer oder ein letzter Rückgang des Ladestands kann
erst eine Minute nach dem Ende der Fahrt ankommen. Kommt er innerhalb von fünf
Minuten und hat sich das Auto seitdem nicht bewegt, wird er dieser Fahrt
zugerechnet.

Beides bleiben Schätzungen, begrenzt dadurch, wie oft dein Auto seine Position
meldet: Eine lange Lücke im Stream ist eine lange Lücke im Wissen.

### Wenn der Positions-Stream verstummt

<a id="when-the-position-stream-goes-quiet"></a>

„Fünf Minuten keine Bewegung“ hat zwei sehr verschiedene Ursachen: Das Auto hat
angehalten, oder der Stream hat aufgehört. Nur das Erste beendet eine Fahrt — das
Zweite zu schließen, teilte früher eine Fahrt durch einen Tunnel oder ein Funkloch
in zwei Fahrten.

Ein Halt wird daher erst umgesetzt, wenn etwas ihn **bestätigt**: eine
Positionsmeldung, die das Auto stehend zeigt, ein ausdrückliches „bewegt sich
nicht“ bei Autos, die so etwas senden, oder die Fahrertür, die sich bei der Ankunft
öffnet, ohne dass danach noch Bewegung kommt. Fehlt all das, bleibt die Fahrt offen, bis die
Meldungen zurückkommen und es klären — ist das Auto weitergefahren, war es die ganze
Zeit eine Fahrt; taucht es dort wieder auf, wo es verschwand, stand es wirklich, und
die Fahrt endet rückwirkend bei der letzten Bewegung. Kommt der Stream nie zurück,
schließt die Fahrt nach einer halben Stunde, und weil das Ende in jedem Fall
rückdatiert wird, kostet ein spätes Schließen keine Genauigkeit.

### Eine Position weit weg

<a id="a-position-far-away"></a>

Ab und zu sendet BMW eine einzelne Position weit weg von dem Ort, an dem das Auto
wirklich steht, und die nächste wieder dort, wo es stand. Als Bewegung gezählt,
„fuhr“ ein geparktes Auto so in null Zeit hin und zurück: eine Fahrt über 170 km
für ein Auto, das 10 m zur Wallbox bewegt wurde.

Eine Bewegung zwischen zwei Positionen, die schneller ist, als ein Auto fährt
(über 250 km/h, gemessen an BMWs eigener Zeit auf jeder Position), wird daher
ignoriert: Sie beginnt keine Fahrt und zählt auch nicht zu einer. Eine Position
ohne BMWs Zeit wird immer geglaubt.

Fahrten, die aufgezeichnet wurden, bevor das ignoriert wurde, können noch in
deinem Verlauf stehen. Findet BavarianData eine, zeigt **Einstellungen →
Reparaturen** den Eintrag **Fahrten, die nicht stimmen können**: eine Liste jeder
solchen Fahrt, alle angehakt. Mit OK werden die angehakten Fahrten endgültig
entfernt, aus der Fahrtenliste, den Statistiken und dem Export; entferne den Haken,
um eine zu behalten, dann wird sie nicht mehr angeboten. Angeboten werden nur
Fahrten ab 10 km, die im Schnitt über 250 km/h bräuchten: Eine kurze Fahrt kann
mit einem zu spät erfassten Start gespeichert sein, und das sind echte Fahrten.
Nie angeboten wird eine Fahrt, bei der der Kilometerstand um ihre Strecke wuchs,
und auch nicht die 0-Minuten-Fahrten eines Autos, das jede Fahrt beim Parken in
einem Zug meldet: Bei so einem Auto sagt die Zeit nichts. Für dieses Auto passen
[Berichte am Fahrtende](#older-cars-that-report-only-at-the-end-of-a-trip) besser.

### Ältere Autos, die nur am Fahrtende melden

<a id="older-cars-that-report-only-at-the-end-of-a-trip"></a>

Die Erkennung oben setzt voraus, dass das Auto seine Position **während der Fahrt**
streamt. Nutzer berichten, dass manche ältere Autos das nicht tun: Ein G31 530d mit
iDrive 6 zum Beispiel sendet Kilometerstand, Tankfüllstand und Position in einem
Schwung am Ende einer Fahrt und während der Fahrt nichts. Live gelesen sieht dieser
Schwung aus wie ein Sprung über viele Kilometer in einem Schritt, daraus kann die
Live-Erkennung kein Fahrtenbuch machen.

Stell für diese Autos **Konfigurieren → Fahrten → Fahrterkennung** auf **Berichte am
Fahrtende**. Die Live-Erkennung ist dann aus. Sind mehrere Autos im Konto, wähle
zuerst dieses Auto: Die Einstellung gilt je Fahrzeug, ein Auto, das während der
Fahrt streamt, bleibt also auf **Live**. Stattdessen wird jeder
[Fahrzeugbericht](DE-Feature-Automations) (ein neuer Kilometerstand, der 5 Minuten
lang gleich geblieben ist) zu einer Fahrt:

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-configure-trip-detection.png?v=2026-10-11" alt="Die Einstellung Fahrterkennung unter Konfigurieren, Fahrten, mit ihren zwei Möglichkeiten: Live und Berichte am Fahrtende (Screenshot auf Englisch)" width="460" />
</p>

- **Von wo nach wo:** von dem Ort, an dem das Auto beim vorigen Bericht stand, zu dem
  Ort, an dem es jetzt steht (Zonenname oder, mit **Adressen auflösen**, eine
  Adresse).
- **Strecke:** die Differenz des Kilometerstands, in ganzen Kilometern, wie das Auto
  sie meldet.
- **Kraftstoff:** die `stats` der Fahrt enthalten `fuel_start_l`, `fuel_end_l` und,
  sofern unterwegs nicht getankt wurde, `fuel_used_l`. Kurze Fahrten zeigen oft
  0 L, weil diese Autos den Tank in ganzen Litern melden.
- **Ladestand (Elektroautos und Plug-in-Hybride):** Die Fahrt reicht vom
  Akkustand, mit dem das Auto losgefahren ist (einschließlich jeder Ladung seit dem
  vorigen Bericht), bis zum Stand in seinem Bericht, und die Energie wird daraus
  berechnet, wie bei jeder anderen Fahrt.
- **Startzeit:** Der Schwung sagt, wann das Auto *geparkt* hat, nie, wann es
  losgefahren ist. Eine Fahrt bekommt deshalb nur dann eine echte Startzeit, wenn
  BavarianData erfährt, wann die Fahrt begann: Ruf in diesem Moment
  `bavariandata.mark_trip_start` auf, zum Beispiel aus einer Automation, die läuft,
  wenn sich dein Handy mit dem Bluetooth des Autos verbindet. Kommen für eine Fahrt
  mehrere Markierungen an (ein Handy, das sich neu verbindet), zählt die früheste.
  Eine Markierung, die nach dem Bericht des Autos ankommt, gehört zur nächsten
  Fahrt, und eine Markierung mehr als 12 Stunden vor dem Bericht wird ignoriert.
- **Ohne Markierung** wird die Fahrt zu ihrer Ankunftszeit **ohne Dauer**
  gespeichert: Die Karte zeigt für sie keine Minuten, und der Export lässt die Dauer
  leer. Das ist Absicht. Der vorige Bericht ist der Zeitpunkt, an dem das Auto
  zuletzt geparkt hat, vielleicht Tage vorher. Als Start genommen ergäbe er eine
  Dauer, die nicht stimmt.

Der erste Bericht nach dem Umstellen setzt nur den Ausgangspunkt, die erste Fahrt
kommt also mit der zweiten Fahrt. Zuordnung, Pendelketten und der Auslöser *in Zone
angekommen* funktionieren wie bei jeder anderen Fahrt. Eine *laufende Fahrt* gibt
es bei diesen Autos nicht, weil während der Fahrt nichts ankommt, und eine Route
nur, wenn ein Handy sie liefert (siehe unten).

#### Die Route vom Handy

Ein i3 sendet während der Fahrt keine Position, dein Handy schon: Die Home
Assistant Companion App meldet seinen Standort als `device_tracker`. Steht
**Fahrterkennung** auf **Berichte am Fahrtende** und ist **Route aufzeichnen** an,
zeigt **Konfigurieren → Fahrten** für dieses Auto einen zweiten Bildschirm,
**Route vom Handy**:

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-configure-trips-phone.png?v=2026-10-27" alt="Der Bildschirm Route vom Handy mit seinen vier Feldern, Handy, Handy ist im Auto, Zweites Handy und Zweites Handy ist im Auto, alle leer" width="460" />
</p>

- **Handy**: der `device_tracker` des Handys. Seine Positionen während der Fahrt
  werden zur Route der Fahrt.
- **Handy ist im Auto** (optional): ein Binärsensor, der an ist, solange das Handy
  mit dem Auto verbunden ist, zum Beispiel ein Android-Auto- oder
  Bluetooth-Sensor der Companion App oder ein Template-Sensor aus dem
  CarPlay-WLAN-Namen. Schaltet er ein, zählt das wie
  `bavariandata.mark_trip_start`, die Fahrt bekommt ihre Startzeit also ohne
  Automation. Behalten werden nur Positionen, solange er an ist. Ohne ihn gelten
  die Positionen von der Startmarkierung der Fahrt bis zur Ankunft.
- **Zweites Handy** / **Zweites Handy ist im Auto** (beide optional): dasselbe
  Paar für eine zweite Person am Steuer, etwa den Partner. Jedes Handy sammelt
  seine eigenen Positionen. Waren beide Handys dabei, zeichnet das erste die
  Route; die des zweiten gilt, wenn das erste zu Hause blieb oder woanders
  endete. Schaltet einer der beiden Sensoren ein, setzt das die Startmarkierung,
  die früheste zählt. Bleibt das zweite Paar leer, ändert sich nichts.

Was das Auto sagt, hat Vorrang:

- **Strecke, Dauer und Ladezustand kommen vom Auto.** Das Handy zeichnet nur die
  Linie. Eine GPS-Spur misst auf kurvigen Straßen zu kurz, der Kilometerstand
  nicht.
- **Das Handy muss dort enden, wo das Auto geparkt hat.** Liegt die letzte
  Position des Handys mehr als 500 m von dem Ort entfernt, den das Auto beim
  Parken gemeldet hat, war das Handy nicht in diesem Auto (jemand anderes ist
  gefahren). Die Fahrt behält dann ihre gerade Linie.
- **Ohne Start keine Route.** Ohne Startmarkierung sagt nichts, welche Positionen
  des Handys zur Fahrt gehören.
- Positionen näher als 50 m an der vorigen (Stau) und Standorte ungenauer als
  100 m werden ausgelassen. Positionen liegen nur im Arbeitsspeicher und landen
  nur als Teil der Route einer Fahrt auf der Festplatte. Ein Neustart während der
  Fahrt verliert die bis dahin gesammelten Positionen.

Eine Fahrt mit einer Route vom Handy trägt in `get_trips` `track_source: phone`.
Wie oft das Handy meldet, legen die Standort-Einstellungen der Companion App
fest. Häufigere Updates ergeben eine feinere Route und leeren den Handy-Akku
schneller.

Ein Besitzer eines iDrive-6-Autos hat auf BavarianData ein eigenes Fahrtenbuch
aufgebaut, bevor es diesen Modus gab. Das Fahrtende kommt vom Auto, der Fahrtbeginn
von der Bluetooth-Verbindung des Handys, und jede Fahrt wird als Zeile in Google
Sheets geschrieben: [BMW-Fahrtenbuch für iDrive
6](https://github.com/ursubey/Home-Assistant-BMW-CarData-Logbook-iDrive6) von
@ursubey. Es ist ein unabhängiges Community-Projekt und wird von BavarianData weder
gepflegt noch getestet.

## Die Fahrt, die gerade läuft

<a id="seeing-the-drive-thats-happening-now"></a>

Eine laufende Fahrt steht noch nicht im Fahrtenbuch — sie hat kein Ende, keine
endgültige Strecke und nichts zum Zuordnen —, daher wird sie getrennt und live
angezeigt:

- Ein Binärsensor **Fahrt aktiv** pro Fahrzeug: `an`, solange eine Fahrt läuft, mit
  der bisherigen Fahrt als Attributen — `started`, `start_location`,
  `distance_km`, `duration_s`, `soc_start`, `soc_now`, `energy_kwh`,
  `last_movement` und `held`.
- Auf der Karte: ein **Abzeichen in der Übersicht** (Strecke und Minuten bisher,
  antippen für die Attribute) und eine **aktive Zeile oben in der Fahrten-Ansicht**
  — woher du kamst, Strecke und Zeit bisher und, bei eingeschalteter
  [Routenaufzeichnung](#recording-the-route-opt-in), die bisherige Route auf einer
  Karte.
- In `bavariandata.get_trips`: eine Liste `open_trips` neben den gespeicherten
  Fahrten.

Zwei Dinge, bevor du darauf automatisierst:

- **Es ist kein Sensor „Auto bewegt sich“**, deshalb heißt er auch nicht so. Er
  sagt dir, dass *eine Fahrt offen* ist. Eine Fahrt öffnet bei der ersten
  Positionsmeldung mit Bewegung und schließt fünf Minuten nach der letzten — länger,
  solange der Stream schweigt (siehe [oben](#when-the-position-stream-goes-quiet)),
  und genau so sieht Parken in der Tiefgarage aus. Er bleibt nach der Ankunft also
  einige Minuten `an`, und bis zu einer halben Stunde, wenn das Auto ohne Empfang
  parkt. Das Ende der gespeicherten Fahrt wird trotzdem richtig rückdatiert; nur das
  Live-Signal hängt nach. Für die feinere Frage nutze das Attribut `last_movement`.
- **Die Werte sind vorläufig.** Die Strecke kommt vom Kilometerstand, der nur in
  ganzen Kilometern zählt, sie zeigt in der ersten Minute einer Fahrt also `unknown`
  und hängt danach etwas hinter der GPS-Spur her. Der endgültige Datensatz wird
  beim Schließen aus der besten verfügbaren Quelle berechnet.
- **Ein Neustart während der Fahrt teilt sie nicht.** Stoppt Home Assistant
  während einer Fahrt, wird sie bis dahin gespeichert und das Signal geht auf
  `aus`. Fährt das Auto noch, wenn Home Assistant wieder da ist (innerhalb von
  10 Minuten), läuft die Fahrt ab ihrem ursprünglichen Start weiter und wird bei
  der Ankunft als eine Fahrt gespeichert. Stand das Auto schon oder war die
  Fahrertür offen, ist die nächste Fahrt eine eigene. Das Wetter entlang der Fahrt
  deckt den Teil vor dem Neustart über die aufgezeichnete Route ab, ohne
  Routenaufzeichnung über die Zone, in der sie begann.

## Privatsphäre von Haus aus

<a id="privacy-by-default"></a>

Endpunkte werden als **Ortsnamen gespeichert, nie als Koordinaten**:

- Ein Punkt innerhalb einer **Zone** von Home Assistant zeigt den Namen der Zone.
  Eine kleinere Zone am Haus (Carport, Einfahrt) zeigt Home, nach derselben Regel
  wie beim [Laden](DE-Feature-Charging-History-and-Cost#where-the-energy-came-from): innerhalb
  deiner Zone Home und höchstens 150 m von ihrem Mittelpunkt. Der Auslöser *in
  Zone angekommen* nennt weiter die kleinere Zone.
- Ein Punkt außerhalb jeder Zone wird **nur dann** als Adresse gespeichert, wenn du
  unter **Konfigurieren → Fahrten** **Adressen auflösen** einschaltest. Dabei werden
  die Koordinaten des Endpunkts an Nominatim von OpenStreetMap gesendet; gespeichert
  wird die Adresse, die Koordinaten selbst nie.
- Sonst zeigt der Endpunkt **Unbekannt**, und die Fahrt trägt
  `location_assumed: true`. Das passiert, wenn es gar keine Position gab, oder
  wenn die Position außerhalb jeder Zone lag und keine Adresse hat: Entweder ist
  **Adressen auflösen** aus, oder OpenStreetMap hat nicht geantwortet. Eine
  Abfrage, die scheitert (Zeitüberschreitung oder überlasteter Server), wird
  wenige Sekunden später noch einmal versucht. Weil Koordinaten nie gespeichert
  werden, lässt sich ein unbekannter Endpunkt nachträglich nicht auflösen.

## Die Route aufzeichnen (optional)

<a id="recording-the-route-opt-in"></a>

Standardmäßig behält eine Fahrt nur ihre benannten Endpunkte — genug für das
Fahrtenbuch, aber nicht für eine Karte. Schalte **Route aufzeichnen** unter
**Konfigurieren → Fahrten** ein, und jede neue Fahrt speichert zusätzlich ihre
**GPS-Spur**: die Linie der Koordinaten entlang der Fahrt, jeweils mit Zeitpunkt,
sodass eine Karte zeigen kann, wo das Auto fuhr, **und** die Fahrt abspielen kann.

- Das ist die **einzige** Einstellung, die rohe Koordinaten auf die Festplatte
  schreibt — deine genauen Start- und Zielpunkte eingeschlossen —, deshalb ist sie
  standardmäßig aus und unabhängig von der Adressauflösung.
- Sie wirkt ab der **nächsten** Fahrt, die beginnt; schon gespeicherte Fahrten
  behalten, womit sie aufgezeichnet wurden, und eine laufende Fahrt behält die
  Einstellung, mit der sie begann.
- Die Spur hängt am Fahrt-Datensatz und wird von **`bavariandata.get_trips`**
  zurückgegeben (als Liste `track` von Punkten). Jeder Punkt ist `[lat, lon, t]`,
  wobei `t` die ganzen **Sekunden seit Fahrtbeginn** sind — so kann eine Karte die
  Route in Echtzeit animieren und nach Tempo einfärben. Routen von vor dieser
  Funktion speichern zweistellige Punkte `[lat, lon]` und kommen ohne Zeiten zurück;
  ihre Zeiten lassen sich nicht nachträglich ergänzen. Die Spur ist nie im CSV- oder
  druckbaren [Export](DE-Feature-Export) enthalten, der bei Ortsnamen bleibt.
- Die Spur ist begrenzt und leicht ausgedünnt, sodass auch eine mehrstündige Fahrt
  eine kompakte Route bleibt statt eines endlosen Stroms von Punkten. Ein Halt
  erscheint als einzelner Punkt, dessen Abstand zum nächsten Zeitstempel zeigt, wie
  lange das Auto stand.

Sind Routen aufgezeichnet, zeichnet die Ansicht **Fahrtenkarte** der Dashboard-Karte
(`view: map`) sie auf einer Karte, eingefärbt nach Zuordnung und filterbar nach
Zeitraum ([siehe Karte](DE-The-Dashboard-Card#trip-map-view-map)).

## Wetter entlang der Strecke (optional)

<a id="weather-along-the-route-opt-in"></a>

CarData liefert keine Außentemperatur. Wie viel mehr das Auto in der Kälte braucht,
lässt sich also nur am Wetter von außen messen. Schalte **Wetter entlang der Strecke**
unter **Konfigurieren → Fahrten** ein (`trip_weather`, ein Schalter für alle Autos),
und jede Fahrt bekommt das Wetter, durch das das Auto tatsächlich gefahren ist, von
[Open-Meteo](https://open-meteo.com) (kostenlos, ohne Schlüssel, ohne BMW-Kontingent).

- **Während der Fahrt** merkt sich die Integration alle 5 Minuten oder 5 km einen
  Wegpunkt, auf etwa 1 km gerundet, **nur im Speicher**. Route aufzeichnen muss dafür
  nicht an sein.
- **Nach der Fahrt** schickt eine Anfrage diese Wegpunkte an Open-Meteo. Die Antwort
  ist das Wetter im 15-Minuten-Takt an jedem Punkt, auf die Geländehöhe dort
  umgerechnet. Ein Pass ist also kälter als das Tal, in dem die Fahrt begann.
- **Was an der Fahrt gespeichert wird:** je Wegpunkt die Zeit seit Fahrtbeginn, die
  Temperatur, Regen, Windstärke und -richtung, die Geländehöhe und die Fahrtrichtung,
  dazu eine zeitgewichtete Temperatur für die ganze Fahrt mit tiefstem und höchstem
  Wert. **Keine Koordinaten.** Die Wegpunkte werden nach der Anfrage verworfen.
- **Fahrten von vorher** werden nach und nach nachgetragen: entlang ihrer
  aufgezeichneten Route, wenn es eine gibt, sonst an ihren beiden Enden, wenn das
  Zonen sind, sonst an deinem Zuhause. Jeder Datensatz sagt, woher (`source`: `route`,
  `track`, `ends` oder `home`).
- Eine fehlgeschlagene Abfrage wird 15 Minuten später noch einmal versucht. Eine
  ältere Fahrt, für die Open-Meteo keine Antwort hatte, wird einen Tag später
  erneut abgefragt; die Fahrten dahinter kommen vorher dran.
- **Einmal am Tag** fragt es außerdem die tiefste und höchste Temperatur des Tages
  dort ab, wo jedes Auto steht (zu Hause, bei einem Auto, das nie eine Position
  gesendet hat), damit die Effizienz-Karte das heutige Band in ihrem Diagramm nach
  Temperatur markieren kann. Behalten werden nur Datum und Temperaturen, nie die
  Position, als `outside_temp_c` und `outside_temp_date` des Sensors *Echte Reichweite*.
  Sie liegen beim Verlauf, ein Neustart behält sie also und fragt nicht erneut.

Was dein Zuhause verlässt, ist die Strecke jeder Fahrt auf etwa 1 km genau, einmal,
und einmal am Tag, ebenso genau, wo jedes Auto steht, an Open-Meteo. Deshalb ist
der Schalter standardmäßig aus.

Die Details einer Fahrt auf der Karte zeigen die Temperatur (mit Spanne, wenn sie
unterwegs schwankte), `get_trips` liefert den ganzen Datensatz als `weather`, und der
[CSV-Export](DE-Feature-Export#csv) hat ihn in vier Spalten. Was die Werte zusammen
ergeben, steht unter [Effizienz & Reichweite](DE-Feature-Efficiency-and-Range#consumption-by-outside-temperature).

## Zuordnung

Fahrten werden automatisch als **geschäftlich**, **privat** oder **Pendeln**
eingeordnet:

- Lege unter **Konfigurieren → Fahrten** eine **Arbeitszone** fest, damit Fahrten
  Zuhause↔Arbeit als Pendelfahrten erkannt werden. Zuhause ist Home Assistants
  Zone **Zuhause**, oder die auf demselben Bildschirm gewählte **Heimzone**
  (`home_zone`), wenn Home Assistant woanders läuft.
- Alles andere wird als **Standard-Typ** eingeordnet — ab Werk **Privat**. Wähle
  **Geschäftlich**, wenn das für deine Fahrten der ehrliche Standard ist, oder
  **nicht zuordnen**, um jede Fahrt von Hand einzuordnen.
- Korrigiere jede Vermutung mit **`bavariandata.set_trip_class`** oder dem
  Bearbeiten-Element auf der
  [Fahrten-Karte](DE-The-Dashboard-Card#trips--driving-journal-view-trips).

Die automatische Zuordnung ist immer nur ein **Ausgangspunkt**: Eine Fahrt, die du
selbst eingeordnet hast, wird nie überschrieben, und das Ändern dieser
Einstellungen berührt keine bereits gespeicherten Fahrten.

### Eine Pendelfahrt mit Zwischenstopp

Ein Einkauf zwischen Zuhause und Arbeit lässt das Auto lange genug stehen, dass
**zwei** Fahrten aufgezeichnet werden, von denen keine allein Zuhause→Arbeit ist.
Dafür gibt es die **Toleranz für Zwischenstopps** (Standard **30 Minuten**): Steht
das Auto zwischen dem Ende der einen und dem Beginn der nächsten Fahrt nicht länger
als das, bilden die Fahrten eine *Kette*, und eine Kette von einer Pendelzone zur
anderen zählt als Pendeln — mit allen Abschnitten, rückwirkend. Die Stopps bleiben
im Fahrtenbuch als eigene Fahrten sichtbar; sie tragen nur alle das Abzeichen
Pendeln.

```
Zuhause ──12 min──▶ Supermarkt ──[22 min Stopp]──▶ Arbeit    beide Abschnitte = Pendeln
Zuhause ──8 min───▶ Bäcker ──────[15 min Stopp]──▶ Zuhause   beide Abschnitte = privat
Arbeit ───5 min───▶ Mittagessen ─[40 min Stopp]──▶ Arbeit    beide Abschnitte = privat
```

Gut zu wissen:

- Eine Kette **endet, wenn sie Zuhause oder die Arbeit erreicht**, sodass eine
  Mittagsrunde vom Büro und zurück nicht in die Morgenfahrt gezogen wird.
- Geprüft werden beide **Enden** der Kette, nicht irgendein Endpunkt — eine
  Rundfahrt, die zu Hause beginnt und endet, bleibt privat, egal wie viele Stopps
  sie hatte.
- Bis zu **fünf** Fahrten können eine Kette bilden. Eine längere Folge kurzer
  Strecken ist ein Tag voller Besorgungen und behält daher den Standard-Typ.
- Stopps unter etwa **fünf Minuten** teilen eine Fahrt ohnehin nie, diese
  Einstellung regelt also den Bereich darüber. Mit **0** schaltest du die
  Verkettung ganz ab.

## Fahrten zusammenfassen und löschen

Ein Stopp unterwegs beendet eine Fahrt, darum kann eine Strecke zu zwei oder drei
Fahrten in der Liste werden. **Bearbeiten** auf der
[Fahrten-Karte](DE-The-Dashboard-Card#trips--driving-journal-view-trips) fügt sie
wieder zusammen oder entfernt Fahrten, die du nicht behalten willst.

**Zusammenfassen** macht eine Fahrt aus zwei oder mehr aufeinanderfolgenden:

- Sie reicht vom ersten Start bis zum letzten Ziel. Die Strecke ist die aller Teile,
  dazu Kilometer, die der Tacho dazwischen gezählt hat, und die Stopps zählen zur
  Dauer.
- Die Energie ist das, was der Akku über die Teile verloren hat. Beim Plug-in-Hybrid,
  Benziner und Diesel gilt dasselbe für den Kraftstoff.
- Die Zuordnung ist die, die du selbst gesetzt hast, sonst die des längsten Teils.
- Es geht nicht, wenn eine andere Fahrt dazwischen liegt, wenn das Auto länger als
  2 Stunden stand oder wenn beim Stopp geladen oder getankt wurde. Die Karte sagt,
  woran es liegt.

Die ursprünglichen Fahrten bleiben mit der neuen gespeichert. **Wieder trennen** bringt
sie genau so zurück, wie sie waren; eine Zuordnung, die du der zusammengefassten Fahrt
gegeben hast, geht dabei verloren.

**Löschen** ist endgültig. Die Fahrt verschwindet auch aus den Monatssummen, der
Statistik und dem Export. Die Kilometer-Übersicht bleibt, wie sie ist: Sie folgt dem
Tacho, nicht den Fahrten.

Die laufende Fahrt lässt sich erst zusammenfassen oder löschen, wenn sie zu Ende ist.
Automationen und Skripte können dasselbe mit
[`merge_trips`, `separate_trip` und `delete_trips`](DE-Services-Reference#merge_trips).

## Wie der Verbrauch gemessen wird

<a id="how-consumption-is-measured"></a>

BMW streamt den Ladezustand in **ganzen Prozent**. Bei einem 78-kWh-Akku ist eine
Stufe also etwa 0,8 kWh wert — über eine 30-km-Pendelfahrt ein Rundungsfehler, über
eine 1-km-Strecke die ganze Messung. Etwas Feineres gibt es nicht: Der einzige
andere Energiewert im Stream (`smeEnergyDeltaFullyCharged`) ist dieselbe Größe auf
ganze kWh gerundet, und BMWs eigenes Verbrauchsfeld je Fahrt
(`energyConsumptionComfort`) sendet nicht jedes Auto — der i5 zum Beispiel nie.
BavarianData zeigt daher zwei Werte und verweigert einen dritten.

**Der Hauptwert: eine Energiebilanz.** Allein aus dem Ladeverlauf gemessen — zwei
Ladevorgänge schließen ein Fenster ein, jeder mit einem Kilometerstand und einem
Ladezustand zum Ende, sodass gefahrene Strecke und gelieferte Energie dazwischen
bekannt sind, ohne dass eine Fahrt erkannt worden sein muss.

```
verbraucht = zwischen den beiden Messungen geladene Energie
             − (Ladezustand am Ende − Ladezustand am Anfang) × Kapazität
Strecke    = Kilometerstand am Ende − Kilometerstand am Anfang
```

Die geladene Energie wird aus der gestreamten Ladeleistung integriert, nicht aus
einem gerundeten Ladezustand abgelesen, dieser Wert ist also nicht an die
Ein-Prozent-Auflösung gebunden. Und weil er nie den Fahrt-Datensatz liest, stimmt
er auch in einem Monat, in dem eine Fahrt verpasst wurde (ausgefallener Stream,
Update, Tiefgarage). Er reicht von der ersten bis zur letzten Ladung, meist etwas
kürzer als der Kalendermonat.

**Welche Seite des Ladegeräts er beschreibt, hängt von deiner Einrichtung ab**, und
die Karte sagt es:

- **Ab Akku** — der Standard. BMW streamt die *batterieseitige* Ladeleistung, die
  Energie in dieser Summe ist also das, was im Akku ankam, nicht was aus der Wand
  floss. Direkt vergleichbar mit der Verbrauchsanzeige des Autos.
- **Ab Steckdose** — nur, wenn jede Ladung im Fenster einen *gemessenen* Netzwert
  hat, aus einer verknüpften Wallbox-Energie-Entität oder aus BMWs
  Ladehistorien-Import. Dieser Wert **enthält die Ladeverluste**, liegt also über der
  Anzeige des Autos und ist das, was der Strom tatsächlich gekostet hat. Nur dann
  zeigt die Karte darunter auch den batterieseitigen Wert, mit der Differenz als
  Ladeverlust — denn nur dann messen die beiden wirklich Verschiedenes.

**Der batterieseitige Fahrtenwert.** Gesamte Fahrtenergie über gesamte
Fahrtstrecke, ebenfalls mit der Anzeige des Autos vergleichbar. Er ist eine nach
Strecke gewichtete Summe, *kein* Mittel der Werte je Fahrt: Ein Mittel von
Verhältnissen lässt eine 2-km-Strecke eine 200-km-Fahrt überstimmen, was das
Ergebnis stark aufbläht. Er misst dieselbe Größe wie die batterieseitige Bilanz, nur
über Fahrterkennung und Ladezustands-Differenzen — deshalb führt die Bilanz, und
dieser Wert erscheint nur daneben, wenn die Bilanz netzseitig ist.

**Der Verbrauch je Fahrt wird unter 3 % Ladezustand zurückgehalten.** Darunter ist
die Rundung die Messung — eine 1-km-Fahrt, die zufällig ein Prozent verliert, ergäbe
~78 kWh/100 km. Solche Fahrten zeigen Strecke, Dauer und Energie wie gewohnt, aber
keinen Verbrauch, und sie können weder „beste“ noch „schlechteste“ Fahrt des Monats
sein. In einem typischen Monat aus kurzen Besorgungen und langen Pendelfahrten
tragen also nur die längeren Fahrten einen Wert; das ist das ehrliche Ergebnis,
keine Lücke.

**Plug-in-Hybride bekommen keinen Verbrauch je Fahrt.** Die Energie einer Fahrt ist
der Rückgang der Batterieladung, doch ein Hybrid kann einen Teil der Strecke mit
Kraftstoff gefahren sein, und der Stream liefert keine rein elektrische Strecke, durch
die man teilen könnte. Eine 40-km-Fahrt mit 4 kWh und einem Liter Benzin ergäbe
10 kWh/100 km — einen Wert, den kein Teil des Autos erreicht hat. Hybrid-Fahrten
behalten daher ihre Energie, der Verbrauchswert bleibt leer, und sie zählen nicht zum
batterieseitigen Durchschnitt. Auch der am Stecker gemessene Monatsverbrauch wird aus
demselben Grund zurückgehalten ([mehr](DE-Feature-Efficiency-and-Range#plug-in-hybride)).

**Eine Hybrid-Fahrt speichert keinen End-Ladezustand, wenn währenddessen keiner kam.**
Manche Plug-in-Hybride senden ihren Ladezustand nie; der einzige Wert ist dann der
von vor der Fahrt. Statt ihn auch als Ende zu speichern, als hätte sich die Batterie
nie bewegt, behält die Fahrt ihren Start-Ladezustand und lässt Ende, verbrauchten
Ladezustand und Energie leer; die Karte zeigt dafür keine Ladezustandszeile. Ein
Elektroauto sendet seinen Ladezustand bei jeder Änderung, daher ist ein
unveränderter Wert auf einer kurzen Fahrt echt und bleibt erhalten.

> Auch die **Rekuperation** wird in **kWh/100 km** gezeigt, nicht in kWh: BMWs
> `recuperationTotal` ist als Durchschnitt pro 100 km dokumentiert, ein Monat ist
> also ein nach Strecke gewichtetes Mittel davon, nie eine Summe.

### Kraftstoff pro Fahrt

<a id="fuel-per-trip"></a>

Bei einem Benziner oder Diesel und bei einem Plug-in-Hybrid hält jede Fahrt auch
den Tank beim Losfahren und beim Parken fest, in `stats` (`fuel_start_l`,
`fuel_end_l` und, sofern unterwegs nicht getankt wurde, `fuel_used_l`), bei der
Live-Erkennung wie bei Berichten am Fahrtende. Die Karte zeigt die auf der Fahrt
verbrauchten Liter, und die Fahrtenliste ihren Verbrauch (`fuel_l_per_100km`, oder
km/l oder mpg, wo deine Einheiten es sagen).

Der Verbrauch erscheint nur bei einer Fahrt, die **2 Liter oder mehr** verbraucht
hat. Der Tank wird in ganzen Litern gemeldet, die um einen schwanken, oder in
Prozent, und ein Schritt davon ist bei einem 50-Liter-Tank ein halber Liter: Bei
einer kurzen Fahrt wäre der Schritt der Anzeige der größte Teil des Werts.
Folgen BMWs Liter dem Füllstand nicht mehr (manche Autos schicken sie nur ab und
zu), wird der Füllstand mit der Tankgröße verwendet, die du unter **Konfigurieren →
Dein Auto → Fahrzeugdaten** eingetragen hast; ohne sie zeigt eine Fahrt keinen
Kraftstoff. Der Wert zwischen zwei Tankstopps in der [Kraftstoff-Ansicht](DE-The-Dashboard-Card#fuel-view-fuel)
bleibt der genauere.

## Der Monatssensor und die Übersichten

- Ein Sensor **Fahrstrecke (dieser Monat)** pro Fahrzeug trägt die Monatssumme und
  die Aufteilung geschäftlich/privat/Pendeln.
- Ein Binärsensor **Fahrt aktiv** pro Fahrzeug für die gerade laufende Fahrt — siehe
  [oben](#seeing-the-drive-thats-happening-now).
- Die Details stecken in den Diensten (und der Karte), nicht in einer Flut von
  Entitäten:
  - **`bavariandata.get_trips`** — gespeicherte Fahrten als Antwortdaten, dazu
    `open_trips` für eine laufende Fahrt. Jede Fahrt trägt den Kilometerstand
    beim Losfahren und Abstellen (`odometer_start_km`, `odometer_end_km`; `null`
    bei Fahrten, die vor 0.9.34 aufgezeichnet wurden).
  - **`bavariandata.get_driving_summary`** — die Monatsübersicht: Strecke (gegen den
    Vormonat), die Aufteilung, Verbrauch, Rekuperation, eine Fahrstil-Bewertung, die
    häufigsten Ziele und (mit Tarif) geschätzte Fahrtkosten. Der Verbrauch kommt als
    zwei Schlüssel — `energy_balance` (steckdosenseitig, mit dem Fenster und den
    Eingangswerten) und `avg_consumption_kwh_per_100km` (batterieseitig); siehe
    [wie der Verbrauch gemessen wird](#how-consumption-is-measured). Beide können
    fehlen, wenn ihre Eingangswerte keinen Wert tragen.

## Ansehen & exportieren

- Die [Kartenansicht `view: trips`](DE-The-Dashboard-Card#trips--driving-journal-view-trips).
- [Export](DE-Feature-Export) als CSV oder druckbarer Bericht.
