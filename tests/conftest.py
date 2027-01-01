"""Test-Konfiguration: Repo-Root auf sys.path, stellbare Uhr, Hilfsfunktionen."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

KREIS = {
    "name": "Küche",
    "p_entity": "sensor.dose_p",
    "i_entity": "sensor.dose_i",
    "u_entity": "sensor.dose_u",
    "max_a": 10,
    "dauerlauf_h": 6,
    "r_ohm": 1.0,
    "regeln_aus": [],
}


class Uhr:
    """Stellbare Uhr über freezegun — auch state.last_updated läuft darüber."""

    def __init__(self, freezer) -> None:
        from homeassistant.util import dt as dt_util

        self.freezer = freezer
        self.dt_util = dt_util
        berlin = dt_util.get_time_zone("Europe/Berlin")
        freezer.move_to(datetime(2026, 11, 10, 12, 0, 0, tzinfo=berlin))

    @property
    def now(self):
        return self.dt_util.now()

    def weiter(self, sekunden: float) -> None:
        self.freezer.tick(timedelta(seconds=sekunden))


@pytest.fixture
async def uhr(freezer, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    return Uhr(freezer)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def speicher_im_arbeitsspeicher(hass_storage):
    """Store nicht ins .storage-Verzeichnis des Repos schreiben."""
    yield


@pytest.fixture
def dienst_mitschrift(hass, monkeypatch):
    """Zeichnet alle Dienstaufrufe auf.

    Dauerhafte Meldungen legen seit HA 2023.7 keine Zustände mehr an,
    deshalb wird hier der Dienst selbst beobachtet.
    """
    from homeassistant.core import ServiceRegistry

    aufrufe = []
    orig = ServiceRegistry.async_call

    async def mitschreiber(self, domain, service, service_data=None, **kwargs):
        aufrufe.append((domain, service, dict(service_data or {})))
        return await orig(self, domain, service, service_data, **kwargs)

    monkeypatch.setattr(ServiceRegistry, "async_call", mitschreiber)
    return aufrufe


def mitschrift_fuer(aufrufe, dienst, notification_id=None, kreis=None):
    """Daten aller Aufrufe eines persistent_notification-Dienstes.

    Ohne `notification_id`: alle Aufrufe des Dienstes (die ID enthält einen
    Hash und ist nicht Teil der Test-Schnittstelle).
    """
    return [
        daten
        for domain, service, daten in aufrufe
        if (domain, service) == ("persistent_notification", dienst)
        and (notification_id is None or daten.get("notification_id") == notification_id)
        and (kreis is None or kreis in daten.get("title", ""))
    ]


def entry_anlegen(hass, kreise=None, **optionen):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.stromwacht.const import DOMAIN

    hass.config.config_dir = str(Path(__file__).resolve().parent.parent)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={"kreise": [dict(k) for k in (kreise or [KREIS])]},
        options=optionen,
    )
    entry.add_to_hass(hass)
    return entry


def messwerte_setzen(hass, p="100", i="0.4", u="230", haus=None):
    hass.states.async_set("sensor.dose_p", p)
    hass.states.async_set("sensor.dose_i", i)
    hass.states.async_set("sensor.dose_u", u)
    if haus is not None:
        hass.states.async_set("sensor.zahler_p", haus)


def coordinator_von(hass):
    from custom_components.stromwacht.const import DOMAIN

    return next(iter(hass.data[DOMAIN].values()))


async def takt(hass, uhr, sekunden=60):
    """Uhr vorstellen und den Coordinator neu bewerten."""
    uhr.weiter(sekunden)
    await coordinator_von(hass).async_refresh()
    await hass.async_block_till_done()


async def minuten(hass, uhr, anzahl, werte=None):
    """`anzahl` Minuten im realistischen Minutentakt ablaufen lassen.

    Ein einzelner Sprung von Stunden wäre für den Kern eine Datenlücke
    (alles über 15 Minuten gilt als nicht beobachtet), und ein Wert, der
    nie wieder gemeldet wird, gilt nach 15 Minuten als veraltet. Deshalb
    werden mit `werte` Entitäten jede Minute neu gemeldet, wie es eine
    laufende Steckdose tut.
    """
    for _ in range(anzahl):
        for entity_id, wert in (werte or {}).items():
            hass.states.async_set(entity_id, wert, force_update=True)
        await hass.async_block_till_done()
        await takt(hass, uhr, 60)
