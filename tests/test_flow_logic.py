from datetime import timedelta
import pytest
from homeassistant.core import HomeAssistant
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import async_mock_service, async_fire_time_changed
import homeassistant.util.dt as dt_util

CLIMATE = "climate.tado_arbeitszimmer"
PLUG = "switch.ir_panel"
DESK = "binary_sensor.desk"
PERSON = "person.alex"
SCHED = "schedule.arbeitszeit"
TEMP = "sensor.temp_arbeitszimmer"
ENT = "climate.buro"

def tado(hass, target=17, state="heat"):
    hass.states.async_set(CLIMATE, state, {"hvac_modes": ["off","heat","auto"], "temperature": target,
                                           "current_temperature": 19.0, "min_temp": 5})

EXTRA = {"desk_on_delay": 0, "ir_only_outside_schedule": False, "compensation": False, "max_offset": 3}

async def setup(hass, extra=None):
    global EXTRA
    EXTRA = extra or {"desk_on_delay": 0, "ir_only_outside_schedule": False, "compensation": False, "max_offset": 3, "boost": False}
    from homeassistant.setup import async_setup_component
    await async_setup_component(hass, "climate", {})
    await async_setup_component(hass, "homeassistant", {})
    tado(hass)
    hass.states.async_set(PLUG, "off")
    hass.states.async_set(DESK, "off")
    hass.states.async_set(PERSON, "home")
    hass.states.async_set(SCHED, "off")
    hass.states.async_set(TEMP, "18.0")
    set_temp = async_mock_service(hass, "climate", "set_temperature")
    on = async_mock_service(hass, "homeassistant", "turn_on")
    off = async_mock_service(hass, "homeassistant", "turn_off")
    r = await hass.config_entries.flow.async_init("hybrid_heating", context={"source": config_entries.SOURCE_USER})
    assert r["type"] == FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "name": "Büro", "climate_entity": CLIMATE, "heater_entity": PLUG, "desk_presence_entity": DESK,
        "person_entities": [PERSON], "schedule_entity": SCHED, "temperature_sensor": TEMP})
    assert r["step_id"] == "settings"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "away_temp": 16, "eco_temp": 18, "hysteresis": 0.3, "desk_off_delay": 5, "ir_max_runtime": 120, **EXTRA})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return set_temp, on, off

async def test_full(hass: HomeAssistant, freezer):
    set_temp, on, off = await setup(hass)
    st = hass.states.get(ENT)
    assert st.attributes["betriebsart"] == "eco"
    assert set_temp[-1].data["temperature"] == 18
    n = len(set_temp)
    # Zeitplan an -> Komfort 20
    tado(hass, 18); hass.states.async_set(SCHED, "on"); await hass.async_block_till_done()
    assert set_temp[-1].data["temperature"] == 20.0 and len(set_temp) == n+1
    assert not on
    # Schreibtisch -> IR an (18 <= 19.7)
    tado(hass, 20); hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    assert on and on[-1].data["entity_id"] == PLUG
    assert len(set_temp) == n+1  # kein erneuter tado-Aufruf
    hass.states.async_set(PLUG, "on"); await hass.async_block_till_done()
    # Temperatur erreicht -> IR aus
    hass.states.async_set(TEMP, "20.1"); await hass.async_block_till_done()
    assert off and off[-1].data["entity_id"] == PLUG
    hass.states.async_set(PLUG, "off")
    # unter Hysterese-Band, aber nicht drunter -> bleibt aus
    hass.states.async_set(TEMP, "19.8"); await hass.async_block_till_done()
    assert len(on) == 1
    # Präsenz weg -> erst nach 5 min Komfort
    hass.states.async_set(DESK, "off"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"
    freezer.tick(timedelta(minutes=6)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "comfort"
    # Niemand zu Hause -> 16
    hass.states.async_set(PERSON, "not_home"); await hass.async_block_till_done()
    assert set_temp[-1].data["temperature"] == 16
    # Solltemperatur über Entität
    hass.states.async_set(PERSON, "home"); tado(hass, 16)
    ent = hass.data["climate"].get_entity(ENT)
    await ent.async_set_temperature(temperature=21)
    await hass.async_block_till_done()
    assert set_temp[-1].data["temperature"] == 21

async def test_max_runtime(hass: HomeAssistant, freezer):
    set_temp, on, off = await setup(hass)
    hass.states.async_set(SCHED, "on"); hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    assert on
    hass.states.async_set(PLUG, "on"); await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=121)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert off and hass.states.get(ENT).attributes["infrarot_gesperrt"] is True

async def test_options(hass: HomeAssistant):
    await setup(hass)
    entry = hass.config_entries.async_entries("hybrid_heating")[0]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {
        "climate_entity": CLIMATE, "heater_entity": PLUG, "away_temp": 15, "eco_temp": 18,
        "hysteresis": 0.3, "desk_off_delay": 5, "ir_max_runtime": 0, "desk_on_delay": 0, "ir_only_outside_schedule": False, "compensation": False, "max_offset": 3})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["schedule_entity"] is None
    st = hass.states.get(ENT)
    assert st is not None and st.attributes["zeitplan_aktiv"] is True


NEW = {"desk_on_delay": 2, "ir_only_outside_schedule": True, "compensation": True, "max_offset": 3, "boost": False}

async def test_on_delay_and_ir_only(hass, freezer):
    set_temp, on, off = await setup(hass, NEW)   # Zeitplan aus
    n = len(set_temp)
    hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["schreibtisch_belegt"] is False   # noch Verzögerung
    hass.states.async_set(DESK, "off"); await hass.async_block_till_done()   # nur kurz rein
    freezer.tick(timedelta(minutes=3)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert not on and hass.states.get(ENT).attributes["schreibtisch_belegt"] is False
    hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=3)); async_fire_time_changed(hass); await hass.async_block_till_done()
    st = hass.states.get(ENT).attributes
    assert st["betriebsart"] == "desk_ir" and on                  # nur Infrarot
    assert len(set_temp) == n                                       # tado bleibt auf Eco
    # Abend-Override -> Heizkörper heizt mit
    from homeassistant.helpers import entity_registry as er
    sw = [e.entity_id for e in er.async_get(hass).entities.values() if e.unique_id.endswith("_override")][0]
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"
    assert set_temp[-1].data["temperature"] >= 20
    # Mitternacht -> Override aus
    freezer.move_to(dt_util.now().replace(hour=23, minute=59, second=59) + timedelta(seconds=2))
    async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "off"
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk_ir"

async def test_compensation(hass, freezer):
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0})
    # tado misst 19,1 am Heizkörper, Raum 16,3 -> Ausgleich 2,5..3 K
    hass.states.async_set(CLIMATE, "heat", {"hvac_modes": ["off","heat"], "temperature": 18, "current_temperature": 19.1})
    hass.states.async_set(TEMP, "16.3"); hass.states.async_set(SCHED, "on"); await hass.async_block_till_done()
    st = hass.states.get(ENT).attributes
    assert st["tado_ausgleich_k"] == 3.0
    assert set_temp[-1].data["temperature"] == 23.0
    # Raum warm -> Ausgleich sinkt, aber höchstens alle 10 Minuten
    hass.states.async_set(CLIMATE, "heat", {"hvac_modes": ["off","heat"], "temperature": 23, "current_temperature": 21.0})
    hass.states.async_set(TEMP, "20.2"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["tado_ausgleich_k"] == 3.0
    freezer.tick(timedelta(minutes=11))
    hass.states.async_set(TEMP, "20.1"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["tado_ausgleich_k"] == 1.0
    assert set_temp[-1].data["temperature"] == 21.0


async def test_sensor_dropout(hass, freezer):
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0})
    hass.states.async_set(CLIMATE, "heat", {"hvac_modes": ["off","heat"], "temperature": 18, "current_temperature": 22.0})
    hass.states.async_set(TEMP, "19.5"); hass.states.async_set(SCHED, "on"); await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["tado_ausgleich_k"] == 2.5 and a["temperatur_quelle"] == "raumsensor"
    # Raumsensor fällt aus -> letzter Wert wird gehalten, Ausgleich bleibt
    hass.states.async_set(TEMP, "unavailable"); await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["current_temperature"] == 19.5
    assert a["temperatur_quelle"] == "raumsensor_gehalten"
    assert a["tado_ausgleich_k"] == 2.5
    # nach 30 Minuten: Schätzung aus tado minus Ausgleich, nicht die rohe tado-Temperatur
    freezer.tick(timedelta(minutes=31))
    hass.states.async_set(CLIMATE, "heat", {"hvac_modes": ["off","heat"], "temperature": 20.5, "current_temperature": 22.4})
    await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["temperatur_quelle"] == "tado_geschaetzt"
    assert a["current_temperature"] == 19.9
    assert a["tado_ausgleich_k"] == 2.5
    # Sensor wieder da -> normale Regelung
    hass.states.async_set(TEMP, "19.8"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["temperatur_quelle"] == "raumsensor"


async def test_boost(hass):
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0, "boost": True})
    hass.states.async_set(CLIMATE, "heat", {"hvac_modes": ["off","heat"], "temperature": 18, "current_temperature": 18.0})
    hass.states.async_set(TEMP, "16.0"); hass.states.async_set(SCHED, "on"); await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["aufheiz_boost"] is True
    assert set_temp[-1].data["temperature"] == 25.0
    # 19,2 °C: noch im Boost (Ausstieg erst bei Soll - 0,5)
    hass.states.async_set(TEMP, "19.2"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["aufheiz_boost"] is True
    # 19,6 °C: Boost aus, normale Regelung mit Ausgleich
    hass.states.async_set(TEMP, "19.6"); await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["aufheiz_boost"] is False
    assert set_temp[-1].data["temperature"] < 25.0
    # Eco: kein Boost
    hass.states.async_set(SCHED, "off"); hass.states.async_set(TEMP, "15.0"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["aufheiz_boost"] is False


async def test_feierabend(hass):
    from homeassistant.helpers import entity_registry as er
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0})
    sw = [e.entity_id for e in er.async_get(hass).entities.values() if e.unique_id.endswith("_feierabend")][0]
    hass.states.async_set(SCHED, "on"); hass.states.async_set(DESK, "on"); hass.states.async_set(TEMP, "18.0")
    await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"
    hass.states.async_set(PLUG, "on"); await hass.async_block_till_done()
    # Feierabend: Eco, Infrarot aus, obwohl Zeitplan läuft und Schreibtisch belegt ist
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    a = hass.states.get(ENT).attributes
    assert a["betriebsart"] == "eco" and a["feierabend"] is True
    assert set_temp[-1].data["temperature"] == 18  # eco_temp
    assert off and off[-1].data["entity_id"] == PLUG
    # Zeitplan endet -> bleibt an
    hass.states.async_set(SCHED, "off"); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "on"
    # Zeitplan startet wieder -> Feierabend aus, normale Regelung
    hass.states.async_set(SCHED, "on"); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "off"
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"


def _uid(hass, suffix):
    from homeassistant.helpers import entity_registry as er
    return [e.entity_id for e in er.async_get(hass).entities.values() if e.unique_id.endswith(suffix)][0]


async def test_urlaub(hass, freezer):
    import datetime as _dt
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-24 10:00:00+01:00")
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0})
    sw, bis = _uid(hass, "_urlaub"), _uid(hass, "_urlaub_bis")
    hass.states.async_set(SCHED, "on"); hass.states.async_set(TEMP, "18.0"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "comfort"
    await hass.services.async_call("date", "set_value", {"entity_id": bis, "date": "2026-12-27"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "eco"
    # Schreibtisch im Urlaub: nur Infrarot
    hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk_ir"
    # nach dem letzten Urlaubstag automatisch aus
    freezer.move_to("2026-12-28 00:00:01+01:00")
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "off"
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"


async def test_heat_timer_and_presence_off(hass, freezer):
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    set_temp, on, off = await setup(hass, {**NEW, "desk_on_delay": 0})
    sw = _uid(hass, "_heat_timer")
    urlaub = _uid(hass, "_urlaub")
    hass.states.async_set(SCHED, "off"); hass.states.async_set(TEMP, "17.0"); await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": urlaub}, blocking=True)
    assert hass.states.get(ENT).attributes["betriebsart"] == "eco"
    # Heizen auf Zeit schlägt Urlaub
    hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(ENT).attributes["betriebsart"] == "desk"
    assert hass.states.get(sw).attributes["endet_um"] is not None
    # 20 min weg -> bleibt an, 31 min weg -> aus
    hass.states.async_set(DESK, "off"); await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=20)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "on"
    freezer.tick(timedelta(minutes=11)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "off"
    assert hass.states.get(ENT).attributes["betriebsart"] == "eco"
    # Heizdauer läuft ab (Schreibtisch belegt)
    hass.states.async_set(DESK, "on"); await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    freezer.tick(timedelta(hours=3, minutes=1)); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert hass.states.get(sw).state == "off"
