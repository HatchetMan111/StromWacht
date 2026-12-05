"""Sensor-Plattform: Status je Kreis, Zuleitungswiderstand, Haus und Rest."""
from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .collector import StromWachtCoordinator
from .const import DOMAIN, geraet_info
from .core.model import STATES
from .core.rules import HAUS


def _text(findings, lernt_noch: bool) -> str:
    if not findings:
        return "StromWacht sammelt noch Basisdaten …" if lernt_noch else "Alles im grünen Bereich."
    geordnet = sorted(findings, key=lambda f: -STATES.index(f.state))
    return "\n".join(f.message for f in geordnet)


class StromWachtBasis(CoordinatorEntity[StromWachtCoordinator], SensorEntity):
    """Gemeinsamer Rumpf: Gerät, Name, eindeutige ID."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry: ConfigEntry, name: str, suffix: str) -> None:
        super().__init__(coordinator)
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{suffix}"
        self._attr_device_info = geraet_info(entry)


class StromWachtKreisStatus(StromWachtBasis):
    """Status eines Kreises mit menschenlesbarer Meldung und Live-Werten."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES
    _attr_icon = "mdi:multiplicity"

    def __init__(self, coordinator, entry: ConfigEntry, kreis: str) -> None:
        super().__init__(coordinator, entry, f"{kreis} Status", f"{kreis}_status")
        self.kreis = kreis

    def _daten(self):
        if not self.coordinator.data:
            return None
        return self.coordinator.data["kreise"].get(self.kreis)

    @property
    def native_value(self):
        daten = self._daten()
        return daten["stufe"] if daten else None

    @property
    def extra_state_attributes(self):
        daten = self._daten()
        if not daten:
            return {}
        watch = daten["watch"]
        befunde = daten["findings"]
        attrs = {
            "nachricht": _text(befunde, watch.lernt_noch),
            "aktive_regeln": [f.regel for f in befunde],
            "sammelt": watch.lernt_noch,
        }
        if befunde:
            attrs["seit"] = min(f.seit for f in befunde).isoformat()
        if watch.p is not None:
            attrs["leistung_w"] = round(watch.p, 1)
        if watch.i is not None:
            attrs["strom_a"] = round(watch.i, 2)
        if watch.u is not None:
            attrs["spannung_v"] = round(watch.u, 1)
        if watch.r_ohm is not None:
            attrs["zuleitung_ohm"] = watch.r_ohm
        return attrs


class StromWachtZuleitung(StromWachtBasis):
    """Geschätzter Widerstand der Zuleitung (experimentell)."""

    _attr_native_unit_of_measurement = "Ω"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:resistor"

    def __init__(self, coordinator, entry: ConfigEntry, kreis: str) -> None:
        super().__init__(coordinator, entry, f"{kreis} Zuleitungswiderstand", f"{kreis}_zuleitung")
        self.kreis = kreis

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        watch = self.coordinator.data["kreise"].get(self.kreis, {}).get("watch")
        return watch.r_ohm if watch else None

    @property
    def extra_state_attributes(self):
        if not self.coordinator.data:
            return {}
        watch = self.coordinator.data["kreise"].get(self.kreis, {}).get("watch")
        if not watch:
            return {}
        attrs = {}
        if watch.r_hub_a is not None:
            attrs["lasthub_a"] = watch.r_hub_a
        if watch.r_leerlauf_v is not None:
            attrs["leerlaufspannung_v"] = watch.r_leerlauf_v
        return attrs


class StromWachtHausStatus(StromWachtBasis):
    """Status des Haus-Zählers (IR-Lesekopf)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES
    _attr_icon = "mdi:home-lightning-bolt"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "Haus Status", "haus_status")

    def _daten(self):
        if not self.coordinator.data:
            return None
        return self.coordinator.data["haus"]

    @property
    def native_value(self):
        daten = self._daten()
        return daten["stufe"] if daten else None

    @property
    def extra_state_attributes(self):
        daten = self._daten()
        if not daten:
            return {}
        watch = daten["watch"]
        befunde = daten["findings"]
        attrs = {
            "nachricht": _text(befunde, watch.lernt_noch),
            "aktive_regeln": [f.regel for f in befunde],
            "sammelt": watch.lernt_noch,
            "zu_traege": daten["langsam"],
        }
        if befunde:
            attrs["seit"] = min(f.seit for f in befunde).isoformat()
        if watch.p is not None:
            attrs["leistung_w"] = round(watch.p, 1)
        if watch.rest is not None:
            attrs["rest_w"] = round(watch.rest, 1)
        return attrs


class StromWachtRest(StromWachtBasis):
    """Hausleistung minus Summe der Steckdosen."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = "W"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:help-circle-outline"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "Unvermessener Rest", "rest")

    @property
    def native_value(self):
        if not self.coordinator.data or not self.coordinator.data["haus"]:
            return None
        rest = self.coordinator.data["haus"]["watch"].rest
        return round(rest, 1) if rest is not None else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: StromWachtCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[SensorEntity] = []
    for name, watch in coordinator.kreise.items():
        entities.append(StromWachtKreisStatus(coordinator, entry, name))
        if watch.cfg.i_entity and watch.cfg.u_entity:
            entities.append(StromWachtZuleitung(coordinator, entry, name))
    if coordinator.haus:
        entities.append(StromWachtHausStatus(coordinator, entry))
        if coordinator.kreise:
            entities.append(StromWachtRest(coordinator, entry))
    async_add_entities(entities)
