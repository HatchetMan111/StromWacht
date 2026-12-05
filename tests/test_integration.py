"""Integrationstest mit HA-Testharness: Setup, Entitäten, Alarm, Push, Reload."""
from conftest import (
    KREIS,
    coordinator_von,
    entry_anlegen,
    messwerte_setzen,
    minuten,
    mitschrift_fuer,
    takt,
)


from custom_components.stromwacht.const import DOMAIN, EVENT_ALARM
from custom_components.stromwacht.core.model import KRITISCH, NORMAL, WARNUNG


async def test_setup_und_entitaeten(hass, uhr):
    messwerte_setzen(hass, haus="1000")
    entry = entry_anlegen(hass, haus_entity="sensor.zahler_p")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    status = hass.states.get("sensor.stromwacht_kuche_status")
    assert status is not None
    assert status.state == NORMAL
    assert status.attributes["leistung_w"] == 100.0
    assert status.attributes["spannung_v"] == 230.0
    assert status.attributes["sammelt"] is True

    assert hass.states.get("sensor.stromwacht_kuche_zuleitungswiderstand") is not None
    assert hass.states.get("sensor.stromwacht_haus_status") is not None
    rest = hass.states.get("sensor.stromwacht_unvermessener_rest")
    assert rest is not None
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "off"


async def test_ueberstrom_loest_alarm_aus(hass, uhr, dienst_mitschrift):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass)
    ereignisse = []
    hass.bus.async_listen(EVENT_ALARM, ereignisse.append)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # 12 A statt 0,4 A: nach einer Minute ist der Grenzwert überschritten
    hass.states.async_set("sensor.dose_i", "12.0")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "off"

    await takt(hass, uhr, 61)
    status = hass.states.get("sensor.stromwacht_kuche_status")
    assert status.state == KRITISCH
    assert status.attributes["aktive_regeln"] == ["ueberstrom"]
    assert "12.0 A" in status.attributes["nachricht"]
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "on"

    # Event und dauerhafte Meldung
    alarme = [e for e in ereignisse if e.data["typ"] == "alarm"]
    assert alarme and alarme[0].data["regel"] == "ueberstrom"
    erstellt = mitschrift_fuer(dienst_mitschrift, "create", "stromwacht_kueche_ueberstrom")
    assert erstellt and "12.0 A" in erstellt[0]["message"]
    assert "kein Brandschutz" in erstellt[0]["message"]

    # Alarm bleibt über eine Stunde bestehen: kein zweiter Push, keine Entwarnung
    await minuten(hass, uhr, 61, werte={"sensor.dose_i": "12.0"})
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "on"

    # Last weg → Entwarnung, Alarm-Entität aus, Meldung gelöscht
    hass.states.async_set("sensor.dose_i", "5.0")
    await hass.async_block_till_done()
    await takt(hass, uhr, 61)
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "off"
    assert mitschrift_fuer(dienst_mitschrift, "dismiss", "stromwacht_kueche_ueberstrom")
    assert [e.data["typ"] for e in ereignisse] == ["alarm", "entwarnung"]


async def test_push_mit_cooldown_und_ruhezeit(hass, uhr, dienst_mitschrift):
    pushes = []
    hass.services.async_register("notify", "testpush", lambda call: pushes.append(call.data))
    messwerte_setzen(hass)
    entry = entry_anlegen(hass, notify_service="notify.testpush")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # 23:30 Uhr: Dauerläufer nach 6 h über 100 W, also mitten in der Ruhezeit
    uhr.weiter(11 * 3600 + 30 * 60)
    hass.states.async_set("sensor.dose_p", "500.0")
    await hass.async_block_till_done()
    await minuten(hass, uhr, 6 * 60, werte={"sensor.dose_p": "500.0"})
    status = hass.states.get("sensor.stromwacht_kuche_status")
    assert status.state == WARNUNG
    assert "dauerlauf" in status.attributes["aktive_regeln"]
    assert mitschrift_fuer(dienst_mitschrift, "create", "stromwacht_kueche_dauerlauf")
    assert pushes == []

    # 07:00 Uhr: Ruhezeit vorbei → genau ein Push
    await minuten(hass, uhr, 90, werte={"sensor.dose_p": "500.0"})
    assert len(pushes) == 1
    assert "Warnung" in pushes[0]["title"]
    assert "kein Brandschutz" in pushes[0]["message"]

    # Kritischer Alarm nachts geht sofort raus
    uhr.weiter(16 * 3600)  # wieder 23:00 Uhr
    hass.states.async_set("sensor.dose_i", "12.0")
    await hass.async_block_till_done()
    await takt(hass, uhr, 61)
    assert len(pushes) == 2
    assert "Kritisch" in pushes[1]["title"]


async def test_push_dienst_fehlt_haelt_nicht_auf(hass, uhr):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass, notify_service="notify.gibt_es_nicht")
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set("sensor.dose_i", "12.0")
    await hass.async_block_till_done()
    await takt(hass, uhr, 61)
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "on"


async def test_optionen_neu_laden_ohne_verlust(hass, uhr):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Drei bewertete Stunden in die Baseline schreiben, dann Optionen ändern
    coordinator = coordinator_von(hass)
    watch = coordinator.kreise["Küche"]
    await minuten(hass, uhr, 3 * 60, werte={"sensor.dose_p": "100"})
    assert watch.closed_hours >= 2

    werkstatt = dict(KREIS, name="Werkstatt", p_entity="sensor.werk_p", i_entity=None, u_entity=None)
    hass.config_entries.async_update_entry(
        entry, options={"kreise": [dict(KREIS), werkstatt], "sensitivity": 3.0}
    )
    await hass.async_block_till_done()

    coordinator2 = coordinator_von(hass)
    assert set(coordinator2.kreise) == {"Küche", "Werkstatt"}
    assert coordinator2.gcfg.sensitivity == 3.0
    assert coordinator2.kreise["Küche"].closed_hours == watch.closed_hours
    assert hass.states.get("sensor.stromwacht_werkstatt_status") is not None
    assert hass.states.get("sensor.stromwacht_werkstatt_zuleitungswiderstand") is None


async def test_entladen(hass, uhr):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.stromwacht_kuche_status").state == "unavailable"
    assert not hass.data.get(DOMAIN)
