"""Einstellwerte der Hybridheizung: Heizdauer und Abschaltung ohne Präsenz."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_ABSENT_OFF_MIN, DEFAULT_HEAT_HOURS, DOMAIN, SIGNAL_STATE


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities(
        [
            _Setting(entry, "heizdauer_h", "heat_hours", UnitOfTime.HOURS, 0.5, 12, 0.5, DEFAULT_HEAT_HOURS, "mdi:timer-cog-outline"),
            _Setting(entry, "absent_off_min", "absent_off", UnitOfTime.MINUTES, 0, 180, 5, DEFAULT_ABSENT_OFF_MIN, "mdi:account-clock-outline"),
        ]
    )


class _Setting(RestoreNumber):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, key, tkey, unit, vmin, vmax, step, default, icon) -> None:
        self._entry_id = entry.entry_id
        self._key = key
        self._attr_translation_key = tkey
        self._attr_unique_id = f"{entry.entry_id}_{tkey}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_native_unit_of_measurement = unit
        self._attr_native_min_value = vmin
        self._attr_native_max_value = vmax
        self._attr_native_step = step
        self._attr_native_value = default
        self._attr_icon = icon

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) is not None and last.native_value is not None:
            self._attr_native_value = last.native_value
        self._publish()

    def _publish(self) -> None:
        self.hass.data[DOMAIN][self._entry_id][self._key] = self._attr_native_value
        async_dispatcher_send(self.hass, SIGNAL_STATE.format(self._entry_id))

    async def async_set_native_value(self, value: float) -> None:
        self._attr_native_value = value
        self._publish()
        self.async_write_ha_state()
