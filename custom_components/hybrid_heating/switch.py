"""Schalter der Hybridheizung.

- Abend-Override: am Schreibtisch auch außerhalb des Zeitplans mit Heizkörper
  heizen. Schaltet sich um Mitternacht automatisch ab.
- Feierabend: Heizung bis zum nächsten Start des Zeitplans auf Eco, Infrarot
  aus. Schaltet sich ab, sobald der Zeitplan wieder einschaltet (ohne Zeitplan:
  um Mitternacht).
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
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.restore_state import RestoreEntity
import homeassistant.util.dt as dt_util

from .const import CONF_SCHEDULE, DOMAIN, SIGNAL_FEIERABEND, SIGNAL_OVERRIDE

ATTR_ACTIVATED = "aktiviert_am"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([EveningOverrideSwitch(entry), FeierabendSwitch(entry)])


class EveningOverrideSwitch(SwitchEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "override"
    _attr_icon = "mdi:sofa-single"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry_id = entry.entry_id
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

    @callback
    def _midnight(self, _now: datetime) -> None:
        if self._attr_is_on:
            self._set(False)

    @callback
    def _set(self, value: bool) -> None:
        self._attr_is_on = value
        self._activated = dt_util.now().date().isoformat() if value else None
        self._publish()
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
