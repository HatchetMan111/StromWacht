"""Alarm-Tracker: Cooldown, Ruhezeit, Entwarnung — ohne Home Assistant.

Ausführen: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "stromwacht"))

from core.model import KRITISCH, NORMAL, WARNUNG, Finding  # noqa: E402
from core.tracker import ALARM, ENTWARNUNG, AlarmTracker  # noqa: E402

T0 = datetime(2026, 11, 10, 10, 0, 0)
MORGEN = datetime(2026, 11, 11, 7, 0)


def meldung(regel="spannung", state=WARNUNG):
    return Finding("Küche", regel, state, "m", "t", T0)


class TrackerTest(unittest.TestCase):
    def test_neuer_alarm(self):
        t = AlarmTracker(quiet=None)
        self.assertEqual(t.update([meldung()], T0), [(ALARM, meldung())])
        self.assertEqual(t.worst, WARNUNG)

    def test_gleicher_zustand_bleibt_still(self):
        t = AlarmTracker(quiet=None)
        t.update([meldung()], T0)
        self.assertEqual(t.update([meldung()], T0 + timedelta(minutes=1)), [])

    def test_verschaerfung_sofort_auch_nachts(self):
        t = AlarmTracker()
        t.update([meldung()], datetime(2026, 11, 10, 23, 30))
        kritisch = meldung(state=KRITISCH)
        self.assertEqual(t.update([kritisch], datetime(2026, 11, 11, 3, 0)), [(ALARM, kritisch)])
        self.assertEqual(t.worst, KRITISCH)

    def test_entwarnung_nach_langerem_alarm(self):
        t = AlarmTracker(quiet=None)
        t.update([meldung()], T0)
        self.assertEqual(t.update([], T0 + timedelta(minutes=61)), [(ENTWARNUNG, meldung())])
        self.assertEqual(t.worst, NORMAL)

    def test_kurzer_alarm_bekommt_keine_entwarnung(self):
        # Sonst erzeugte jedes Flappen zwei Pushes
        t = AlarmTracker(quiet=None)
        t.update([meldung()], T0)
        self.assertEqual(t.update([], T0 + timedelta(minutes=5)), [])

    def test_zurueckgestellter_alarm_verklaungen_still(self):
        # In der Ruhezeit zurückgestellt, vor dem Morgen verklungen: gar kein Ereignis
        t = AlarmTracker()
        nachts = datetime(2026, 11, 10, 23, 0)
        self.assertEqual(t.update([meldung()], nachts), [])
        self.assertEqual(t.update([], nachts + timedelta(hours=1)), [])
        self.assertEqual(t.flush(MORGEN), [])

    def test_cooldown_haelt_flattern_kurz(self):
        t = AlarmTracker(cooldown_s=3600, quiet=None)
        t.update([meldung()], T0)
        t.update([], T0 + timedelta(minutes=5))
        self.assertEqual(t.update([meldung()], T0 + timedelta(minutes=30)), [])
        t.update([], T0 + timedelta(minutes=31))
        self.assertEqual(t.update([meldung()], T0 + timedelta(minutes=61)), [(ALARM, meldung())])

    def test_ruhezeit_haelt_warnung_zurueck(self):
        t = AlarmTracker()
        f = meldung()
        nachts = datetime(2026, 11, 10, 23, 0)
        self.assertEqual(t.update([f], nachts), [])
        self.assertEqual(t.flush(nachts + timedelta(minutes=30)), [])
        self.assertEqual(t.flush(MORGEN), [(ALARM, f)])

    def test_kritisch_in_der_ruhezeit_sofort(self):
        t = AlarmTracker()
        f = meldung(state=KRITISCH)
        self.assertEqual(t.update([f], datetime(2026, 11, 11, 3, 0)), [(ALARM, f)])

    def test_entwarnung_nachts_wartet_auf_den_morgen(self):
        t = AlarmTracker()
        f = meldung()
        t.update([f], datetime(2026, 11, 10, 20, 0))
        self.assertEqual(t.update([], datetime(2026, 11, 11, 3, 0)), [])
        self.assertEqual(t.flush(MORGEN), [(ENTWARNUNG, f)])

    def test_flappen_waehrend_der_ruhezeit(self):
        # Alarm 23:00 (zurückgestellt), weg 00:00, wieder da 01:00: morgens genau eine Meldung
        t = AlarmTracker()
        f = meldung()
        t.update([f], datetime(2026, 11, 10, 23, 0))
        self.assertEqual(t.update([], datetime(2026, 11, 11, 0, 0)), [])
        self.assertEqual(t.update([f], datetime(2026, 11, 11, 1, 0)), [])
        self.assertEqual(t.flush(MORGEN), [(ALARM, f)])

    def test_wiederkehrender_alarm_nachts_gibt_keine_falsche_entwarnung(self):
        # Alarm 20:00, weg 03:00 (Entwarnung wartet), wieder da 04:00: morgens
        # kommt der Alarm, nicht die inzwischen falsche Entwarnung
        t = AlarmTracker()
        f = meldung()
        t.update([f], datetime(2026, 11, 10, 20, 0))
        self.assertEqual(t.update([], datetime(2026, 11, 11, 3, 0)), [])
        self.assertEqual(t.update([f], datetime(2026, 11, 11, 4, 0)), [])
        self.assertEqual(t.flush(MORGEN), [(ALARM, f)])


class RuhezeitTest(unittest.TestCase):
    def test_ueber_mitternacht(self):
        t = AlarmTracker()
        self.assertTrue(t.in_quiet(datetime(2026, 11, 10, 23, 0)))
        self.assertTrue(t.in_quiet(datetime(2026, 11, 11, 3, 0)))
        self.assertFalse(t.in_quiet(datetime(2026, 11, 11, 7, 0)))
        self.assertFalse(t.in_quiet(datetime(2026, 11, 10, 21, 59)))

    def test_innerhalb_eines_tages(self):
        t = AlarmTracker(quiet=(13, 15))
        self.assertTrue(t.in_quiet(datetime(2026, 11, 10, 14, 0)))
        self.assertFalse(t.in_quiet(datetime(2026, 11, 10, 15, 0)))
        self.assertFalse(t.in_quiet(datetime(2026, 11, 10, 12, 0)))

    def test_aus(self):
        t = AlarmTracker(quiet=None)
        self.assertFalse(t.in_quiet(datetime(2026, 11, 11, 3, 0)))


if __name__ == "__main__":
    unittest.main()
