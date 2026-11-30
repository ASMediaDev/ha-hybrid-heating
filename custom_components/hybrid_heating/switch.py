"""Abend-Override: am Schreibtisch auch außerhalb des Zeitplans mit Heizkörper heizen.

Schaltet sich um Mitternacht automatisch ab.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.restore_state import RestoreEntity
import homeassistant.util.dt as dt_util

from .const import DOMAIN, SIGNAL_OVERRIDE

ATTR_ACTIVATED = "aktiviert_am"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([EveningOverrideSwitch(entry)])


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
