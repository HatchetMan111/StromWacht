"""Regeln für einzelne Kreise (Steckdosen) — ohne Home Assistant.

Ausführen: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "stromwacht"))

from core.model import KRITISCH, WARNUNG, KreisConfig  # noqa: E402
from core.rules import KreisWatch  # noqa: E402

T0 = datetime(2026, 11, 10, 12, 0, 0)


def spielen(watch, start, sekunden, schritt=1.0, p=None, i=None, u=None):
    """Speist Werte ein; das erste Beispiel liegt `schritt` nach `start`."""
    out = []
    for k in range(1, int(sekunden // schritt) + 1):
        t = start + timedelta(seconds=k * schritt)
        out.append(
            watch.feed(
                t,
                p=p(t) if callable(p) else p,
                i=i(t) if callable(i) else i,
                u=u(t) if callable(u) else u,
            )
        )
    return out


def stunde(watch, start, p=None, i=None):
    """Spielt eine volle Stunde im Sekundentakt ein, dann den ersten Takt der nächsten Stunde."""
    spielen(watch, start, 3600, p=p, i=i)
    return watch.tick(start + timedelta(seconds=3601))


def regeln(befunde):
    """Alle Regel-IDs, die in der Liste der Befunde auftauchen."""
    return {f.regel for befund in befunde for f in befund}


def takten(schlitz):
    """Leistungsmuster: an, solange der Schlitz innerhalb der Stunde gerade ist."""
    def p(t):
        s = t.minute * 60 + t.second
        return 500.0 if (s // schlitz) % 2 == 0 else 0.0

    return p


def springen(periode):
    """Strommuster: alle `periode` Sekunden ein Sprung 0 → 8 A für 100 s."""
    def i(t):
        s = t.minute * 60 + t.second
        return 8.0 if s % periode < 100 else 0.0

    return i


class SpannungTest(unittest.TestCase):
    def test_normalbereich_bleibt_still(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u"))
        self.assertEqual(regeln(spielen(w, T0, 600, u=230.0)), set())

    def test_eine_minute_ausserhalb_ist_kritisch(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u"))
        spielen(w, T0, 120, u=230.0)
        befunde = spielen(w, T0 + timedelta(seconds=120), 130, u=190.0)
        self.assertEqual(regeln(befunde[:60]), set())
        erster = befunde[60][0]
        self.assertEqual((erster.regel, erster.state), ("spannung", KRITISCH))
        self.assertIn("zu niedrig", erster.message)

    def test_ueberspannung_meldet_zu_hoch(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u"))
        befunde = spielen(w, T0, 61, u=260.0)
        self.assertIn("zu hoch", befunde[-1][0].message)

    def test_kurzer_einbruch_meldet_nichts(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u"))
        alle = spielen(w, T0, 120, u=230.0)
        alle += spielen(w, T0 + timedelta(seconds=120), 30, u=190.0)
        alle += spielen(w, T0 + timedelta(seconds=150), 120, u=230.0)
        self.assertEqual(regeln(alle), set())

    def test_regel_abschaltbar(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u", regeln_aus=frozenset({"spannung"})))
        self.assertEqual(regeln(spielen(w, T0, 120, u=190.0)), set())

    def test_verzoegert_gelieferter_wert_wird_nicht_verworfen(self):
        # Der Minutentakt läuft auf 12:01, dann kommt ein Wert mit Zeitstempel
        # 12:00:30 an: übernehmen, aber die Zeit nicht zurückdrehen
        w = KreisWatch(KreisConfig("Test", i_entity="i", max_a=10))
        spielen(w, T0, 61, i=12.0)  # Alarm steht
        w.tick(T0 + timedelta(seconds=61))
        self.assertEqual(regeln([w.feed(T0 + timedelta(seconds=30), i=5.0)]), set())
        self.assertEqual(w.i, 5.0)
        self.assertEqual(w.tick(T0 + timedelta(seconds=122)), [])

    def test_veraltete_spannung_meldet_nichts(self):
        w = KreisWatch(KreisConfig("Test", u_entity="u"))
        spielen(w, T0, 30, u=190.0)  # zu kurz für einen Alarm
        self.assertEqual(w.tick(T0 + timedelta(seconds=1100)), [])


class UeberstromTest(unittest.TestCase):
    def test_grenzwert_nach_einer_minute(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i", max_a=10))
        spielen(w, T0, 120, i=5.0)
        befunde = spielen(w, T0 + timedelta(seconds=120), 130, i=12.0)
        self.assertEqual(regeln(befunde[:60]), set())
        self.assertEqual(befunde[60][0].regel, "ueberstrom")
        self.assertEqual(befunde[60][0].state, KRITISCH)

    def test_ohne_grenzwert_keine_regel(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i"))
        self.assertEqual(regeln(spielen(w, T0, 300, i=12.0)), set())

    def test_hysterese_und_reset(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i", max_a=10))
        spielen(w, T0, 61, i=12.0)
        # Knapp unter dem Grenzwert pendeln: Alarm endet, ohne zu flackern
        self.assertEqual(regeln(spielen(w, T0 + timedelta(seconds=61), 120, i=9.8)), set())
        # Deutlich darunter: Timer zurückgesetzt, ein neuer Anstieg braucht wieder eine Minute
        spielen(w, T0 + timedelta(seconds=181), 60, i=5.0)
        self.assertEqual(regeln(spielen(w, T0 + timedelta(seconds=241), 50, i=12.0)), set())


class DauerlaufTest(unittest.TestCase):
    def konfig(self, **kwargs):
        return KreisWatch(KreisConfig("Test", dauerlauf_w=100, dauerlauf_h=0.05, **kwargs))  # 3 min

    def test_dauerlauf_nach_schwelle(self):
        w = self.konfig()
        self.assertEqual(regeln(spielen(w, T0, 179, p=500.0)), set())
        befunde = spielen(w, T0 + timedelta(seconds=179), 5, p=500.0)
        self.assertEqual([f.regel for f in befunde[-1]], ["dauerlauf"])
        self.assertEqual(befunde[-1][0].seit, T0 + timedelta(seconds=1))

    def test_unterbrechung_setzt_timer_zurueck(self):
        w = self.konfig()
        spielen(w, T0, 120, p=500.0)
        spielen(w, T0 + timedelta(seconds=120), 30, p=0.0)
        self.assertEqual(regeln(spielen(w, T0 + timedelta(seconds=150), 100, p=500.0)), set())

    def test_abschaltbar(self):
        w = KreisWatch(KreisConfig("Test", dauerlauf_h=None))
        self.assertEqual(regeln(spielen(w, T0, 600, p=500.0)), set())


class KurzlaufTest(unittest.TestCase):
    def test_sechster_kurzer_lauf_warnt(self):
        w = KreisWatch(KreisConfig("Test", kurzlauf_n=6))
        start = T0
        for _ in range(5):
            self.assertEqual(regeln(spielen(w, start, 10, p=500.0)), set())
            start += timedelta(seconds=10)
            self.assertEqual(regeln(spielen(w, start, 20, p=0.0)), set())
            start += timedelta(seconds=20)
        spielen(w, start, 10, p=500.0)
        befund = spielen(w, start + timedelta(seconds=10), 20, p=0.0)
        self.assertEqual([f.regel for f in befund[0]], ["kurzlauf"])

    def test_lange_laeufe_zaehlen_nicht(self):
        w = KreisWatch(KreisConfig("Test"))
        start = T0
        alle = []
        for _ in range(8):
            alle += spielen(w, start, 120, p=500.0)
            start += timedelta(seconds=120)
            alle += spielen(w, start, 30, p=0.0)
            start += timedelta(seconds=30)
        self.assertNotIn("kurzlauf", regeln(alle))

    def test_kleine_geraete_zaehlen_nicht(self):
        # 10 W liegt über der Ein-Schwelle, aber unter der Kurzlauf-Mindestleistung
        w = KreisWatch(KreisConfig("Test", kurzlauf_n=4))
        start = T0
        for _ in range(5):
            spielen(w, start, 10, p=10.0)
            start += timedelta(seconds=10)
            spielen(w, start, 20, p=0.0)
            start += timedelta(seconds=20)
        self.assertEqual(regeln(spielen(w, start, 10, p=10.0)), set())


class GelernteStundenTest(unittest.TestCase):
    def test_mehr_zyklen_als_ueblich(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            self.assertEqual(stunde(w, datetime(2026, 11, 1 + tag, 8), p=takten(360)), [])
        self.assertEqual(w.closed_hours, 3)
        self.assertFalse(w.lernt_noch)
        letzter = stunde(w, datetime(2026, 11, 4, 8), p=takten(180))
        self.assertEqual([(f.regel, f.state) for f in letzter], [("zyklen", WARNUNG)])

    def test_sammelphase_meldet_nichts(self):
        w = KreisWatch(KreisConfig("Test"))
        # Am zweiten Tag wäre „doppelt so viele Zyklen“ noch nicht bewertbar
        self.assertEqual(stunde(w, datetime(2026, 11, 1, 8), p=takten(360)), [])
        self.assertEqual(stunde(w, datetime(2026, 11, 2, 8), p=takten(180)), [])
        self.assertTrue(w.lernt_noch)

    def test_stundenenergie_verdoppelt(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            stunde(w, datetime(2026, 11, 1 + tag, 8), p=lambda t: 100.0)
        letzter = stunde(w, datetime(2026, 11, 4, 8), p=lambda t: 200.0)
        self.assertEqual([(f.regel, f.state) for f in letzter], [("stundenenergie", WARNUNG)])
        self.assertIn("Reibung", letzter[0].tipp)

    def test_stundenenergie_halbiert(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            stunde(w, datetime(2026, 11, 1 + tag, 8), p=lambda t: 200.0)
        letzter = stunde(w, datetime(2026, 11, 4, 8), p=lambda t: 100.0)
        self.assertEqual([f.regel for f in letzter], ["stundenenergie"])
        self.assertIn("überhaupt noch", letzter[0].tipp)

    def test_selten_genutztes_geraet_bleibt_still(self):
        # Drei Tage 0 Wh, am vierten läuft das Gerät eine Stunde: kein Alarm,
        # weil der Median unter 5 Wh liegt.
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            stunde(w, datetime(2026, 11, 1 + tag, 8), p=lambda t: 0.0)
        self.assertEqual(stunde(w, datetime(2026, 11, 4, 8), p=lambda t: 1500.0), [])

    def test_unvollstaendige_stunde_verwässert_nicht(self):
        # HA startet um 08:30: die halbe Stunde darf nicht als volle Stunde in die Baseline
        w = KreisWatch(KreisConfig("Test"))
        stunde(w, datetime(2026, 11, 1, 8, 30), p=lambda t: 100.0)
        self.assertEqual(w.closed_hours, 0)
        stunde(w, datetime(2026, 11, 2, 8), p=lambda t: 100.0)
        self.assertEqual(w.closed_hours, 1)
        self.assertAlmostEqual(w.export()["energy"]["8"][0], 100.0, places=1)

    def test_luecke_setzt_dauerlauf_timer_zurueck(self):
        # Gerät meldet eine Stunde, ist dann einen Tag offline: der Dauerlauf
        # darf am nächsten Tag nicht „seit gestern“ weiterzählen
        w = KreisWatch(KreisConfig("Test", dauerlauf_w=100, dauerlauf_h=12))
        befunde = spielen(w, T0, 600, p=500.0)
        self.assertEqual(regeln(befunde), set())
        befunde = spielen(w, T0 + timedelta(days=1), 600, p=500.0)
        self.assertEqual(regeln(befunde), set())


class SprungTest(unittest.TestCase):
    def test_ein_anlauf_zaehlt_einmal(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i"))
        spielen(w, T0, 10, i=0.0)
        spielen(w, T0 + timedelta(seconds=10), 10, i=8.0)
        self.assertEqual(w.spruenge, 1)

    def test_langsames_anklettern_ist_kein_sprung(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i"))
        spielen(w, T0, 20, i=lambda t: float(t.second))
        self.assertEqual(w.spruenge, 0)

    def test_langsam_meldende_steckdose_zaehlt_keine_spruenge(self):
        # Meldet nur alle 10 s: eine Änderung ist kein Sprung im 1-Hz-Sinn.
        w = KreisWatch(KreisConfig("Test", i_entity="i"))
        spielen(w, T0, 10, schritt=10.0, i=0.0)
        spielen(w, T0 + timedelta(seconds=10), 10, schritt=10.0, i=8.0)
        self.assertEqual(w.spruenge, 0)

    def test_mehr_spruenge_als_ueblich(self):
        w = KreisWatch(KreisConfig("Test", i_entity="i"))
        for tag in range(3):
            self.assertEqual(stunde(w, datetime(2026, 11, 1 + tag, 8), p=0.0, i=springen(600)), [])
        letzter = stunde(w, datetime(2026, 11, 4, 8), p=0.0, i=springen(300))
        self.assertEqual([f.regel for f in letzter], ["spruenge"])


class NachtminimumTest(unittest.TestCase):
    def nacht(self, w, tag, minimum):
        start = datetime(2026, 11, 1 + tag, 2, 0)
        return spielen(w, start, 3 * 3600 + 60, schritt=60.0, p=float(minimum))

    def test_gestiegenes_nachtminimum(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            self.assertEqual(regeln(self.nacht(w, tag, 10)), set())
        befunde = self.nacht(w, 3, 40)
        gefunden = {f.regel: f for f in befunde[-1]}
        self.assertIn("nachtminimum", gefunden)
        self.assertIn("40 W", gefunden["nachtminimum"].message)

    def test_gleiches_nachtminimum_bleibt_still(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(4):
            self.assertNotIn("nachtminimum", regeln(self.nacht(w, tag, 10)))

    def test_unwesentliche_aenderung_bleibt_still(self):
        # 14 W liegt unter „+5 W oder +50 %“ gegenüber 10 W
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            self.nacht(w, tag, 10)
        self.assertNotIn("nachtminimum", regeln(self.nacht(w, 3, 14)))


class ZuleitungTest(unittest.TestCase):
    def messen(self, r_ohm, strom=10.0, minuten=90):
        """Minütliche Messung; die Spannung folgt der Last: U = 232 V − R · I."""
        w = KreisWatch(KreisConfig("Test", i_entity="i", u_entity="u"))
        befund = []
        for m in range(minuten):
            ampere = strom if m % 2 else 0.0
            befund = w.feed(T0 + timedelta(minutes=m), i=ampere, u=232.0 - r_ohm * ampere)
        return w, befund

    def test_hoher_widerstand_warnt(self):
        w, befund = self.messen(1.5)
        self.assertAlmostEqual(w.r_ohm, 1.5, places=2)
        self.assertEqual([f.regel for f in befund], ["zuleitung"])

    def test_gesunde_zuleitung_bleibt_still(self):
        w, befund = self.messen(0.3)
        self.assertAlmostEqual(w.r_ohm, 0.3, places=2)
        self.assertEqual(befund, [])

    def test_zu_kleiner_lasthub_keine_aussage(self):
        w, befund = self.messen(1.5, strom=4.0)
        self.assertIsNone(w.r_ohm)
        self.assertEqual(befund, [])

    def test_zu_wenig_minuten_keine_aussage(self):
        w, befund = self.messen(1.5, minuten=15)
        self.assertIsNone(w.r_ohm)
        self.assertEqual(befund, [])


class PersistenzTest(unittest.TestCase):
    def test_export_import_roundtrip(self):
        w = KreisWatch(KreisConfig("Test"))
        for tag in range(3):
            stunde(w, datetime(2026, 11, 1 + tag, 8), p=lambda t: 100.0)
        neu = KreisWatch(KreisConfig("Test"))
        neu.import_(w.export())
        self.assertFalse(neu.lernt_noch)
        # Nach dem Import sofort bewertbar: die Verdopplung schlägt ohne neues Lernen an
        letzter = stunde(neu, datetime(2026, 11, 4, 8), p=lambda t: 200.0)
        self.assertEqual([f.regel for f in letzter], ["stundenenergie"])

    def test_import_von_muell_crash_sicher(self):
        w = KreisWatch(KreisConfig("Test"))
        w.import_(None)
        w.import_({"nacht": ["x", 12.0], "closed_hours": "viel"})
        self.assertEqual(list(w.night_mins), [12.0])
        self.assertEqual(w.closed_hours, 0)


if __name__ == "__main__":
    unittest.main()
