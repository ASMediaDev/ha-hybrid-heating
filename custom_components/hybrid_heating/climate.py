"""Klima-Entität der Hybridheizung.

Logik:
- Niemand zu Hause            -> Heizkörper auf Abwesend-Temperatur, IR aus
- Zu Hause, Zeitplan aus      -> Heizkörper auf Eco-Temperatur, IR aus
- Zu Hause, Zeitplan an       -> Heizkörper auf Komfort (Solltemperatur), IR aus
- Am Schreibtisch             -> Heizkörper auf Komfort, IR als Booster bis Komfort erreicht

Der Heizkörper wird nur beschrieben, wenn sich sein Soll ändert (schont tado/Batterien).
Manuelle Änderungen am Thermostat bleiben bis zum nächsten Moduswechsel bestehen.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODES,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate.const import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_MODE,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_HOME,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.restore_state import RestoreEntity
import homeassistant.util.dt as dt_util

SENSOR_HOLD = timedelta(minutes=30)  # letzten Raumsensorwert so lange halten
OFFSET_MIN_INTERVAL = timedelta(minutes=10)  # Ausgleich höchstens so oft ändern
BOOST_BELOW = 1.0  # K unter Soll: Thermostat auf Maximum
BOOST_EXIT = 0.5  # K unter Soll: Boost beenden
RADIATOR_MAX = 25.0

from .const import (
    CONF_AWAY_TEMP,
    CONF_CLIMATE,
    CONF_BOOST,
    CONF_COMPENSATION,
    CONF_DESK_OFF_DELAY,
    CONF_DESK_ON_DELAY,
    CONF_DESK_PRESENCE,
    CONF_ECO_TEMP,
    CONF_HEATER,
    CONF_HYSTERESIS,
    CONF_IR_MAX_RUNTIME,
    CONF_IR_ONLY_OUTSIDE_SCHEDULE,
    CONF_MAX_OFFSET,
    CONF_PERSONS,
    CONF_SCHEDULE,
    CONF_TEMP_SENSOR,
    DEFAULT_COMFORT_TEMP,
    DEFAULT_BOOST,
    DEFAULT_COMPENSATION,
    DEFAULT_DESK_ON_DELAY,
    DEFAULT_IR_ONLY_OUTSIDE_SCHEDULE,
    DEFAULT_MAX_OFFSET,
    DOMAIN,
    MODE_AWAY,
    MODE_COMFORT,
    MODE_DESK,
    MODE_DESK_IR,
    MODE_ECO,
    MODE_OFF,
    PRESET_AUTO,
    PRESET_AWAY,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESETS,
    SIGNAL_FEIERABEND,
    SIGNAL_STATE,
    SIGNAL_OVERRIDE,
)

_LOGGER = logging.getLogger(__name__)

INVALID_STATES = (STATE_UNAVAILABLE, STATE_UNKNOWN, None)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([HybridHeatingClimate(entry)])


class HybridHeatingClimate(ClimateEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "hybrid"
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = PRESETS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_min_temp = 5.0
    _attr_max_temp = 28.0

    def __init__(self, entry: ConfigEntry) -> None:
        cfg = {**entry.data, **entry.options}
        self._climate: str = cfg[CONF_CLIMATE]
        self._heater: str = cfg[CONF_HEATER]
        self._desk: str | None = cfg.get(CONF_DESK_PRESENCE)
        self._persons: list[str] = cfg.get(CONF_PERSONS) or []
        self._schedule: str | None = cfg.get(CONF_SCHEDULE)
        self._temp_sensor: str | None = cfg.get(CONF_TEMP_SENSOR)
        self._away_temp = float(cfg[CONF_AWAY_TEMP])
        self._eco_temp = float(cfg[CONF_ECO_TEMP])
        self._hysteresis = float(cfg[CONF_HYSTERESIS])
        self._desk_off_delay = int(cfg[CONF_DESK_OFF_DELAY])
        self._ir_max_runtime = int(cfg[CONF_IR_MAX_RUNTIME])
        self._desk_on_delay = int(cfg.get(CONF_DESK_ON_DELAY, DEFAULT_DESK_ON_DELAY))
        self._ir_only_outside = bool(
            cfg.get(CONF_IR_ONLY_OUTSIDE_SCHEDULE, DEFAULT_IR_ONLY_OUTSIDE_SCHEDULE)
        )
        self._compensation = bool(cfg.get(CONF_COMPENSATION, DEFAULT_COMPENSATION))
        self._boost_enabled = bool(cfg.get(CONF_BOOST, DEFAULT_BOOST))
        self._boost = False
        self._max_offset = float(cfg.get(CONF_MAX_OFFSET, DEFAULT_MAX_OFFSET))
        self._entry_id = entry.entry_id

        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Hybridheizung",
            model="Heizkörper + Infrarot",
        )
        self._attr_hvac_mode = HVACMode.HEAT
        self._attr_preset_mode = PRESET_AUTO
        self._attr_target_temperature = DEFAULT_COMFORT_TEMP
        self._attr_current_temperature = None

        self._lock = asyncio.Lock()
        self._desk_present = False
        self._desk_off_unsub = None
        self._desk_on_unsub = None
        self._offset = 0.0  # aktueller tado-Ausgleich in K
        self._offset_changed: datetime | None = None
        self._last_room_temp: float | None = None
        self._last_room_temp_at: datetime | None = None
        self._temp_source = "unbekannt"
        self._mode: str | None = None
        self._radiator_target: float | str | None = None  # zuletzt gesendetes Soll
        self._ir_since: datetime | None = None
        self._ir_locked = False

    # ------------------------------------------------------------------ Lifecycle

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        if (last := await self.async_get_last_state()) is not None:
            if last.state in (HVACMode.HEAT, HVACMode.OFF):
                self._attr_hvac_mode = HVACMode(last.state)
            if last.attributes.get("preset_mode") in PRESETS:
                self._attr_preset_mode = last.attributes["preset_mode"]
            if (temp := last.attributes.get(ATTR_TEMPERATURE)) is not None:
                self._attr_target_temperature = float(temp)

        tracked = [self._climate, self._heater, *self._persons]
        for ent in (self._desk, self._schedule, self._temp_sensor):
            if ent:
                tracked.append(ent)
        self.async_on_remove(
            async_track_state_change_event(self.hass, tracked, self._async_state_changed)
        )
        self.async_on_remove(
            async_track_time_interval(self.hass, self._async_tick, timedelta(minutes=1))
        )
        self.async_on_remove(self._cancel_desk_timer)
        self.async_on_remove(self._cancel_desk_on_timer)
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_OVERRIDE.format(self._entry_id), self._async_override_changed
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FEIERABEND.format(self._entry_id), self._async_override_changed
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_STATE.format(self._entry_id), self._async_override_changed
            )
        )

        self._desk_present = self._is_on(self._desk) if self._desk else False
        await self._async_control()

    @callback
    def _cancel_desk_timer(self) -> None:
        if self._desk_off_unsub:
            self._desk_off_unsub()
            self._desk_off_unsub = None

    @callback
    def _cancel_desk_on_timer(self) -> None:
        if self._desk_on_unsub:
            self._desk_on_unsub()
            self._desk_on_unsub = None

    @callback
    def _async_override_changed(self) -> None:
        self.hass.async_create_task(self._async_control())

    def _override_active(self) -> bool:
        return bool(self.hass.data.get(DOMAIN, {}).get(self._entry_id, {}).get("override"))

    def _shared(self, key: str) -> bool:
        return bool(self.hass.data.get(DOMAIN, {}).get(self._entry_id, {}).get(key))

    def _feierabend_active(self) -> bool:
        return self._shared("feierabend")

    # -------------------------------------------------------------------- Events

    @callback
    def _async_state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        if entity_id == self._desk:
            self._handle_desk_change()
        self.hass.async_create_task(self._async_control())

    @callback
    def _handle_desk_change(self) -> None:
        if self._is_on(self._desk):
            self._cancel_desk_timer()
            if self._desk_present or self._desk_on_unsub:
                return
            if self._desk_on_delay <= 0:
                self._desk_present = True
                return

            @callback
            def _confirmed(_now: datetime) -> None:
                self._desk_on_unsub = None
                if self._is_on(self._desk):
                    self._desk_present = True
                    self.hass.async_create_task(self._async_control())

            self._desk_on_unsub = async_call_later(
                self.hass, timedelta(minutes=self._desk_on_delay), _confirmed
            )
            return
        # Präsenz weg: ausstehende Einschaltverzögerung verwerfen
        self._cancel_desk_on_timer()
        if not self._desk_present or self._desk_off_unsub:
            return
        if self._desk_off_delay <= 0:
            self._desk_present = False
            return

        @callback
        def _expired(_now: datetime) -> None:
            self._desk_off_unsub = None
            self._desk_present = False
            self.hass.async_create_task(self._async_control())

        self._desk_off_unsub = async_call_later(
            self.hass, timedelta(minutes=self._desk_off_delay), _expired
        )

    async def _async_tick(self, _now: datetime) -> None:
        await self._async_control()

    # ------------------------------------------------------------------- Helpers

    def _state(self, entity_id: str | None):
        return self.hass.states.get(entity_id) if entity_id else None

    def _is_on(self, entity_id: str | None) -> bool:
        st = self._state(entity_id)
        return st is not None and st.state == STATE_ON

    def _anyone_home(self) -> bool:
        if not self._persons:
            return True
        known = []
        for ent in self._persons:
            st = self._state(ent)
            if st is None or st.state in INVALID_STATES:
                continue
            if ent.startswith("zone."):
                try:
                    known.append(int(st.state) > 0)
                except ValueError:
                    continue
            elif ent.startswith(("person.", "device_tracker.")):
                known.append(st.state == STATE_HOME)
            else:
                known.append(st.state == STATE_ON)
        # Unbekannt -> lieber warm als kalt
        return any(known) if known else True

    def _schedule_active(self) -> bool:
        if not self._schedule:
            return True
        return self._is_on(self._schedule)

    def _tado_temperature(self) -> float | None:
        st = self._state(self._climate)
        if st is not None and (temp := st.attributes.get(ATTR_CURRENT_TEMPERATURE)) is not None:
            try:
                return float(temp)
            except (TypeError, ValueError):
                return None
        return None

    def _room_temperature(self) -> float | None:
        """Raumtemperatur bestimmen und die Quelle merken.

        Fällt der Raumsensor aus, wird zuerst der letzte Wert gehalten
        (SENSOR_HOLD). Danach wird aus der tado-Temperatur abzüglich des
        zuletzt gültigen Ausgleichs geschätzt - nie die rohe tado-Temperatur,
        die am Heizkörper deutlich zu hoch misst.
        """
        now = dt_util.utcnow()
        if self._temp_sensor:
            st = self._state(self._temp_sensor)
            if st is not None and st.state not in INVALID_STATES:
                try:
                    temp = float(st.state)
                except ValueError:
                    pass
                else:
                    self._last_room_temp = temp
                    self._last_room_temp_at = now
                    self._temp_source = "raumsensor"
                    return temp
            if (
                self._last_room_temp is not None
                and self._last_room_temp_at is not None
                and now - self._last_room_temp_at <= SENSOR_HOLD
            ):
                self._temp_source = "raumsensor_gehalten"
                return self._last_room_temp
            tado = self._tado_temperature()
            if tado is None:
                self._temp_source = "unbekannt"
                return None
            self._temp_source = "tado_geschaetzt"
            return round(tado - self._offset, 1)
        tado = self._tado_temperature()
        self._temp_source = "tado" if tado is not None else "unbekannt"
        return tado

    def _compute_mode(self) -> str:
        if self._attr_hvac_mode == HVACMode.OFF:
            return MODE_OFF
        preset = self._attr_preset_mode
        if preset == PRESET_AWAY:
            return MODE_AWAY
        if preset == PRESET_ECO:
            return MODE_ECO
        if preset == PRESET_COMFORT:
            return MODE_DESK if self._desk_present else MODE_COMFORT
        # Automatik
        if not self._anyone_home():
            return MODE_AWAY
        if self._shared("timer"):
            return MODE_DESK if self._desk_present else MODE_COMFORT
        if self._feierabend_active():
            return MODE_ECO
        schedule = self._schedule_active() and not self._shared("urlaub")
        if self._desk_present:
            if self._ir_only_outside and not schedule and not self._override_active():
                return MODE_DESK_IR
            return MODE_DESK
        if schedule:
            return MODE_COMFORT
        return MODE_ECO

    def _ir_allowed(self, mode: str) -> bool:
        if mode in (MODE_DESK, MODE_DESK_IR):
            return True
        # Ohne Präsenzmelder dient IR im Komfortmodus als Aufheiz-Booster
        return mode == MODE_COMFORT and not self._desk

    # ------------------------------------------------------------------- Control

    async def _async_control(self) -> None:
        async with self._lock:
            mode = self._compute_mode()
            temp = self._room_temperature()
            self._attr_current_temperature = temp
            self._mode = mode

            target = {
                MODE_OFF: None,
                MODE_AWAY: self._away_temp,
                MODE_ECO: self._eco_temp,
                MODE_DESK_IR: self._eco_temp,
                MODE_COMFORT: self._attr_target_temperature,
                MODE_DESK: self._attr_target_temperature,
            }[mode]
            if mode in (MODE_COMFORT, MODE_DESK):
                self._update_offset(temp)
                self._update_boost(temp)
                if self._boost:
                    target = RADIATOR_MAX
                else:
                    target = min(target + self._offset, RADIATOR_MAX)
            else:
                self._offset = 0.0
                self._offset_changed = None
                self._boost = False
            await self._async_apply_radiator(mode, target)

            ir_on_now = self._is_on(self._heater)
            want_ir = self._decide_ir(mode, temp, ir_on_now)
            await self._async_apply_ir(want_ir, ir_on_now)

            self.async_write_ha_state()

    def _update_boost(self, room_temp: float | None) -> None:
        """Aufheiz-Boost: weit unter Soll das Thermostat ganz aufdrehen.

        tado misst am Heizkörper zu warm und drosselt das Ventil sonst schon,
        bevor der Raum warm ist. Ein- bei Soll-1 K, aus bei Soll-0,5 K.
        """
        if not self._boost_enabled or room_temp is None:
            self._boost = False
            return
        target = self._attr_target_temperature
        if self._boost:
            if room_temp >= target - BOOST_EXIT:
                self._boost = False
        elif room_temp <= target - BOOST_BELOW:
            self._boost = True

    def _update_offset(self, room_temp: float | None) -> None:
        """tado misst am Heizkörper zu warm: Soll um die Differenz anheben.

        0,5-K-Schritte mit Hysterese, begrenzt auf max_offset und höchstens
        eine Änderung alle OFFSET_MIN_INTERVAL. Ist der Raum warm genug, wird
        der Ausgleich nicht weiter erhöht. Ohne echten Raumsensorwert bleibt
        der Ausgleich eingefroren.
        """
        if not self._compensation or not self._temp_sensor:
            self._offset = 0.0
            return
        if room_temp is None or self._temp_source != "raumsensor":
            return  # Sensor weg/gehalten: Ausgleich einfrieren
        tado = self._tado_temperature()
        if tado is None:
            return
        raw = max(0.0, min(tado - room_temp, self._max_offset))
        if abs(raw - self._offset) < 0.5:
            return
        new = round(raw * 2) / 2
        if room_temp >= self._attr_target_temperature and new > self._offset:
            return
        now = dt_util.utcnow()
        if (
            self._offset > 0
            and self._offset_changed is not None
            and now - self._offset_changed < OFFSET_MIN_INTERVAL
        ):
            return
        self._offset = new
        self._offset_changed = now

    def _decide_ir(self, mode: str, temp: float | None, ir_on_now: bool) -> bool:
        if not self._ir_allowed(mode):
            self._ir_locked = False  # Sperre aufheben, sobald der Schreibtisch verlassen wird
            return False
        if self._ir_locked or temp is None:
            return False
        if (
            ir_on_now
            and self._ir_max_runtime > 0
            and self._ir_since is not None
            and dt_util.utcnow() - self._ir_since >= timedelta(minutes=self._ir_max_runtime)
        ):
            _LOGGER.info("Infrarot-Maximallaufzeit erreicht, Panel gesperrt bis Präsenzende")
            self._ir_locked = True
            return False
        setpoint = self._attr_target_temperature
        if ir_on_now:
            return temp < setpoint
        return temp <= setpoint - self._hysteresis

    async def _async_apply_radiator(self, mode: str, target: float | None) -> None:
        st = self._state(self._climate)
        if st is None or st.state in INVALID_STATES:
            return
        modes = st.attributes.get(ATTR_HVAC_MODES, [])

        if mode == MODE_OFF:
            if self._radiator_target == MODE_OFF:
                return
            if HVACMode.OFF in modes:
                if st.state != HVACMode.OFF:
                    await self._call(CLIMATE_DOMAIN, SERVICE_SET_HVAC_MODE,
                                     {ATTR_ENTITY_ID: self._climate, ATTR_HVAC_MODE: HVACMode.OFF})
            else:
                await self._call(CLIMATE_DOMAIN, SERVICE_SET_TEMPERATURE,
                                 {ATTR_ENTITY_ID: self._climate,
                                  ATTR_TEMPERATURE: st.attributes.get("min_temp", 5)})
            self._radiator_target = MODE_OFF
            return

        if self._radiator_target == target:
            return
        current_target = st.attributes.get(ATTR_TEMPERATURE)
        if st.state == HVACMode.HEAT and current_target is not None and float(current_target) == target:
            self._radiator_target = target  # steht schon richtig, kein Aufruf nötig
            return
        data: dict[str, Any] = {ATTR_ENTITY_ID: self._climate, ATTR_TEMPERATURE: target}
        if st.state != HVACMode.HEAT and HVACMode.HEAT in modes:
            data[ATTR_HVAC_MODE] = HVACMode.HEAT
        if await self._call(CLIMATE_DOMAIN, SERVICE_SET_TEMPERATURE, data):
            self._radiator_target = target

    async def _async_apply_ir(self, want: bool, is_on: bool) -> None:
        st = self._state(self._heater)
        if st is None or st.state in INVALID_STATES:
            self._ir_since = None
            return
        if want and not is_on:
            if await self._call("homeassistant", SERVICE_TURN_ON, {ATTR_ENTITY_ID: self._heater}):
                self._ir_since = dt_util.utcnow()
        elif not want and is_on:
            await self._call("homeassistant", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: self._heater})
            self._ir_since = None
        elif want and is_on and self._ir_since is None:
            self._ir_since = dt_util.utcnow()
        elif not want:
            self._ir_since = None

    async def _call(self, domain: str, service: str, data: dict[str, Any]) -> bool:
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Aufruf %s.%s fehlgeschlagen: %s", domain, service, err)
            return False
        return True

    # --------------------------------------------------------------- Properties

    @property
    def hvac_action(self) -> HVACAction:
        if self._attr_hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self._is_on(self._heater):
            return HVACAction.HEATING
        st = self._state(self._climate)
        if st is not None and st.attributes.get(ATTR_HVAC_ACTION) == HVACAction.HEATING:
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        runtime = None
        if self._ir_since is not None:
            runtime = round((dt_util.utcnow() - self._ir_since).total_seconds() / 60)
        return {
            "betriebsart": self._mode,
            "heizkoerper_soll": self._radiator_target,
            "tado_ausgleich_k": self._offset,
            "temperatur_quelle": self._temp_source,
            "aufheiz_boost": self._boost,
            "abend_override": self._override_active(),
            "feierabend": self._feierabend_active(),
            "urlaub": self._shared("urlaub"),
            "heizen_auf_zeit": self._shared("timer"),
            "infrarot_aktiv": self._is_on(self._heater),
            "infrarot_laufzeit_min": runtime,
            "infrarot_gesperrt": self._ir_locked,
            "schreibtisch_belegt": self._desk_present,
            "jemand_zuhause": self._anyone_home(),
            "zeitplan_aktiv": self._schedule_active(),
        }

    # ------------------------------------------------------------------ Services

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self._attr_target_temperature = float(temp)
        if (hvac := kwargs.get(ATTR_HVAC_MODE)) is not None:
            self._attr_hvac_mode = HVACMode(hvac)
        await self._async_control()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self._attr_hvac_mode = hvac_mode
        await self._async_control()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        self._attr_preset_mode = preset_mode
        await self._async_control()

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
