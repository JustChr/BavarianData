# Spritmonitor: jeder Ladevorgang auf Spritmonitor.de, ohne Abtippen

> 🇬🇧 [English version](Feature-Spritmonitor)

[Spritmonitor.de](https://www.spritmonitor.de) führt Buch über die
Tankfüllungen und Ladungen eines Fahrzeugs: Du trägst jede Tankfüllung oder
Ladung ein, und es rechnet Verbrauch
und Kosten über die Monate aus und vergleicht dein Auto mit anderen desselben
Modells. Die meisten tippen jeden Ladevorgang von Hand ein. BavarianData kennt
jeden Ladevorgang ohnehin und kann ihn für dich eintragen: Sobald das Kabel ab
ist, landet der Ladevorgang als ein Eintrag bei deinem Fahrzeug auf Spritmonitor.

- **Kostenlos.** Ein kostenloses Spritmonitor-Konto genügt.
- **Kein API-Kontingent.** Es nutzt die Ladevorgänge, die BavarianData aus
  BMWs Live-Stream aufzeichnet, nicht die [50 Anfragen am Tag](DE-Feature-API-Quota).
- **Standardmäßig aus, pro Auto.** Nichts verlässt Home Assistant, bevor du es
  für ein Auto einschaltest, und Ladevorgänge, die davor endeten, werden nie
  gesendet.

## Was ein Eintrag enthält

| Spritmonitor-Feld | Woher |
| --- | --- |
| Datum | Der Tag, an dem der Ladevorgang endete, in der Zeitzone von Home Assistant |
| Kilometerstand | Der Kilometerstand des Autos am Ende des Ladevorgangs (in Meilen, wenn dein Spritmonitor-Fahrzeug in Meilen geführt wird) |
| Energie (kWh) | Der Wert des Wallbox-Zählers, wenn du [einen eingebunden hast](DE-Settings-Reference#charging-costs--history), oder aus BMWs Ladehistorie; sonst, was im Akku ankam. Der Eintrag sagt, welcher es ist (*von der Wallbox* oder *vom Fahrzeug gemessen*), denn der Akku-Wert enthält die Ladeverluste nicht |
| Ladestand nach dem Laden | Der SoC des Autos am Ende. Ein Ladevorgang, der bei 100 % endet, ist ein voller |
| AC oder DC, Leistung, Dauer | Was das Auto gemeldet hat; die Dauer lässt die Zeit weg, in der es mit Kabel gewartet hat |
| Preis | Die [Kosten](DE-Feature-Charging-History-and-Cost) des Ladevorgangs (Heimtarif, von BMW abgerechnete oder selbst eingetragene Kosten) in ihrer Währung. Leer, wenn es keine gibt, damit du den Preis einer öffentlichen Säule selbst nachtragen kannst |

Position, Adresse und Energiemix werden nicht gesendet.

**Ein Einstecken, ein Eintrag.** Ein Auto mit Ladezeitplan lädt, wartet, lädt
weiter und klimatisiert sich vor der Abfahrt; BavarianData führt das alles als
einen Ladevorgang (das *Einstecken*), und genauso der Eintrag. Er wird gesendet,
sobald das Kabel ab ist, oder wenn die nächste Fahrt beginnt, falls das
Abstecken nicht gemeldet wurde. Ein Auto, das den Stecker nie meldet, hält seine
Ladeabschnitte getrennt; dort wird jeder Abschnitt zu einem eigenen Eintrag,
sobald er endet. Ein Vorgang, bei dem sich das Auto nur geheizt oder gekühlt
hat, wird nicht gesendet.

**Ein nur teilweise gesehener Ladevorgang** (das Laden lief schon, als Home
Assistant es bemerkte, oder Home Assistant startete währenddessen neu) enthält
weniger Energie, als hineinging. Er wird als Teilladung **ohne** Ladestand und
mit einer Notiz eingetragen, damit Spritmonitor aus zu wenigen Kilowattstunden
keinen Verbrauch errechnet: Es trägt die Energie stattdessen in die nächste
Ladung weiter.

**Der erste Eintrag deines Spritmonitor-Fahrzeugs** geht als Spritmonitors
*erster* Eintrag hinein, der seinen Ladestand als Ausgangspunkt für die
folgenden behält.

**Trage die Akkukapazität in Spritmonitor ein.** Bei einem Elektroauto nimmt
Spritmonitor einen Ladestand nur an, wenn die Akkukapazität des Fahrzeugs
eingetragen ist (*Mein Account → Fahrzeug bearbeiten → Batteriekapazität*). Ohne sie gehen die
Ladevorgänge trotzdem hinein, aber ohne Ladestand, sodass eine Teilladung keinen
eigenen Verbrauch bekommt. Das Protokoll sagt das einmal.

## Einrichten

1. **Ein Spritmonitor-Konto:** Falls du noch keins hast,
   [registriere dich](https://www.spritmonitor.de/de/registrieren.html) auf
   spritmonitor.de (**Registrieren**). Das ist kostenlos.
2. **Dein Auto bei Spritmonitor:** Drücke unter **Mein Account** auf
   **Fahrzeug hinzufügen** und wähle als **Kraftstoffart** **Elektrizität**. Trage auch
   die **Batteriekapazität** ein: Ohne sie nimmt Spritmonitor keinen Ladestand
   an. Ein Plug-in-Hybrid braucht neben dem Kraftstofftank einen Strom-Tank. Bei
   einem Auto, das schon angelegt ist, prüfst du nur die Kapazität
   (*Fahrzeug bearbeiten*).
3. **Der Token:** Öffne unter **Mein Account** **Passwort ändern**, gehe zu
   **API Zugriffstokens** und drücke **Neuen Token erzeugen**. Kopiere ihn
   sofort: Spritmonitor zeigt ihn nur einmal an.
4. **In Home Assistant:** Gehe zu **Einstellungen → Geräte & Dienste →
   BavarianData → Konfigurieren → Live-Daten teilen → Spritmonitor (Ladelog)**.
   Bei mehreren Autos wählst du zuerst das Auto.
5. Schalte **Ladevorgänge in Spritmonitor eintragen** ein, füge den Token unter
   **API-Token** ein und drücke **OK**. BavarianData fragt Spritmonitor
   nach deinen Fahrzeugen und prüft damit auch den Token; einen abgelehnten Token
   meldet der Bildschirm.
6. Wähle das **Spritmonitor-Fahrzeug**, in das die Ladevorgänge gehen, und
   drücke **OK**.

Der nächste Ladevorgang, der mit abgezogenem Kabel endet, steht wenige Sekunden
später bei deinem Fahrzeug auf Spritmonitor.

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-spritmonitor-target-de.png?v=2026-12-08" alt="Die zweite Seite, Spritmonitor-Fahrzeug: eine Auswahl der Fahrzeuge des Kontos mit Strom-Tank, hier BMW i4 (M BD 4711)" width="460" />
</p>

Jedes Feld ist in der
[Einstellungsreferenz](DE-Settings-Reference#spritmonitor-charging-log) beschrieben.

## Fragen

### Werden meine alten Ladevorgänge gesendet?

Nein. Gesendet werden nur Ladevorgänge, die nach dem Einschalten enden. Aus- und
wieder einschalten oder ein anderes Spritmonitor-Fahrzeug wählen fängt ebenfalls
ab diesem Moment an.

### Was, wenn ich einen Eintrag in Spritmonitor korrigiere?

Er bleibt so, wie du ihn korrigiert hast. Jeder Ladevorgang wird einmal
gesendet; BavarianData ändert oder löscht einen Eintrag danach nie.

### Kann ein Ladevorgang doppelt bei Spritmonitor landen?

Nein. BavarianData merkt sich über Neustarts hinweg, was es gesendet hat, und
jeder Eintrag trägt einen Schlüssel, den Spritmonitor wiedererkennt: Geht eine
Antwort verloren und der Eintrag wird erneut gesendet, aktualisiert
Spritmonitor den vorhandenen Eintrag, statt einen zweiten anzulegen.

### Ein Plug-in-Hybrid

Wähle auf der zweiten Seite den Strom-Tank des Plug-in-Hybrids. Spritmonitor
führt die Tanks mit Namen auf, etwa *BMW X5 xDrive50e, Strom*.

### Zwei Autos

Jedes Auto hat seinen eigenen Schalter, Token und sein Spritmonitor-Fahrzeug;
ein später hinzugefügtes Auto übernimmt sie nicht. Siehe
[mehrere Autos](DE-Feature-Multiple-Cars-and-Accounts).

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/bavariandata-spritmonitor-vehicle-de.png?v=2026-12-08" alt="Die Fahrzeugfrage bei zwei Autos: eine Auswahl Fahrzeug und der Knopf Weiter" width="460" />
</p>

### In Spritmonitor kommt nichts an

- Im Protokoll steht *Spritmonitor refused the token*: Erzeuge einen neuen
  Token wie in Schritt 3 und füge ihn erneut ein. Bis dahin wird dieses Auto nur
  alle sechs Stunden versucht; Speichern seiner Einstellungen versucht es sofort.
- Im Protokoll steht *Spritmonitor no longer accepts this version of
  BavarianData*: Dein Token ist in Ordnung, aber Spritmonitor lehnt die Kennung
  ab, mit der sich diese Version von BavarianData meldet. Aktualisiere
  BavarianData; die Ladevorgänge warten bis dahin.
- Im Protokoll steht *Spritmonitor takes no entries for … Spritmonitor vehicle*:
  Das Fahrzeug wurde auf spritmonitor.de gelöscht, oder der Token gehört zu
  einem anderen Konto. Wähle das Fahrzeug erneut; die Ladevorgänge warten bis
  dahin.
- Im Protokoll steht *Spritmonitor refused the charge*: Der Grund folgt in
  derselben Zeile. Dieser Ladevorgang wird übersprungen, die folgenden gehen
  weiter.
- Das Kabel steckt noch: Der Ladevorgang wird gesendet, wenn es ab ist.
- Spritmonitor war nicht erreichbar: Der Ladevorgang wird innerhalb einer Stunde
  erneut versucht. Scheitert Spritmonitors Server dreimal an einem
  Ladevorgang, sagt das Protokoll das, und dieser wird übersprungen, damit er
  die folgenden nicht aufhält.
