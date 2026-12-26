# Fehlerbehebung: Einrichtung, Stream & Kontingent

> 🇬🇧 [English version](Troubleshooting-Setup-and-Stream)

Teil von [Fehlerbehebung & FAQ](DE-Troubleshooting-and-FAQ). Einrichtung, Anmeldung, der Live-Stream, Abrufe und das Tageskontingent.

- [„Autorisierung nicht abgeschlossen“: access_denied bei der Einrichtung](#onboarding-fails-with-access-denied)
- [„Dieses BMW-Konto ist in Home Assistant bereits eingerichtet“](#setup-says-this-bmw-account-is-already-set-up)
- [Ein neues Fahrzeug erscheint als FIN, ohne Modell](#a-new-car-shows-up-as-its-vin-with-no-model)
- [Ein Konfigurieren-Bildschirm zeigt nach einem Update leere Zeilen](#configure-empty-after-update)
- [Es kommen keine Daten an („Keine BMW CarData Stream-Daten empfangen“)](#no-data-arriving)
- [„BMW CarData Stream nicht autorisiert“ (MQTT rc=5, Not authorized)](#stream-authorization-failing)
- [Nur ein Stream pro Konto](#only-one-stream-per-account)
- [Ein Abruf schlägt mit „HTTP 400“ oder einem anderen HTTP-Fehler fehl](#a-fetch-fails-with-http-400-or-another-http-error)
- [„BMW CarData API-Kontingent aufgebraucht“](#quota-exhausted)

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

## Ein Konfigurieren-Bildschirm zeigt nach einem Update leere Zeilen

<a id="configure-empty-after-update"></a>

Symptom: Nach einem Update von BavarianData öffnet sich ein **Konfigurieren**-Bildschirm
mit Zeilen, Feldern oder Knöpfen ohne Text, und als Titel steht nur der Name der
Integration. Das betrifft Bildschirme, die das Update neu gebracht hat (#287).

Der Browser lädt die Texte der Bildschirme einer Integration einmal und behält sie,
bis die Seite neu geladen wird. Ein Tab, der über Update und Neustart offen blieb,
hat noch die alten Texte, und ein neuer Bildschirm hat dann nichts anzuzeigen.
**Lade den Browser hart neu** (Strg+F5, auf dem Mac Cmd+Umschalt+R) oder setze den
Frontend-Cache der App zurück (siehe [den Abschnitt zur App](DE-Troubleshooting-The-Card#custom-element-doesnt-exist-app))
und öffne den Bildschirm dann erneut.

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
4. Immer noch nichts? **Fahre etwa zehn Minuten**, parke, verriegle das Auto und
   warte 15 Minuten. Manche älteren Autos senden erst etwas,
   [wenn eine Fahrt endet](DE-Feature-Trips#older-cars-that-report-only-at-the-end-of-a-trip).
5. Kommt auch nach der Fahrt nichts an, **fordere dein Datenarchiv an**, auf der
   CarData-Seite im BMW-Portal. Es kommt direkt von BMW, ohne BavarianData.
   Fehlen darin Kilometerstand, Tank- oder Ladestand und Position, hat BMW diese
   Daten von deinem Auto nicht. Mit Einstellungen in Home Assistant lässt sich das
   nicht beheben; wende dich an den BMW-Support. Ver- und Entriegeln und die
   Fahrzeugsuche in der MyBMW App können trotzdem funktionieren. Veröffentliche das
   Archiv nicht: Es enthält deine FIN und kann Positionen enthalten.

Streamt **48 Stunden** lang nichts, erscheint unter **Einstellungen → Reparaturen**
der Hinweis **„Keine BMW CarData Stream-Daten empfangen“**, der hierher verweist.
Läuft der Stream, aber von einer ausgewählten Datengruppe kommt seit Tagen gar
nichts, heißt der Hinweis stattdessen **„Ein ausgewählter Daten-Cluster hat nie
gestreamt“**: Diese Datengruppe ist in der Datenauswahl im Portal nicht
gespeichert, oder dein Auto liefert diese Daten nicht. Aktiviere sie erneut unter
**Konfigurieren → Gestreamte Daten auswählen** oder wähle sie ab.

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
| CU-403 | Verboten | BMW lehnt jede Anfrage deines Kontos ab, sogar die Liste seiner Autos, während der Stream weiterläuft. Prüfe die Berechtigungen in den [Diagnosedaten](DE-Troubleshooting-Getting-Help#download-diagnostics). Fehlt **CarData API**, lösche den Client im Portal, lege einen neuen mit beiden Abos an und gib Home Assistant die neue ID mit **Neu konfigurieren** ([so geht's](DE-Getting-Started-1-BMW-Portal-Setup#finding-your-client-id-again)). BMW sperrt die API außerdem danach, woher die Anfrage kommt: Anfragen aus der Ukraine und Russland lehnt es ab (BMW-Support, November 2026), egal in welchem Land das Konto geführt wird, und nur ein VPN in der EU hilft dagegen. Ist **CarData API** erteilt und trifft nichts davon zu, kann nur BMW sagen, warum: schreib an **bmwcardata-b2c-support@bmwgroup.com**, mit der Logzeile und ihrer Uhrzeit. |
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

Bei einem anderen Code oder ohne Code [eröffne ein Issue](DE-Troubleshooting-Getting-Help#where-to-get-help)
mit der Zeile; ersetze vorher die FIN im Pfad durch `…`.

## „BMW CarData API-Kontingent aufgebraucht“

<a id="quota-exhausted"></a>

Hast du alle [50 REST-Anfragen](DE-Feature-API-Quota) des Tages verbraucht, erscheint unter
**Einstellungen → Reparaturen** der Hinweis **„BMW CarData API-Kontingent aufgebraucht“**
mit dem Zeitpunkt, zu dem es zurückgesetzt wird: um 00:00 UTC, wenn bei BMW ein neuer Tag beginnt. **Der Stream
fließt die ganze Zeit weiter** — nur `fetch_*`-Aufrufe pausieren.
