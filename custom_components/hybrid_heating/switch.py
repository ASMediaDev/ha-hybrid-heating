"""Schalter der Hybridheizung.

- Abend-Override: am Schreibtisch auch außerhalb des Zeitplans mit Heizkörper
  heizen. Schaltet sich um Mitternacht automatisch ab.
- Feierabend: Heizung bis zum nächsten Start des Zeitplans auf Eco, Infrarot
  aus. Schaltet sich ab, sobald der Zeitplan wieder einschaltet (ohne Zeitplan:
  um Mitternacht).
- Urlaub: Zeitplan aussetzen (Büro auf Eco, am Schreibtisch nur Infrarot) bis
  einschließlich „Letzter Urlaubstag“ oder bis zum Ausschalten.
- Heizen auf Zeit: Komfort für die eingestellte Heizdauer, unabhängig von
  Zeitplan, Urlaub und Feierabend.
Abend-Override und Heizen auf Zeit gehen außerdem aus, wenn der Schreibtisch
länger als „Aus ohne Präsenz nach“ leer ist.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.restore_state import RestoreEntity
import homeassistant.util.dt as dt_util

from datetime import timedelta

from .const import (
    CONF_DESK_PRESENCE,
    CONF_SCHEDULE,
    DOMAIN,
    SIGNAL_FEIERABEND,
    SIGNAL_OVERRIDE,
    SIGNAL_STATE,
)

ATTR_ACTIVATED = "aktiviert_am"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(
        [EveningOverrideSwitch(entry), FeierabendSwitch(entry), UrlaubSwitch(entry), HeatTimerSwitch(entry)]
    )


class _PresenceAutoOff:
    """Schalter geht aus, wenn der Schreibtisch zu lange leer ist."""

    _desk: str | None = None
    _absent_unsub = None

    def _setup_presence(self) -> None:
        if self._desk:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._desk], self._presence_changed)
            )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_STATE.format(self._entry_id), self._check_presence)
        )
        self.async_on_remove(self._cancel_absent)

    @callback
    def _presence_changed(self, _event: Event[EventStateChangedData]) -> None:
        self._check_presence()

    @callback
    def _check_presence(self) -> None:
        minutes = float(self.hass.data[DOMAIN][self._entry_id].get("absent_off_min") or 0)
        st = self.hass.states.get(self._desk) if self._desk else None
        if not self._attr_is_on or not self._desk or minutes <= 0 or (st is not None and st.state == STATE_ON):
            self._cancel_absent()
            return
        if self._absent_unsub is None:
            self._absent_unsub = async_call_later(self.hass, minutes * 60, self._absent_timeout)

    @callback
    def _absent_timeout(self, _now: datetime) -> None:
        self._absent_unsub = None
        if self._attr_is_on:
            self._set(False)

    @callback
    def _cancel_absent(self) -> None:
        if self._absent_unsub is not None:
            self._absent_unsub()
            self._absent_unsub = None


class EveningOverrideSwitch(_PresenceAutoOff, SwitchEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "override"
    _attr_icon = "mdi:sofa-single"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry_id = entry.entry_id
        self._desk = {**entry.data, **entry.options}.get(CONF_DESK_PRESENCE)
        self._attr_unique_id = f"{entry.entry_id}_override"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_is_on = False
        self._activated: str | None = None  # Datum (ISO) des Einschaltens

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == STATE_ON:
            # Nur wiederherstellen, wenn am selben Tag eingeschaltet
            if last.attributes.get(ATTR_ACTIVATED) == dt_util.now().date().isoformat():
                self._attr_is_on = True
                self._activated = last.attributes[ATTR_ACTIVATED]
        self._publish()
        self.async_on_remove(
            async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=0)
        )
        self._setup_presence()
        self._check_presence()

    @callback
    def _midnight(self, _now: datetime) -> None:
        if self._attr_is_on:
            self._set(False)

    @callback
    def _set(self, value: bool) -> None:
        self._attr_is_on = value
        self._activated = dt_util.now().date().isoformat() if value else None
        self._publish()
        self._check_presence()
        self.async_write_ha_state()

    @callback
    def _publish(self) -> None:
        self.hass.data[DOMAIN][self._entry_id]["override"] = self._attr_is_on
        async_dispatcher_send(self.hass, SIGNAL_OVERRIDE.format(self._entry_id))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {ATTR_ACTIVATED: self._activated}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set(False)


ATTR_ACTIVATED_AT = "aktiviert_um"


class FeierabendSwitch(SwitchEntity, RestoreEntity):
    """Heizung für den Rest des Tages ruhen lassen."""

    _attr_has_entity_name = True
    _attr_translation_key = "feierabend"
    _attr_icon = "mdi:home-export-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        cfg = {**entry.data, **entry.options}
        self._entry_id = entry.entry_id
        self._schedule: str | None = cfg.get(CONF_SCHEDULE)
        self._attr_unique_id = f"{entry.entry_id}_feierabend"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_is_on = False
        self._activated_at: datetime | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == STATE_ON:
            activated = dt_util.parse_datetime(str(last.attributes.get(ATTR_ACTIVATED_AT) or ""))
            if activated is not None and not self._expired_since(activated):
                self._attr_is_on = True
                self._activated_at = activated
        self._publish()
        if self._schedule:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [self._schedule], self._schedule_changed)
            )
        else:
            self.async_on_remove(
                async_track_time_change(self.hass, self._midnight, hour=0, minute=0, second=0)
            )

    def _expired_since(self, activated: datetime) -> bool:
        """Ist der Zeitplan seit dem Einschalten neu gestartet (z. B. während eines Neustarts)?"""
        if self._schedule:
            st = self.hass.states.get(self._schedule)
            return st is not None and st.state == STATE_ON and st.last_changed > activated
        return dt_util.as_local(activated).date() != dt_util.now().date()

    @callback
    def _schedule_changed(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if (
            self._attr_is_on
            and new is not None
            and new.state == STATE_ON
            and (old is None or old.state != STATE_ON)
        ):
            self._set(False)

    @callback
    def _midnight(self, _now: datetime) -> None:
        if self._attr_is_on:
            self._set(False)

    @callback
    def _set(self, value: bool) -> None:
        self._attr_is_on = value
        self._activated_at = dt_util.utcnow() if value else None
        self._publish()
        self.async_write_ha_state()

    @callback
    def _publish(self) -> None:
        self.hass.data[DOMAIN][self._entry_id]["feierabend"] = self._attr_is_on
        async_dispatcher_send(self.hass, SIGNAL_FEIERABEND.format(self._entry_id))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            ATTR_ACTIVATED_AT: self._activated_at.isoformat() if self._activated_at else None
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set(False)


class UrlaubSwitch(SwitchEntity, RestoreEntity):
    """Zeitplan aussetzen, solange Urlaub ist."""

    _attr_has_entity_name = True
    _attr_translation_key = "urlaub"
    _attr_icon = "mdi:beach"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_urlaub"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_is_on = False

    def _data(self) -> dict[str, Any]:
        return self.hass.data[DOMAIN][self._entry_id]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == STATE_ON:
            self._attr_is_on = True
        self._publish()
        self.async_on_remove(
            async_track_time_change(self.hass, self._check_end, hour=0, minute=0, second=1)
        )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_STATE.format(self._entry_id), self._check_end)
        )
        self._check_end()

    @callback
    def _check_end(self, _now: datetime | None = None) -> None:
        last_day = self._data().get("urlaub_bis")
        if self._attr_is_on and last_day is not None and dt_util.now().date() > last_day:
            self._set(False)

    @callback
    def _set(self, value: bool) -> None:
        if self._attr_is_on == value:
            return
        self._attr_is_on = value
        self._publish()
        self.async_write_ha_state()

    @callback
    def _publish(self) -> None:
        self._data()["urlaub"] = self._attr_is_on
        async_dispatcher_send(self.hass, SIGNAL_OVERRIDE.format(self._entry_id))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        last_day = self._data().get("urlaub_bis") if self.hass else None
        return {"letzter_urlaubstag": last_day.isoformat() if last_day else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set(True)
        self._check_end()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set(False)


ATTR_ENDS_AT = "endet_um"


class HeatTimerSwitch(_PresenceAutoOff, SwitchEntity, RestoreEntity):
    """Komfort für eine begrenzte Zeit, z. B. zum Basteln im Urlaub."""

    _attr_has_entity_name = True
    _attr_translation_key = "heat_timer"
    _attr_icon = "mdi:timer-play-outline"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry_id = entry.entry_id
        self._desk = {**entry.data, **entry.options}.get(CONF_DESK_PRESENCE)
        self._attr_unique_id = f"{entry.entry_id}_heat_timer"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_is_on = False
        self._ends_at: datetime | None = None
        self._end_unsub = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == STATE_ON:
            ends = dt_util.parse_datetime(str(last.attributes.get(ATTR_ENDS_AT) or ""))
            if ends is not None and ends > dt_util.utcnow():
                self._attr_is_on = True
                self._ends_at = ends
                self._schedule_end()
        self._publish()
        self.async_on_remove(self._cancel_end)
        self._setup_presence()
        self._check_presence()

    def _schedule_end(self) -> None:
        self._cancel_end()
        if self._ends_at is not None:
            delay = max(0.0, (self._ends_at - dt_util.utcnow()).total_seconds())
            self._end_unsub = async_call_later(self.hass, delay, self._timeout)

    @callback
    def _cancel_end(self) -> None:
        if self._end_unsub is not None:
            self._end_unsub()
            self._end_unsub = None

    @callback
    def _timeout(self, _now: datetime) -> None:
        self._end_unsub = None
        self._set(False)

    @callback
    def _set(self, value: bool) -> None:
        self._attr_is_on = value
        if value:
            hours = float(self.hass.data[DOMAIN][self._entry_id].get("heizdauer_h") or 1)
            self._ends_at = dt_util.utcnow() + timedelta(hours=hours)
            self._schedule_end()
        else:
            self._ends_at = None
            self._cancel_end()
        self._publish()
        self._check_presence()
        self.async_write_ha_state()

    @callback
    def _publish(self) -> None:
        self.hass.data[DOMAIN][self._entry_id]["timer"] = self._attr_is_on
        async_dispatcher_send(self.hass, SIGNAL_OVERRIDE.format(self._entry_id))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {ATTR_ENDS_AT: self._ends_at.isoformat() if self._ends_at else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set(False)
