"""Datenmodelle für StromWacht — pur, ohne Home-Assistant-Importe."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

NORMAL = "normal"
WARNUNG = "warnung"
KRITISCH = "kritisch"
STATES = [NORMAL, WARNUNG, KRITISCH]

# EN 50160: 230 V ± 10 %. StromWacht meldet, wenn der Wert eine Minute
# am Stück außerhalb liegt — nicht erst nach der Norm-Zehn-Minuten-Mittelung.
U_MIN = 207.0
U_MAX = 253.0

DISCLAIMER = "Frühwarnung, kein Brandschutz."

REGELN_KREIS = [
    "spannung", "ueberstrom", "spruenge", "zyklen", "kurzlauf",
    "dauerlauf", "nachtminimum", "stundenenergie", "zuleitung",
]
REGELN_HAUS = ["haus_spitze", "haus_nachtminimum", "rest", "zaehler"]


@dataclass(frozen=True)
class Finding:
    """Eine aktive Regel-Meldung."""

    kreis: str
    regel: str
    state: str
    message: str
    tipp: str
    seit: datetime
    wert: float | None = None

    @property
    def key(self) -> str:
        return f"{self.kreis}:{self.regel}"


def worst_state(findings) -> str:
    """Höchste Stufe aller Meldungen („normal“, wenn nichts aktiv ist)."""
    level = 0
    for f in findings:
        if f.state in STATES:
            level = max(level, STATES.index(f.state))
    return STATES[level]


@dataclass
class KreisConfig:
    """Eine Steckdose mit ihren Sensoren und Schwellen."""

    name: str
    p_entity: str | None = None
    i_entity: str | None = None
    u_entity: str | None = None
    on_w: float = 2.0                 # ab dieser Leistung gilt der Kreis als „an“
    max_a: float | None = None       # Strom-Grenzwert (None = Regel aus)
    dauerlauf_w: float = 100.0       # Dauerläufer: Leistungsschwelle
    dauerlauf_h: float | None = 6.0  # Dauerläufer: Stunden (None/0 = Regel aus)
    r_ohm: float | None = 1.0        # Zuleitungswiderstand (None/0 = Regel aus)
    r_min_hub_a: float = 8.0         # nötiger Lasthub für eine belastbare Aussage
    sprung_a: float = 5.0            # Stromsprung: Amplitude
    zyklus_min_w: float = 50.0       # nur Läufe ab dieser Leistung zählen als Kurzlauf
    kurzlauf_n: int = 6              # so viele kurze Läufe pro Stunde = Warnung
    regeln_aus: frozenset = frozenset()

    def regel_aktiv(self, regel: str) -> bool:
        return regel not in self.regeln_aus


@dataclass
class HouseConfig:
    """Der Haus-Leistungssensor (z. B. IR-Lesekopf)."""

    p_entity: str | None = None
    regeln_aus: frozenset = frozenset()

    def regel_aktiv(self, regel: str) -> bool:
        return regel not in self.regeln_aus


@dataclass
class WatchConfig:
    """Globale Einstellungen."""

    sensitivity: float = 2.0       # Z-Score-Schwelle
    baseline_days: int = 14        # Tage, die die gelernten Baselines umfassen
    rest_min_delta_w: float = 100.0  # Unvermessener Rest: Mindestabweichung in W
