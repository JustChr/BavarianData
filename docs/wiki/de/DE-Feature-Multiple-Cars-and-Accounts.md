# Mehrere Fahrzeuge & Konten

> 🇬🇧 [English version](Feature-Multiple-Cars-and-Accounts)

BavarianData entstand rund um ein Fahrzeug in einem BMW-Konto, und seitdem ging
es darum, die anderen Konstellationen genauso gut zu bedienen. Diese Seite zeigt
das Gesamtbild: was ein Konfigurationseintrag abdeckt, was sich mit einem
zweiten Fahrzeug oder einem zweiten Konto ändert, und an welchen wenigen Stellen
du weiterhin sagen musst, welches Auto gemeint ist.

## Ein Eintrag pro Konto, nicht pro Fahrzeug

<a id="one-entry-per-account-not-per-car"></a>

Ein Konfigurationseintrag ist **ein BMW-Konto**: eine Client-ID, eine
OAuth-Anmeldung, ein MQTT-Stream, ein Tageskontingent von 50 Anfragen — und
**alle Fahrzeuge dieses Kontos**. Jede FIN wird zu einem eigenen
[Gerät](DE-Feature-Entities-and-Devices) mit eigenen Entitäten, eigener
Historie, eigenem Ladekonto und eigener Reifenakte.

Also:

- **Zwei Fahrzeuge in einem Konto** → die Integration **einmal** hinzufügen.
  Beide Autos erscheinen.
- **Zwei Konten** (deins und das des Partners, oder ein BMW- und ein
  MINI-Konto) → die Integration **zweimal** hinzufügen, je Client-ID einmal.
- **Ein Konto zweimal** wird abgelehnt. Die Einrichtung bricht mit *„Dieses BMW-Konto ist bereits eingerichtet"* ab, wenn ein
  anderer Eintrag dasselbe Konto nutzt — auch dann, wenn du dafür im Portal eine
  zweite Client-ID erzeugt hast. Das ist keine selbst erfundene Einschränkung:
  BMW erlaubt **eine Stream-Verbindung pro Konto**, zwei Einträge würden sich
  also abwechselnd aussperren, und das Kontingent von 50 Anfragen zählt pro
  Konto, nicht pro Client-ID.

Ein Fahrzeug kann nur in einem Konto sein, daher wird keine FIN je von zwei
Einträgen bedient.

## Ein Fahrzeug später hinzufügen

<a id="adding-a-car-later"></a>

Kaufst du einen zweiten BMW oder meldest ein vorhandenes Auto erst nach der
Einrichtung bei CarData an, taucht es einfach auf: Es läuft über denselben
Stream, seine Entitäten erscheinen also von selbst, sobald das Auto etwas sendet.

Zwei Dinge geschehen dabei von selbst:

- **Name und Modell.** Alles, was aus einer FIN einen „i5 eDrive40" macht, stammt
  aus einem einmaligen REST-Aufruf. Er erfolgt, sobald das Fahrzeug zum ersten
  Mal im Stream auftaucht (eine Anfrage aus dem Tageskontingent, einmalig).
- **Die Schonfrist der Abdeckungsprüfung.** Der
  [Stream-Selbsttest](DE-Getting-Started-4-Choose-Data#did-it-work) gibt einem
  neuen Auto eine Woche, bevor er einen Cluster als stumm meldet. Diese Uhr
  läuft pro Fahrzeug — ein nach zwei Jahren hinzugefügtes Auto gilt also nicht
  ab dem ersten Tag als unvollständig.

Die Felder des neuen Fahrzeugs musst du weiterhin **im BMW-Portal** ankreuzen:
Die Datenauswahl gilt je Fahrzeug und hat keine API. Rufe dafür erneut
**Konfigurieren → Gestreamte Daten auswählen** auf und wähle auf der
Portalseite, die der Aktivator öffnet, das neue Auto
([Schritt 4](DE-Getting-Started-4-Choose-Data)). Danach sucht die Integration
das Auto selbst und legt es samt Entitäten an — du musst weder auf eine Fahrt
warten noch **Konfigurieren → Jetzt von BMW abrufen → Fahrzeuge suchen** drücken. (Eine erneute Autorisierung des Kontos
tut dasselbe.)

<a id="adding-a-car-corner-cases"></a>

### Sonderfälle

- **Ein geparktes Auto kann tagelang unsichtbar bleiben.** Der Stream von BMW
  enthält nur, was das Auto *jetzt* sendet, und hebt nichts für später auf. Ein
  schlafendes Auto sagt also nichts, bis etwas es weckt — eine Tür, das Laden,
  eine Fahrt. Deshalb fragt die Integration BMW nach der Fahrzeugliste des Kontos,
  statt zu warten: beim Abschluss von **Gestreamte Daten auswählen**, bei einer
  erneuten Autorisierung und auf Abruf mit **Fahrzeuge suchen**.
- **Ein gefundenes Auto startet mit REST-Werten, nicht mit Live-Werten.** Die
  Suche legt das Auto als Gerät an und füllt seine Entitäten aus einem
  Telematik-Abruf (Name und Modell aus einer zweiten Anfrage). Live-Werte —
  Position, Türen, Ladeleistung — kommen erst, wenn das Auto streamt, und nur
  wenn seine Felder im Portal angekreuzt sind.
- **Nur primäre Fahrzeuge werden hinzugefügt.** Ein Auto, das BMW für das Konto mit dem
  Status SECONDARY führt, wird nicht übernommen.
- **Es kostet Kontingent, einmal pro Auto.** Zwei Anfragen aus den 50 pro Tag,
  nur wenn ein neues Auto gefunden wird; ohne neues Auto wird nichts verbraucht.
  Ist das Kontingent aufgebraucht, wird das Auto übersprungen; **Fahrzeuge
  suchen** versucht es später erneut.
- **Ein fehlgeschlagener Versuch wird nicht von selbst wiederholt.** Hat BMW für
  ein Auto noch keine Daten, versucht die Integration es bis zum nächsten Neustart
  von Home Assistant nicht erneut, damit ein Auto, für das BMW nicht antworten
  kann, das Kontingent nicht leert. Mit **Fahrzeuge suchen** stößt du es neu an.
- **Ein Auto, das bereits streamt, wird nicht noch einmal abgerufen.** Hat es
  zuerst gesendet, wird es durch diese Nachricht angelegt und der zusätzliche
  Abruf entfällt.
- **Dasselbe Konto erneut hinzuzufügen behält alles.** **Gerät hinzufügen** mit
  einer bereits eingerichteten Client-ID autorisiert den vorhandenen Eintrag an
  Ort und Stelle neu, samt Verlauf.

## Kontingent mit mehreren Fahrzeugen

<a id="quota-with-several-cars"></a>

Die 50 Anfragen pro Tag gehören dem **Konto**, und die tägliche Aktualisierung
kostet **2 Anfragen je Fahrzeug** (Telematik-Container und Reifendiagnose).
Drei Autos in einem Konto sind 6 von 50 pro Tag — reichlich Luft. Zwei getrennte
Konten haben je 50, weil BMW pro Konto zählt. Siehe
[API-Kontingent](DE-Feature-API-Quota).

## Die Fahrzeuge auseinanderhalten

<a id="telling-the-cars-apart"></a>

| Wo | Was zu tun ist |
| --- | --- |
| **Die Karte** | Eine Karte je Fahrzeug: `device:` setzen (die Auswahl bietet jedes Auto mit Namen an) oder `vin:`. Ohne Angabe wird das erste gefundene Fahrzeug genommen. |
| **Dienste** | Das Auto unter **Fahrzeug** wählen (`device_id:`) oder `vin:` angeben; beides bestimmt auch das Konto. Ein Dienst für ein einzelnes Auto lehnt einen Aufruf ohne Auto ab und nennt die Autos; `fetch_telematic_data`, `get_charging_sessions`, `get_trips`, `get_coverage_report` und `import_statistics` lesen ohne Angabe **alle** Autos. Siehe [Dienste](DE-Services-Reference). |
| **Automatisierungen** | [Geräte-Auslöser](DE-Feature-Automations#geräte-auslöser) gehören zu einem Auto: Auto wählen, und nur seine Ereignisse lösen die Automation aus. Die `bavariandata_*`-Ereignisse enthalten `vin`, `entry_id` und `vehicle` (den Namen des Autos); filtere auf `trigger.event.data.vin`. Der [Blueprint](DE-Feature-Automations) für fertiges Laden hat einen Filter **Cars** und nennt das Auto; die übrigen nehmen die Entitäten eines Autos, also jedem Auto eine eigene Automation geben. |
| **Die MQTT-Brücke** | Topics laufen je FIN (`<prefix>/<vin>/soc`, `<prefix>/<vin>/stream`), mehrere Autos teilen sich also kollisionsfrei ein Präfix. Ob ein Auto für evcc veröffentlicht wird und ob es seinen ganzen Stream teilt, stellst du je Auto ein, und ein später hinzugekommenes Auto startet ausgeschaltet: Seine FIN landet auf keinem Broker, bis du es einschaltest. Den evcc-Block je Fahrzeug erzeugt `bavariandata.get_evcc_config` mit dessen `vin`. |
| **ABRP** | Je Fahrzeug: Jedes Auto wird mit seinem eigenen Token aus der ABRP-App gesendet, und auch der Positionsschalter gilt je Auto. Ein eigener API-Schlüssel, falls du einen brauchst, gilt gemeinsam. Siehe [Einstellungen](DE-Settings-Reference#abrp-a-better-routeplanner). |
| **Spritmonitor** | Immer je Fahrzeug: Jedes Auto hat seinen eigenen Token und sein eigenes Spritmonitor-Fahrzeug, und ein später hinzugekommenes Auto startet ausgeschaltet, auch auf einem Konto, das bisher ein Auto hatte. Siehe [Spritmonitor](DE-Feature-Spritmonitor#zwei-autos). |
| **Wallbox-Zähler & Ladeverluste** | Je Fahrzeug: **Konfigurieren → Ladekosten & Verlauf** fragt zuerst nach dem Fahrzeug. Gib jedem Auto seinen eigenen Zähler, wenn jedes eine eigene Wallbox hat; dann können beide gleichzeitig laden, und jede Schätzung folgt ihrem Zähler. Eine Wallbox für beide Autos ist kein Problem: Ein zweites Auto übernimmt den Zähler des ersten, und der Zähler zählt für das Auto, das gerade zu Hause lädt. Nur solange **beide** zu Hause daran laden (auch Autos eines anderen Kontos), beansprucht ihn keines: Jeder Ladevorgang wird dann mit seinem eigenen batterieseitigen Wert abgerechnet, und keine Schätzung folgt dem Zähler. Der Preis gilt für alle Autos. |
| **Fahrteinstellungen** | Je Fahrzeug: **Konfigurieren → Fahrten** fragt zuerst nach dem Fahrzeug, und jedes Auto behält seine eigene Arbeitszone, seinen Standard-Typ, seine Toleranz für Zwischenstopps, Fahrterkennung und Routenaufzeichnung. Nur **Adressen auflösen**, **Wetter entlang der Strecke** und die **Fahrt-Diagnoseaufzeichnung** gelten gemeinsam. Siehe [Einstellungen](DE-Settings-Reference#trips). |
| **Debug-Protokollierung** | Der Log-Level ist ein Schalter für die ganze Integration — er kann nicht je Konto gelten. Die ausführliche Protokollierung bleibt aktiv, solange **irgendein** Eintrag sie anhat, und protokolliert währenddessen die Daten aller Konten. |
| **Reparaturen & Hinweise** | Abdeckungs-Reparaturen nennen das Fahrzeug; Kontingent- und Stream-Reparaturen nennen das Konto mit seinem Titel, also den Namen seiner Autos (ein umbenannter Eintrag behält deinen Namen). Auch das Diagnose-Gerät jedes Kontos ist nach ihm benannt. |

**Einstellungen je Fahrzeug.** Fahrten, Ladekosten, die MQTT-Brücke, ABRP und
Spritmonitor fragen zuerst nach dem Fahrzeug; die nächste Seite beginnt mit den eigenen
Einstellungen dieses Autos, die gemeinsamen folgen unter **Alle Fahrzeuge**.
Siehe [Einstellungen](DE-Settings-Reference#trips).

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-vehicle-picker.png?v=2026-10-11b" alt="Die Fahrzeugabfrage bei zwei Autos: eine Fahrzeug-Auswahl und die Schaltfläche Weiter" width="460" />
</p>

### Zwei Autos desselben Modells

<a id="two-cars-of-the-same-model"></a>

Jedes Auto ist ein Gerät mit dem Namen seines Modells, und Home Assistant bildet
daraus die Entitäts-IDs. Zwei Autos desselben Modells bekommen deshalb dieselben
IDs, das zweite mit `_2` am Ende (`sensor.ix3_50_xdrive_…` und
`sensor.ix3_50_xdrive_…_2`). Darunter hängt jede Entität an der FIN ihres
eigenen Autos, es wird also nichts vermischt; die IDs sind nur schwer zu lesen.

Gib jedem Auto einen eigenen Namen und lass Home Assistant die IDs mit umbenennen:

1. **Einstellungen → Geräte & Dienste → Geräte**, eines der Autos öffnen.
2. Das **Stift**-Symbol wählen und einen Namen eingeben, zum Beispiel *iX3 Anna*.
3. Wenn Home Assistant fragt, ob auch die Entitäts-IDs umbenannt werden sollen,
   mit **Ja** bestätigen. Sie heißen dann `sensor.ix3_anna_…`.

Dein Name bleibt: BavarianData überschreibt nie einen Gerätenamen, den du gesetzt
hast. Die [Karte](DE-The-Dashboard-Card) findet die Entitäten eines Autos über
sein Gerät und funktioniert weiter. Automationen, Skripte und Dashboards mit den
alten Entitäts-IDs brauchen die neuen.

Die FIN ist bewusst nicht Teil der Entitäts-IDs: Sie stünde sonst in jedem
Screenshot und jeder geteilten Konfiguration.

## Einen Eintrag entfernen

<a id="removing-an-entry"></a>

Das Entfernen eines Eintrags lässt den anderen unberührt weiterlaufen: Stream,
Dienste und Karte bleiben, wie sie sind. Der entfernte Eintrag nimmt seine
gespeicherte Historie, seinen Abdeckungsstand und seine Reifendaten mit und
räumt zurückgehaltene evcc-Topics für **jedes** Fahrzeug ab, das er je hatte —
auch für eines, das nur gestreamt und nie Basisdaten geliefert hat. Auch die
Bilder seiner Autos werden gelöscht.

## Ein Fahrzeug entfernen

<a id="removing-a-car"></a>

Ein verkauftes Auto, oder eines, das jetzt im BMW-Konto eines anderen ist, lässt
sich einzeln löschen: **Einstellungen → Geräte & Dienste → Geräte**, das Auto
öffnen und im ⋮-Menü **Löschen** wählen. Das entfernt seine Entitäten und alles,
was BavarianData dafür gespeichert hat: Lade- und Fahrtenverlauf, das
Kilometerprotokoll, die Reifendiagnose, seine Langzeitstatistiken, seine Bilder,
seine eigenen Einstellungen (Fahrten, Wallbox-Zähler, Kilometerbudget) und
zurückgehaltene evcc-Topics. Die anderen Autos des Kontos bleiben unberührt; das
Konto wird dabei einmal neu geladen. Das Diagnose-Gerät des Kontos lässt sich so
nicht löschen, es gehört zum Konto.

Stellt **Fahrzeuge suchen** (oder `fetch_vehicle_mappings`) fest, dass BMW ein
Auto nicht mehr für das Konto führt, meldet eine Reparatur das und verweist
hierher. Ein Auto, das noch im Konto ist, kommt mit seiner nächsten
Stream-Nachricht zurück, mit leerem Verlauf.
