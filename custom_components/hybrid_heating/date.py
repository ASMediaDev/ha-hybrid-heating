"""Letzter Urlaubstag der Hybridheizung."""

from __future__ import annotations

from datetime import date

from homeassistant.components.date import DateEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN, SIGNAL_STATE


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([UrlaubBisDate(entry)])


class UrlaubBisDate(DateEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "urlaub_bis"
    _attr_icon = "mdi:calendar-end"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_urlaub_bis"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_native_value = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            try:
                self._attr_native_value = date.fromisoformat(last.state)
            except ValueError:
                self._attr_native_value = None
        self._publish()

    def _publish(self) -> None:
        self.hass.data[DOMAIN][self._entry_id]["urlaub_bis"] = self._attr_native_value
        async_dispatcher_send(self.hass, SIGNAL_STATE.format(self._entry_id))

    async def async_set_value(self, value: date) -> None:
        self._attr_native_value = value
        self._publish()
        self.async_write_ha_state()
