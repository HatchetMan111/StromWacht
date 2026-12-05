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

**HACS (benutzerdefiniertes Repository):**
HACS → ⋮ → *Benutzerdefinierte Repositories* → `HatchetMan111/StromWacht`,
Kategorie *Integration* → herunterladen → Home Assistant neu starten.

**Manuell:** `custom_components/stromwacht` nach `config/custom_components/`
kopieren und Home Assistant neu starten.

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

Die Card wird bei der Einrichtung automatisch als Lovelace-Ressource registriert
(`/stromwacht/stromwacht-card.js`). Im YAML-Modus von Lovelace `resources.yaml` ergänzen.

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
python3 -m pytest -q          # 79 Tests (73 Kern + 6 HA-Harness)
cd dashboard && npm run build:ha   # Card bauen → custom_components/stromwacht/
```

Der Kern (`custom_components/stromwacht/core/`) hat keine Home-Assistant-Importe
und ist vollständig mit unittest getestet. Die Stunden-Baseline stammt aus der
[Hausmeister-Engine](https://github.com/HatchetMan111/HausmeisterServer).

## Lizenz

MIT – siehe [LICENSE](LICENSE).
