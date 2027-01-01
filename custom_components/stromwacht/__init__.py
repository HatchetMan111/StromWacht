"""StromWacht-Integration für Home Assistant — Frühwarnung für Stromkreise."""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, PLATFORMS, VERSION
from .collector import StromWachtConfigEntry, StromWachtCoordinator

_LOGGER = logging.getLogger(__name__)

CARD_FILENAME = "stromwacht-card.js"
URL_BASE = "/stromwacht"
CARD_URL = f"{URL_BASE}/{CARD_FILENAME}"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Statische Auslieferung und Auto-Laden der Dashboard-Card registrieren."""
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Card bereitstellen und automatisch als Frontend-Modul laden."""
    if hass.data.get(f"{DOMAIN}_card_registered"):
        return
    if hass.http is None:  # z. B. reduzierte Testumgebung
        return
    karte = Path(__file__).parent / CARD_FILENAME
    if not karte.exists():
        _LOGGER.warning("StromWacht-Card fehlt (%s) – Dashboard-Karte nicht verfügbar", karte)
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(karte), cache_headers=True)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    hass.data[f"{DOMAIN}_card_registered"] = True


async def async_setup_entry(hass: HomeAssistant, entry: StromWachtConfigEntry) -> bool:
    """Einrichtung der Integration."""
    await _async_register_card(hass)

    coordinator = StromWachtCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await coordinator.async_start()
    await coordinator.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: StromWachtConfigEntry) -> bool:
    """Entladen: Baselines sichern, Listener lösen, Plattformen entladen."""
    coordinator: StromWachtCoordinator | None = hass.data[DOMAIN].get(entry.entry_id)
    if coordinator:
        coordinator.async_stop()
        await coordinator.async_save_now()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def _update_listener(hass: HomeAssistant, entry: StromWachtConfigEntry) -> None:
    """Geänderte Optionen übernehmen: sichern, dann neu laden (Baselines bleiben)."""
    coordinator: StromWachtCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_save_now()
    await hass.config_entries.async_reload(entry.entry_id)
