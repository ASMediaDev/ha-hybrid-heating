"""Hybridheizung: Heizkörper als Grundlast, Infrarotpanel als Booster am Schreibtisch."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DEFAULT_ABSENT_OFF_MIN, DEFAULT_HEAT_HOURS, DOMAIN

PLATFORMS: list[Platform] = [Platform.CLIMATE, Platform.SWITCH, Platform.NUMBER, Platform.DATE]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Gemeinsamer Zustand zwischen Klima-Entität und Override-Schalter
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "override": False,
        "feierabend": False,
        "urlaub": False,
        "urlaub_bis": None,
        "timer": False,
        "heizdauer_h": DEFAULT_HEAT_HOURS,
        "absent_off_min": DEFAULT_ABSENT_OFF_MIN,
    }
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return ok
