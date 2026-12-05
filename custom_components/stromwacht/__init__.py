"""StromWacht-Integration für Home Assistant — Frühwarnung für Stromkreise."""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

try:
    from homeassistant.components.http import StaticPathConfig
except ImportError:  # HA vor 2024.2
    StaticPathConfig = None

from .const import DOMAIN, PLATFORMS
from .collector import StromWachtConfigEntry, StromWachtCoordinator

_LOGGER = logging.getLogger(__name__)

CARD_FILENAME = "stromwacht-card.js"
URL_BASE = "/stromwacht"


def _card_url() -> str:
    return f"{URL_BASE}/{CARD_FILENAME}"


async def async_setup(hass: HomeAssistant, config) -> bool:
    """Statische Auslieferung der gebündelten Dashboard-Card registrieren."""
    karte = Path(__file__).parent / CARD_FILENAME
    if not karte.exists():
        _LOGGER.warning("StromWacht-Card fehlt (%s) – Dashboard-Karte nicht verfügbar", karte)
    elif hass.http is not None:
        url, pfad = _card_url(), str(karte)
        if StaticPathConfig is not None:
            await hass.http.async_register_static_paths(
                [StaticPathConfig(url, pfad, cache_headers=False)]
            )
        else:
            # HA vor 2024.7 kennt nur die synchrone Variante.
            await hass.async_add_executor_job(
                hass.http.register_static_path, url, pfad, False
            )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: StromWachtConfigEntry) -> bool:
    """Einrichtung der Integration."""
    coordinator = StromWachtCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await coordinator.async_start()
    await coordinator.async_config_entry_first_refresh()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_update_listener))

    await _async_ensure_lovelace_resource(hass)
    return True


async def _async_ensure_lovelace_resource(hass: HomeAssistant) -> None:
    """Card als Lovelace-Ressource registrieren — Plug & Play, idempotent."""
    if not (Path(__file__).parent / CARD_FILENAME).exists():
        return
    lovelace = hass.data.get("lovelace")
    if lovelace is None:
        _LOGGER.warning(
            "StromWacht-Card: Lovelace ist nicht geladen — Card nicht automatisch "
            "registriert. Ressource manuell hinzufügen: %s",
            _card_url(),
        )
        return

    url = _card_url()
    mode = getattr(lovelace, "mode", None)
    mode_value = getattr(mode, "value", mode)
    if mode_value == "yaml":
        _LOGGER.warning(
            "StromWacht-Card: Lovelace läuft im YAML-Modus — automatische "
            "Registrierung nicht möglich. In lovelace/resources.yaml ergänzen: "
            "- res_type: module\n  url: %s",
            url,
        )
        return

    try:
        resources = lovelace.resources
        if not getattr(resources, "loaded", True):
            await resources.async_load()
        if any(item.get("url") == url for item in resources.async_items()):
            return  # schon registriert (HACS-Update oder Neustart)
        await resources.async_create_item({"res_type": "module", "url": url})
        _LOGGER.info("StromWacht-Card automatisch als Lovelace-Ressource registriert: %s", url)
    except Exception:  # noqa: BLE001 — Registrierung darf die Integration nie blockieren
        _LOGGER.warning(
            "StromWacht-Card konnte nicht automatisch registriert werden. "
            "Ressource manuell hinzufügen (JavaScript-Modul): %s",
            url,
            exc_info=True,
        )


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
