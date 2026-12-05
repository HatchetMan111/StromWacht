"""Binärsensor: einer für alle Meldungen zusammen."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .collector import StromWachtCoordinator
from .const import DOMAIN, geraet_info


class StromWachtAlarm(CoordinatorEntity[StromWachtCoordinator], BinarySensorEntity):
    """An, sobald irgendwo eine Meldung aktiv ist."""

    _attr_has_entity_name = True
    _attr_name = "Alarm"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: StromWachtCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_alarm"
        self._attr_device_info = geraet_info(entry)

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data and self.coordinator.data["befunde"])

    @property
    def extra_state_attributes(self):
        if not self.coordinator.data:
            return {}
        befunde = self.coordinator.data["befunde"]
        return {
            "anzahl": len(befunde),
            "stufe": self.coordinator.data["stufe"],
            "kreise": sorted({f.kreis for f in befunde}),
            "meldungen": [f"{f.kreis}: {f.message}" for f in befunde],
        }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: StromWachtCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([StromWachtAlarm(coordinator, entry)])
