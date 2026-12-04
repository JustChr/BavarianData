# Fehlerbehebung & FAQ

> 🇬🇧 [English version](Troubleshooting-and-FAQ)

**Direkt zu:**

- **Einrichtung:** [access denied](#onboarding-fails-with-access-denied) ·
  [Konto schon eingerichtet](#setup-says-this-bmw-account-is-already-set-up) ·
  [neues Auto zeigt nur die FIN](#a-new-car-shows-up-as-its-vin-with-no-model) ·
  [leerer Konfigurieren-Bildschirm nach Update](#configure-empty-after-update)
- **Der Stream:** [keine Daten](#no-data-arriving) ·
  [nicht autorisiert (rc=5)](#stream-authorization-failing) ·
  [ein Stream pro Konto](#only-one-stream-per-account)
- **Ein Wert stimmt nicht:** [Akkustand steht beim Laden](#the-battery-level-stands-still-while-the-car-charges) ·
  [ein Sensor unbekannt oder hängt](#one-sensor-reads-unknown) ·
  [ein Feld kommt nie an](#field-never-arrives) ·
  [ein absurder Wert](#sensor-value-looks-wrong) ·
  [Türstatus unverändert](#doors-lock-hasnt-changed-in-days) ·
  [Liter ändern sich nie](#fuel-litres-never-change)
- **Die Karte:** [kein Dashboard nach der Einrichtung](#no-dashboard-appears) ·
  [Karte fehlt nach einem Update](#the-card-doesnt-show-up-after-an-update) ·
  [Custom element in der App](#custom-element-doesnt-exist-app) ·
  [Konfigurationsfehler nach Neuladen](#config-error-after-reload) ·
  [Schlüsselnamen statt Text](#card-shows-key-names)
- **Abrufe und Kontingent:** [HTTP 400 und andere Fehler](#a-fetch-fails-with-http-400-or-another-http-error) ·
  [Kontingent aufgebraucht](#quota-exhausted)
- **Was es nicht kann:** [das Auto steuern](#the-car-cant-be-controlled) ·
  [Motorräder](#does-bavariandata-work-with-a-bmw-motorcycle)
- **Hilfe holen:** [Diagnosedaten herunterladen](#download-diagnostics) ·
  [Debug-Protokollierung](#debug-logging) ·
  [eine Fahrt aufzeichnen](#capturing-a-drive-for-trip-detection) ·
  [vollständig entfernen](#clean-uninstall) ·
  [Wo es Hilfe gibt](#where-to-get-help)

## „Autorisierung nicht abgeschlossen“: access_denied bei der Einrichtung

<a id="onboarding-fails-with-access-denied"></a>

Home Assistant zeigt das als **„Autorisierung nicht abgeschlossen“**, mit *„Die
Geräteautorisierung konnte nicht abgeschlossen werden“* und `access_denied` in den
Details. BMWs Backend für die Geräteautorisierung kann `access_denied` („The user
has declined authorization“) melden, **obwohl du nie eine Zustimmungsseite gesehen hast und die
Anmeldung offensichtlich geklappt hat**. Das liegt an BMW, nicht an der
Integration — der BMW-Support hat (auf ein Ticket hin) bestätigt, dass der
Device-Code-Ablauf von einem internen Partnersystem mit „Synchronisationsproblemen“
abgewickelt wird. Die Integration kann daran nichts ändern.

> **Update, 28.07.2026 — laut BMW behoben.** BMW hat mehreren Projekten mitgeteilt,
> dass das Synchronisationsproblem des Partnersystems gelöst ist, und das Nutzern mit
> Tickets per E-Mail bestätigt. Die meisten Betroffenen kamen danach sofort durch.
> **Betroffene Clients werden nicht an Ort und Stelle repariert**: BMWs Anweisung ist,
> **den CarData Client im Portal zu löschen, einen neuen anzulegen** (beide Abos
> anhaken) und den Device-Ablauf mit der neuen Client-ID erneut zu durchlaufen. Hängst
> du seit Wochen fest, mach das zuerst — vor dem Ritual unten.

Klappt es trotzdem nicht, lag es wiederholt an zwei Dingen außerhalb des Ablaufs:

- **Datenschutzeinstellungen der MyBMW App.** Mehrere kamen erst durch, nachdem sie
  die Datenschutz- bzw. Datenfreigabe-Einstellungen des Profils in der MyBMW App auf
  **alle** gesetzt und das Auto **einmal gestartet** hatten, damit die Änderung
  übernommen wird. Danach kannst du sie wieder zurücknehmen.
- **Werbeblocker.** AdGuard, Pi-hole & Co. können die Bestätigungsseite des Portals
  kaputt machen. Schalte sie für den Versuch ab.

Darüber hinaus kann es ein paar Anläufe brauchen. Diese Abfolge hat bei anderen
(mehrfach) verlässlich funktioniert:

1. Öffne ein **neues Inkognito- bzw. privates Browserfenster**.
2. Gehe **von Hand** ins My-BMW-/CarData-Portal — **nicht** über den vorausgefüllten
   Link, und entferne ein etwaiges `?user_code=…` aus der Adresse.
3. Melde dich an, öffne **Gerät authentifizieren**, **tippe den Code von Hand ein**
   (achte darauf, dass kein Banner „falscher Code“ erscheint) und bestätige.
   Meist landest du auf einer Seite „Login erfolgreich“ bzw. „im Auto fortfahren“ —
   **im Auto musst du nichts tun**; die Seite ist nur eine Bestätigung. Geh direkt
   zurück zu Home Assistant und klicke auf **OK**.
4. Ist der Code inzwischen abgelaufen, klicke in Home Assistant auf **OK** für
   einen neuen Code und wiederhole.
5. Nach mehreren Versuchen immer noch nichts? **Lösche den Client** im BMW-Portal,
   lege einen neuen an (beide Abos anhaken) und autorisiere mit der neuen Client-ID
   erneut.

Hilft nichts davon, **hör auf, es erneut zu versuchen, und warte**. Das ist auf
BMW-Seite wirklich eine Lotterie. Viele kamen erst durch, nachdem sie es mehrere
Stunden bis ein paar Tage ruhen ließen (manchmal geht es über Nacht ohne weiteres
Zutun); schnelle Wiederholungen scheinen nicht zu helfen. Einen Trick, der bei allen
funktioniert, gibt es nicht. Für die hartnäckigsten Fälle bleibt nur der BMW-Support:
**bmwcardata-b2c-support@bmwgroup.com** (mit der Referenz-ID aus der Fehlermeldung,
falls BMW eine gezeigt hat).

## Es kommen keine Daten an („Keine BMW CarData Stream-Daten empfangen“)

<a id="no-data-arriving"></a>

1. Stelle sicher, dass du [Schritt 4](DE-Getting-Started-4-Choose-Data)
   abgeschlossen hast — die Deskriptoren müssen im Portal eingeschaltet **und
   gespeichert** sein.
2. Löse in der MyBMW App ein Ver- oder Entriegeln aus, damit das Auto eine
   Aktualisierung sendet.
3. Führe **`bavariandata.get_coverage_report`** aus
   ([Dienste](DE-Services-Reference#get_coverage_report)) — er sagt dir genau, welche
   erwarteten Deskriptoren nicht angekommen sind, sodass du ein Auswahlproblem von
   einem „das Auto sendet es nicht“-Problem unterscheiden kannst. Kommen von einer
   Datengruppe *einige* Felder an, ist sie in Ordnung; kommt keines an, liegt es an
   der Auswahl.

Streamt **48 Stunden** lang nichts, erscheint unter **Einstellungen → Reparaturen**
der Hinweis **„Keine BMW CarData Stream-Daten empfangen“**, der hierher verweist.
Läuft der Stream, aber von einer ausgewählten Datengruppe kommt seit Tagen gar
nichts, heißt der Hinweis stattdessen **„Ein ausgewählter Daten-Cluster hat nie
gestreamt“**: Diese Datengruppe ist in der Datenauswahl im Portal nicht
gespeichert, oder dein Auto liefert diese Daten nicht. Aktiviere sie erneut unter
**Konfigurieren → Gestreamte Daten auswählen** oder wähle sie ab.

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
3. **Sendet BMW ihn noch?** Die [Diagnosedaten](#download-diagnostics) listen jedes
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
suchst das Feld in den [Diagnosedaten](#download-diagnostics). Ein Feld, das dort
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

BavarianData lässt Liter weg, die mehr als einen Tag älter sind als der Füllstand.
Die Ansicht Kraftstoff zeigt dann den Füllstand und findet Tankstopps darin. Der
Verbrauch zwischen Tankstopps wird in Litern berechnet und bleibt bei einem solchen
Auto leer.

## Ein neues Fahrzeug erscheint als FIN, ohne Modell

<a id="a-new-car-shows-up-as-its-vin-with-no-model"></a>

Alles, was ein Auto benennt — Modell, Baureihe, Softwarestand, der Gerätename
selbst — stammt aus einem REST-Aufruf an BMW. Bis er beantwortet ist, ist ein Auto eine
nackte FIN.

Der Abruf erfolgt automatisch, sobald ein Auto zum ersten Mal im Stream
auftaucht, und nach jedem Start von Home Assistant erneut für jedes Auto, dem
die Daten noch fehlen (eine Anfrage je solchem Auto). Wer nicht warten
will, ruft **Konfigurieren → Jetzt von BMW abrufen → Fahrzeug-Basisdaten
abrufen** auf — das deckt alle Fahrzeuge des Eintrags ab.

Derselbe Aufruf verrät der Integration auch den Antrieb und auf welcher Seite
der Fahrer sitzt. Ohne ihn zeichnet die Karte bei einem Rechtslenker die Türen
auf der falschen Seite. Ein fehlgeschlagener Aufruf hinterlässt eine Warnung im Log (`basic data request failed`) mit BMWs Statuscode.

Die gestreamten Felder sind eine eigene Sache: BMWs Datenauswahl gilt je
Fahrzeug und nur im Portal. Kreuze die Felder des neuen Autos über
**Konfigurieren → Gestreamte Daten auswählen** an. Siehe
[Mehrere Fahrzeuge & Konten](DE-Feature-Multiple-Cars-and-Accounts#adding-a-car-later).

## „Dieses BMW-Konto ist in Home Assistant bereits eingerichtet“

<a id="setup-says-this-bmw-account-is-already-set-up"></a>

Ein Konfigurationseintrag deckt ein ganzes CarData-Konto ab, **einschließlich
aller Fahrzeuge darin** — ein zweiter Eintrag je Auto ist nicht nötig, und er wird abgelehnt, selbst wenn du im BMW-Portal eine zweite
Client-ID erzeugt hast.

BMW erlaubt nur **eine Stream-Verbindung pro Konto**. Zwei Einträge für dasselbe
Konto würden sich also abwechselnd aussperren, und beide würden dasselbe
Tageskontingent von 50 Anfragen verbrauchen, während jeder 50 für sich
annimmt. Um den vorhandenen Eintrag auf eine neue Client-ID desselben Kontos
umzustellen, nutze **Neu konfigurieren** an der Integration: Fahrzeuge und ihr
Verlauf bleiben. Zwei *verschiedene* Konten dürfen
problemlos nebeneinander bestehen — siehe
[Mehrere Fahrzeuge & Konten](DE-Feature-Multiple-Cars-and-Accounts).

## Ein Konfigurieren-Bildschirm zeigt nach einem Update leere Zeilen

<a id="configure-empty-after-update"></a>

Symptom: Nach einem Update von BavarianData öffnet sich ein **Konfigurieren**-Bildschirm
mit Zeilen, Feldern oder Knöpfen ohne Text, und als Titel steht nur der Name der
Integration. Das betrifft Bildschirme, die das Update neu gebracht hat (#287).

Der Browser lädt die Texte der Bildschirme einer Integration einmal und behält sie,
bis die Seite neu geladen wird. Ein Tab, der über Update und Neustart offen blieb,
hat noch die alten Texte, und ein neuer Bildschirm hat dann nichts anzuzeigen.
**Lade den Browser hart neu** (Strg+F5, auf dem Mac Cmd+Umschalt+R) oder setze den
Frontend-Cache der App zurück (siehe [den Abschnitt zur App](#custom-element-doesnt-exist-app))
und öffne den Bildschirm dann erneut.

## „BMW CarData Stream nicht autorisiert“ (MQTT rc=5, Not authorized)

<a id="stream-authorization-failing"></a>

Wird der Stream als **nicht autorisiert** (`MQTT rc=5`, im Protokoll `Not authorized`)
abgelehnt und bleibt es dabei, erscheint unter **Einstellungen → Reparaturen** der
Hinweis **„BMW CarData Stream nicht autorisiert“**. Die Integration versucht es
zuerst selbst erneut und autorisiert sich neu; der Hinweis erscheint erst, wenn das eine
Weile nichts gebracht hat.

Wird auch ein frisch erneuerter Token abgelehnt, liegt es nicht an der Anmeldung,
und der Hinweis heißt stattdessen **„Ein anderes Programm hält den BMW-Stream“**:
siehe [ein Stream pro Konto](#only-one-stream-per-account). Sonst gibt es zwei
übliche Ursachen:

1. **Veraltete Token.** Führe **Konfigurieren → Verbindung → Token jetzt erneuern** aus. Schlägt es
   weiter fehl, **Konfigurieren → Verbindung → Neu bei BMW autorisieren** (das Refresh-Token läuft
   etwa alle zwei Wochen ab — siehe [access denied](#onboarding-fails-with-access-denied),
   falls die Neuautorisierung selbst abgelehnt wird).
2. **Ein anderer Client hält den Stream.** BMW erlaubt nur
   [einen Stream pro Konto](#only-one-stream-per-account) — trenne jeden anderen
   CarData-Client und lade die Integration dann neu.

## Nur ein Stream pro Konto

<a id="only-one-stream-per-account"></a>

BMW erlaubt **nur einen gleichzeitigen Streaming-Client** pro Konto (GCID). Wer den
Stream hat, behält ihn, und BMW weist jeden anderen mit *not authorized* (MQTT rc=5)
ab, derselben Antwort wie bei einer falschen Anmeldung. Der Stream wechselt nur,
wenn sein Inhaber ihn loslässt, mindestens einmal pro Stunde zum Erneuern der
Anmeldung. Zwei Programme sperren sich also abwechselnd aus: Werte bleiben für
Minuten oder Stunden stehen, der Verbindungssensor zeigt den Stream lange als nicht
verbunden, und evcc verliert den Ladezustand.

Wird auch eine frisch erneuerte Anmeldung abgelehnt, weiß BavarianData, dass ein
anderes Programm den Stream hält. Es versucht es alle paar Minuten erneut und
übernimmt den Stream, sobald er frei ist; dauert das länger als eine halbe Stunde,
erscheint unter **Einstellungen → Reparaturen** der Hinweis **„Ein anderes Programm
hält den BMW-Stream“**.

Der häufigste zweite Client ist **evccs eigenes BMW-CarData-Fahrzeug**; andere sind
eine zweite CarData-Integration, ein ioBroker- oder openHAB-Adapter, ein
MagicMirror-Modul oder ein Garmin-Widget. Du musst dich nicht zwischen ihnen
entscheiden: Lass BavarianData den Stream halten und gib ihn mit der
[MQTT-Brücke](DE-Feature-evcc-and-Wallbox-Bridge#one-stream-per-account) über MQTT an
die anderen weiter; dort steht in einer Tabelle, was du für welches Werkzeug
einstellst. Eine zweite CarData-Integration in Home Assistant kann ihn nicht teilen;
entscheide dich für eine.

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

## Nach der Einrichtung erscheint kein Dashboard

<a id="no-dashboard-appears"></a>

Erwartet: In der Seitenleiste taucht nichts Neues auf. BavarianData legt **Entitäten und
Geräte** an, kein Dashboard. Die mitgelieferte Karte registriert sich als
Dashboard-*Ressource* und ist damit verfügbar — platzieren musst du sie selbst: ein
beliebiges Dashboard öffnen, **✏️ Bearbeiten → ➕ Karte hinzufügen**, **BavarianData Card**
wählen. Siehe [Die Dashboard-Karte](DE-The-Dashboard-Card).

Fehlt **BavarianData Card** in der Kartenauswahl ganz, *ist* das ein Fehler — lies in den
nächsten beiden Abschnitten weiter.

## Die Karte erscheint nach einem Update nicht

<a id="the-card-doesnt-show-up-after-an-update"></a>

**Lade den Browser hart neu** — die mitgelieferte Karte wird hartnäckig zwischengespeichert.

## „Custom element doesn't exist: bavariandata-card“ in der App

<a id="custom-element-doesnt-exist-app"></a>

Symptom: Die Karte funktioniert in einem Desktop-Browser, aber die **Companion App** von
Home Assistant (iOS oder Android) zeigt einen roten Kasten *Konfigurationsfehler* mit
`Custom element doesn't exist: bavariandata-card`.

Die Karte wird einmal für die ganze Instanz registriert — sieht ein Browser sie, ist die
Seite der Integration in Ordnung, und etwas auf dem Telefon lädt die Kartendatei nicht.
Fang nicht mit Cache-Leeren an; zwei schnelle Tests grenzen es vorher ein.

**Test 1 — öffne dasselbe Dashboard im Browser des Telefons** (Safari unter iOS, Chrome
unter Android), nicht in der App. Gleiche Rendering-Engine, anderer Cache und andere
Verbindungseinstellungen — so trennst du die beiden möglichen Ursachen:

- **Geht im Browser, kaputt in der App** → es ist der eigene Frontend-Cache der App. Ein
  Neustart von Home Assistant oder des Telefons leert ihn *nicht*; das musst du in der App
  tun:
  - iOS: **Einstellungen → Companion App → Debugging → Frontend-Cache zurücksetzen**
    (*Reset frontend cache*), dann die App beenden (wegwischen) und neu öffnen.
  - Android: **Einstellungen → Companion App → Fehlerbehebung → Cache leeren**
    (*Troubleshooting → Clear cache*), dann die App beenden und neu öffnen.
- **Auch im Browser kaputt** → weiter mit Test 2.

**Test 2 — kann das Telefon die Kartendatei überhaupt laden?** Öffne im Browser des
Telefons deine Home-Assistant-Adresse mit angehängtem Pfad:

```
/bavariandata/bavariandata-card.js
```

- **Eine Wand aus JavaScript** → die Datei ist erreichbar, die Karte scheitert also beim
  Laden. Die Karte lädt weitere Dateien von ihrem eigenen Ort nach, eine je Gruppe von
  Ansichten. Sagt die Browser-Konsole *BavarianData card: could not load its parts*, ist
  eine davon nicht angekommen: Probiere `/bavariandata/bavariandata-card-overview.js`
  genauso. Ein 404 dort ist das Reverse-Proxy-Problem unten. Sonst öffne bitte ein Issue
  mit deiner iOS-/Android-Version und, wenn du drankommst, den Fehlern aus der
  Browser-Konsole.
- **404 / „nicht gefunden“** → deine Verbindung erreicht den Pfad nicht. Das ist ein
  **Reverse Proxy** (Nginx, Traefik, Caddy, Cloudflare Tunnel …), der nur die bekannten
  Pfade weiterleitet — `/api/`, `/static/`, `/frontend_latest/` und Co. Eigene Karten
  liegen außerhalb davon: die von BavarianData unter `/bavariandata/`, Karten aus dem Marketplace unter
  `/local/community/` (vor 2026.11 `/hacsfiles/`). Der Proxy muss alles weiterleiten. Home Assistant Cloud (Nabu Casa) tut das und
  ist nicht betroffen.

Für beide Tests gut zu wissen: Die Companion App nutzt deine **interne** URL nur, wenn du
ihr gesagt hast, welches WLAN dein Zuhause ist (**Einstellungen → Companion App →
Verbindung → Interne URL**, mit gesetzter SSID). Ohne das nutzt sie die externe URL *auch
in deinem Heim-WLAN* — so versteckt sich ein Proxy-Problem, bis man es auf dem Telefon
ansieht. Teste die URL, die die App tatsächlich nutzt, am besten beide.

Gegenprobe, falls du eine andere Karte aus dem Marketplace oder HACS installiert hast: Ist *die* auf dem Telefon auch
kaputt, liegt es an der Verbindung oder der App, nicht an dieser Integration.

## Nach einem Neuladen zeigt jede Karte „Konfigurationsfehler“

<a id="config-error-after-reload"></a>

Symptom: Die Karten werden beim ersten Öffnen von Home Assistant richtig angezeigt, und
nach F5 wird jede zu einem Kasten *Konfigurationsfehler*. Ein hartes Neuladen hilft nicht,
nur eine neue Browsersitzung.

Aktualisiere die Integration und starte Home Assistant neu. Bleibt es:

1. Gehe zu **Einstellungen → Dashboards → ⋮ → Ressourcen** und prüfe, ob
   `/bavariandata/bavariandata-card.js?v=…` aufgeführt ist, mit einem `?v=`, das zu
   deiner installierten Version passt. Sie wird automatisch angelegt und aktuell gehalten.
2. Fehlt die Liste oder ist sie ausgegraut, werden deine Dashboard-Ressourcen per YAML
   verwaltet. Füge die Ressource selbst in `configuration.yaml` hinzu:

   ```yaml
   lovelace:
     mode: yaml
     resources:
       - url: /bavariandata/bavariandata-card.js
         type: module
   ```

   Seit Home Assistant 2026.2 kannst du stattdessen bei einem YAML-Dashboard
   `resource_mode: storage` setzen und BavarianData die Ressource verwalten lassen.

Ursache war, dass die Karte früher als Frontend-Modul eingebunden wurde, das Home
Assistant als nicht abgewartetes `import()` in die Seite schreibt. Der Service Worker des
Frontends kann diese Seite ohne dieses Modul aus seinem Cache ausliefern, sodass das Element
`bavariandata-card` nie definiert wurde und jede platzierte Karte auf den Fehlerkasten
zurückfiel — siehe [home-assistant/frontend#18728][fe18728]. Dashboard-Ressourcen werden
dagegen mit der Lovelace-Konfiguration ausgeliefert und geladen, bevor ein Dashboard
angezeigt wird.

[fe18728]: https://github.com/home-assistant/frontend/issues/18728

## Die Karte zeigt Namen wie `no_vehicle_title` statt Text

<a id="card-shows-key-names"></a>

Symptom: Die Karte erscheint, aber jede Beschriftung ist ein technischer Name mit
Unterstrichen (`no_vehicle_title`, `tires` …) statt Wörtern.

Die Karte hat ihre Texte in eigenen Dateien, eine pro Sprache
(`bavariandata-card-strings-en.js`, `bavariandata-card-strings-de.js` …), die sie von
ihrem eigenen Ort nachlädt. Hier ist die englische nicht angekommen. Die Browser-Konsole
sagt das mit der Zeile *BavarianData card: could not load its en strings*. Fehlt nur die
Datei deiner eigenen Sprache, zeigt die Karte Englisch statt Namen.

1. **Lade den Browser hart neu** oder setze den Frontend-Cache der App zurück (siehe
   [den Abschnitt zur App](#custom-element-doesnt-exist-app)).
2. Öffne deine Home-Assistant-Adresse mit angehängtem
   `/bavariandata/bavariandata-card-strings-en.js`. Ein 404 dort ist dasselbe
   **Reverse-Proxy**-Problem wie in Test 2 oben: Er muss alles unter `/bavariandata/`
   weiterleiten.

## Ein Abruf schlägt mit „HTTP 400“ oder einem anderen HTTP-Fehler fehl

<a id="a-fetch-fails-with-http-400-or-another-http-error"></a>

Ein `fetch_*`-Aufruf oder die tägliche Aktualisierung, die BMW ablehnt,
schreibt eine Zeile wie
`HTTP 400 (CU-105: No permission for specified containerId) for GET …` ins
Protokoll. Der `CU-`-Code ist BMWs eigener. Die wichtigsten:

| Code | Bedeutung | Was tun |
| --- | --- | --- |
| CU-104 | Keine Berechtigung für dieses Auto | Das Auto ist deinem Konto nicht zugeordnet oder nicht telematikfähig. Prüfe, ob es in BMWs CarData-Portal steht. |
| CU-105 / CU-121 | Der Telemetrie-Container ist unbekannt oder fehlerhaft | Konfigurieren → Verbindung → **Telemetrie-Container zurücksetzen** ([Einstellungen](DE-Settings-Reference#das-menü-konfigurieren)), dann erneut abrufen. |
| CU-403 | Verboten | BMW lehnt jede Anfrage deines Kontos ab, sogar die Liste seiner Autos, während der Stream weiterläuft. Prüfe die Berechtigungen in den [Diagnosedaten](#download-diagnostics). Fehlt **CarData API**, lösche den Client im Portal, lege einen neuen mit beiden Abos an und gib Home Assistant die neue ID mit **Neu konfigurieren** ([so geht's](DE-Getting-Started-1-BMW-Portal-Setup#finding-your-client-id-again)). BMW sperrt die API außerdem danach, woher die Anfrage kommt: Anfragen aus der Ukraine und Russland lehnt es ab (BMW-Support, November 2026), egal in welchem Land das Konto geführt wird, und nur ein VPN in der EU hilft dagegen. Ist **CarData API** erteilt und trifft nichts davon zu, kann nur BMW sagen, warum: schreib an **bmwcardata-b2c-support@bmwgroup.com**, mit der Logzeile und ihrer Uhrzeit. |
| CU-400 | Fehlerhafte Anfrage | BMW lehnt ein Feld eines Containers ab und damit den ganzen Abruf (im Oktober 2026 eine Woche lang für die Serviceumfänge). Schlägt der tägliche Abruf mit CU-400 fehl, melde es in einem Issue. |
| CU-429 | Zu viele Anfragen | Siehe [Kontingent aufgebraucht](#quota-exhausted) unten. |

Der Stream ist von keinem davon betroffen.

**HTTP 502 (Bad Gateway) oder 503** ohne `CU-`-Code heißt: BMWs vorgelagerter Server hat den Dienst dahinter nicht
erreicht. Das ist ein Ausfall bei BMW, kein Fehler in deiner Einrichtung.
Zeigt das CarData-Portal zur selben Zeit Fehler für dein Auto, ist das die
Bestätigung. Jeder Versuch verbraucht trotzdem Kontingent, also nicht immer
wieder abrufen; die tägliche Aktualisierung versucht es erneut, und der Stream
liefert meist weiter. (Vom 23. bis 26. Okt. 2026 gab es so einen Ausfall in
mehreren Ländern.)

Bleibt der Stream nach so einem Ausfall verbunden, sendet aber nichts, auch
nicht nach einem Ver- oder Entriegeln in der App, sieh dir die Stream-Seite des
Autos im Portal an: Der Ausfall im Oktober 2026 hat bei manchen Autos die
Datenauswahl gelöscht. Speichere sie erneut oder starte **Konfigurieren →
Gestreamte Daten auswählen**, dann liefert der Stream innerhalb einer Minute.

Bei einem anderen Code oder ohne Code [eröffne ein Issue](#wo-es-hilfe-gibt)
mit der Zeile; ersetze vorher die FIN im Pfad durch `…`.

## „BMW CarData API-Kontingent aufgebraucht“

<a id="quota-exhausted"></a>

Hast du alle [50 REST-Anfragen](DE-Feature-API-Quota) des Tages verbraucht, erscheint unter
**Einstellungen → Reparaturen** der Hinweis **„BMW CarData API-Kontingent aufgebraucht“**
mit dem Zeitpunkt, zu dem es zurückgesetzt wird: um 00:00 UTC, wenn bei BMW ein neuer Tag beginnt. **Der Stream
fließt die ganze Zeit weiter** — nur `fetch_*`-Aufrufe pausieren.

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
