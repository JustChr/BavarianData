# Fehlerbehebung: ein Wert stimmt nicht

> 🇬🇧 [English version](Troubleshooting-Values)

Teil von [Fehlerbehebung & FAQ](DE-Troubleshooting-and-FAQ). Ein Sensor, der hängt, fehlt, absurd ist oder sich nie ändert, und was BavarianData nicht kann.

- [Der Akkustand bleibt beim Laden stehen](#the-battery-level-stands-still-while-the-car-charges)
- [Ein Sensor bleibt „unbekannt“ oder hängt, während sich der Rest aktualisiert](#one-sensor-reads-unknown)
- [Ein Feld aus dem Portal kommt nie an](#field-never-arrives)
- [Ein Sensor zeigt einen absurden Wert oder nach einem Update „unbekannt“](#sensor-value-looks-wrong)
- [„Status der Türen“ hat sich seit Tagen nicht geändert](#doors-lock-hasnt-changed-in-days)
- [Die Tankfüllung in Litern ändert sich nie](#fuel-litres-never-change)
- [Das Auto lässt sich nicht steuern](#the-car-cant-be-controlled)
- [Funktioniert BavarianData mit einem BMW-Motorrad?](#does-bavariandata-work-with-a-bmw-motorcycle)

## Der Akkustand bleibt beim Laden stehen

<a id="the-battery-level-stands-still-while-the-car-charges"></a>

BMW CarData streamt den Ladezustand beim Laden oft eine Stunde oder länger
nicht, also bleibt *Battery HV State Of Charge* stehen und springt dann. Nimm
stattdessen **Ladezustand (integrationsseitig vorhergesagt)**: Er zählt aus der
Ladeleistung oder deinem Wallbox-Zähler weiter. Siehe
[Ladezustand beim Laden](DE-Feature-State-of-Charge).

## Ein Sensor bleibt „unbekannt“ oder hängt, während sich der Rest aktualisiert

<a id="one-sensor-reads-unknown"></a>

Meist kein Fehler. Prüfe drei Dinge:

1. **Wird er berechnet statt von BMW gesendet?** *Reale Reichweite*, die
   Ladekosten-Sensoren und *Batteriezustand* brauchen erst etwas Ladeverlauf. Das
   Attribut `status` der Realen Reichweite sagt, worauf sie wartet. Siehe
   [Unbekannt oder nicht verfügbar?](DE-Feature-Entities-and-Devices#unknown-or-unavailable)
2. **Ist es der richtige Sensor?** Mehrere Reichweiten- und Ladezustands-Sensoren
   sehen ähnlich aus, und manche ändern sich nur beim Laden oder am Ende einer
   Fahrt. Siehe [welche Reichweiten-Entität](DE-Feature-Entities-and-Devices#which-range-entity-to-use)
   und [welche Ladezustands-Entität](DE-Feature-Entities-and-Devices#which-state-of-charge-entity-to-use)
   verwenden.
3. **Sendet BMW ihn noch?** Die [Diagnosedaten](DE-Troubleshooting-Getting-Help#download-diagnostics) listen jedes
   Feld mit Anzahl und Zeitpunkt der letzten Ankunft. Kommt ein Feld weiter an,
   aber seine Entität folgt nicht, ist das ein Fehler — öffne ein Issue mit den
   Diagnosedaten im Anhang.

   Kam ein Feld früher an und bleibt jetzt aus, während andere weiter kommen,
   speichere die Datenauswahl des Autos im Portal erneut, auch wenn das Feld
   noch angehakt ist (oder nutze **Konfigurieren → Gestreamte Daten auswählen**).
   BMW hat schon Teile einer gespeicherten Auswahl verloren, und erneutes
   Speichern brachte die Felder zurück
   ([D#419](https://github.com/JustChr/BavarianData/discussions/419)).

## Ein Feld aus dem Portal kommt nie an

<a id="field-never-arrives"></a>

Das BMW- und das MINI-Portal listen jeden Datenpunkt für jedes Auto, auch
solche, die dein Auto nie sendet. Ein Häkchen in der Datenauswahl erlaubt BMW,
das Feld weiterzugeben; es bringt das Auto nicht dazu, es zu messen oder zu
melden. Manche Felder beantwortet BMW nur mit Platzhalterwerten, und daraus legt
BavarianData keinen Sensor an.

Bekannte Fälle:

- **Reifendiagnose bei Autos mit iDrive 6.** BMWs digitale Reifendiagnose gibt
  es mit iDrive 6 nicht, die Felder zum Reifenzustand bleiben also leer
  ([#174](https://github.com/JustChr/BavarianData/issues/174)). Seit 0.9.22
  werden für diese Autos keine Reifendiagnose-Sensoren angelegt.
- **Tankfüllstand bei MINI-Benzinern** ([#100](https://github.com/JustChr/BavarianData/issues/100)).
- **Reifendruck beim MINI Cooper SE (F56)**, obwohl die Sensoren verbaut sind
  ([#180](https://github.com/JustChr/BavarianData/discussions/180)).
- **Bewegung und Zündung** (`vehicle.isMoving`, `engine.isIgnitionOn`,
  `engine.isActive`). Kein bisher gesehenes Auto sendet sie, ob elektrisch oder
  nicht, und auch BMWs REST-Daten enthalten dafür nichts. Fahrten werden
  stattdessen an Position und Kilometerstand erkannt.
- **Kühlmitteltemperatur, Licht und 12-V-Batterie beim X3 xDrive30e (G01)**
  ([D#388](https://github.com/JustChr/BavarianData/discussions/388)). Zwei
  dieser Autos kennen wir inzwischen, keines hat sie gesendet.

Welche der ausgewählten Felder dein Auto wirklich liefert, zeigt
[`get_coverage_report`](DE-Services-Reference#get_coverage_report), oder du
suchst das Feld in den [Diagnosedaten](DE-Troubleshooting-Getting-Help#download-diagnostics). Ein Feld, das dort
nie ankommt, lässt sich in BavarianData nicht beheben. Kommt ein Feld an, aber
seine Entität folgt nicht, ist das ein Fehler: Öffne ein Issue mit den
Diagnosedaten im Anhang.

## Ein Sensor zeigt einen absurden Wert oder nach einem Update „unbekannt“

<a id="sensor-value-looks-wrong"></a>

**Hast du die Einheit in den Einstellungen einer Entität geändert?** Versionen bis
0.9.6 hatten einen Fehler, bei dem diese Einheit bei jedem Neustart von Home Assistant
erneut angewandt wurde. Ein Reifendruck, den das Auto in kPa meldet, aber in bar
angezeigt wurde, wurde jedes Mal durch 100 geteilt und lief gegen null —
`2.5e-10 bar` nach fünf Neustarts
([Issue #7](https://github.com/JustChr/BavarianData/issues/7)). Werte, die das Auto
selten sendet, wie der Reifendruck, traf es am schlimmsten, weil erst eine frische
Nachricht des Autos den Wert zurücksetzte. Installationen mit dem Einheitensystem
**US customary** waren betroffen, ohne etwas zu ändern, weil Home Assistant dort die
Anzeigeeinheit selbst wählt — Strecke, Geschwindigkeit, Temperatur, Druck und Volumen.

Aktualisiere auf die neueste Version. Ab dann wird der Wert in der Einheit gespeichert,
in der das Auto ihn sendet, und die Einheit, in der du ihn anzeigst, spielt dafür keine
Rolle.

**Warum er dann „unbekannt“ zeigt:** Ein bereits abgedrifteter Wert lässt sich nicht
retten, und das Update verwirft ihn bewusst, statt eine falsche Zahl zu behalten. Der
Sensor füllt sich, sobald das Auto diesen Wert das nächste Mal meldet — bei den meisten
sofort, beim Reifendruck am Ende deiner **nächsten Fahrt**. Der aufgezeichnete Verlauf
behält die alten falschen Werte; nur neue Messungen stimmen.

Anzeigen kannst du weiterhin jede Einheit, die du magst. **Einstellungen → Geräte &
Dienste → Entitäten →** die Entität **→ ⚙ → Maßeinheit** ist wieder sicher.

## „Status der Türen“ hat sich seit Tagen nicht geändert

<a id="doors-lock-hasnt-changed-in-days"></a>

Erwartet und kein Fehler. BMW legt `vehicle.cabin.door.lock.status` **nicht** auf den
Stream — er wird nur bei einem REST-Aufruf erneuert, zeigt also das Schloss zum
Zeitpunkt der letzten [täglichen Aktualisierung](DE-Feature-API-Quota#the-daily-refresh)
und kann Tage alt sein.

Nutze stattdessen **Zustand der Türen** (`vehicle.cabin.door.status`): Er wird gestreamt
und folgt jedem Ver- und Entriegeln innerhalb von Sekunden, mit denselben Werten
`Gesichert` / `Verriegelt` / `Teilweise verriegelt` / `Entriegelt`. Siehe
[Welche Verriegelungs-Entität verwenden](DE-Feature-Entities-and-Devices#which-lock-entity-to-use).

## Die Tankfüllung in Litern ändert sich nie

<a id="fuel-litres-never-change"></a>

Liegt an BMW und ist kein Fehler. Manche Autos (etwa ein 530e Plug-in-Hybrid)
senden die Tankfüllung in Litern (`vehicle.drivetrain.fuelSystem.remainingFuel`) nur
mit ihrem gelegentlichen Teleservice-Anruf, den Tankfüllstand in Prozent
(`vehicle.drivetrain.fuelSystem.level`) dagegen bei jeder Fahrt. Die Liter stehen
dann wochenlang still. BMWs eigener CarData-Export zeigt denselben alten Wert, mit
dem Zeitstempel des letzten Teleservice-Anrufs.

BavarianData lässt Liter weg, die mehr als einen Tag älter sind als der Füllstand,
und Liter, von denen sich der Füllstand seitdem um 5 Punkte entfernt hat (ein X5
xDrive50e sandte seine Liter einmal am Morgen, danach nur noch den Füllstand). Die Ansicht Kraftstoff zeigt dann den Füllstand und findet Tankstopps darin. Der
Verbrauch zwischen Tankstopps wird in Litern berechnet und bleibt bei einem solchen
Auto leer.

## Das Auto lässt sich nicht steuern

<a id="the-car-cant-be-controlled"></a>

**Nur lesend.** CarData kann keine Befehle senden, daher kann diese Integration das Auto
nicht verriegeln, vorklimatisieren oder anderweitig steuern. Automationen steuern externe
Geräte als Reaktion auf die Daten des Autos — siehe
[Ereignisse & Blueprints](DE-Feature-Automations).

## Funktioniert BavarianData mit einem BMW-Motorrad?

<a id="does-bavariandata-work-with-a-bmw-motorcycle"></a>

Nein. Laut BMWs CarData-Leitfaden ist Streaming für **BMW Motorrad** nicht verfügbar. Ein
Motorrad kann trotzdem dem Konto zugeordnet sein und die Einrichtung durchlaufen, sein
Gerät bliebe dann einfach leer. Erkennt die Integration in den Basisdaten des Fahrzeugs
ein Motorrad, zeigt sie unter **Einstellungen → Reparaturen** die Warnung **„BMW-Motorräder
können ihre Daten nicht streamen“**. Auf deiner Seite gibt es nichts zu beheben; entferne den Eintrag, wenn zum Konto
kein Auto gehört.
