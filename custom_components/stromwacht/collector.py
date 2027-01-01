"""Ereignisgetriebene Datenerfassung, Bewertung im Minutentakt, Meldungen.

Anders als der Hausmeister wird nicht gepollt: Ein 5-Minuten-Takt verliert
Spitzen. Jeder Zustandswechsel einer gewählten Entität wird sofort in den
Ringpuffer des Kreises geschrieben; ein 60-s-Takt erledigt Zeitbuchung,
Stundenwechsel und Nachtminimum.
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    COOLDOWN_SEKUNDEN,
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
    EVENT_ALARM,
    LANGSAM_SEKUNDEN,
    PUBLISH_SEKUNDEN,
    STORE_VERSION,
    TICK_SEKUNDEN,
)
from .core.model import STATES, HouseConfig, KreisConfig, WatchConfig, worst_state
from .core.rules import HAUS, HouseWatch, KreisWatch
from .core.tracker import ALARM, ENTWARNUNG, AlarmTracker, Event as TrackerEvent
from .notify import async_ha_meldung, async_push

_LOGGER = logging.getLogger(__name__)

# Bewusst ohne Typ-Parameter: ConfigEntry ist erst ab HA 2024 generisch.
StromWachtConfigEntry = ConfigEntry


def _setting(entry: ConfigEntry, key: str, default=None):
    """Optionen schlagen Konfiguration — Optionen lassen sich live ändern."""
    return entry.options.get(key, entry.data.get(key, default))


def _zahl(raw, default: float | None = None) -> float | None:
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _kreise_aus_entry(entry: ConfigEntry) -> list[KreisConfig]:
    """Kreise aus den Optionen; doppelte Namen bekommen einen Zusatz."""
    out: list[KreisConfig] = []
    gesehen: set[str] = set()
    for nr, daten in enumerate(_setting(entry, CONF_KREISE, []) or []):
        if not isinstance(daten, dict) or not daten.get(CONF_P):
            continue
        name = str(daten.get(CONF_NAME) or f"Kreis {nr + 1}").strip()
        basis, nr2 = name, 2
        while name.lower() in gesehen:
            name = f"{basis} {nr2}"
            nr2 += 1
        gesehen.add(name.lower())
        out.append(
            KreisConfig(
                name=name,
                p_entity=daten[CONF_P],
                i_entity=daten.get(CONF_I) or None,
                u_entity=daten.get(CONF_U) or None,
                max_a=_zahl(daten.get(CONF_MAX_A)),
                dauerlauf_h=_zahl(daten.get(CONF_DAUERLAUF_H), DEFAULT_DAUERLAUF_H),
                r_ohm=_zahl(daten.get(CONF_R_OHM), DEFAULT_R_OHM),
                regeln_aus=frozenset(daten.get(CONF_REGELN_AUS) or []),
            )
        )
    return out


def _haus_aus_entry(entry: ConfigEntry) -> HouseConfig | None:
    entity = _setting(entry, CONF_HAUS_ENTITY)
    if not entity:
        return None
    # „Zähler-Check“ bleibt standardmäßig aus: Misst der Zähler den Netzaustausch
    # (negativ bei Einspeisung), würde die Regel ständig anschlagen. Wer sie
    # braucht, wählt sie unter Optionen ausdrücklich ab (Default = aus).
    return HouseConfig(
        p_entity=entity,
        regeln_aus=frozenset(_setting(entry, CONF_HAUS_REGELN_AUS, ["zaehler"]) or []),
    )


def _global_aus_entry(entry: ConfigEntry) -> WatchConfig:
    return WatchConfig(
        sensitivity=_zahl(_setting(entry, CONF_SENSITIVITY), DEFAULT_SENSITIVITY) or DEFAULT_SENSITIVITY,
        baseline_days=int(_zahl(_setting(entry, CONF_BASELINE_DAYS), DEFAULT_BASELINE_DAYS) or DEFAULT_BASELINE_DAYS),
    )


def _ruhe_aus_entry(entry: ConfigEntry) -> tuple[int, int]:
    von = int(_zahl(_setting(entry, CONF_RUHE_VON), DEFAULT_RUHE[0]) or 0)
    bis = int(_zahl(_setting(entry, CONF_RUHE_BIS), DEFAULT_RUHE[1]) or 0)
    return von % 24, bis % 24


class StromWachtCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Hält die Wächter, bewertet und verteilt die Meldungen."""

    def __init__(self, hass: HomeAssistant, entry: StromWachtConfigEntry) -> None:
        self.entry = entry
        self.gcfg = _global_aus_entry(entry)
        self.kreise: dict[str, KreisWatch] = {}
        self._zuordnung: dict[str, tuple[str, str]] = {}  # entity_id → (Kreis, Größe)
        for cfg in _kreise_aus_entry(entry):
            watch = KreisWatch(cfg, self.gcfg)
            self.kreise[cfg.name] = watch
            for feld, groesse in ((cfg.p_entity, "p"), (cfg.i_entity, "i"), (cfg.u_entity, "u")):
                if feld:
                    self._zuordnung[feld] = (cfg.name, groesse)

        haus_cfg = _haus_aus_entry(entry)
        self.haus: HouseWatch | None = HouseWatch(haus_cfg, self.gcfg) if haus_cfg else None
        self._haus_entity = haus_cfg.p_entity if haus_cfg else None
        self.notify_service: str | None = _setting(entry, CONF_NOTIFY) or None

        self.tracker = AlarmTracker(COOLDOWN_SEKUNDEN, quiet=_ruhe_aus_entry(entry))
        self._gemeldet: dict = {}  # letzte an HA gemeldete Meldungen
        self._store = Store(hass, STORE_VERSION, f"{DOMAIN}_{entry.entry_id}")
        self._saved_stand: tuple | None = None
        self._unsub: list = []
        self._melden: set = set()  # laufende Benachrichtigungs-Tasks
        self._haus_zeiten: deque = deque(maxlen=10)
        self.haus_langsam = False
        self._last_publish = None
        self._last_eval = None  # Zeit der letzten Bewertung (Doppel-Runden-Schutz)
        self._last_sig: tuple | None = None
        self._unbekannt: set = set()  # Entitäten mit unlesbarem Wert (einmalige Warnung)

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=TICK_SEKUNDEN),
        )

    # ------------------------------------------------------------------
    # Start / Stopp / Persistenz
    # ------------------------------------------------------------------

    async def async_start(self) -> None:
        """Baselines laden und auf Zustandswechsel der Sensoren lauschen."""
        try:
            data = await self._store.async_load()
        except Exception:  # noqa: BLE001 — kaputter Store darf die Integration nicht blockieren
            _LOGGER.exception("StromWacht-Baselines konnten nicht geladen werden")
            data = None
        self._importieren(data)
        self._saved_stand = self._stand()

        ziele = list(self._zuordnung)
        if self._haus_entity and self._haus_entity not in ziele:
            ziele.append(self._haus_entity)
        if ziele:
            self._unsub.append(
                async_track_state_change_event(self.hass, ziele, self._on_change)
            )
            # Der Listener sieht nur künftige Wechsel — nach einem Neustart
            # müssen die schon vorhandenen Werte einmal gelesen werden.
            for entity_id in ziele:
                state = self.hass.states.get(entity_id)
                if state is not None:
                    self._verarbeiten(state)

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsub:
            unsub()
        self._unsub = []
        for task in self._melden:
            task.cancel()
        self._melden = set()

    def _importieren(self, data) -> None:
        if not isinstance(data, dict):
            return
        kreise = data.get("kreise")
        if isinstance(kreise, dict):
            for name, watch in self.kreise.items():
                watch.import_(kreise.get(name))
        if self.haus:
            self.haus.import_(data.get("haus"))

    def _stand(self) -> tuple:
        """Lernstand aller Wächter — ändert sich nur bei Stunden- oder Nachtwechsel."""
        stand = tuple((w.closed_hours, len(w.night_mins)) for w in self.kreise.values())
        if self.haus:
            stand += ((self.haus.closed_nights, len(self.haus.night_mins)),)
        return stand

    async def async_save_now(self) -> None:
        """Baselines sofort sichern (vor Reload und Entladen)."""
        try:
            await self._store.async_save(self._export())
            self._saved_stand = self._stand()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("StromWacht-Baselines konnten nicht gespeichert werden")

    def _export(self) -> dict:
        return {
            "version": STORE_VERSION,
            "kreise": {name: watch.export() for name, watch in self.kreise.items()},
            "haus": self.haus.export() if self.haus else None,
        }

    # ------------------------------------------------------------------
    # Ereignisgetriebene Erfassung
    # ------------------------------------------------------------------

    @callback
    def _on_change(self, event: Event) -> None:
        changed = False
        states = event.data.get("changed")
        if states is None:  # ältere HA-Versionen
            states = [event.data["new_state"]] if event.data.get("new_state") else []
        for state in states:
            if self._verarbeiten(state):
                changed = True
        if changed:
            now = dt_util.now()
            ereignisse = self._runde(now)
            self._publish(now, force=any(art == ALARM for art, _ in ereignisse))

    def _verarbeiten(self, state) -> bool:
        if state is None or getattr(state, "state", None) is None:
            return False
        try:
            # Geräte melden teils „12,5“ oder „12.5 W“ — beides normalisieren.
            wert = float(str(state.state).replace(",", ".").split()[0])
        except (ValueError, TypeError, IndexError):
            if state.entity_id not in self._unbekannt:
                self._unbekannt.add(state.entity_id)
                _LOGGER.warning(
                    "StromWacht: Wert von %s ist nicht lesbar (%r) – Messwert übersprungen",
                    state.entity_id,
                    state.state,
                )
            return False  # unavailable/unknown: läuft über die Verfallszeit ab
        self._unbekannt.discard(state.entity_id)
        last = state.last_updated
        now = last if last.tzinfo else last.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        now = dt_util.as_local(now)

        if state.entity_id == self._haus_entity:
            self.haus.feed_house(now, wert)
            self._haus_zeiten.append(now)
            return True

        ziel = self._zuordnung.get(state.entity_id)
        if ziel is None:
            return False
        name, groesse = ziel
        self.kreise[name].feed(now, **{groesse: wert})
        if groesse == "p" and self.haus:
            self.haus.feed_plug(name, now, wert)
        return True

    def _haus_ist_langsam(self) -> bool:
        """75. Perzentil der Abstände über der Grenze → träg.

        Ein Perzentil statt des Medians: Nach einem Reconnect folgen oft
        mehrere schnelle Updates, die einen eigentlich trägen Zähler
        nicht „schnell“ aussehen lassen dürfen.
        """
        zeiten = list(self._haus_zeiten)
        if len(zeiten) < 4:
            return False
        abstaende = sorted(
            (b - a).total_seconds() for a, b in zip(zeiten, zeiten[1:])
        )
        return abstaende[int(len(abstaende) * 0.75)] > LANGSAM_SEKUNDEN

    # ------------------------------------------------------------------
    # Bewertung
    # ------------------------------------------------------------------

    @callback
    def _runde(self, now) -> list[TrackerEvent]:
        """Alle Wächter bewerten. Liefert neue, verschärfte oder verschwundene Meldungen."""
        # Der 60-s-Takt und Zustandswechsel können dicht beieinander liegen;
        # die Bewertung ist teuer genug, dass zweimal pro Sekunde nicht nötig ist.
        if self._last_eval is not None and (now - self._last_eval).total_seconds() < 5:
            return []
        self._last_eval = now
        befunde = []
        for watch in self.kreise.values():
            befunde += watch.tick(now)
        if self.haus:
            self.haus_langsam = self._haus_ist_langsam()
            befunde += self.haus.tick(now, slow=self.haus_langsam)

        wechsel = self._wechsel(befunde)
        pushes = self.tracker.update(befunde, now) + self.tracker.flush(now)
        for art, f in wechsel:
            self.hass.bus.async_fire(
                EVENT_ALARM,
                {
                    "typ": art,
                    "kreis": f.kreis,
                    "regel": f.regel,
                    "stufe": f.state,
                    "meldung": f.message,
                    "tipp": f.tipp,
                    "seit": f.seit.isoformat(),
                },
            )
        if wechsel or pushes:
            task = self.hass.async_create_task(self._async_melden(wechsel, pushes))
            self._melden.add(task)
            task.add_done_callback(self._melden.discard)
        return wechsel

    def _wechsel(self, befunde: list) -> list[TrackerEvent]:
        """Neue, verschärfte oder verschwundene Meldungen — unabhängig von der Ruhezeit.

        Ereignis und dauerhafte HA-Meldung entstehen sofort; nur der Push
        wartet über den Tracker das Ende der Ruhezeit ab.
        """
        aktuell = {f.key: f for f in befunde}
        wechsel: list[TrackerEvent] = []
        for key, f in aktuell.items():
            alt = self._gemeldet.get(key)
            if alt is None or STATES.index(f.state) > STATES.index(alt.state):
                wechsel.append((ALARM, f))
        for key, alt in self._gemeldet.items():
            if key not in aktuell:
                wechsel.append((ENTWARNUNG, alt))
        self._gemeldet = aktuell
        return wechsel

    async def _async_melden(
        self, wechsel: list[TrackerEvent], pushes: list[TrackerEvent]
    ) -> None:
        for art, f in wechsel:
            try:
                await async_ha_meldung(self.hass, f, art)
            except Exception:  # noqa: BLE001 — eine Meldung darf die Bewertung nie stoppen
                _LOGGER.exception("StromWacht-HA-Meldung fehlgeschlagen: %s", f.key)
        for art, f in pushes:
            try:
                await async_push(self.hass, f, art, self.notify_service)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("StromWacht-Push fehlgeschlagen: %s", f.key)

    async def _async_update_data(self) -> dict[str, Any]:
        now = dt_util.now()
        self._runde(now)
        if self._stand() != self._saved_stand:
            await self.async_save_now()
        return self._daten()

    @callback
    def _publish(self, now, force: bool = False) -> None:
        """Entitäten schreiben: Meldungswechsel sofort, Live-Werte gedrosselt."""
        sig = tuple(sorted((f.key, f.state) for f in self.tracker.active.values()))
        if not force and sig == self._last_sig:
            if self._last_publish is not None and (now - self._last_publish).total_seconds() < PUBLISH_SEKUNDEN:
                return
        self._last_sig = sig
        self._last_publish = now
        self.async_set_updated_data(self._daten())

    def _daten(self) -> dict[str, Any]:
        aktiv = list(self.tracker.active.values())
        kreise = {}
        for name, watch in self.kreise.items():
            befunde = [f for f in aktiv if f.kreis == name]
            kreise[name] = {"findings": befunde, "stufe": worst_state(befunde), "watch": watch}
        haus = None
        if self.haus:
            befunde = [f for f in aktiv if f.kreis == HAUS]
            haus = {
                "findings": befunde,
                "stufe": worst_state(befunde),
                "watch": self.haus,
                "langsam": self.haus_langsam,
            }
        return {"kreise": kreise, "haus": haus, "stufe": self.tracker.worst, "befunde": aktiv}
