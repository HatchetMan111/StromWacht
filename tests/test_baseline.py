"""Stunden-Baseline und Z-Score — ohne Home Assistant.

Ausführen: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "stromwacht"))

from core.baseline import HourBaseline, z_score  # noqa: E402


class ZScoreTest(unittest.TestCase):
    def test_mit_streuung(self):
        self.assertEqual(z_score(110.0, 100.0, 5.0, 2.0), 2.0)
        self.assertEqual(z_score(90.0, 100.0, 5.0, 2.0), -2.0)

    def test_konstante_historie_sprung_zaehlt(self):
        """Regression aus dem Hausmeister: pstdev = 0 darf niemals z = 0 erzwingen."""
        self.assertEqual(z_score(100.0, 100.0, 0.0, 2.0), 0.0)
        self.assertGreaterEqual(z_score(130.0, 100.0, 0.0, 2.0), 2.0)

    def test_sechsfache_leistung_ist_kritischer_als_verdopplung(self):
        self.assertEqual(z_score(200.0, 100.0, 0.0, 2.0), 2.01)
        self.assertEqual(z_score(600.0, 100.0, 0.0, 2.0), 10.0)

    def test_boden_friert_kleine_schwankungen_nicht_ein(self):
        """Wh-Basis: 0,4 Wh Differenz bei konstanter Historie ist Rauschen."""
        self.assertEqual(z_score(10.4, 10.0, 0.0, 2.0, floor=5.0), 0.0)
        self.assertGreaterEqual(z_score(16.0, 10.0, 0.0, 2.0, floor=5.0), 2.0)


class HourBaselineTest(unittest.TestCase):
    def test_sammelphase(self):
        b = HourBaseline(min_samples=2)
        self.assertEqual(b.add_and_score(8, 10.0).n, 0)
        self.assertEqual(b.add_and_score(8, 10.0).n, 0)
        self.assertEqual(b.add_and_score(8, 10.0).n, 2)

    def test_aktueller_wert_verfaelscht_baseline_nicht(self):
        b = HourBaseline(min_samples=3)
        for v in (10.0, 10.0, 10.0, 10.0):
            b.add_and_score(8, v)
        score = b.add_and_score(8, 100.0)
        self.assertEqual(score.median, 10.0)
        self.assertEqual(score.spread, 0.0)
        self.assertGreaterEqual(score.z, 2.0)

    def test_stunden_sind_getrennt(self):
        b = HourBaseline(min_samples=3)
        for _ in range(5):
            b.add_and_score(8, 10.0)
        self.assertEqual(b.count(9), 0)
        self.assertEqual(b.count(8), 5)

    def test_export_import_roundtrip(self):
        b = HourBaseline(min_samples=3)
        for v in (10.0, 12.0, 11.0, 10.5):
            b.add_and_score(8, v)
        c = HourBaseline(min_samples=3)
        c.import_(b.export())
        self.assertEqual(list(c.buckets[8]), [10.0, 12.0, 11.0, 10.5])

    def test_import_von_muell_crash_sicher(self):
        b = HourBaseline()
        b.import_(None)
        b.import_({"x": [1.0], "99": [1.0], "-1": [1.0], "9": "keine Liste", "10": ["x", 1.0]})
        self.assertEqual(b.count(9), 0)
        self.assertEqual(list(b.buckets[10]), [1.0])


if __name__ == "__main__":
    unittest.main()
