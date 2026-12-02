# Effizienz & reale Reichweite

> 🇬🇧 [English version](Feature-Efficiency-and-Range)

Wie viel das Auto wirklich verbraucht und wie weit das tatsächlich reicht —
gemessen aus deinem eigenen [Ladeverlauf](DE-Feature-Charging-History-and-Cost)
statt aus der Prognose des Autos übernommen. Ohne REST-Kontingent: Jeder Wert
stammt aus Datensätzen, die der Stream ohnehin erzeugt hat.

## Wie gemessen wird

Jeder Ladevorgang speichert den **Kilometerstand** und den **Ladezustand** in dem
Moment, in dem er endete. Zwei Ladevorgänge schließen daher ein Fenster ein, in
dem sowohl die gefahrene Strecke als auch die hineingeflossene Energie bekannt
sind:

```
verbraucht = zwischen den beiden Messungen geladene Energie
             − die Ladung, die am Ende noch im Akku steckt
Strecke    = Kilometerstand am Ende − Kilometerstand am Anfang
```

Dabei wird bewusst **nichts aus deinen Fahrten** gelesen. Die Fahrterkennung kann
eine Fahrt verpassen — ein ausgefallener Stream, ein Update, eine Garage ohne
Empfang —, und einen ganzen Monat Laden durch einen halben Monat Fahren zu teilen,
ergibt einen maßlos überhöhten Wert. An einem echten Auto ergab ein solcher Monat
86,8 kWh/100 km aus der Fahrtenstrecke und 20,4 aus dem Kilometerstand.

### Das verwendete Fenster

Ein Fenster braucht zwei Ladungen und mindestens ~50 km dazwischen. Feste „letzte
30 Tage“ blieben daher bei allen leer, die selten laden, und „seit jeher“ zitierte
im Juni noch den letzten Winter. Deshalb gilt: **Das kürzeste Fenster, das eine
Antwort liefert, gewinnt** — 30 Tage, dann 90, dann ein Jahr, dann der ganze
Verlauf. Karte und Sensor sagen immer, aus welchem Fenster der Wert stammt —
*letzte 30 Tage* bedeutet etwas anderes als *gesamte Historie*.

### Welche Seite des Ladegeräts

- **Batterieseitig** (`ab Batterie`) — was das Auto dem Akku entnommen hat. Das ist
  der Wert, der mit der Anzeige des Autos vergleichbar ist, und der einzige, aus dem
  eine Reichweite berechnet werden darf.
- **Netzseitig** (`ab Steckdose`) — was aus der Wand kam, einschließlich der
  Ladeverluste. Nur verfügbar, wenn jede Ladung im Fenster tatsächlich am Netz
  *gemessen* wurde (BMWs eigene Ladehistorie oder eine verknüpfte
  Wallbox-Energie-Entität).

Ein Wert ist nie eine Mischung aus beiden. Lässt sich eine Ladung im Fenster nur
auf einer Seite lesen, meldet die andere Seite einfach nichts, statt über eine
Lücke hinweg zu summieren.

**Vorklimatisierung am Kabel** zählt nur auf einer Seite. Der netzseitige Wert
behält sie, denn bezahlt hast du sie fürs Fahren. Der batterieseitige Wert und
damit die reale Reichweite lassen sie weg: Diese Energie hat das Auto am Kabel
aus dem Netz geheizt oder gekühlt, sie kam nie aus dem Akku. Ohne das würde eine
tägliche Vorklimatisierung von etwa 1,5 kWh bei 35 km Arbeitsweg rund
4 kWh/100 km dazurechnen und die reale Reichweite um 15–20 % zu niedrig zeigen.

## Reale Reichweite

<a id="real-range"></a>

```
Reichweite mit vollem Akku = nutzbare Kapazität ÷ Verbrauch × 100
Reichweite von hier        = das, skaliert mit dem aktuellen Ladezustand
```

Als Kapazität dient BMWs eigene Angabe zur nutzbaren Energie (`maxEnergy`), ersetzt
durch den vom [Batteriezustand](DE-Feature-Battery-Health) gelernten Wert, sobald
dieser sicher ist — der Sensor sagt, welchen er verwendet hat.

Beide Hälften müssen vorhanden sein. Hat das Auto nie eine Kapazität gemeldet oder
reicht der Verlauf noch nicht für einen Verbrauch, bleibt der Sensor **unbekannt**,
statt eine Reichweite auf einer Annahme zu zeigen.

### Verglichen mit der Prognose des Autos

Die Karte zeigt die Abweichung zu BMWs Restreichweiten-Prognose
(`kombiRemainingElectricRange` — die Zahl im Kombiinstrument). Positiv heißt: Dein
gemessener Verbrauch reicht *weiter*, als das Auto verspricht.

Ein Auto, das diesen Deskriptor nicht streamt, bekommt keinen Vergleich — die reale
Reichweite erscheint trotzdem. *Zuletzt gesendete Restreichweite* springt nicht
ein: Beim Plug-in-Hybrid enthält sie den Tankinhalt. Die übrigen
Reichweiten-Sensoren erklärt
[Welche Reichweiten-Entität verwenden](DE-Feature-Entities-and-Devices#which-range-entity-to-use).

BMWs Wert wird nur über **20 % Ladung** auf einen vollen Akku hochgerechnet:
Darunter vervielfacht die Division einer kleinen Restreichweite durch einen kleinen
Prozentwert auch ihren eigenen Fehler.

## Der Sensor Reale Reichweite

<a id="the-real-range-sensor"></a>

Pro E-Auto ein Sensor **Reale Reichweite**:

- **Zustand** — wie weit es mit der aktuellen Ladung kommt, in km.
- **Attribute** — Reichweite mit vollem Akku, der gemessene Verbrauch mit Seite und
  Fenster, der netzseitige Wert und der gemessene Ladeverlust, die Kapazität und
  woher sie stammt, BMWs eigene Prognose und die prozentuale Abweichung.

Er wird für ein E-Auto angelegt, das einen Kilometerstand streamt — nicht für einen
[Plug-in-Hybrid](#plug-in-hybride). Bis der Verlauf einen Wert trägt, zeigt er
`unknown`, und das Attribut `status` sagt, welche Hälfte fehlt:

- `not_enough_history` — noch kein [Fenster](#das-verwendete-fenster) hat zwei
  Ladungen mit ~50 km dazwischen. Normal bei einer neuen Installation; er füllt
  sich von selbst nach ein paar weiteren Ladungen mit Fahrten dazwischen.
- `no_capacity` — das Auto hat seine nutzbare Kapazität (`maxEnergy`) nicht
  gesendet. Prüfe, ob die Datengruppe Elektrofahrzeug ausgewählt ist.
- `ok` und trotzdem `unknown` — es fehlt ein aktueller Ladezustand zum Skalieren;
  `range_full_km` hat den Wert bereits. Siehe
  [welche Ladezustands-Entität verwenden](DE-Feature-Entities-and-Devices#which-state-of-charge-entity-to-use).

`unknown` ist hier nie ein Fehler im Stream: BMWs Reichweiten-Sensoren
aktualisieren sich so oder so.

> **Zum hier gezeigten Ladeverlust.** Er ist *gemessen* — netzseitiger gegen
> batterieseitigen Verbrauch über dasselbe Fenster — und etwas anderes als die
> Einstellung **Ladeverluste (%)** unter *Ladekosten & Verlauf*, die eine von dir
> angegebene Annahme ist, damit Kosten hochgerechnet werden können, wenn nichts das
> Netz gemessen hat. Hast du beides, ist der gemessene Wert eine gute Probe für die
> Zahl, die du eingetragen hast.

## Plug-in-Hybride

<a id="plug-in-hybrids"></a>

Ein Plug-in-Hybrid bekommt **keinen Verbrauchswert und keine reale Reichweite** — und
auch keine [Ladekosten pro 100 km](DE-Feature-Charging-History-and-Cost#kosten-einrichten).
Der Kilometerstand zählt jeden Kilometer, auch die, die der Motor gefahren ist, und
nichts in den Fahrzeugdaten sagt, wie viele das waren. Die geladene Energie durch alle
geteilt ergibt einen um genau den Kraftstoffanteil zu niedrigen Wert: Ein Auto, das
zur Hälfte mit Kraftstoff fährt, zeigte die Hälfte seines echten Verbrauchs und eine
doppelt so große reale Reichweite, wie die Batterie schafft — etwa 186 km aus einem
19,7-kWh-Akku, der tatsächlich rund 90 schafft. Deshalb werden die Werte
zurückgehalten, statt falsch angezeigt zu werden, und `get_efficiency` liefert
`status: plug_in_hybrid`.

Stattdessen bekommt ein Hybrid **BMWs eigene Werte**, wo das Auto sie sendet. Autos mit
EU-Typgenehmigung ab etwa 2021 führen Zähler über die Lebensdauer (OBFCM) für den
verbrannten Kraftstoff, die geladene Netzenergie und die Strecke dahinter, getrennt
danach, ob der Motor lief. BMW liefert sie mit der täglichen Abfrage, sie kosten also
kein Kontingent. Daraus zeigt die Effizienzansicht den **elektrischen Verbrauch**
(Netz-kWh pro 100 km mit Motor aus), den **elektrisch gefahrenen Anteil**, den
**Kraftstoff pro 100 km** und die Netzenergie über alle Fahrten. Es sind Werte über die
Lebensdauer, seit das Auto gebaut wurde, und sie erscheinen ab 500 km. Ein Auto ohne
diese Zähler behält die Erklärung.

Was bei einem Hybrid weiter funktioniert: der [Batteriezustand](DE-Feature-Battery-Health),
der [Ladeverlauf](DE-Feature-Charging-History-and-Cost) mit Energie und Kosten und die
Energie jeder Fahrt. Als Hybrid gilt ein Auto, sobald es sowohl Daten der
Hochvoltbatterie als auch Kraftstoffdaten gestreamt hat. Hat ein Hybrid aus einer
früheren Version einen Sensor Reale Reichweite oder Ladekosten pro 100 km, wird er
beim nächsten Neustart entfernt.

## Verbrauch nach Außentemperatur

<a id="consumption-by-outside-temperature"></a>

Mit eingeschaltetem [Wetter entlang der Strecke](DE-Feature-Trips#weather-along-the-route-opt-in)
landet jede Fahrt mit Verbrauchswert und Wetter in einem 5-°C-Band ihrer
Außentemperatur: unter 0, 0–5, 5–10 … ab 25. Der Wert eines Bands ist seine Energie
geteilt durch seine Strecke, eine lange Autobahnfahrt zählt also mit dem, was sie
gefahren ist, und ein Band zeigt einen Wert erst, wenn 30 km dahinterstehen.

Der **Kälteaufschlag** vergleicht die Fahrten unter 5 °C mit denen bei 15–25 °C,
sobald beide Seiten 100 km haben: „Unter 5 °C verbraucht es 38 % mehr als bei
15–25 °C.“ Bis dahin sagt die Karte, worauf sie noch wartet.

**Heute** ist im Diagramm markiert: Einmal am Tag fragt die Integration die
Temperatur dort ab, wo das Auto steht, und die Karte hebt dieses Band hervor und
sagt *Heute etwa 6 °C, wo das Auto steht*. So liest du ab, was von den Fahrten
heute zu erwarten ist. Es ist die Mitte zwischen Tiefst- und Höchstwert des Tages.

Diese Werte gelten **je Fahrt**: der Akkurückgang während der Fahrt, also ohne
Ladeverluste, und sie passen nicht eins zu eins zum Wert aus dem Ladeverlauf oben.
Ein Plug-in-Hybrid bekommt keine, aus demselben Grund wie oben.

## Ansehen

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/wattfried-efficiency.png?v=2026-11-06" alt="Karte Effizienz und Reichweite: reale Reichweite beim aktuellen Ladezustand, wie weit das unter der Prognose des Autos liegt, der gemessene Verbrauch mit Seite des Ladegeräts und Fenster, die nutzbare Kapazität und ihre Herkunft sowie ein Balkendiagramm des Verbrauchs nach Monat, und ein zweites Balkendiagramm des Verbrauchs nach Außentemperatur mit dem Kälteaufschlag darunter" width="420" />
</p>

Nutze die [Kartenansicht `view: efficiency`](DE-The-Dashboard-Card#efficiency--range-view-efficiency):
die reale Reichweite von hier, der gemessene Verbrauch, der Ladeverlust, die
Kapazität, deine Kosten pro 100 km mit dem Solaranteil des Monats und ein
Balkendiagramm des Verbrauchs nach Monat — dort zeigt sich die Jahreszeit, denn
der Winterverbrauch eines E-Autos liegt regelmäßig ein Drittel über dem Sommer. Mit
Wetter entlang der Strecke zeigt ein zweites Diagramm den
[Verbrauch nach Außentemperatur](#consumption-by-outside-temperature).

Oder rufe [`bavariandata.get_efficiency`](DE-Services-Reference#get_efficiency)
auf, um das ganze Profil einschließlich des Monatsverlaufs zu bekommen.

## Warum die Werte vom Auto abweichen können

- **Die Anzeige des Autos mittelt anders.** BMWs eigene Verbrauchsanzeige setzt
  sich nach eigenen Regeln zurück und gewichtet anders; diese hier ist eine
  schlichte Summe Energie über Strecke über ganze Ladezyklen.
- **Netzseitig liegt höher als batterieseitig**, um die Ladeverluste — eine
  langsame AC-Ladung in der Kälte kann 10–15 % verlieren.
- **Kurze, kalte Fahrten kosten mehr als der Durchschnitt.** Der Wert beschreibt
  das ganze Fenster, ein Januar voller 5-km-Strecken liegt daher weit über einem
  Sommerdurchschnitt. Dann stimmt die Zahl, sie ist nicht falsch.
