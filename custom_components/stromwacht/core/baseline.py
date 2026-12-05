"""Stunden-Baseline: Median und Streuung je Tageszeit.

Übernommen aus der Hausmeister-Engine (HatchetMan111/HausmeisterServer), damit
StromWacht nicht von einer anderen Integration abhängt.
"""
from __future__ import annotations

import statistics
from collections import deque
from dataclasses import dataclass


@dataclass
class Score:
    n: int          # Werte in der Baseline (ohne den aktuellen)
    median: float
    spread: float   # Standardabweichung
    z: float


def z_score(
    value: float,
    median: float,
    spread: float,
    sensitivity: float,
    floor: float = 1.0,
) -> float:
    if spread > 0:
        return round((value - median) / spread, 2)

    # Konstante Historie (pstdev = 0): Ohne Streuung bliebe der Z-Score für
    # immer 0 und selbst drastische Sprünge würden nie auffallen. Jede Änderung
    # über dem Boden zählt deshalb als echte Veränderung — und eine sechsfache
    # Leistung auch entsprechend stärker als eine Verdopplung.
    delta = abs(value - median)
    if delta <= floor:
        return 0.0
    relative = delta / max(abs(median), 1.0)
    return round(max(sensitivity + 0.01, relative * 2), 2)


class HourBaseline:
    """Median und Streuung je Stunde des Tages (0–23)."""

    def __init__(self, max_samples: int = 840, min_samples: int = 6) -> None:
        self.max_samples = max_samples
        self.min_samples = min_samples
        self.buckets: dict[int, deque] = {
            h: deque(maxlen=max_samples) for h in range(24)
        }

    def add_and_score(
        self,
        hour: int,
        value: float,
        sensitivity: float = 2.0,
        floor: float = 1.0,
    ) -> Score:
        """Wert in seine Stunde eintragen und gegen die bisherigen werten.

        Der aktuelle Wert darf seine eigene Referenz nicht verwässern.
        Solange die Baseline noch zu klein ist, liefert Score.n = 0.
        """
        bucket = self.buckets[hour]
        bucket.append(value)
        hist = list(bucket)[:-1]
        if len(hist) < self.min_samples:
            return Score(0, 0.0, 0.0, 0.0)
        median = statistics.median(hist)
        spread = statistics.pstdev(hist)
        return Score(len(hist), median, spread, z_score(value, median, spread, sensitivity, floor))

    def count(self, hour: int) -> int:
        return len(self.buckets[hour])

    def export(self) -> dict[str, list[float]]:
        return {
            str(hour): [float(v) for v in bucket]
            for hour, bucket in self.buckets.items()
            if len(bucket)
        }

    def import_(self, data) -> None:
        if not isinstance(data, dict):
            return
        for hour, values in data.items():
            try:
                h = int(hour)
            except (TypeError, ValueError):
                continue
            if not 0 <= h <= 23 or not isinstance(values, (list, tuple)):
                continue
            bucket = self.buckets[h]
            for v in values:
                try:
                    bucket.append(float(v))
                except (TypeError, ValueError):
                    continue
