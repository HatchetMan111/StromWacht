"""Regeln für Kreise (Steckdosen) und das Haus — deterministisch, ohne HA-Importe.

Absolute Regeln (Grenzwerte, Kurzlauf, Dauerläufer) greifen ab der ersten Minute.
Gelernte Regeln (Stundenenergie, Sprünge und Zyklen gegen die Baseline,
Nachtminimum) brauchen mindestens drei Tage Daten und melden vorher nichts.
"""
from __future__ import annotations

import statistics
from collections import deque
from datetime import datetime, timedelta

from .baseline import HourBaseline
from .model import (
    KRITISCH,
    U_MAX,
    U_MIN,
    WARNUNG,
    Finding,
    HouseConfig,
    KreisConfig,
    WatchConfig,
)

GRENZ_SEKUNDEN = 60     # so lange muss ein Grenzwert am Stück überschritten sein
STALE_SEKUNDEN = 900    # danach gilt ein Messwert als veraltet
STICH_PROBE = 5         # aufeinanderfolgende Minuten-Ticks für Spitze und Rest
ZAEHLER_TICKS = 10      # Minuten für die Zähler-Plausibilität
NACHT_VON, NACHT_BIS = 2, 5
HAUS = "Haus"

TIPP = {
    "spannung": (
        "Andere Steckdose im Haus vergleichen: Nur hier auffällig → Stecker, "
        "Kupplung und Klemmen dieses Kreises prüfen lassen. Im ganzen Haus "
        "auffällig → Verteilnetzbetreiber kontaktieren."
    ),
    "ueberstrom": (
        "Last sofort reduzieren. Passen Leitung und Stecker zur Last? Große "
        "Lasten nicht über Mehrfachsteckdosen, Kreis vom Elektriker prüfen lassen."
    ),
    "spruenge": (
        "Welches Gerät schaltet hier so oft? Relais, Thermostat und den "
        "Anlaufstrom des Motors prüfen (Startkondensator)."
    ),
    "zyklen": (
        "Häufiges Ein- und Ausschalten: Thermostat, Drucksensor oder Füllstand "
        "prüfen. Kurzlauf verschleißt Kompressor und Relais."
    ),
    "kurzlauf": (
        "Gerät taktet: Thermostat, Relais oder Verdichter prüfen – am Gerät "
        "lauschen, ob es ständig neu startet."
    ),
    "dauerlauf": (
        "Läuft das Gerät wirklich noch, oder klebt ein Relais bzw. der "
        "Kompressor? Gerät abfühlen (heiß?) und Lüftung prüfen."
    ),
    "nachtminimum": (
        "Was läuft nachts neu oder dauernd? Netzteil, Lüfter, Display, "
        "Standby-Fehler eines Geräts."
    ),
    "stundenenergie_mehr": (
        "Gerät prüfen: Steigender Verbrauch bei gleicher Aufgabe heißt meist "
        "steigende Reibung – Filter, Lager, Verdichter, Kalk."
    ),
    "stundenenergie_weniger": (
        "Läuft das Gerät überhaupt noch? Kühlung, Heizung oder Pumpe kontrollieren."
    ),
    "zuleitung": (
        "Stecker, Kupplung und Mehrfachsteckdose dieses Kreises prüfen (warm?). "
        "Die Messung ist experimentell – im Zweifel Elektriker."
    ),
    "haus_spitze": (
        "Welche große Last läuft gerade? Heizstab, Durchlauferhitzer, defektes "
        "Gerät – gezielt ausschalten und beobachten."
    ),
    "haus_nachtminimum": (
        "Was läuft nachts neu oder dauernd? Unbekannten Verbraucher über den "
        "Zähler eingrenzen."
    ),
    "rest": (
        "Ein Verbraucher außerhalb der Steckdosen zieht mehr als sonst: neue "
        "Geräte, Heizband, Warmwasser-Zirkulation – oder ein Fehler in einer Leitung."
    ),
    "zaehler": (
        "Lesekopf und Zähler prüfen. Misst der Sensor den Hausverbrauch oder den "
        "Netzaustausch? Bei eigener PV ist die Abweichung normal."
    ),
}


def _trim(times: deque, now: datetime, seconds: float) -> None:
    while times and (now - times[0]).total_seconds() > seconds:
        times.popleft()


def _fresh(ts: datetime | None, now: datetime) -> bool:
    return ts is not None and (now - ts).total_seconds() <= STALE_SEKUNDEN


def _night_alert(mins: deque) -> tuple[bool, float]:
    """Vergleicht die letzte Nacht mit den davor: (auffällig, übliches Minimum)."""
    hist = list(mins)[:-1]
    if len(hist) < 3:
        return False, 0.0
    median = statistics.median(hist)
    return mins[-1] > median + max(5.0, 0.5 * abs(median)), median


class KreisWatch:
    """Überwacht eine Steckdose (Leistung, optional Strom und Spannung)."""

    def __init__(self, cfg: KreisConfig, gcfg: WatchConfig | None = None) -> None:
        self.cfg = cfg
        self.g = gcfg or WatchConfig()
        cap = 60 * self.g.baseline_days
        self._energy = HourBaseline(cap, min_samples=3)
        self._jumps = HourBaseline(cap, min_samples=3)
        self._cycles = HourBaseline(cap, min_samples=3)
        self.night_mins: deque[float] = deque(maxlen=self.g.baseline_days)
        self.closed_hours = 0

        # (Strom, Spannung), eine Messung pro Minute = 24 h
        self._minute: deque[tuple[float, float]] = deque(maxlen=1440)
        self._jump_times: deque[datetime] = deque()
        self._cycle_times: deque[datetime] = deque()
        self._short_runs: deque[datetime] = deque()
        self._i_hist: deque[tuple[datetime, float]] = deque(maxlen=15)

        self.p: float | None = None
        self.i: float | None = None
        self.u: float | None = None
        self._p_ts: datetime | None = None
        self._i_ts: datetime | None = None
        self._u_ts: datetime | None = None
        self._last_ts: datetime | None = None
        self._cur_hour: datetime | None = None
        self._hour_wh = 0.0
        self._hour_observed = 0.0

        self._on = False
        self._on_since: datetime | None = None
        self._run_peak = 0.0
        self._run_since: datetime | None = None
        self._u_bad_since: datetime | None = None
        self._i_bad_since: datetime | None = None
        self._last_jump: datetime | None = None
        self._minute_ts: datetime | None = None
        self._r_next: datetime | None = None
        self._r_bad = 0
        self._r_since: datetime | None = None
        self.r_ohm: float | None = None
        self.r_leerlauf_v: float | None = None
        self.r_hub_a: float | None = None

        self._night_date = None
        self._night_min = float("inf")
        self._night_observed = 0.0
        self._timed: dict[str, tuple[Finding, datetime]] = {}

    @property
    def lernt_noch(self) -> bool:
        """True, solange die gelernten Regeln noch keine Basis haben."""
        return self.closed_hours < 3

    @property
    def spruenge(self) -> int:
        """Gezählte Stromsprünge der letzten zwei Stunden."""
        return len(self._jump_times)

    # ------------------------------------------------------------------
    # Eingang
    # ------------------------------------------------------------------

    def feed(
        self,
        now: datetime,
        p: float | None = None,
        i: float | None = None,
        u: float | None = None,
    ) -> list[Finding]:
        """Messwert aufnehmen (ereignisgetrieben) und alle aktiven Meldungen liefern."""
        self._advance(now, p=p, i=i, u=u)
        return self.findings(now)

    def tick(self, now: datetime) -> list[Finding]:
        """Minuten-Takt ohne neuen Messwert: Zeitbuchung, Stundenwechsel, Nachtminimum."""
        self._advance(now)
        return self.findings(now)

    def _advance(
        self,
        now: datetime,
        p: float | None = None,
        i: float | None = None,
        u: float | None = None,
    ) -> None:
        last = self._last_ts
        if last is not None and now < last:
            # Der Takt war schon weiter als der Zeitstempel dieses Werts (verzögerte
            # Lieferung): Wert übernehmen, aber die Zeitachse nicht zurückdrehen —
            # sonst bliebe bei selten sendenden Steckdosen ein Alarm stehen.
            now = last
        dt = 0.0
        if last is not None:
            dt = (now - last).total_seconds()
            if dt > STALE_SEKUNDEN:
                # Lücke (Gerät offline, HA-Neustart): Timer und Muster dürfen
                # nicht über die Lücke hinweg weiterlaufen.
                self._on = False
                self._run_peak = 0.0
                self._run_since = None
                self._u_bad_since = None
                self._i_bad_since = None
                self._i_hist.clear()
                self._night_date = None
            # Strom fließt mit dem letzten bekannten Wert bis zum neuen
            # Zeitpunkt; nach einer Lücke wird nichts mehr angesetzt. Die
            # Beobachtungszeit zählt auch über den Stundenwechsel hinweg, damit
            # der Rollover (0,5–1,5 h) die Stunde sauber als unvollständig
            # verwerfen kann — sonst ginge sie ganz verloren.
            if dt <= STALE_SEKUNDEN and self.p is not None:
                self._hour_wh += self.p * dt / 3600
                self._hour_observed += dt
        self._last_ts = now
        if p is not None:
            self.p = max(float(p), 0.0)
            self._p_ts = now
        if i is not None:
            self.i = float(i)
            self._i_ts = now
        if u is not None:
            self.u = float(u)
            self._u_ts = now

        self._rollover(now)
        if _fresh(self._p_ts, now):
            self._track_power(now, dt)
        else:
            # Keine Leistungsmessung (mehr): Laufzeiten nicht weiterlaufen lassen
            self._on = False
            self._run_peak = 0.0
            self._run_since = None
        if i is not None:
            self._track_current(now)
        self._track_minute(now)

    # ------------------------------------------------------------------
    # Stundenwechsel: Energie und Zähler der abgelaufenen Stunde werten
    # ------------------------------------------------------------------

    def _rollover(self, now: datetime) -> None:
        hour_start = now.replace(minute=0, second=0, microsecond=0)
        cur = self._cur_hour
        if cur is not None and hour_start > cur:
            # Lücken (Neustart, Uhrumstellung) ergeben keine vollständige Stunde
            if 0.5 <= (hour_start - cur).total_seconds() / 3600 <= 1.5:
                self._close_hour(cur, hour_start)
            self._hour_wh = 0.0
            self._hour_observed = 0.0
        self._cur_hour = hour_start

    def _close_hour(self, prev: datetime, now: datetime) -> None:
        if self._hour_observed < 0.9 * 3600:
            return  # nicht vollständig beobachtet
        self.closed_hours += 1
        name = self.cfg.name

        if self.cfg.regel_aktiv("stundenenergie"):
            wh = self._hour_wh
            score = self._energy.add_and_score(
                prev.hour, round(wh, 3), self.g.sensitivity, floor=5.0
            )
            if score.n and score.median >= 5.0 and score.z >= self.g.sensitivity:
                mehr = wh > score.median
                state = KRITISCH if score.z >= 2 * self.g.sensitivity else WARNUNG
                self._timed["stundenenergie"] = (
                    Finding(
                        name,
                        "stundenenergie",
                        state,
                        f"{wh:.0f} Wh in der Stunde {prev:%H}–{now:%H} Uhr, "
                        f"üblich {score.median:.0f} Wh (± {score.spread:.0f}).",
                        TIPP["stundenenergie_mehr" if mehr else "stundenenergie_weniger"],
                        now,
                        round(wh, 1),
                    ),
                    now + timedelta(hours=1),
                )

        self._score_counter(
            self._jumps, "spruenge", "Stromsprünge", prev, now, self._jump_times
        )
        self._score_counter(
            self._cycles, "zyklen", "Schaltzyklen", prev, now, self._cycle_times
        )

    def _score_counter(
        self,
        baseline: HourBaseline,
        regel: str,
        label: str,
        prev: datetime,
        now: datetime,
        times: deque,
    ) -> None:
        """Zähler der abgelaufenen Stunde gegen dieselbe Stunde der Vortage werten."""
        if not self.cfg.regel_aktiv(regel):
            return
        count = sum(1 for t in times if prev <= t < now)
        score = baseline.add_and_score(prev.hour, float(count), self.g.sensitivity)
        if score.n and score.z >= self.g.sensitivity and count >= 3 and count > score.median:
            self._timed[regel] = (
                Finding(
                    self.cfg.name,
                    regel,
                    WARNUNG,
                    f"{count} {label} in der Stunde {prev:%H}–{now:%H} Uhr, "
                    f"üblich {score.median:.0f} (± {score.spread:.0f}).",
                    TIPP[regel],
                    now,
                    float(count),
                ),
                now + timedelta(hours=1),
            )

    # ------------------------------------------------------------------
    # Mustererkennung
    # ------------------------------------------------------------------

    def _track_power(self, now: datetime, dt: float) -> None:
        p = self.p
        on_w = self.cfg.on_w

        # Ein-/Ausschaltzyklen mit Hysterese
        if self._on:
            if p < on_w * 0.5:
                self._on = False
                dauer = (now - self._on_since).total_seconds()
                if dauer < 60 and self._run_peak >= self.cfg.zyklus_min_w:
                    self._short_runs.append(now)
                self._run_peak = 0.0
            else:
                self._run_peak = max(self._run_peak, p)
        elif p >= on_w:
            self._on = True
            self._on_since = now
            self._run_peak = p
            self._cycle_times.append(now)

        # Dauerläufer: durchgehend über der Schwelle. Ohne Hysterese nach
        # unten — ein Gerät, das um die Schwelle pendelt (60 W bei 100 W
        # Schwelle), darf keinen endlosen „Dauerläufer seit X h“ erzeugen.
        dauerlauf_w = self.cfg.dauerlauf_w
        if dauerlauf_w > 0 and p >= dauerlauf_w:
            if self._run_since is None:
                self._run_since = now
        elif dauerlauf_w > 0:
            self._run_since = None

        # Nachtminimum (02–05 Uhr), Abdeckung in Sekunden statt Ticks
        if NACHT_VON <= now.hour < NACHT_BIS:
            if self._night_date != now.date():
                self._night_date = now.date()
                self._night_min = float("inf")
                self._night_observed = 0.0
            self._night_min = min(self._night_min, p)
            self._night_observed += dt
        elif self._night_date is not None:
            self._close_night(now)

        _trim(self._cycle_times, now, 2 * 3600)
        _trim(self._jump_times, now, 2 * 3600)

    def _close_night(self, now: datetime) -> None:
        self._night_date = None
        beobachtet, minimum = self._night_observed, self._night_min
        self._night_observed = 0.0
        if beobachtet < 3600 or minimum == float("inf"):
            return  # zu wenig Daten in der Nacht
        self.night_mins.append(minimum)
        if not self.cfg.regel_aktiv("nachtminimum"):
            return
        alert, median = _night_alert(self.night_mins)
        if alert:
            self._timed["nachtminimum"] = (
                Finding(
                    self.cfg.name,
                    "nachtminimum",
                    WARNUNG,
                    f"Nachtminimum {minimum:.0f} W statt üblich {median:.0f} W.",
                    TIPP["nachtminimum"],
                    now,
                    round(minimum, 1),
                ),
                now + timedelta(hours=20),
            )

    def _track_current(self, now: datetime) -> None:
        self._i_hist.append((now, self.i))
        # Sprung: Vergleich mit dem Wert von vor rund zwei Sekunden. Bei
        # selten meldenden Steckdosen ist der älteste Wert im Puffer weit weg
        # — dann ist jede Änderung ein „Sprung“, deshalb erst ab ~1 Hz bewerten.
        ref = None
        ref_ts = None
        grenze = now - timedelta(seconds=1.5)
        for ts, value in self._i_hist:
            if ts > grenze:
                break
            ref = value
            ref_ts = ts
        # Nur bewerten, wenn tatsächlich ein ~1 Hz vorliegender Referenzwert
        # existiert; bei langsam meldenden Steckdosen (z. B. alle 10 s) ist
        # jede Änderung sonst ein falscher „Sprung“.
        if ref is None or ref_ts is None:
            return
        if (now - ref_ts).total_seconds() > 5:
            return
        if self.i - ref < self.cfg.sprung_a:
            return
        # Ein einzelner Anlauf darf nicht mehrfach gezählt werden, während das
        # Vergleichsfenster über die Flanke wandert.
        if self._last_jump is None or (now - self._last_jump).total_seconds() >= 5:
            self._jump_times.append(now)
            self._last_jump = now

    def _track_minute(self, now: datetime) -> None:
        if self._minute_ts is not None and (now - self._minute_ts).total_seconds() < 60:
            return
        if not (_fresh(self._i_ts, now) and _fresh(self._u_ts, now)):
            return
        self._minute.append((self.i, self.u))
        self._minute_ts = now

    def _eval_widerstand(self, now: datetime) -> None:
        if self._r_next is not None and now < self._r_next:
            return
        self._r_next = now + timedelta(minutes=5)
        pts = list(self._minute)
        if len(pts) < 20:
            self._r_reset()
            return
        hub = max(i for i, _ in pts) - min(i for i, _ in pts)
        self.r_hub_a = round(hub, 2)
        if hub < self.cfg.r_min_hub_a:
            # Lasthub zu klein: Die Spannungsunschärfe der Steckdose wäre
            # größer als das Signal.
            self._r_reset()
            return
        n = len(pts)
        mi = sum(i for i, _ in pts) / n
        mu = sum(u for _, u in pts) / n
        cov = sum((i - mi) * (u - mu) for i, u in pts)
        var = sum((i - mi) ** 2 for i, _ in pts)
        if var <= 1e-9:
            self._r_reset()
            return
        slope = cov / var  # V pro A; gesunde Zuleitung: Last zieht die Spannung runter
        self.r_ohm = round(max(-slope, 0.0), 3)
        self.r_leerlauf_v = round(mu - slope * mi, 1)
        if (
            self.cfg.regel_aktiv("zuleitung")
            and self.cfg.r_ohm
            and self.r_ohm >= self.cfg.r_ohm
        ):
            self._r_bad += 1
            if self._r_since is None:
                self._r_since = now
        else:
            self._r_bad = 0
            self._r_since = None

    def _r_reset(self) -> None:
        self.r_ohm = None
        self.r_leerlauf_v = None
        self.r_hub_a = None  # sonst zeigt die Entität den Hub des alten Fensters
        self._r_bad = 0
        self._r_since = None

    # ------------------------------------------------------------------
    # Meldungen
    # ------------------------------------------------------------------

    def findings(self, now: datetime) -> list[Finding]:
        out: list[Finding] = []
        name = self.cfg.name
        aktiv = self.cfg.regel_aktiv
        self._eval_widerstand(now)

        for regel, (finding, until) in self._timed.items():
            if now <= until:
                out.append(finding)
        self._timed = {k: v for k, v in self._timed.items() if now <= v[1]}

        # A – Spannungsgrenze (EN 50160: 230 V ± 10 %)
        if aktiv("spannung") and _fresh(self._u_ts, now):
            if self.u < U_MIN or self.u > U_MAX:
                if self._u_bad_since is None:
                    self._u_bad_since = now
                elif (now - self._u_bad_since).total_seconds() >= GRENZ_SEKUNDEN:
                    art = "zu niedrig" if self.u < U_MIN else "zu hoch"
                    out.append(
                        Finding(
                            name,
                            "spannung",
                            KRITISCH,
                            f"Spannung {art}: {self.u:.0f} V "
                            f"(erlaubt {U_MIN:.0f}–{U_MAX:.0f} V).",
                            TIPP["spannung"],
                            self._u_bad_since,
                            round(self.u, 1),
                        )
                    )
            else:
                self._u_bad_since = None
        else:
            self._u_bad_since = None

        # B – Stromgrenzwert
        if aktiv("ueberstrom") and self.cfg.max_a and _fresh(self._i_ts, now):
            if self.i > self.cfg.max_a:
                if self._i_bad_since is None:
                    self._i_bad_since = now
                elif (now - self._i_bad_since).total_seconds() >= GRENZ_SEKUNDEN:
                    out.append(
                        Finding(
                            name,
                            "ueberstrom",
                            KRITISCH,
                            f"Strom {self.i:.1f} A über dem Grenzwert "
                            f"{self.cfg.max_a:.0f} A.",
                            TIPP["ueberstrom"],
                            self._i_bad_since,
                            round(self.i, 1),
                        )
                    )
            elif self.i < self.cfg.max_a * 0.95:
                self._i_bad_since = None
        else:
            self._i_bad_since = None

        # E – Dauerläufer
        if (
            aktiv("dauerlauf")
            and self.cfg.dauerlauf_h
            and self._run_since is not None
            and _fresh(self._p_ts, now)
        ):
            stunden = (now - self._run_since).total_seconds() / 3600
            if stunden >= self.cfg.dauerlauf_h:
                out.append(
                    Finding(
                        name,
                        "dauerlauf",
                        WARNUNG,
                        f"Seit {stunden:.1f} h dauerhaft über "
                        f"{self.cfg.dauerlauf_w:.0f} W (aktuell {self.p:.0f} W).",
                        TIPP["dauerlauf"],
                        self._run_since,
                        round(self.p, 1),
                    )
                )

        # D – Kurzlauf (absolut, rollierendes Stundenfenster)
        _trim(self._short_runs, now, 3600)
        if aktiv("kurzlauf") and len(self._short_runs) >= max(2, self.cfg.kurzlauf_n):
            out.append(
                Finding(
                    name,
                    "kurzlauf",
                    WARNUNG,
                    f"{len(self._short_runs)} kurze Läufe unter 1 min "
                    "in der letzten Stunde.",
                    TIPP["kurzlauf"],
                    self._short_runs[0],
                    float(len(self._short_runs)),
                )
            )

        # H – Zuleitungswiderstand (experimentell): drei Messungen am Stück
        # über der Grenze, damit eine einzelne unrunde Minute nicht Alarm schlägt.
        if self._r_bad >= 3 and self.r_ohm is not None:
            out.append(
                Finding(
                    name,
                    "zuleitung",
                    WARNUNG,
                    f"Zuleitungswiderstand ca. {self.r_ohm:.2f} Ω über der Grenze "
                    f"{self.cfg.r_ohm:.2f} Ω (Lasthub {self.r_hub_a:.0f} A) "
                    "– experimentell.",
                    TIPP["zuleitung"],
                    self._r_since,
                    self.r_ohm,
                )
            )

        return out

    # ------------------------------------------------------------------
    # Persistenz: gelernte Baselines über Neustarts retten
    # ------------------------------------------------------------------

    def export(self) -> dict:
        return {
            "version": 1,
            "energy": self._energy.export(),
            "jumps": self._jumps.export(),
            "cycles": self._cycles.export(),
            "nacht": [float(v) for v in self.night_mins],
            "closed_hours": self.closed_hours,
        }

    def import_(self, data) -> None:
        if not isinstance(data, dict):
            return
        self._energy.import_(data.get("energy"))
        self._jumps.import_(data.get("jumps"))
        self._cycles.import_(data.get("cycles"))
        nacht = data.get("nacht")
        if isinstance(nacht, (list, tuple)):
            for v in nacht:
                try:
                    self.night_mins.append(float(v))
                except (TypeError, ValueError):
                    continue
        stunden = data.get("closed_hours")
        if isinstance(stunden, int) and not isinstance(stunden, bool) and stunden >= 0:
            self.closed_hours = stunden


class HouseWatch:
    """Überwacht den Haus-Leistungssensor und den Rest außerhalb der Steckdosen."""

    def __init__(self, cfg: HouseConfig, gcfg: WatchConfig | None = None) -> None:
        self.cfg = cfg
        self.g = gcfg or WatchConfig()
        cap = 60 * self.g.baseline_days
        self._power = HourBaseline(cap)
        self._rest = HourBaseline(cap)
        self.night_mins: deque[float] = deque(maxlen=self.g.baseline_days)
        self.closed_nights = 0

        self.p: float | None = None
        self.rest: float | None = None
        self.plugsum: float = 0.0
        self.plugs: dict[str, tuple[datetime, float]] = {}
        self._p_ts: datetime | None = None

        self._night_date = None
        self._night_min = float("inf")
        self._night_observed = 0.0
        self._last_night_ts: datetime | None = None
        self._streak: dict[str, int] = {}
        self._seit: dict[str, datetime] = {}
        self._timed: dict[str, tuple[Finding, datetime]] = {}

    @property
    def lernt_noch(self) -> bool:
        """True, solange die gelernten Regeln noch keine Basis haben."""
        return self.closed_nights < 3

    def feed_house(self, now: datetime, p: float) -> None:
        self.p = max(float(p), 0.0)
        self._p_ts = now

    def feed_plug(self, kreis: str, now: datetime, p: float) -> None:
        self.plugs[kreis] = (now, max(float(p), 0.0))

    def _bump(self, regel: str, now: datetime) -> None:
        self._streak[regel] = self._streak.get(regel, 0) + 1
        self._seit.setdefault(regel, now)

    def _drop(self, regel: str) -> None:
        self._streak[regel] = 0
        self._seit.pop(regel, None)

    def tick(self, now: datetime, slow: bool = False) -> list[Finding]:
        """Minuten-Takt. `slow` = Zähler meldet seltener als alle 30 s."""
        self._timed = {k: v for k, v in self._timed.items() if now <= v[1]}
        out: list[Finding] = [f for f, _ in self._timed.values()]
        if not _fresh(self._p_ts, now):
            # Ohne Hausleistung sind Spitze und Nachtminimum nicht bewertbar.
            # Rest und Zähler-Check tragen die Steckdosen-Updates allein —
            # sie bleiben aktiv, solange frische Plugs da sind.
            self._drop("haus_spitze")
            self._night(now)
            out += self._plugs(now)
            return out

        # Vor dem Zusammenstellen der Liste: ein frisch bewertetes Nachtminimum
        # gehört noch in diesen Takt.
        self._night(now)
        sens = self.g.sensitivity

        # I – Spitze gegen die übliche Leistung dieser Uhrzeit. Ein träger
        # Zähler kann Spitzen gar nicht sehen, die Regel bleibt dann aus.
        if not slow and self.cfg.regel_aktiv("haus_spitze"):
            score = self._power.add_and_score(now.hour, self.p, sens, floor=50.0)
            if score.n and score.z >= sens and self.p > score.median:
                self._bump("haus_spitze", now)
            else:
                self._drop("haus_spitze")
            if self._streak["haus_spitze"] >= STICH_PROBE:
                state = KRITISCH if score.z >= 2 * sens else WARNUNG
                out.append(
                    Finding(
                        HAUS,
                        "haus_spitze",
                        state,
                        f"Hausleistung {self.p:.0f} W, üblich für diese Uhrzeit "
                        f"{score.median:.0f} W (± {score.spread:.0f}).",
                        TIPP["haus_spitze"],
                        self._seit["haus_spitze"],
                        round(self.p, 1),
                    )
                )

        out += self._plugs(now)
        return out

    def _plugs(self, now: datetime) -> list[Finding]:
        """K/L – Steckdosen gegen das Haus. Läuft auch ohne frische Hausleistung."""
        out: list[Finding] = []
        sens = self.g.sensitivity
        # 20 min statt 15: Ein Zähler, der exakt alle 15 min meldet, darf
        # durch den 60-s-Takt nicht ständig aus dem Fenster rutschen.
        frisch = [
            p
            for ts, p in self.plugs.values()
            if (now - ts).total_seconds() <= STALE_SEKUNDEN + 300
        ]
        self.plugsum = sum(frisch)
        if frisch:
            self.rest = (self.p - self.plugsum) if self.p is not None else None
            if self.cfg.regel_aktiv("rest") and self.rest is not None:
                score = self._rest.add_and_score(now.hour, self.rest, sens, floor=0.0)
                if (
                    score.n
                    and score.z >= sens
                    and self.rest - score.median >= self.g.rest_min_delta_w
                ):
                    self._bump("rest", now)
                else:
                    self._drop("rest")
                if self._streak["rest"] >= STICH_PROBE:
                    out.append(
                        Finding(
                            HAUS,
                            "rest",
                            WARNUNG,
                            f"Unvermessener Verbrauch "
                            f"{self.rest - score.median:+.0f} W über dem Üblichen "
                            f"({score.median:.0f} W).",
                            TIPP["rest"],
                            self._seit["rest"],
                            round(self.rest, 1),
                        )
                    )
            else:
                self._drop("rest")
            if self.cfg.regel_aktiv("zaehler"):
                # Nur sinnvoll, wenn das Haus positiv misst (Verbrauch statt
                # Netzaustausch) — bei negativer Hausleistung (Einspeisung)
                # würde die Regel immer anschlagen.
                if self.p is not None and self.p > 0 and self.plugsum > self.p * 1.10 + 50:
                    self._bump("zaehler", now)
                else:
                    self._drop("zaehler")
                if self._streak["zaehler"] >= ZAEHLER_TICKS:
                    out.append(
                        Finding(
                            HAUS,
                            "zaehler",
                            WARNUNG,
                            f"Die Steckdosen melden {self.plugsum:.0f} W, "
                            f"das Haus aber nur {self.p:.0f} W.",
                            TIPP["zaehler"],
                            self._seit["zaehler"],
                            round(self.plugsum, 1),
                        )
                    )
            else:
                self._drop("zaehler")
        else:
            self.rest = None
            self._drop("rest")
            self._drop("zaehler")
        return out

    def _night(self, now: datetime) -> None:
        if NACHT_VON <= now.hour < NACHT_BIS:
            if not _fresh(self._p_ts, now):
                # Ohne Hausleistung ist das Minimum nicht aussagekräftig —
                # den begonnenen Block verwerfen, nicht fortschreiben.
                self._night_date = None
                self._night_observed = 0.0
                self._last_night_ts = None
                return
            if self._night_date != now.date():
                self._night_date = now.date()
                self._night_min = float("inf")
                self._night_observed = 0.0
                self._last_night_ts = None
            if self._last_night_ts is not None:
                dt = (now - self._last_night_ts).total_seconds()
                if dt <= STALE_SEKUNDEN:
                    self._night_observed += dt
            self._last_night_ts = now
            self._night_min = min(self._night_min, self.p)
        elif self._night_date is not None:
            self._close_night(now)

    def _close_night(self, now: datetime) -> None:
        self._night_date = None
        beobachtet, minimum = self._night_observed, self._night_min
        self._night_observed = 0.0
        self._last_night_ts = None
        if beobachtet < 3600 or minimum == float("inf"):
            return  # zu wenig Daten in der Nacht
        self.night_mins.append(minimum)
        self.closed_nights += 1
        if not self.cfg.regel_aktiv("haus_nachtminimum"):
            return
        alert, median = _night_alert(self.night_mins)
        if alert:
            self._timed["haus_nachtminimum"] = (
                Finding(
                    HAUS,
                    "haus_nachtminimum",
                    WARNUNG,
                    f"Nachtminimum der Hausleistung {minimum:.0f} W statt "
                    f"üblich {median:.0f} W.",
                    TIPP["haus_nachtminimum"],
                    now,
                    round(minimum, 1),
                ),
                now + timedelta(hours=20),
            )

    def export(self) -> dict:
        return {
            "version": 1,
            "power": self._power.export(),
            "rest": self._rest.export(),
            "nacht": [float(v) for v in self.night_mins],
            "closed_nights": self.closed_nights,
        }

    def import_(self, data) -> None:
        if not isinstance(data, dict):
            return
        self._power.import_(data.get("power"))
        self._rest.import_(data.get("rest"))
        nacht = data.get("nacht")
        if isinstance(nacht, (list, tuple)):
            for v in nacht:
                try:
                    self.night_mins.append(float(v))
                except (TypeError, ValueError):
                    continue
        naechte = data.get("closed_nights")
        if isinstance(naechte, int) and not isinstance(naechte, bool) and naechte >= 0:
            self.closed_nights = naechte
