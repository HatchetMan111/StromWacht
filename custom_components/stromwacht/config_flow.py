"""Config Flow für StromWacht: Kreise anlegen, Zähler und Meldewege einstellen."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_BASELINE_DAYS,
    CONF_DAUERLAUF_H,
    CONF_HAUS_ENTITY,
    CONF_HAUS_REGELN_AUS,
    CONF_I,
    CONF_KREISE,
    CONF_MAX_A,
    CONF_NAME,
    CONF_NOTIFY,
    CONF_P,
    CONF_R_OHM,
    CONF_REGELN_AUS,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_SENSITIVITY,
    CONF_U,
    DEFAULT_BASELINE_DAYS,
    DEFAULT_DAUERLAUF_H,
    DEFAULT_R_OHM,
    DEFAULT_RUHE,
    DEFAULT_SENSITIVITY,
    DOMAIN,
)
from .core.model import REGELN_HAUS, REGELN_KREIS

_LOESCHEN = "loeschen"


def _current(entry: ConfigEntry, key: str, default=None):
    return entry.options.get(key, entry.data.get(key, default))


def _zahl(minimum, maximum, schritt, einheit):
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=schritt,
            unit_of_measurement=einheit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _sensor() -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))


def _kreis_schema(aktuell: dict[str, Any] | None = None) -> vol.Schema:
    a = aktuell or {}
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=a.get(CONF_NAME, "Kreis 1")): str,
            vol.Required(CONF_P, default=a.get(CONF_P)): _sensor(),
            vol.Optional(CONF_I, description={"suggested_value": a.get(CONF_I)}): _sensor(),
            vol.Optional(CONF_U, description={"suggested_value": a.get(CONF_U)}): _sensor(),
            vol.Optional(
                CONF_MAX_A, description={"suggested_value": a.get(CONF_MAX_A)}
            ): _zahl(1, 63, 0.5, "A"),
            vol.Required(
                CONF_DAUERLAUF_H, default=a.get(CONF_DAUERLAUF_H, DEFAULT_DAUERLAUF_H)
            ): _zahl(0, 48, 0.5, "h"),
            vol.Required(CONF_R_OHM, default=a.get(CONF_R_OHM, DEFAULT_R_OHM)): _zahl(0, 5, 0.1, "Ω"),
            vol.Optional(
                CONF_REGELN_AUS, default=list(a.get(CONF_REGELN_AUS, []))
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=REGELN_KREIS,
                    multiple=True,
                    translation_key="regeln_kreis",
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
        }
    )


def _kreis_aus_form(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_NAME: str(user_input.get(CONF_NAME, "")).strip() or "Kreis",
        CONF_P: user_input[CONF_P],
        CONF_I: user_input.get(CONF_I) or None,
        CONF_U: user_input.get(CONF_U) or None,
        CONF_MAX_A: user_input.get(CONF_MAX_A),
        CONF_DAUERLAUF_H: float(user_input.get(CONF_DAUERLAUF_H) or 0.0),
        CONF_R_OHM: float(user_input.get(CONF_R_OHM) or 0.0),
        CONF_REGELN_AUS: list(user_input.get(CONF_REGELN_AUS) or []),
    }


def _name_doppelt(name: str, kreise: list[dict], ausnahme: str | None = None) -> bool:
    return any(
        k[CONF_NAME].lower() == name.lower() for k in kreise if k[CONF_NAME] != ausnahme
    )


def _entity_fehlt(hass: HomeAssistant, kreis: dict[str, Any]) -> bool:
    """True, wenn ein konfigurierter Sensor nicht (mehr) existiert."""
    for feld in (CONF_P, CONF_I, CONF_U):
        entity_id = kreis.get(feld)
        if entity_id and hass.states.get(entity_id) is None:
            return True
    return False


class StromWachtConfigFlow(ConfigFlow, domain=DOMAIN):
    """Behandelt den Config Flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Erster Schritt: der erste Kreis (meist eine Steckdose)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            kreis = _kreis_aus_form(user_input)
            if _entity_fehlt(self.hass, kreis):
                errors["base"] = "entity_not_found"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="StromWacht",
                    data={CONF_KREISE: [kreis]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_kreis_schema(user_input if user_input is not None else None),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> "StromWachtOptionsFlow":
        """Options-Flow registrieren (macht „Konfigurieren“ sichtbar)."""
        return StromWachtOptionsFlow()


class StromWachtOptionsFlow(OptionsFlow):
    """Grundeinstellungen, danach Kreise hinzufügen, bearbeiten oder entfernen."""

    def __init__(self) -> None:
        self._global: dict[str, Any] = {}
        self._kreise: list[dict[str, Any]] = []
        self._edit_name: str | None = None

    @property
    def _entry(self) -> ConfigEntry:
        """Der zum Options-Flow gehörende ConfigEntry (HA 2024.12+)."""
        return self.config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is None:
            return self.async_show_form(step_id="init", data_schema=self._global_schema())
        self._global = user_input
        self._kreise = [dict(k) for k in (_current(self._entry, CONF_KREISE, []) or [])]
        return await self.async_step_menu()

    @callback
    def _global_schema(self) -> vol.Schema:
        e = self._entry
        ruhe = (_current(e, CONF_RUHE_VON, DEFAULT_RUHE[0]), _current(e, CONF_RUHE_BIS, DEFAULT_RUHE[1]))
        # „Zähler-Check“ ist standardmäßig aus; auch wenn die Option noch nie
        # gespeichert wurde, muss das Formular diesen Default anzeigen und
        # beim Speichern beibehalten (nicht stillschweigend aktivieren).
        haus_regeln_aus = _current(e, CONF_HAUS_REGELN_AUS, None)
        if haus_regeln_aus is None:
            haus_regeln_aus = ["zaehler"]
        return vol.Schema(
            {
                vol.Optional(
                    CONF_HAUS_ENTITY, description={"suggested_value": _current(e, CONF_HAUS_ENTITY)}
                ): _sensor(),
                vol.Optional(
                    CONF_NOTIFY, description={"suggested_value": _current(e, CONF_NOTIFY)}
                ): str,
                vol.Optional(
                    CONF_HAUS_REGELN_AUS,
                    default=list(haus_regeln_aus),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=REGELN_HAUS,
                        multiple=True,
                        translation_key="regeln_haus",
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_SENSITIVITY, default=_current(e, CONF_SENSITIVITY, DEFAULT_SENSITIVITY)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1.5, max=4.0, step=0.1)
                ),
                vol.Required(
                    CONF_BASELINE_DAYS, default=_current(e, CONF_BASELINE_DAYS, DEFAULT_BASELINE_DAYS)
                ): selector.NumberSelector(selector.NumberSelectorConfig(min=7, max=30, step=1)),
                vol.Required(CONF_RUHE_VON, default=ruhe[0]): _zahl(0, 23, 1, "Uhr"),
                vol.Required(CONF_RUHE_BIS, default=ruhe[1]): _zahl(0, 23, 1, "Uhr"),
            }
        )

    async def async_step_menu(self, user_input: dict[str, Any] | None = None):
        optionen = ["kreis_hinzu"]
        if self._kreise:
            optionen.extend(["kreis_bearbeiten", "abschliessen"])
        return self.async_show_menu(step_id="menu", menu_options=optionen)

    async def async_step_kreis_hinzu(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            kreis = _kreis_aus_form(user_input)
            if _entity_fehlt(self.hass, kreis):
                return self.async_show_form(
                    step_id="kreis_hinzu",
                    data_schema=_kreis_schema(kreis),
                    errors={"base": "entity_not_found"},
                )
            if _name_doppelt(kreis[CONF_NAME], self._kreise):
                return self.async_show_form(step_id="kreis_hinzu", data_schema=_kreis_schema(kreis), errors={"base": "name_doppelt"})
            self._kreise.append(kreis)
            return await self.async_step_menu()
        return self.async_show_form(step_id="kreis_hinzu", data_schema=_kreis_schema())

    async def async_step_kreis_bearbeiten(self, user_input: dict[str, Any] | None = None):
        if user_input is None:
            schema = vol.Schema(
                {
                    vol.Required(CONF_NAME): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[k[CONF_NAME] for k in self._kreise],
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            )
            return self.async_show_form(step_id="kreis_bearbeiten", data_schema=schema)
        self._edit_name = user_input[CONF_NAME]
        return await self.async_step_kreis_edit()

    async def async_step_kreis_edit(self, user_input: dict[str, Any] | None = None):
        aktuell = next((k for k in self._kreise if k[CONF_NAME] == self._edit_name), None)
        if aktuell is None:
            return await self.async_step_menu()
        schema = _kreis_schema(aktuell).extend(
            {vol.Optional(_LOESCHEN, default=False): selector.BooleanSelector()}
        )
        if user_input is not None:
            if user_input.get(_LOESCHEN):
                self._kreise.remove(aktuell)
                return await self.async_step_menu()
            daten = {k: v for k, v in user_input.items() if k != _LOESCHEN}
            kreis = _kreis_aus_form(daten)
            if _entity_fehlt(self.hass, kreis):
                return self.async_show_form(
                    step_id="kreis_edit",
                    data_schema=schema,
                    errors={"base": "entity_not_found"},
                )
            if _name_doppelt(kreis[CONF_NAME], self._kreise, ausnahme=aktuell[CONF_NAME]):
                return self.async_show_form(step_id="kreis_edit", data_schema=schema, errors={"base": "name_doppelt"})
            self._kreise[self._kreise.index(aktuell)] = kreis
            return await self.async_step_menu()
        return self.async_show_form(step_id="kreis_edit", data_schema=schema)

    async def async_step_abschliessen(self, user_input: dict[str, Any] | None = None):
        if not self._kreise:
            # Ohne Kreis wäre die Integration ein No-op — zurück ins Menü,
            # wo nur „Kreis hinzufügen“ angeboten wird.
            return await self.async_step_menu()
        return self.async_create_entry(
            title="", data={**self._global, CONF_KREISE: self._kreise}
        )
