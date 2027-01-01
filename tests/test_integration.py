"""Integrationstest mit HA-Testharness: Setup, Entitäten, Alarm, Push, Reload."""
from pathlib import Path

from pytest_homeassistant_custom_component.common import MockConfigEntry

from conftest import (
    KREIS,
    coordinator_von,
    entry_anlegen,
    messwerte_setzen,
    minuten,
    mitschrift_fuer,
    takt,
)

from custom_components.stromwacht.const import (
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
    CONF_BASELINE_DAYS,
    CONF_U,
    DOMAIN,
    EVENT_ALARM,
    VERSION,
)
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
    erstellt = mitschrift_fuer(dienst_mitschrift, "create", kreis="Küche")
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
    # dismiss trägt nur die ID (mit Hash) — ein Aufruf genügt als Nachweis
    assert mitschrift_fuer(dienst_mitschrift, "dismiss")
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
    assert mitschrift_fuer(dienst_mitschrift, "create", kreis="Küche")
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


async def test_komma_werte_werden_gelesen(hass, uhr):
    # Geräte wie Tasmota/IR-Köpfe melden „12,5“ statt „12.5“
    messwerte_setzen(hass, p="100", i="0,4", u="229,5")
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    status = hass.states.get("sensor.stromwacht_kuche_status")
    assert status.attributes["strom_a"] == 0.4
    assert status.attributes["spannung_v"] == 229.5


async def test_unbekannter_wert_warnt_einmal(hass, uhr, caplog):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set("sensor.dose_i", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.stromwacht_alarm").state == "off"
    treffer = [r for r in caplog.records if "nicht lesbar" in r.message]
    assert len(treffer) == 1  # genau eine Warnung, kein Log-Spam


async def test_zaehler_regel_ist_default_aus(hass, uhr):
    # Ohne Zähler-Regel darf „Steckdosen > Haus“ nicht alarmieren (PV-Einspeisung!)
    messwerte_setzen(hass, p="100", haus="-2000")
    entry = entry_anlegen(hass, haus_entity="sensor.zahler_p")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await minuten(hass, uhr, 15, werte={"sensor.zahler_p": "-2000"})
    status = hass.states.get("sensor.stromwacht_haus_status")
    assert "zaehler" not in status.attributes["aktive_regeln"]


async def test_zaehler_regel_einschaltbar(hass, uhr):
    # Wer sie braucht, aktiviert sie unter Optionen
    messwerte_setzen(hass, p="100", haus="1000")
    entry = entry_anlegen(hass, haus_entity="sensor.zahler_p", haus_regeln_aus=["rest", "haus_spitze", "haus_nachtminimum"])
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set("sensor.dose_i", "12.0")
    await minuten(hass, uhr, 21, werte={"sensor.dose_p": "3000", "sensor.zahler_p": "1000"})
    status = hass.states.get("sensor.stromwacht_haus_status")
    assert "zaehler" in status.attributes["aktive_regeln"]


async def test_leere_kreise_laden_ohne_absturz(hass, uhr):
    # 0 Kreise (z. B. Altbestand) darf den Setup nicht killen
    hass.config.config_dir = str(Path(__file__).resolve().parent.parent)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"kreise": []})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.data[DOMAIN][entry.entry_id].kreise
    assert hass.states.get("binary_sensor.stromwacht_alarm") is not None


async def test_config_flow_legt_kreis_an_und_validiert_sensoren(hass, uhr):
    messwerte_setzen(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] == "form"
    assert result["step_id"] == "user"

    basis = {
        CONF_NAME: "Küche",
        CONF_P: "sensor.dose_p",
        CONF_I: "sensor.dose_i",
        CONF_U: "sensor.dose_u",
        CONF_MAX_A: 10,
        CONF_DAUERLAUF_H: 6,
        CONF_R_OHM: 1.0,
    }
    bad = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**basis, CONF_P: "sensor.gibt_es_nicht"}
    )
    assert bad["type"] == "form"
    assert bad["errors"] == {"base": "entity_not_found"}

    good = await hass.config_entries.flow.async_configure(
        result["flow_id"], basis
    )
    assert good["type"] == "create_entry"
    assert good["title"] == "StromWacht"
    assert good["data"][CONF_KREISE][0][CONF_NAME] == "Küche"


async def test_options_flow_registriert_und_zaehler_bleibt_aus(hass, uhr):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass, haus_entity="sensor.zahler_p")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    assert result["step_id"] == "init"

    # Zähler-Check wurde nie gespeichert → Default muss ["zaehler"] bleiben.
    menu = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_HAUS_ENTITY: "sensor.zahler_p",
            CONF_NOTIFY: "",
            CONF_SENSITIVITY: 2.0,
            CONF_BASELINE_DAYS: 14,
            CONF_RUHE_VON: 22,
            CONF_RUHE_BIS: 7,
        },
    )
    assert menu["type"] == "menu"
    assert "abschliessen" in menu["menu_options"]

    done = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "abschliessen"}
    )
    assert done["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.options[CONF_HAUS_REGELN_AUS] == ["zaehler"]


async def test_options_flow_weitere_kreise_hinzufuegen(hass, uhr):
    messwerte_setzen(hass)
    hass.states.async_set("sensor.werk_p", "50")
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    menu = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_SENSITIVITY: 2.0,
            CONF_BASELINE_DAYS: 14,
            CONF_RUHE_VON: 22,
            CONF_RUHE_BIS: 7,
        },
    )
    assert menu["type"] == "menu"
    assert "kreis_hinzu" in menu["menu_options"]

    form = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": "kreis_hinzu"}
    )
    assert form["type"] == "form"
    assert form["step_id"] == "kreis_hinzu"

    menu2 = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            CONF_NAME: "Werkstatt",
            CONF_P: "sensor.werk_p",
            CONF_DAUERLAUF_H: 6,
            CONF_R_OHM: 1.0,
        },
    )
    assert menu2["type"] == "menu"

    done = await hass.config_entries.options.async_configure(
        menu2["flow_id"], {"next_step_id": "abschliessen"}
    )
    assert done["type"] == "create_entry"
    await hass.async_block_till_done()
    assert [k[CONF_NAME] for k in entry.options[CONF_KREISE]] == ["Küche", "Werkstatt"]
    assert hass.states.get("sensor.stromwacht_werkstatt_status") is not None


async def test_karte_wird_automatisch_geladen(hass, uhr):
    messwerte_setzen(hass)
    entry = entry_anlegen(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    urls = hass.data.get("frontend_extra_module_url", set())
    if hasattr(urls, "urls"):
        urls = urls.urls
    assert f"/stromwacht/stromwacht-card.js?v={VERSION}" in urls
