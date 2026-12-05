"""Regeln für das Haus (Lesekopf + Steckdosen) — ohne Home Assistant.

Ausführen: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "stromwacht"))

from core.model import KRITISCH, HouseConfig  # noqa: E402
from core.rules import HouseWatch  # noqa: E402

T0 = datetime(2026, 11, 10, 12, 0, 0)


def takten(watch, start, leistung, steckdose=None, minuten=60, slow=False):
    """Hausleistung (und optional eine Steckdose) im Minutentakt einspeisen."""
    out = []
    for k in range(minuten):
        t = start + timedelta(seconds=60 * k)
        watch.feed_house(t, leistung)
        if steckdose is not None:
            watch.feed_plug("Dose", t, steckdose)
        out.append(watch.tick(t, slow=slow))
    return out


def regeln(befunde):
    return {f.regel for befund in befunde for f in befund}


class SpitzeTest(unittest.TestCase):
    def test_gewohnte_last_bleibt_still(self):
        w = HouseWatch(HouseConfig())
        for tag in range(2):
            self.assertEqual(regeln(takten(w, datetime(2026, 11, 1 + tag, 12), 500.0)), set())

    def test_ungewoehliche_spitze_nach_fuenf_minuten(self):
        w = HouseWatch(HouseConfig())
        takten(w, datetime(2026, 11, 1, 12), 500.0)
        befunde = takten(w, datetime(2026, 11, 2, 12), 500.0, minuten=10)
        befunde += takten(w, datetime(2026, 11, 2, 12, 10), 3000.0, minuten=10)
        self.assertEqual(regeln(befunde[:14]), set())
        self.assertEqual([(f.regel, f.state) for f in befunde[14]], [("haus_spitze", KRITISCH)])

    def test_kurze_spitze_meldet_nichts(self):
        w = HouseWatch(HouseConfig())
        takten(w, datetime(2026, 11, 1, 12), 500.0)
        befunde = takten(w, datetime(2026, 11, 2, 12), 500.0, minuten=10)
        befunde += takten(w, datetime(2026, 11, 2, 12, 10), 3000.0, minuten=4)
        befunde += takten(w, datetime(2026, 11, 2, 12, 14), 500.0, minuten=10)
        self.assertEqual(regeln(befunde), set())

    def test_traeger_zaehler_sieht_keine_spitzen(self):
        w = HouseWatch(HouseConfig())
        takten(w, datetime(2026, 11, 1, 12), 500.0)
        befunde = takten(w, datetime(2026, 11, 2, 12), 3000.0, minuten=20, slow=True)
        self.assertEqual(regeln(befunde), set())


class RestTest(unittest.TestCase):
    def test_unvermessener_verbrauch_steigt(self):
        w = HouseWatch(HouseConfig())
        self.assertEqual(regeln(takten(w, T0, 1000.0, steckdose=300.0, minuten=30)), set())
        befunde = takten(w, T0 + timedelta(minutes=30), 1000.0, steckdose=0.0, minuten=10)
        self.assertEqual(regeln(befunde[:4]), set())
        self.assertEqual([f.regel for f in befunde[4]], ["rest"])

    def test_kleine_abweichung_bleibt_still(self):
        # 30 W mehr liegen unter der Mindestabweichung von 100 W
        w = HouseWatch(HouseConfig())
        takten(w, T0, 1000.0, steckdose=300.0, minuten=30)
        befunde = takten(w, T0 + timedelta(minutes=30), 1000.0, steckdose=270.0, minuten=10)
        self.assertEqual(regeln(befunde), set())

    def test_ohne_steckdosen_kein_rest(self):
        w = HouseWatch(HouseConfig())
        takten(w, T0, 1000.0)
        self.assertIsNone(w.rest)


class ZaehlerTest(unittest.TestCase):
    def test_steckdosen_ueber_haus(self):
        w = HouseWatch(HouseConfig())
        befunde = takten(w, T0, 100.0, steckdose=500.0, minuten=10)
        self.assertEqual(regeln(befunde[:9]), set())
        self.assertEqual([f.regel for f in befunde[9]], ["zaehler"])

    def test_abschaltbar(self):
        w = HouseWatch(HouseConfig(regeln_aus=frozenset({"zaehler"})))
        self.assertEqual(regeln(takten(w, T0, 100.0, steckdose=500.0, minuten=15)), set())


class NachtTest(unittest.TestCase):
    def nacht(self, w, tag, minimum):
        return takten(w, datetime(2026, 11, 1 + tag, 2, 0), float(minimum), minuten=182)

    def test_gestiegenes_nachtminimum(self):
        w = HouseWatch(HouseConfig())
        for tag in range(3):
            self.assertNotIn("haus_nachtminimum", regeln(self.nacht(w, tag, 300.0)))
        self.assertIn("haus_nachtminimum", regeln(self.nacht(w, 3, 700.0)))

    def test_gleiches_nachtminimum_bleibt_still(self):
        w = HouseWatch(HouseConfig())
        for tag in range(4):
            self.assertNotIn("haus_nachtminimum", regeln(self.nacht(w, tag, 300.0)))

    def test_zu_kurze_nacht_wird_nicht_gewertet(self):
        w = HouseWatch(HouseConfig())
        takten(w, datetime(2026, 11, 1, 2, 0), 300.0, minuten=20)
        w.tick(datetime(2026, 11, 1, 5, 30))
        self.assertEqual(w.closed_nights, 0)


class DatenTest(unittest.TestCase):
    def test_ohne_hausdaten_keine_meldung(self):
        w = HouseWatch(HouseConfig())
        w.feed_house(T0, 5000.0)
        self.assertEqual(w.tick(T0 + timedelta(minutes=20)), [])
        self.assertIsNone(w.rest)

    def test_persistenz_roundtrip(self):
        w = HouseWatch(HouseConfig())
        for tag in range(2):
            takten(w, datetime(2026, 11, 1 + tag, 12), 500.0)
        neu = HouseWatch(HouseConfig())
        neu.import_(w.export())
        befunde = takten(neu, datetime(2026, 11, 3, 12), 3000.0, minuten=6)
        self.assertEqual([f.regel for f in befunde[4]], ["haus_spitze"])


if __name__ == "__main__":
    unittest.main()
