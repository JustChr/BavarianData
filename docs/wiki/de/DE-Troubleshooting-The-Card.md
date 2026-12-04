# Fehlerbehebung: die Dashboard-Karte

> 🇬🇧 [English version](Troubleshooting-The-Card)

Teil von [Fehlerbehebung & FAQ](DE-Troubleshooting-and-FAQ). Die Karte fehlt, zeigt einen Fehler oder Schlüsselnamen statt Text.

- [Nach der Einrichtung erscheint kein Dashboard](#no-dashboard-appears)
- [Die Karte erscheint nach einem Update nicht](#the-card-doesnt-show-up-after-an-update)
- [„Custom element doesn't exist: bavariandata-card“ in der App](#custom-element-doesnt-exist-app)
- [Nach einem Neuladen zeigt jede Karte „Konfigurationsfehler“](#config-error-after-reload)
- [Die Karte zeigt Namen wie `no_vehicle_title` statt Text](#card-shows-key-names)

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
