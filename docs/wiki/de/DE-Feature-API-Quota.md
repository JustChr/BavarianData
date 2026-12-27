# API-Kontingent

> 🇬🇧 [English version](Feature-API-Quota)

BMW begrenzt die CarData-REST-API auf **50 Anfragen pro Tag je Konto**. BMWs Tag
läuft von Mitternacht bis Mitternacht UTC: Der Zähler wird um **00:00 UTC**
zurückgesetzt, nicht 24 Stunden nach jeder Anfrage. Die Integration zählt und
erzwingt das selbst.

## Was Kontingent verbraucht

- Jeder manuelle Aufruf eines **`fetch_*`**-Dienstes
  ([Dienste](DE-Services-Reference)).
- Die **tägliche Aktualisierung**: **2 Anfragen alle 24 h je Fahrzeug** für
  alles, was BMW nicht streamen kann (siehe unten).
- Einmalige Abrufe bei der Einrichtung (Fahrzeug-Basisdaten, das Fahrzeugbild),
  die nicht wiederholt werden, weil sich diese Daten nicht ändern. **Absenden**
  bei der [Bildquelle](DE-Settings-Reference#dein-auto) mit BMW CarData holt das
  Bild jedes Autos neu: eine Anfrage je Auto.
- **Erneutes Autorisieren** und der Abschluss von
  [Gestreamte Daten auswählen](DE-Settings-Reference#das-menü-konfigurieren): je
  eine Anfrage, um ein neu hinzugekommenes Auto des Kontos zu finden. Ein
  gefundenes Auto kostet einmalig eine weitere.
- Das Einrichten des Telematik-Containers und sein Ersetzen (**Telemetrie-Container
  zurücksetzen** oder nach einem Update, das seinen Inhalt ändert): je eine
  Anfrage zum Auflisten, Anlegen und Löschen, ein Zurücksetzen kostet also etwa
  drei. BMW zählt auch diese.

## Die tägliche Aktualisierung

<a id="the-daily-refresh"></a>

49 seiner rund 295 Telematikfelder kann BMW nicht streamen — Servicebedarfe,
Condition Based Service, Check-Control-Meldungen, Reifenverschleiß,
Verbrauchszähler über die Lebensdauer, Verriegelungsstatus der Türen. Nur über
die REST-API kommen sie nach Home Assistant, daher holt die Integration sie
einmal am Tag:

| Anfrage | Umfasst |
| --- | --- |
| Der Telematik-**Container** | Alle 41 nicht streambaren Felder, die der Container-Endpunkt liefern kann, dazu jedes Feld deiner gewählten Datengruppen, das der Stream tragen könnte, damit auch ein Feld ankommt, das dein Auto nie streamt (etwa der Ladestand eines X3 30e). Eine Antwort, die älter ist als das, was der Stream schon gemeldet hat, wird ignoriert — **eine Anfrage für alles** |
| **Reifendiagnose** | Profiltiefe und Restlaufleistung pro Rad — ein eigener Endpunkt, also eine eigene Anfrage |

Beide Endpunkte gelten je Fahrzeug, die Aktualisierung kostet also **2 Anfragen
pro Auto**: 2 pro Tag bei einem Auto, 4 bei zweien, 6 bei dreien — von 50.
Täglich ist Absicht:
Diese Werte ändern sich über Tage, nicht über Minuten.

Die Aktualisierung läuft 24 Stunden nach der letzten. Ein Abruf von Hand mit
einem `fetch_*`-Dienst verschiebt sie nicht. War BMW gar nicht erreichbar (etwa
ohne Netz), versucht sie es eine Stunde später erneut, höchstens zweimal, und
wartet dann auf den nächsten Tag.

## Was kein Kontingent verbraucht

- Der **MQTT-Stream** — der Hauptweg der Daten. Alle gestreamten Sensoren, der
  Lade-, Fahrten- und Batterieverlauf, die Statistiken und der Export sind
  **kostenlos**.
- Die Dienste **`get_*`** sowie `export_history` / `import_statistics` /
  `set_trip_class` / `merge_trips` / `separate_trip` / `delete_trips` /
  `set_charge_cost` / `set_refuel_cost` — sie lesen oder
  schreiben den lokalen Speicher der Integration.

Bevorzuge den Stream. Frage nur ab, was der Stream wirklich nicht
transportieren kann, und speichere, was geholt wurde — das Fahrzeugbild und die
Reifendiagnose überstehen aus genau diesem Grund Neustarts, damit ein Neustart
nie eine Anfrage kostet, um etwas zurückzuholen, das schon da war.

## Im Blick behalten

Ein Diagnosesensor **Verbleibendes API-Kontingent** zeigt, wie viele der 50
Anfragen noch übrig sind, mit den Attributen `used`, `limit` und `next_reset`.

Ist das Kontingent einmal aufgebraucht, erscheint unter **Einstellungen →
Reparaturen** ein Hinweis, wann es zurückgesetzt wird. **Die gestreamten Daten
fließen die ganze Zeit weiter** — nur REST-Abrufe pausieren, bis der Zähler um
00:00 UTC zurückgesetzt wird.
