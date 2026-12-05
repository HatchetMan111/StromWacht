"""Konstanten für die StromWacht-Integration."""
from __future__ import annotations

from homeassistant.const import Platform

try:
    from homeassistant.helpers.device_registry import DeviceInfo
except ImportError:  # HA vor 2024.3
    from homeassistant.helpers.entity import DeviceInfo  # type: ignore[attr-defined]

DOMAIN = "stromwacht"
VERSION = "0.1.0"
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

# Globale Einstellungen (liegen in den Optionen)
CONF_HAUS_ENTITY = "haus_entity"
CONF_HAUS_REGELN_AUS = "haus_regeln_aus"
CONF_KREISE = "kreise"
CONF_NOTIFY = "notify_service"
CONF_SENSITIVITY = "sensitivity"
CONF_BASELINE_DAYS = "baseline_days"
CONF_RUHE_VON = "ruhe_von"
CONF_RUHE_BIS = "ruhe_bis"

# Felder eines Kreises
CONF_NAME = "name"
CONF_P = "p_entity"
CONF_I = "i_entity"
CONF_U = "u_entity"
CONF_MAX_A = "max_a"
CONF_DAUERLAUF_H = "dauerlauf_h"
CONF_R_OHM = "r_ohm"
CONF_REGELN_AUS = "regeln_aus"

DEFAULT_SENSITIVITY = 2.0
DEFAULT_BASELINE_DAYS = 14
DEFAULT_DAUERLAUF_H = 6.0
DEFAULT_R_OHM = 1.0
DEFAULT_RUHE = (22, 7)

TICK_SEKUNDEN = 60         # Bewertungstakt ohne neuen Messwert
PUBLISH_SEKUNDEN = 10      # Live-Werte höchstens so oft in die Entitäten schreiben
LANGSAM_SEKUNDEN = 30      # Zähler meldet seltener → keine Spitzenregel
COOLDOWN_SEKUNDEN = 3600   # höchstens ein Push pro Meldung und Stunde
STORE_VERSION = 1

EVENT_ALARM = "stromwacht_alarm"


def geraet_info(entry) -> DeviceInfo:
    """Alle Entitäten hängen an einem Gerät „StromWacht“."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="StromWacht",
        manufacturer="HatchetMan111",
        model="Frühwarnung Stromkreis",
        sw_version=VERSION,
    )

REGEL_TEXT = {
    "spannung": "Spannung außerhalb des zulässigen Bereichs",
    "ueberstrom": "Strom über dem Grenzwert",
    "spruenge": "Mehr Stromsprünge als sonst",
    "zyklen": "Mehr Schaltzyklen als sonst",
    "kurzlauf": "Gerät taktet (Kurzlauf)",
    "dauerlauf": "Dauerläufer",
    "nachtminimum": "Nachtminimum gestiegen",
    "stundenenergie": "Stundenverbrauch ungewöhnlich",
    "zuleitung": "Zuleitungswiderstand erhöht (experimentell)",
    "haus_spitze": "Ungewöhnliche Spitze im Haus",
    "haus_nachtminimum": "Nachtminimum des Hauses gestiegen",
    "rest": "Unvermessener Verbrauch gestiegen",
    "zaehler": "Steckdosen und Zähler passen nicht zusammen",
}
