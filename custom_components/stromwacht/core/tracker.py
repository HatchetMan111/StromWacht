"""Alarm-Tracker: Cooldown, Ruhezeit, Entwarnung — pur, ohne HA-Importe.

Der Tracker entscheidet, *wann* eine Meldung verschickt wird. Die Regeln
liefern nur den aktuellen Zustand (Liste aktiver Findings).
"""
from __future__ import annotations

from datetime import datetime

from .model import KRITISCH, STATES, Finding, worst_state

ALARM = "alarm"
ENTWARNUNG = "entwarnung"

Event = tuple[str, Finding]


class AlarmTracker:
    def __init__(
        self,
        cooldown_s: float = 3600.0,
        quiet: tuple[int, int] | None = (22, 7),
    ) -> None:
        self.cooldown_s = cooldown_s
        self.quiet = quiet
        self._active: dict[str, Finding] = {}
        self._sent: dict[str, datetime] = {}
        self._pending: dict[str, tuple[str, Finding]] = {}

    @property
    def active(self) -> dict[str, Finding]:
        return dict(self._active)

    @property
    def worst(self) -> str:
        return worst_state(self._active.values())

    def in_quiet(self, now: datetime) -> bool:
        if not self.quiet:
            return False
        start, end = self.quiet
        if start == end:
            return False
        if start > end:  # über Mitternacht, z. B. 22–7
            return now.hour >= start or now.hour < end
        return start <= now.hour < end

    def update(self, findings: list[Finding], now: datetime) -> list[Event]:
        """Neuen Zustand übernehmen. Liefert die Ereignisse, die zu melden sind."""
        events: list[Event] = []
        current = {f.key: f for f in findings}

        for key, f in current.items():
            old = self._active.get(key)
            if old is not None:
                if STATES.index(f.state) > STATES.index(old.state):
                    # Verschärfung (warnung → kritisch): immer sofort,
                    # auch in der Ruhezeit
                    self._pending.pop(key, None)
                    self._sent[key] = now
                    events.append((ALARM, f))
                continue
            # Eine zurückgestellte Entwarnung ist hinfällig, wenn der Alarm zurückkommt
            self._pending.pop(key, None)
            if not self._sent_within(key, now, self.cooldown_s):
                events += self._emit(key, ALARM, f, now)

        for key, old in self._active.items():
            if key in current:
                continue
            if key in self._pending:
                del self._pending[key]  # nie verschickt → still verklungen
            elif (
                self._sent_within(key, now, 24 * 3600)
                and not self._sent_within(key, now, self.cooldown_s)
            ):
                # Nur ein Alarm, der mindestens eine Cooldown-Phase aktiv war,
                # bekommt eine Entwarnung. Sonst erzeugte jedes Flappen zwei
                # Pushes, und die Cooldown-Zeit würde sich verschieben.
                events += self._emit(key, ENTWARNUNG, old, now)

        self._active = current
        events.sort(key=lambda e: -STATES.index(e[1].state))
        return events

    def flush(self, now: datetime) -> list[Event]:
        """Zurückgestellte Meldungen freigeben, sobald die Ruhezeit vorbei ist."""
        if not self._pending or self.in_quiet(now):
            return []
        events: list[Event] = []
        for key, (kind, f) in self._pending.items():
            if kind == ALARM:
                self._sent[key] = now
            events.append((kind, f))
        self._pending.clear()
        events.sort(key=lambda e: -STATES.index(e[1].state))
        return events

    def _sent_within(self, key: str, now: datetime, seconds: float) -> bool:
        last = self._sent.get(key)
        return last is not None and (now - last).total_seconds() < seconds

    def _emit(self, key: str, kind: str, f: Finding, now: datetime) -> list[Event]:
        """Ereignis sofort melden oder in der Ruhezeit zurückstellen."""
        if kind == ALARM and f.state == KRITISCH:
            self._sent[key] = now
            return [(kind, f)]
        if self.in_quiet(now):
            self._pending[key] = (kind, f)
            return []
        if kind == ALARM:
            self._sent[key] = now
        return [(kind, f)]
