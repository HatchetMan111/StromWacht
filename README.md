# ⚡ StromWacht für Home Assistant

**Frühwarnung für Stromkreise** aus Messwerten, die ohnehin schon da sind: smarte
Steckdosen mit Strom- und Spannungsmessung und ein Zähler mit IR-Lesekopf.
StromWacht meldet ungewöhnliche Spitzen, Grenzwertüberschreitungen, taktende
Geräte, Dauerläufer und schleichend steigenden Verbrauch – mit einem konkreten
Prüfvorschlag statt einer nackten Zahl.

> [!IMPORTANT]
> StromWacht ist **kein Brandschutz** und ersetzt weder FI/RCD noch
> Fehlerlichtbogen-Schutz noch Rauchmelder. Lichtbögen, Fehlerströme und
> stromlose Wackelkontakte erkennt keine Software über diese Messpunkte.
> Jede Meldung trägt diesen Hinweis.

## Was geht – und was nicht

**Erkennbar (indirekte Frühwarnung):**

| Signal | Quelle | Mögliche Ursache |
|---|---|---|
| Spannung unter 207 V oder über 253 V (eine Minute am Stück) | Steckdose | Netzproblem, Verteilnetzbetreiber, defektes Netzteil, hoher Übergangswiderstand |
| Strom über dem eingestellten Grenzwert | Steckdose | Überlast, falsche Leitung, Mehrfachsteckdose |
| Zuleitungswiderstand ΔV/ΔI erhöht (experimentell) | Steckdose mit U **und** I | Widerstand in Stecker, Kupplung, Mehrfachsteckdose oder Leitung |
| Gerät taktet (≥ 6 Läufe unter 1 min pro Stunde) | Steckdose | Relais, Thermostat, Kompressor-Kurzlauf |
| Dauerläufer (Stunden über 100 W) | Steckdose | Klebendes Relais, klemmender Kompressor |
| Mehr Schaltzyklen / Stromsprünge als sonst | Steckdose | Verschleiß, Sensorfehler, verändertes Nutzungsverhalten |
| Stundenverbrauch ungewöhnlich (je Uhrzeit gelernt) | Steckdose | Steigende Reibung (Filter, Lager, Verdichter) oder Gerät fällt aus |
| Nachtminimum gestiegen (02–05 Uhr) | Steckdose, Haus | Neues Standby-Gerät, Lüfter, Display, Defekt |
| Ungewöhnliche Spitze im Haus | Zähler | Heizstab, Durchlauferhitzer, unbekannter Verbraucher |
| Unvermessener Rest (Haus minus Steckdosen) steigt | Zähler + Steckdosen | Verbraucher außerhalb der Steckdosen |
| Steckdosen melden mehr als das Haus | Zähler + Steckdosen | Lesekopf misst Netzaustausch statt Hausverbrauch |

**Nicht erkennbar:** Brandgefahr direkt, Lichtbögen (Signatur im kHz-Bereich,
nur AFCI), Fehler-/Isolationsströme (nur FI/RCD), Übergangswiderstände ohne
Lastanstieg, überlastete Leitungen hinter dem Messpunkt.

## Installation

**Voraussetzung:** Home Assistant **2024.12 oder neuer**.

| Home Assistant | Installationsweg |
|----------------|------------------|
| **2026.11 oder neuer** | Integrierter **Marketplace** (HACS wird nicht mehr benötigt; ab 2026.12 wird ein altes HACS beim Start migriert/entfernt) |
| **2024.12 – 2026.10** | **HACS 2.x** |

### Weg A – Marketplace (Home Assistant 2026.11+)

1. In Home Assistant links in der Seitenleiste **Entdecken** (Marketplace) öffnen
2. Oben rechts auf **Über Link hinzufügen** klicken
3. Den Hinweisdialog bestätigen: **„Ich bin mir der Risiken bewusst und stimme zu“** anhaken → **Fortfahren**
4. Im Dialog **Über einen GitHub-Link hinzufügen**:
   - Falls noch keine GitHub-Verbindung besteht, **GitHub verbinden** wählen und den angezeigten Code unter `https://github.com/login/device` eingeben
   - Als GitHub-Link `https://github.com/HatchetMan111/StromWacht` eintragen
   - **Hinzufügen** klicken – die Kategorie wird automatisch als **Integration** erkannt
5. Unter **Entdecken** nach **StromWacht** suchen und **installieren**
6. Home Assistant **neu starten**

### Weg B – HACS (Home Assistant 2024.12 – 2026.10)

1. **HACS 2.x** in Home Assistant einrichten (HACS verbindet sich beim Setup per GitHub-Device-Code mit deinem GitHub-Konto)
2. **HACS → Integrationen → ⋮ → Eigene Repositories**
3. URL `https://github.com/HatchetMan111/StromWacht` eintragen, Kategorie **Integration**
4. **StromWacht** suchen → **Herunterladen**
5. Home Assistant **neu starten**

> **Hinweis:** HACS installiert immer das neueste GitHub-**Release** (nicht den `main`-Branch).
> Das aktuelle Release ist **v0.2.0**. Falls HACS noch eine alte Version anzeigt: Repository in HACS aktualisieren/refreshen und erneut herunterladen.

### Manuell

`custom_components/stromwacht` nach `config/custom_components/` kopieren und
Home Assistant neu starten.

## Einrichtung

1. *Einstellungen → Geräte & Dienste → Integration hinzufügen → StromWacht*.
2. Ersten **Kreis** anlegen: Name, Leistungssensor (Pflicht), optional Strom und
   Spannung, Strom-Grenzwert. Ein Kreis ist meist eine Steckdose.
3. Unter *Optionen* folgen die Grundeinstellungen (Haus-Leistung vom Lesekopf,
   Push-Dienst, Empfindlichkeit, Ruhezeit) und weitere Kreise.

### Welche Geräte passen?

| Gerät | Sensoren | Kreise |
|---|---|---|
| WLAN-Steckdose (Shelly, Tasmota, ESPHome) | `power`, `voltage`, `current` | 1 Kreis, alle Regeln |
| Zigbee-Steckdose (ZHA, Hue, Aqara …) | `active_power` (W), teils `instantaneous_demand` | 1 Kreis, P-Regeln; Spannung/Strom-Regeln bleiben aus |
| Shelly 3EM / 3EM Pro | `a_current`/`b_current`/`c_current`, `a_voltage`…, `a_act_power`… | **3 Kreise** (Phase A, B, C) + Summen-`power` als Haus-Zähler |
| IR-Lesekopf (Tasmota, vzlogger, DIY) | `power` (W) oder kWh-Stand | Haus-Zähler; Spitzenregel nur bei ≤ 30 s Meldezeit |
| Shelly Plug S / Plus Plug S | `power`, `voltage`, `current` | 1 Kreis, alle Regeln |

Werte mit Komma („12,5“) oder Einheit („12.5 W“) werden korrekt gelesen.
Melden Steckdosen nur bei Änderung, laufen die P-Regeln weiter; nach 15 Minuten
ohne Update gelten die Werte als veraltet und die Regeln schweigen.

 Absolute Regeln (Spannung, Strom, Kurzlauf, Dauerläufer) greifen ab der ersten
Minute. Gelernte Regeln brauchen **drei Tage** mit Daten und zeigen vorher
„sammelt noch Basisdaten“.

## Regeln einstellen

Jede Regel lässt sich je Kreis abschalten. Bewährte Startpunkte:

| Gerät | Besonderheit |
|---|---|
| Kühlschrank, Gefrierschrank | Dauerläufer 6 h ist ein guter Default; Kurzlauf-Regel an lassen |
| Heizlüfter, Heizkörper mit Thermostat | Dauerläufer ausschalten oder hoch setzen; Zyklen werden gelernt |
| Waschmaschine, Geschirrspüler | Zyklen und Sprünge werden gelernt, nach drei Tagen ruhig |
| Server, Netzwerk, Always-on | Dauerläufer und Nachtminimum ausschalten |
| Werkstatt, flexibel genutzte Steckdosen | Zyklen und Kurzlauf meist ausschalten |
| Zähler langsamer als 30 s | Spitzenregel bleibt automatisch aus („zu träge“) |

**Zuleitungswiderstand (experimentell):** Die Steckdose schätzt aus dem
Zusammenhang von Spannung und Strom den Widerstand davor. Normale Leitungen
liegen bei 0,1–0,5 Ω, lange 1,5-mm²-Leitungen darüber. Die Messunschärfe der
Steckdose ist etwa ±0,3 Ω, deshalb braucht die Regel einen Lasthub von
mindestens 8 A und warnt erst nach drei Messungen am Stück. Ein erhöhter
Wert heißt: Stecker und Kupplung prüfen, nicht: Es brennt.

**Zähler-Check** (Steckdosen melden mehr als das Haus) ist **standardmäßig aus**:
Misst der Lesekopf den Netzaustausch (negativ bei Einspeisung), würde die Regel
ständig anschlagen. Wer sie braucht, aktiviert sie unter *Optionen* ausdrücklich.

## Entitäten

Je Kreis:

- `sensor.stromwacht_<kreis>_status` – `normal` / `warnung` / `kritisch`, mit
  `nachricht`, `aktive_regeln`, `seit`, Live-Werten und `sammelt`
- `sensor.stromwacht_<kreis>_zuleitungswiderstand` – nur bei Strom **und** Spannung

Mit Haus-Zähler: `sensor.stromwacht_haus_status`, `sensor.stromwacht_unvermessener_rest`.
Gesamt: `binary_sensor.stromwacht_alarm` (device class `problem`).

**Event** `stromwacht_alarm` mit `typ` (`alarm` / `entwarnung`), `kreis`, `regel`,
`stufe`, `meldung`, `tipp`, `seit` – für eigene Automationen.

## Meldungen

- Dauerhafte Meldung in Home Assistant: sofort bei jedem Alarm, weg bei Entwarnung.
- Push über einen Notify-Dienst (z. B. `notify.mobile_app_handy`), falls eingetragen.
- Ruhezeit (Standard 22–7 Uhr): Warnungen warten bis morgens, kritische Meldungen
  kommen sofort.
- Cooldown: höchstens ein Push pro Meldung und Stunde; ein Alarm, der keine
  Stunde aktiv war, bekommt keine eigene Entwarnung.

## Dashboard-Karte

```yaml
type: custom:stromwacht-card
# optional:
# title: Strom Keller
# entities:
#   - sensor.stromwacht_kueche_status
```

Die Card wird bei der Einrichtung automatisch als Frontend-Modul geladen
(`/stromwacht/stromwacht-card.js?v=0.2.0`) – eine manuelle Lovelace-Ressource ist
nicht nötig.

## Grenzen, die man kennen sollte

- Ein Messwert gilt nach **15 Minuten** ohne Update als veraltet; die Regeln
  schweigen dann. Steckdosen, die seltener melden, brauchen eine kürzere Meldezeit.
- Misst der Lesekopf den **Netzaustausch** (negativ bei Einspeisung), rechnet
  StromWacht ihn auf null – Spitzen nachts funktionieren, tagsüber bei PV nicht.
  Die Regel „Zähler-Check“ ist deshalb standardmäßig aus.
- Die Widerstandsregel sieht nur den Pfad **vor** dem Messpunkt.
- Gelernte Regeln vergleichen mit derselben Stunde der Vortage. Neues Nutzungsverhalten
  (neues Gerät, Urlaub) meldet StromWacht als Auffälligkeit – das ist gewollt.

## Entwicklung

```bash
python -m pip install -r requirements_test.txt
python -m pytest -q              # 89 Tests (78 Kern + 11 HA-Harness)
cd dashboard && npm run build:ha # Card bauen → custom_components/stromwacht/
```

Der Kern (`custom_components/stromwacht/core/`) hat keine Home-Assistant-Importe
und ist vollständig mit unittest getestet. Die Stunden-Baseline stammt aus der
[Hausmeister-Engine](https://github.com/HatchetMan111/HausmeisterServer).

Die GitHub-Action prüft bei jedem Push Hassfest, HACS-Konformität und die Tests.

---

## 🧪 Live-Test (01.01.2027)

Getestet auf einem Proxmox-VE-Host in einem Debian-13-LXC (`ha-test`, `10.120.1.56`) mit **Home Assistant 2026.12.4**:

- **Marketplace:** Repository per GitHub-Link hinzugefügt (Kategorie `integration` automatisch erkannt), **v0.2.0** installiert, HA neu gestartet, Integration per Config-Flow mit Testsensoren (`strom_p_test`, `strom_i_test`, `strom_u_test`) eingerichtet → Status, Zuleitungswiderstand und Alarm-Entität; Live-Werte 100 W / 0,4 A / 230 V korrekt.
- **Options-Flow live:** „Konfigurieren“ ist erreichbar (Init-Formular → Menü → Kreise/Haus); Haus-Zähler `strom_haus_test` ergänzt → `sensor.stromwacht_haus_status` und `sensor.stromwacht_unvermessener_rest` (900 W) erscheinen; `haus_regeln_aus` bleibt beim Speichern ohne Auswahl auf `["zaehler"]` (Zähler-Check default aus).
- **Alarm live:** Strom auf 12 A gesetzt → nach ~61 s Status `kritisch`, aktive Regel `ueberstrom`, `binary_sensor.stromwacht_alarm` `on`; Strom auf 0,5 A gesetzt → nach ~74 s Status `normal`, Alarm `off`.
- **Card:** Wird automatisch per `add_extra_js_url` geladen, findet die Kreise automatisch und rendert mit manueller `entities`-Liste; keine Konsolenfehler.
- **Tests:** `pytest` 89/89 grün, `npm run build:ha` erfolgreich, `py_compile` ohne Befund.

---

## Changelog

### 0.2.0
- 🐛 **Kritischer Fix:** Options-Flow war nicht registriert (`async_get_options_flow` fehlte) – „Konfigurieren“ war in Home Assistant nicht erreichbar; jetzt lassen sich Grundeinstellungen und Kreise wieder über die UI verwalten
- 🐛 **Fix:** „Zähler-Check“ bleibt beim Speichern der Optionen standardmäßig deaktiviert (vorher wurde `haus_regeln_aus` beim ersten Speichern auf `[]` gesetzt und die Regel damit ungewollt aktiviert)
- 🐛 **Fix:** Options-Flow hängt nicht mehr am veralteten `OptionsFlowWithConfigEntry`; Menü ohne Kreise bietet keinen Sackgassen-„Abschließen“-Schritt mehr, Sensor-Validierung ergänzt
- 🐛 **Fix:** Stromsprung-Erkennung prüft jetzt das echte Alter des Referenzwerts (langsam meldende Steckdosen erzeugen keine falschen „Sprünge“ mehr)
- 🐛 **Fix:** Collector ignoriert `None`-States (Entfernen von Entitäten) sauber
- 🐛 **Fix Card:** `customElements`/`customCards` gegen Doppelregistrierung abgesichert, Darstellung nur noch bei relevanten Sensor-Updates (requestAnimationFrame), `disconnectedCallback` räumt auf, `getStubConfig`/statische Grid-Optionen ergänzt
- ✨ **Dev/HACS:** Karte wird über `add_extra_js_url` automatisch geladen (kein Lovelace-Resource-Hack mehr); `hacs.json` bereinigt (ungültiges `domains`-Feld entfernt, Mindestversion 2024.12), Manifest-Abhängigkeiten `frontend`/`http`, `integration_type: hub`, `CONFIG_SCHEMA`, GitHub-Action für Hassfest/HACS/Tests
- 🧪 89 Tests (78 Kern + 11 HA-Harness), inkl. Config-/Options-Flow, Karten-Registrierung und Sprung-Erkennung

### 0.1.0
- Erste Version: StromWacht-Integration + React/Vite-Dashboard-Card

## Lizenz

MIT – siehe [LICENSE](LICENSE).
