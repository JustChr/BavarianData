# Ladeverlauf & Kosten

> 🇬🇧 [English version](Feature-Charging-History-and-Cost)

Weil BavarianData Daten in Echtzeit streamt, zeichnet es jeden abgeschlossenen
Ladevorgang auf und kann ihm einen Preis geben — alles aus dem Stream, ohne
**REST-Kontingent** zu verbrauchen. Der Ladestand während des Ladens hat eine
eigene Seite: [Ladezustand beim Laden](DE-Feature-State-of-Charge).

## Sensoren für geladene Energie

BMW sendet nie einen kWh-Zähler, daher integriert die Integration die
Live-Ladeleistung über die Zeit zu zwei Sensoren pro Fahrzeug:

- **Geladene Energie (gesamt)** — ein nur steigender kWh-Zähler
  (`device_class: energy` / `state_class: total_increasing`). Er zählt jede
  Ladung, ob zu Hause oder nicht. Für das **Energie-Dashboard** nimm stattdessen
  die Reihe
  [geladene Energie zu Hause](DE-Feature-Energy-and-Statistics#adding-to-the-energy-dashboard).
- **Geladene Energie (Ladevorgang)** — setzt sich zu Beginn jedes Ladevorgangs
  zurück. Solange geladen wird, trägt er außerdem, was dieser Ladevorgang bisher
  getan hat, und die Dashboard-Karte zeigt es: `soc_start` (der Ladestand zu
  Beginn), `cost_so_far` und `currency` (zu deinem Tarif, nur zu Hause),
  `cost_partial` (ein Teil der Energie floss, als der Preis unbekannt war) und
  `solar_percent` (der Anteil vom eigenen Dach, wenn
  [Energiequellen](#where-the-energy-came-from) eingerichtet sind). Was sich nicht
  sagen lässt, bleibt leer, nie 0; unterwegs bleiben Kosten und Sonne leer.
  Zwischen zwei Ladevorgängen gibt es diese Attribute nicht.

Beide funktionieren mit jedem Fahrzeug, das die Ladeleistung streamt.

### Wie genau ist das?

<a id="how-accurate-is-it"></a>

Der Wert ist **batterieseitig** — es ist das, was im Akku ankam, nicht was aus der
Wand floss, er liegt also um die Ladeverluste unter deinem Zähler. (Einen echten
Netzwert gibt es nur als `grid_kwh`, aus BMWs Ladehistorien-Import oder aus einer
Wallbox-Entität, die du verknüpfst.)

BMW tastet die Ladeleistung **nicht** gleichmäßig ab. Sie kommt in Schüben, manchmal
mit mehr als einer Stunde dazwischen, und die Integration muss annehmen, dass die
zuletzt gemeldete Leistung bis zur nächsten galt. Bei dichten Werten ist das auf
ein Prozent genau; verstummt der Stream mitten im Laden, kann ein
unrepräsentativer Wert eine lange Strecke bestimmen.

Deshalb ist die laufende Summe **auf das begrenzt, was der Akku aufgenommen haben
kann** — der Anstieg des Ladezustands mal die Akkukapazität, plus ein kleiner
Spielraum dafür, dass der Ladezustand in ganzen Prozent kommt. Die Grenze gilt für die Summe, nicht für jeden
einzelnen Schritt, daher holt eine zurückgehaltene Ladung, die auf einen
Ladezustandswert wartet, alles wieder auf, sobald er eintrifft. Ein Ladevorgang
ohne eigenen Ladezustandswert bleibt trotzdem auf das begrenzt, was die Batterie
vom Startstand aus füllt (von leer, wenn auch der unbekannt ist). Nur ohne
Kapazität gilt keine Grenze.

Das gilt auch für ein Auto, das während der Ladung schläft und den neuen
Ladezustand erst mit dem Ende der Ladung schickt: Beim Abschluss wird die Ladung
noch einmal gegen diesen Wert verrechnet. Die zurückgehaltene Energie behält die
Aufteilung nach PV, Hausbatterie und Netz und den Preis des Moments, in dem sie
geladen wurde, sodass eine Nachtladung, die erst bei Sonnenaufgang freigegeben
wird, trotzdem als Netzstrom zählt.

**Der Wert ist auch nie niedriger, als der Ladezustand beweist**: der Anstieg
minus ein Prozent für die Rundung, mal die Akkukapazität. Das ist wichtig bei
einem Auto, das während der ganzen Ladung zu wenig Leistung meldet, wie manche
MINI Cooper SE. Der Wert ist dann ein Minimum, keine Messung, und kann deutlich
unter deinem Wallbox-Zähler liegen, vor allem bei kurzem Nachladen. Für
Verbrauch und Kosten gilt der Wert der Wallbox. Dafür braucht es einen
Ladezustandswert, der höchstens eine Stunde vor Ladebeginn gemessen wurde. Seit
0.9.35.

**Mit einer verknüpften Wallbox ist stattdessen ihr Zähler die Grenze** (zu
Hause, wo er die Ladung misst). Der Wert ist dann das, was das Auto gemeldet
hat, aber nie mehr, als der Zähler gezählt hat. Das hebt eine Ladung an, für die
das Auto keinen neuen Ladezustand geschickt hat und die die Ladezustands-Grenze
beim Spielraum festgehalten hätte, und es kürzt Leistung, die das Auto zuletzt
gemeldet hat, die Wallbox aber nicht mehr geliefert hat, etwa bei einem
Stromausfall. Die Ladezustands-Grenze gilt wieder, solange der Zähler noch nichts
gezählt hat und wenn er weniger gezählt hat, als der Anstieg des Ladezustands
beweist: Dann hängt er oder misst etwas anderes. Seit 0.9.22; bereits
gespeicherte Ladungen behalten ihren Wert.

Die Grenze braucht einen Ladezustandswert, **der während des Ladevorgangs
gemessen** wurde. Nicht jedes Auto streamt einen: Stammt der einzige verfügbare
Ladezustand aus dem REST-Snapshot, ändert er sich zwischen den Ladungen nie, und
ein Anstieg von null würde jeden Ladevorgang allein auf den Spielraum begrenzen
statt auf das, was das Auto aufgenommen hat. Ein solcher Ladevorgang bleibt
unbegrenzt und wird ohne Ladezustand gespeichert — siehe
[kein Start-/End-Ladezustand](#no-startend-soc-on-a-session) unten.

## Aufgezeichneter Verlauf

Jeder abgeschlossene Ladevorgang wird aufgezeichnet und im **eigenen Speicher**
der Integration gehalten statt im Recorder (der nach zehn Tagen löscht). Erfasst
werden Start- und End-Ladezustand, Energie, Dauer, Spitzenleistung, die Ladekurve
und die Kosten.

Hört eine Ladung auf und lädt dann weiter, bleibt sie **ein Ladevorgang**,
solange die Pause kurz ist: bis zu **fünf Minuten**, wenn das Kabel steckt
(manche Autos pausieren mitten im Laden von selbst), oder bis zu **zwei
Minuten**, wenn dein Auto nicht meldet, ob es angesteckt ist. Eine Ladung, die
auf eine im Auto eingestellte **Startzeit wartet**, bleibt ein Ladevorgang, egal
wie lange sie wartet: Steckst du um 18:20 an und soll das Laden um 01:00
beginnen, lädt das Auto oft erst eine Minute und meldet sich dann bis 01:00 als
*pausiert*. Solange das Auto *pausiert* meldet und das Kabel steckt (bis zu
einem Tag), sind diese Minute und die Ladung in der Nacht ein Ladevorgang, und
die Wartezeit zählt nicht als Ladezeit: Dauer und Durchschnittsleistung lassen
sie weg. Jede andere längere Pause beendet den Ladevorgang, während sie
passiert, auch wenn das Kabel steckt (Solarladen, das eine lange Wolke abwartet,
zum Beispiel), und beim Abziehen werden die Abschnitte ein Ladevorgang
([einmal einstecken, ein Ladevorgang](#one-plug-in-one-session)). Ziehst du das
Kabel, endet der Ladevorgang sofort. Er endet zu dem Zeitpunkt, an dem das Laden aufgehört hat.
Meldet das Auto den Ladevorgang als beendet, kommen seine Ereignisse zum
Ladeende (`bavariandata_charging_stopped` und die Auslöser, die darauf aufbauen)
10 Sekunden später, wenn der Rest der Meldung des Autos da ist: Manche Autos
schicken ihren letzten Ladestand erst kurz nach der Meldung, dass das Laden
beendet ist. Hört das Laden unter dem Ziel auf, löst nach zwei Minuten zuerst
*Laden pausiert* aus; die Ereignisse zum Ladeende folgen, wenn die Wartezeit
vorbei ist, mit steckendem Kabel bis zu fünf Minuten später
([wann ein Ladevorgang als beendet gilt](DE-Feature-Automations#geräte-auslöser)).

Die Aufbewahrung stellst du mit **Verlauf aufbewahren (Monate)** unter
**Konfigurieren → Ladekosten & Verlauf** ein (0 = alles behalten).

<a id="one-plug-in-one-session"></a>

### Einmal einstecken, ein Ladevorgang

BMW führt einen Eintrag vom Einstecken bis zum Abziehen, und BavarianData tut
das auch, sobald das Kabel draußen ist. Ein Auto mit Zeitplan lädt an einem
Einstecken oft mehrmals: kurz direkt nach dem Einstecken, in der Nacht, und
zur Vorklimatisierung vor der Abfahrt. Live wird jeder dieser Abschnitte
aufgezeichnet und gemeldet, wie er passiert, damit *Laden beendet* kommt, wenn
die Ladung endet, und nicht erst, wenn du am nächsten Morgen absteckst. Ziehst
du das Kabel, werden die Abschnitte seit dem Einstecken ein Ladevorgang: die
Werte des Zählers, die Energie, die Kosten und der Energiemix addiert, die
Lücken als Pausenzeit gezählt.

Der Ladevorgang behält jeden Abschnitt (`runs` in `get_charging_sessions`). So
verteilt das Energie-Dashboard die Energie auf die Stunden, in denen sie
wirklich geflossen ist, und nicht über die Wartezeit in der Nacht, und der
Batteriezustand lässt die Vorklimatisierung weg. Die `session_id`, die das
`bavariandata_charging_stopped` jedes Abschnitts mitbrachte, findet den
Ladevorgang weiterhin, auch für `set_charge_cost`.

Kommt das Abziehen nie bei Home Assistant an, beendet die nächste Fahrt das
Einstecken. Die Abschnitte bleiben getrennt, wenn dein Auto nicht meldet, ob es
angesteckt ist, wenn du für einen davon Kosten eingetragen hast, oder wenn dein
Wallbox-Zähler nur einen Teil davon gemessen hat. BMWs Ladeverlauf führt sie
dann zusammen ([frühere Ladungen importieren](#importing-past-charges-from-bmw)).
Einstecken vor v0.9.35-beta.3 bleibt, wie es aufgezeichnet wurde.

### Vorklimatisierung am Kabel

Manche Autos melden *lädt*, während sie sich am Kabel nur heizen oder kühlen,
für eine im Auto eingestellte Abfahrtszeit: Die Batterie ist schon voll, und der
Strom geht in den Innenraum und die Temperatur der Batterie. So ein Lauf wird
trotzdem als Ladevorgang aufgezeichnet, mit Energie und Kosten, und zählt in den
Monatssummen, denn bezahlt hat ihn das Haus; die Zahlen des Monats sagen, wie
viel der geladenen Energie Vorklimatisierung war. Aus dem batterieseitigen
Verbrauch und der realen Reichweite bleibt er aber draußen: Diese Energie kam nie
aus dem Akku ([Effizienz](DE-Feature-Efficiency-and-Range#welche-seite-des-ladegeräts)). In der Karte ist er als
**Vorklimatisierung** markiert, und sein Eintrag sagt `preconditioning_only: true`.
Ein Ladevorgang bekommt die Markierung, wenn das Auto die Vorklimatisierung als
aktiv gemeldet hat, während er lief, und der Ladestand nicht gestiegen ist. Eine
Ladung, bei der das Auto zugleich heizt und die Batterie zulegt, bleibt eine
normale Ladung. Beim Abziehen wird eine Vorklimatisierung nach einer Ladung Teil
des Ladevorgangs dieses Einsteckens
([einmal einstecken, ein Ladevorgang](#one-plug-in-one-session)), der dann eine
normale Ladung ist, mit der Vorklimatisierung als einem seiner Abschnitte.

Manche Autos melden bei einer Vorklimatisierung gar nicht *lädt*, zum Beispiel
wenn sie in der App gestartet wurde. Mit einem
[Wallbox-Zähler](DE-Feature-evcc-and-Wallbox-Bridge#inbound-your-wallboxs-meter-for-the-charging-history) sieht BavarianData sie trotzdem: Solange das
Kabel zu Hause steckt und keine Ladung läuft, beobachtet es den Zähler, und
Energie, die der Zähler zählt, ohne dass das Auto etwas meldet, wird als eigener
Abschnitt aufgezeichnet, als **Vorklimatisierung** markiert, wenn der Ladestand
nicht gestiegen ist. Er hat eigene Zeiten, Kosten und Energieherkunft, und es
gehen keine Lade-Ereignisse dafür raus, denn das Auto hat nie geladen. Beim
Abziehen wird er wie jeder andere Abschnitt Teil des Ladevorgangs dieses
Einsteckens. Stecken zwei Autos am selben Zähler, lässt sich ein Anstieg keinem
zuordnen, und es wird nichts aufgezeichnet.

### Neustart während das Auto lädt

<a id="restarting-while-the-car-is-charging"></a>

Eine laufende Ladung wird schon während des Ladens in den Speicher geschrieben,
daher geht sie nicht mehr verloren, wenn du Home Assistant mittendrin neu
startest, aktualisierst oder die Integration neu lädst. Wenn Home Assistant
zurückkommt:

- **lädt noch** — derselbe Ladevorgang läuft einfach weiter, und die Energie, die
  der Akku gewonnen hat, während niemand zusah, wird gutgeschrieben: aus deinem
  [Wallbox-Zähler](DE-Feature-evcc-and-Wallbox-Bridge#inbound-your-wallboxs-meter-for-the-charging-history),
  wenn einer eingestellt ist, sonst aus dem Ladezustand, sofern das Auto schon
  einen neuen gemeldet hat;
- **Laden schon vorbei** — der Ladevorgang endet beim letzten tatsächlich gesehenen
  Wert, nicht in dem Moment, in dem die Integration es bemerkte. Was danach noch
  floss, ist nicht im Wert enthalten, der Datensatz ist also eine *Untergrenze*.

Meldet das Auto kurz nach dem Neustart einen Stopp, wartet der Ladevorgang zwei
Minuten, bevor er endet, so wie bei einem Stopp im laufenden Betrieb. Lädt es
in dieser Zeit wieder, etwa weil die Wallbox beim Start von Home Assistant ein
paar Sekunden pausiert, bleibt es derselbe Ladevorgang. Meldet das Auto das
Laden als beendet, endet er sofort.

In beiden Fällen wird der Ladevorgang als **`interrupted`** markiert, sichtbar in
`get_charging_sessions` und im Export. Der Batteriezustand überspringt einen
solchen Ladevorgang, außer ein Wallbox-Zähler hat die Lücke mitgezählt (siehe
[Batteriezustand](DE-Feature-Battery-Health#was-als-probe-zählt)); Energie und
Kosten zählen überall sonst weiter.

Auch wenn du eine Entität der Integration aktivierst oder deaktivierst, wird sie
etwa 30 Sekunden später neu geladen. Mach das also am besten, wenn das Auto
gerade nicht lädt.

Welcher der beiden Fälle vorliegt, weiß man erst, wenn das Auto es meldet — und
ein Auto, das mit gleichbleibender Leistung lädt, kann stundenlang schweigen.
Hat sich das Auto zwei Minuten nach dem Neustart noch nicht gemeldet, **fragt die
Integration deshalb bei BMW nach** — BMWs Server kennen den letzten Status, den
das Auto geschickt hat, auch ein Ladeende, während Home Assistant aus war. Das
ist die [automatische Aktualisierung](DE-Settings-Reference#automatic-data-refresh)
nach jedem Start, und ein laufender Ladevorgang wird auch dann geprüft, wenn der
Rest als aktuell übersprungen wird. Ist sie abgeschaltet, wartet der Ladevorgang
auf das Auto und wird als durch den Neustart beendet abgelegt, wenn das Auto 15
Minuten lang schweigt. Dasselbe gilt, wenn BMW nicht antwortet. Ausnahme: Zählt
ein eingebundener [Wallbox-Zähler](DE-Feature-evcc-and-Wallbox-Bridge#eingehend-der-zähler-deiner-wallbox-für-den-ladeverlauf) noch weiter, läuft die
Ladung offensichtlich, und sie geht weiter. Der geschätzte
Ladezustand steigt währenddessen mit der zuletzt gemessenen Rate weiter.

Vor v0.9.9 ging eine laufende Ladung bei einem Neustart ganz verloren, weshalb
hin und wieder eine Ladung im Verlauf fehlen und die Monatssummen zu niedrig sein
konnten.

### Kein Start-/End-Ladezustand bei einem Ladevorgang

<a id="no-startend-soc-on-a-session"></a>

Ein Ladevorgang zeigt keinen Ladezustand, wenn während der Ladung kein
Ladezustandswert ankam. Das ist die ehrliche Antwort, keine fehlende Funktion:
Der zuletzt bekannte Wert kann Tage alt sein und zu einer anderen Ladung gehören,
und ihn als Start und Ende dieser Ladung auszugeben, zeigte bei jeder Ladung des
Autos ein flaches „38 → 38 %“.

Es bedeutet, dass dein Auto
`vehicle.drivetrain.batteryManagement.header` nicht streamt — BMWs (irreführend
benannten) Ladezustand der Hochvoltbatterie.

**Hast du vor v0.9.6 eingerichtet, führe Konfigurieren → Gestreamte Daten
auswählen erneut aus.** Dieser Deskriptor fehlte im alten Einrichtungs-Snippet,
wurde im Portal also nie eingeschaltet und kam nie über den Stream. Die
Abdeckungs-Reparaturmeldung nennt ihn, sobald er lange genug fehlt.

Ist er eingeschaltet und der Wert ändert sich trotzdem nie, sendet dein Auto ihn
nicht, und die Integration kann daran nichts ändern. Energie, Dauer,
Spitzenleistung, Ladekurve und Kosten sind davon in keinem Fall betroffen, und der
Import von BMWs eigener Ladehistorie
([Frühere Ladungen von BMW importieren](#importing-past-charges-from-bmw)) füllt
den Ladezustand dort nach, wo BMW ihn aufgezeichnet hat.

Ladungen **von vor v0.9.6** zeigen das umgekehrte Bild — ein flaches „38 → 38 %“
und etwa 1,4 kWh — und lassen sich ebenfalls aus BMWs Historie reparieren:
[Ladungen von vor v0.9.6 reparieren](#repairing-charges-from-before-v096).

## Woher die Energie kam

<a id="where-the-energy-came-from"></a>

Ist **Konfigurieren → Solar & Energiequellen** eingerichtet, zeichnet jede Ladung
zusätzlich auf, wie viel ihrer Energie vom eigenen Dach, aus dem Hausspeicher und
aus dem Netz kam — in netzseitigen kWh, also auf der Seite, die deine Hauszähler
messen.

Das gilt nur für **Ladungen zu Hause**. An einer öffentlichen Ladesäule, bei der
Arbeit oder an jedem anderen Ort, den das Auto außerhalb deiner Zone Home meldet,
sagen deine Hauszähler nichts darüber, was ins Auto geflossen ist; eine solche
Ladung speichert daher keinen Mix. Dasselbe gilt für die Kosten: Dein Tarif ist
dein Preis zu Hause, also bekommt eine Ladung woanders daraus keine Kosten. Ihre
Energie zählt trotzdem überall. Hat BMW die Ladung selbst abgerechnet, ergänzt
[der Import des BMW-Verlaufs](#importing-past-charges-from-bmw) diese Kosten. Ein
Auto, das gar keine Position meldet, gilt wie bisher als zu Hause, außer bei einer
**DC-Schnellladung**: Ein Schnelllader steht fast nie am Haus, deshalb heißt so eine
Ladung **Ort unbekannt** und bekommt weder Energieherkunft des Hauses noch den
Haustarif; trag selbst ein, was du bezahlt hast. Als DC zählt eine Ladung, wenn das
Auto es meldet, wenn ihre Leistung über 22 kW lag oder wenn sie im Schnitt schneller
lud, als ein BMW mit Wechselstrom kann (beurteilt erst ab 10 Minuten und 5 %). Eine kleinere
Zone direkt am Haus, etwa Carport oder Einfahrt, zählt ebenfalls als zu Hause:
Eine Ladung innerhalb deiner Zone Home und höchstens 150 m von ihrem Mittelpunkt
entfernt wird unter Home abgelegt, egal welche kleinere Zone Home Assistant
meldet. Eine Zone weiter draußen, in einer für die Anwesenheit vergrößerten Zone
Home (der Supermarkt die Straße runter), bleibt ein eigener Ort. Ladungen von
vor v0.9.18, die unterwegs deinen Mix oder Tarif bekommen haben, werden beim
nächsten Start von Home Assistant bereinigt.

Die Karte zeigt am Ladevorgang ein Etikett **☀ 62 % Solar** und beim Aufklappen
die ganze Aufteilung; der Anteil des Monats steht als Attribute (`solar_percent`,
`energy_mix`) am Sensor **Geladene Energie (dieser Monat)**, und Export wie
gedruckter Monatsbericht enthalten die Zahlen. Eine Ladung ganz ohne Solarstrom
bekommt kein Etikett. Der Anteil bezieht sich auf die Energie, die gemessen werden
konnte: Ladungen von vor der Einrichtung der Sensoren zählen zur Energie des Monats,
aber nicht zu seinem Mix, deshalb sagt der Monatsbericht es ausdrücklich, etwa
*76 % — 75 von 99 kWh gemessen*.

### Wie die Aufteilung entschieden wird

Energie wird **während der Lieferung** zugeordnet, nach dem Versorgungsmix des
Hauses in genau diesem Moment — so wie auch der Preis abgetastet wird. Eine Ladung,
die in der Sonne beginnt und nach Sonnenuntergang endet, wird zwischen beiden
aufgeteilt, statt dem zuzufallen, was zuletzt kam.

Das Auto gilt als **ganz normaler Verbraucher**: Es bekommt denselben Mix wie der
restliche Haushalt in diesem Moment. Keine Konvention, die dem Auto zuerst die
Sonne gibt (das schmeichelt dem Dach), und keine, die es zum Grenzverbraucher
macht, der den Netzbezug trägt (das schmeichelt dem Netz). Konkret: In einem
Moment mit 4 kW PV bei den Verbrauchern, 2 kW aus dem Speicher und 2 kW Netzbezug
wird die Energie des Autos zu 50 % PV, 25 % Speicher und 25 % Netz verbucht.

Zwei Folgen, die man kennen sollte:

- **Eingespeister PV-Strom zählt nicht**, und PV-Strom, der *in* den Hausspeicher
  fließt, zählt noch nicht — er wird später als Speicher zugeordnet, wenn er wieder
  herauskommt. So wird dieselbe Kilowattstunde nie doppelt gezählt.
- **Ein fehlender oder nicht verfügbarer Sensor bedeutet „nicht zuordenbar“**,
  nicht „Netz“. Solche Energie landet in einem eigenen Topf, und ein Ladevorgang,
  bei dem nichts zugeordnet werden konnte, speichert gar keinen Mix — denn „wir
  konnten es nicht sagen“ und „nichts davon war Solar“ sind verschiedene Aussagen.
  Der Solaranteil ist immer ein Anteil dessen, was zugeordnet werden *konnte*.
  Eine Ausnahme: Meldet der PV-Sensor bei Sonne unter dem Horizont „unbekannt“
  (viele Wechselrichter gehen nachts offline), zählt er als 0 W, sodass auch
  eine Ladung in der Nacht auf Netz und Hausspeicher aufgeteilt wird.
- **Ein Neustart während einer Ladung hinterlässt eine Lücke**. Die Ladung läuft
  weiter, und die Energie, die sie während des Neustarts von Home Assistant
  aufgenommen hat, zählt in ihrer Summe mit. Für sie wurde aber kein Sensor
  gelesen, sie hat also weder Quelle noch Preis. Die Karte zählt sie als „nicht
  zuordenbar“, damit die Aufteilung einer Ladung immer die ganze Ladung ergibt,
  und im Detail der Ladung steht, dass Home Assistant oder BavarianData
  währenddessen neu gestartet wurde.

### Was es kostet

Setze **Wert des eigenen Solarstroms** — meist deine Einspeisevergütung, also das
Geld, auf das du verzichtest, wenn du nicht einspeist —, und die Kosten einer
Ladung zeigen, was sie dich wirklich gekostet hat: ein fester Wert oder eine
**Preis-Entität** für einen dynamischen Einspeisepreis, gelesen während das Auto
lädt. Bleibt es beim **Bezugspreis**, wird Solarstrom wie Netzstrom bewertet,
bisherige Summen behalten also ihre Bedeutung und nur der Mix ist neu.

Energie aus dem Hausspeicher wird **immer** mit dem Bezugspreis bewertet, der zu
diesem Zeitpunkt galt. Ihr Inhalt kann mittags vom Dach oder nachts um drei aus
einer günstigen Netzstunde gekommen sein, und die Integration kann das nicht
unterscheiden — sie nimmt daher den vorsichtigen Wert, statt eine Ersparnis zu
behaupten, die es vielleicht nie gab. Die rohen kWh je Quelle werden gespeichert,
du kannst diese Rechnung also jederzeit selbst anders aufmachen.

## Kosten einrichten

<a id="setting-up-cost"></a>

Das richtest du unter **Konfigurieren → Ladekosten & Verlauf** ein
([Einstellungen](DE-Settings-Reference#charging-costs--history)). Wähle eine
**Preisquelle**:

- **Fester Preis pro kWh** — ein fester Satz, den du kennst.
- **Preis-Entität** — zeigt auf Tibber, Nordpool, aWATTar, … Diese Entität wird
  *während das Auto lädt* abgetastet, daher wird ein Ladevorgang über einen
  Preiswechsel hinweg richtig abgerechnet und nicht mit dem Preis, der zufällig am
  Ende galt.

> Solange du keine Preisquelle wählst, **werden gar keine Kosten-Entitäten
> angelegt** — ein falscher Wert wäre schlimmer als keiner. Ein Preis, der
> eingetragen ist, während die Preisquelle noch auf **Keine** steht, wird beim
> Speichern abgelehnt, damit er nicht ungenutzt bleibt.

Danach bekommst du pro Fahrzeug:

- **Geladene Energie (dieser Monat)** — immer verfügbar.
- **Ladekosten (dieser Monat)** und **Ladekosten (letzter Ladevorgang)** — sobald
  eine Preisquelle gesetzt ist.
- **Ladekosten pro 100 km** — braucht zusätzlich den Kilometerstand (Datengruppe
  Fahrzeugstatus), den Ladestand, die Batteriegröße und zwei Ladungen, die
  mindestens 50 km auseinanderliegen. Der Wert zählt dieselben Kilometer und
  dieselben Ladungen wie der [Verbrauch](DE-Feature-Efficiency-and-Range) des
  Monats: Die erste Ladung des Monats zählt nicht mit, denn der Kilometerstand
  wird am Ende einer Ladung gelesen, sie bezahlte also Kilometer vor den
  gezählten. Ist die Batterie bei der letzten Ladung des Monats leerer als bei
  der ersten, fuhr der Monat zum Teil mit dieser früheren Ladung; der
  Unterschied kommt zum Preis pro kWh des Monats dazu, ist sie voller, geht er
  ab. Jede spätere Ladung braucht Kosten: Die Strecke umfasst jeden Kilometer,
  also lässt eine Ladung unterwegs, die keine Kosten hat, den Monat ohne diesen
  Wert. Nicht bei einem Plug-in-Hybrid, dessen Kilometerstand auch die mit
  Kraftstoff gefahrenen Kilometer zählt
  ([warum](DE-Feature-Efficiency-and-Range#plug-in-hybride)).

### Eintragen, was eine Ladung gekostet hat

Eine Ladung unterwegs hat keine Kosten, außer BMW hat sie abgerechnet, und ein
Betrag von BMW oder aus dem Tarif passt nicht immer zu dem, was du bezahlt hast.
Tippe die Ladung in der
[Ladeansicht](DE-The-Dashboard-Card#charging-history-view-charging) an, trage die
Summe vom Beleg unter **Bezahlt** ein und tippe **Speichern**.
Der Betrag gilt in der Währung unter **Konfigurieren → Ladekosten & Verlauf**,
und die Karte markiert ihn als *eingetragen*.

Ein eingetragener Betrag ersetzt den von BMW und den aus dem Tarif und zählt
überall, wo Kosten zählen: in der Monatssumme, bei **Ladekosten (dieser Monat)**,
bei den Kosten pro 100 km und im Export. Der ersetzte Betrag bleibt erhalten:
**Entfernen** holt ihn zurück, und ein späterer Import des BMW-Verlaufs
aktualisiert diesen aufbewahrten Betrag, ohne deinen anzufassen. Die
Langzeitstatistik übernimmt den neuen Betrag beim nächsten `import_statistics`.

Eine öffentliche Ladesäule berechnet oft Zeit oder Parken zusätzlich zur Energie.
Trag diesen Teil neben dem Betrag unter **davon Gebühren** ein: Der Betrag bleibt
die Summe der Ladung (er ist das, was du bezahlt hast), und die Details der Ladung
sowie die Spalte `cost_fees` im [Export](DE-Feature-Export) zeigen die Gebühren
getrennt, sodass sich die Energiekosten davon unterscheiden lassen.

Automationen können dasselbe mit
[`bavariandata.set_charge_cost`](DE-Services-Reference#set_charge_cost); die
`session_id` des Ereignisses `bavariandata_charging_stopped` benennt die Ladung.

Die Details der Ladung zeigen auch den **Preis pro kWh**: was ohne die Gebühren
bezahlt wurde, geteilt durch die Energie ab Steckdose. Dort steht *mindestens …*,
wenn sich ein Teil der Ladung nicht bepreisen ließ.

### Seit der letzten Ladung

<a id="since-the-last-charge"></a>

Eine geöffnete Ladung in der
[Ladeansicht](DE-The-Dashboard-Card#charging-history-view-charging) zeigt auch, was
seit der vorherigen gefahren wurde:

- **Strecke und Verbrauch**: die zwischen den beiden Ladungen verbrauchten
  Akkuprozent über die Kilometer des Zählers. Das umfasst alles, was der Akku
  abgegeben hat, also auch den Verbrauch im Stand, und kann deshalb höher liegen
  als der Wert einer einzelnen Fahrt. Gezeigt wird es ab 50 km: Darunter
  verschiebt ein einzelnes Akkuprozent den Wert zu stark. Ein Plug-in-Hybrid
  bekommt nur die Strecke, weil der Verbrenner einen Teil davon gefahren ist.
- **Außentemperatur**: der nach Strecke gewichtete Durchschnitt, mit dem
  niedrigsten und dem höchsten Wert. Dafür muss
  [Wetter entlang der Strecke](DE-Feature-Trips#weather-along-the-route-opt-in)
  eingeschaltet sein.
- **Durchschnittsgeschwindigkeit**: Strecke durch Fahrzeit, vom Start bis zum Ende
  jeder Fahrt, Warten an Ampeln eingeschlossen. Ein Auto, das eine Fahrt erst nach
  dem Abstellen meldet, hat keine, weil die Fahrzeit nicht bekannt ist.

Temperatur und Geschwindigkeit kommen aus den aufgezeichneten Fahrten und fehlen,
wenn diese weniger als 80 % der Strecke abdecken.

## Netzenergie oder Batterieenergie

<a id="grid-energy-vs-battery-energy"></a>

Die Energie wird **an der Batterie** gemessen, liegt also etwas unter dem, was das
Netz geliefert hat. Zwei Wege, das auszugleichen:

- **Wallbox-Sensor** — wähle den **kumulativen** Energiesensor deiner Wallbox
  (**Wallbox-Energiesensor**), und genau dieser Netzwert wird verwendet: Er landet
  als gemessenes `grid_kwh` am Ladevorgang, fließt in die Monatssummen, die
  Statistiken und den Export ein und wird **während der Ladung** abgerechnet, sodass
  ein dynamischer Tarif jede Kilowattstunde zu dem Satz bepreist, der beim
  Eintreffen galt. Ein Wert, der nicht stimmen kann — ein zurückgesetzter Zähler
  oder einer, der weit weniger als der Akku aufnahm oder fast das Doppelte meldet —,
  wird abgelehnt statt geglaubt, und der Ladevorgang behält seinen batterieseitigen
  Wert. Details und Fehlerfälle:
  [MQTT-Brücke (evcc & mehr)](DE-Feature-evcc-and-Wallbox-Bridge#inbound-your-wallboxs-meter-for-the-charging-history).
- **Ladeverluste in Prozent** — sonst den Batteriewert um deine Ladeverluste
  hochrechnen (**Ladeverluste (%)**). Standard ist **0 %**, weil eine erfundene
  Korrektur wie eine Messung aussähe. Mit verknüpftem Wallbox-Zähler brauchst du
  das nicht: Der Verlust wird dann gemessen.

Ein Ladevorgang, während dem der Preis kurz unbekannt war, wird als `partial`
markiert, statt stillschweigend zu niedrig auszufallen. Auch die Kosten des Monats
werden als `partial` markiert, wenn sie eine Ladung ganz ohne Kosten auslassen,
etwa eine unterwegs. Auch gemessene Ladungen zu Hause, die vor v0.9.22
gespeichert wurden, können so markiert sein: Eine ältere Version hat einen Teil
ihrer Energie nicht in Aufteilung und Kosten übernommen. Weil der Preis dafür nie
erfasst wurde, stehen die fehlenden kWh als nicht bepreist (`unpriced_kwh`) da,
statt geschätzt zu werden.

<a id="importing-past-charges-from-bmw"></a>

## Frühere Ladungen von BMW importieren

Der Dienst **`bavariandata.fetch_charging_history`** holt BMWs eigene
aufgezeichnete Ladevorgänge und importiert sie in den lokalen Verlauf, sodass
Ladungen von vor der Installation auf der Karte und in den Monatsübersichten
erscheinen. Überlappende live aufgezeichnete Ladevorgänge werden an Ort und Stelle
um BMWs **gemessene Netzenergie** ergänzt, außer dein Wallbox-Zähler hat die
Ladung schon gemessen: Dann bleiben sein Wert und die daraus berechneten Kosten
erhalten. BMWs eigene abgerechnete Kosten ersetzen sie trotzdem. Schließt BMWs
Eintrag auch kurze Teile derselben Ladung ein, die der Zähler nicht gemessen hat,
gilt BMWs Wert für die ganze Ladung. Dieser Dienst **verbraucht**
API-Kontingent (eine oder mehrere deiner 50 pro Tag). Ohne **Von** und **Bis**
holt er die letzten 30 Tage.

BMW führt **einen Eintrag vom Einstecken bis zum Abziehen**, wie BavarianData
nach dem Abziehen ([einmal einstecken, ein Ladevorgang](#one-plug-in-one-session)).
Abschnitte, die noch getrennt waren (weil dein Auto das Kabel nicht meldet, zum
Beispiel), werden auf dieselbe Weise ein Ladevorgang, wenn BMWs Verlauf ankommt.
BMWs Kennzeichen *vorkonditioniert* beschreibt dann diesen ganzen Ladevorgang, so
wie BMW es meint.

BMWs Eintrag sagt auch, **wann** das Auto innerhalb des Einsteckens geladen hat.
Ein zeit- oder preisgesteuerter Ladevorgang, um 15:00 eingesteckt und ab
Mitternacht geladen, behält diese Stunden als seine Abschnitte: das
[Energie-Dashboard](DE-Feature-Energy-and-Statistics) legt seine kWh in die
Nacht, die Wartezeit zählt als Pause statt als Laden, und seine Leistungskurve
fällt während des Wartens auf null. Ladevorgänge, die vor v0.9.38 importiert
wurden, bekommen das beim nächsten Abruf, der sie abdeckt.

Zwei Ladungen, die BMW getrennt aufführt, bleiben zwei Ladevorgänge, auch wenn
nur wenige Minuten dazwischen liegen (etwa eine Schnellladung, die du gestoppt
und neu gestartet hast). Hat dein Auto die Pause nie gemeldet und wurde live nur
ein Ladevorgang aufgezeichnet, bekommt er die Energie beider Ladungen. Vor
v0.9.43 konnte bei weniger als 30 Minuten Abstand die Energie einer Ladung
verloren gehen: Rufe den Verlauf einmal mit **Von** vor dem betroffenen Tag ab,
um das zu reparieren.

<a id="repairing-charges-from-before-v096"></a>

### Ladungen von vor v0.9.6 reparieren

Bis v0.9.6 kam der Ladezustand nie über den Stream, daher wurde jede Ladung aus
dieser Zeit mit demselben veralteten Wert an beiden Enden gespeichert („38 → 38 %“).
Die Energie wurde auf das begrenzt, was ein flacher Wert zulässt: etwa 2 % des
Akkus, rund 1,4 kWh.

Führe **Ladehistorie abrufen** einmal aus und setze **Von** vor deine erste
betroffene Ladung. Für jede Ladung, bei der BMW einen Anstieg von **mindestens 2
Prozentpunkten** aufgezeichnet hat, die aber flach gespeichert ist, macht der
Import Folgendes:

- er übernimmt BMWs Start- und Endwert,
- er ergänzt BMWs gemessene Netzenergie, die Karte, Monatssummen, Statistiken und
  Export dann zählen,
- er entfernt die batterieseitigen kWh und den Solaranteil, weil beide aus dem
  begrenzten Wert stammen,
- er berechnet die Kosten bei einem festen Preis neu; mit einer Live-Preis-Entität
  bleiben sie erhalten und als **partial** markiert, weil sich vergangene Preise
  nicht rekonstruieren lassen.

Eine Ladung, die auch BMW flach aufgezeichnet hat — etwa ein volles Auto, das
vorklimatisiert —, bleibt genau so, wie sie ist, ebenso eine Ladung, die BMW nicht
aufführt. Ein erneuter Import ändert nichts weiter.

Zwei Dinge bleiben anders als bei einer Ladung, die mit einer korrigierten Version
aufgezeichnet wurde. Diese Ladungen zählen nie zum
[Batteriezustand](DE-Feature-Battery-Health), der batterieseitige Energie braucht.
Und die [reale Reichweite](DE-Feature-Efficiency-and-Range) braucht die
batterieseitigen kWh jeder Ladung, die sie abdeckt; sie zeigt daher nichts statt
eines falschen Werts, bis die reparierten Ladungen älter als 30 Tage sind.

<a id="charging-places"></a>

## Ladeorte

Der Reiter **Orte** der Karte listet jeden Ort, an dem das Auto im gezeigten
Zeitraum geladen hat (ein Monat, ein Jahr, der gesamte Zeitraum oder eigene Daten),
die meistbesuchten zuerst, gebildet aus den aufgezeichneten Ladevorgängen. Zusätzlich
gespeichert wird nichts: Löschst du den Verlauf, verschwinden auch die Orte. Je Ort:

- **Besuche**, die **typische Standzeit** (der Median der Ladedauer dort) und die
  dort insgesamt geladene Energie;
- **AC oder DC**. Das Auto sagt es, wenn es seinen Steckertyp streamt; sonst zählt
  eine Spitze über 22 kW als DC, denn kein BMW lädt an AC schneller. AC- und
  DC-Besuche werden nie miteinander gemittelt;
- die **durchschnittliche Leistung**, die du tatsächlich bekommen hast, und ab zwei
  Besuchen der **beste** Besuch;
- **Minuten je 10 %**, gezählt nur aus Besuchen, die mindestens 20 % nachgeladen
  und bei höchstens 80 % geendet haben. Über 80 % wird ein Schnelllader stark
  langsamer, das ließe einen guten Lader langsam aussehen;
- **vorkonditioniert oder nicht**, wenn es Besuche beider Art gibt. Nur BMWs
  Ladeverlauf sagt, ob die Batterie vorkonditioniert war, dafür braucht es also
  [einen Import](#importing-past-charges-from-bmw);
- die Leistungskurven der letzten fünf Besuche, übereinander gezeichnet.

Ein Ort mit einem Besuch zeigt die Werte dieses Besuchs, nie einen „Durchschnitt“
aus einem. Spät erkannte Ladungen und Ladungen, in die ein Neustart fiel, zählen
als Besuch, aber nicht für die Geschwindigkeit: Ihre Energie ist nur eine
Untergrenze.

**Wie aus Ladungen Orte werden.** Eine Ladung in einer Home-Assistant-Zone gehört
zu dieser Zone. Außerhalb deiner Zonen benennen BMWs Adresse und Ladepunktbetreiber
den Ort; der Betreiber wird nur gezeigt, wenn alle Ladepunkte, die BMW zugeordnet
hat, zum selben gehören. Eine Ladung ganz ohne Position zählt als Zuhause, nach
derselben Regel wie der Tarif, und ist als *angenommen* markiert; eine DC-Ladung
ohne Position heißt stattdessen *Ort unbekannt*. Ladungen
unterwegs ohne Position und ohne Adresse teilen sich eine Zeile **Andere Orte**,
ohne Geschwindigkeiten, weil sie verschiedene Lader mischt.

<a id="remember-charging-locations"></a>

### Ladeorte merken

**Konfigurieren → Ladekosten & Verlauf → Ladeorte merken** (standardmäßig aus)
behält die Koordinaten jeder Ladung. Ist es an, sind Ladungen innerhalb von 75 m
ein Ort, und der Reiter Orte zeigt sie auf einer **Landkarte**. Es schreibt rohe
Koordinaten auf die Festplatte, deshalb ist es aus, bis du es einschaltest.
Schaltest du es wieder aus, wird **jede gespeicherte Koordinate gelöscht**; Zonen,
Adressen und Betreiber bleiben, ebenso die Liste.

Es wirkt ab dem nächsten Laden. Für ältere Ladungen einmal
[den Ladeverlauf abrufen](#importing-past-charges-from-bmw): BMWs Einträge tragen
die Position, und der Import ergänzt sie bei den Ladungen, die du schon hast.

Die Orte kommen von `get_charging_places` (unten), das **kein Kontingent** kostet.
DC-Laden und BMWs Betreibernamen wurden noch in keinen echten Fahrzeugdaten
gesehen. Zeigt deines etwas Merkwürdiges, helfen
[Diagnosedaten](DE-Troubleshooting-Getting-Help#download-diagnostics).

## Auslesen

- Die [Kartenansicht `view: charging`](DE-The-Dashboard-Card#charging-history-view-charging)
  mit ihren Reitern **Ladevorgänge** und **Orte**.
- **`bavariandata.get_charging_places`** liefert die Orte als Antwortdaten des
  Dienstes (optional `vin`, `from`, `to`) — ohne Kontingent.
- **`bavariandata.get_charging_sessions`** liefert den ganzen Verlauf als
  Antwortdaten des Dienstes (optional `vin`, `from`, `to`, `limit`) — ohne
  Kontingent.
- [Export](DE-Feature-Export) als CSV oder druckbarer Bericht.
- [Langzeitstatistiken](DE-Feature-Energy-and-Statistics) im Energie-Dashboard.
