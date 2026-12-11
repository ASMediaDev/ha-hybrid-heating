"""Config- und Options-Flow für die Hybridheizung."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_AWAY_TEMP,
    CONF_CLIMATE,
    CONF_BOOST,
    CONF_COMPENSATION,
    CONF_DESK_OFF_DELAY,
    CONF_DESK_ON_DELAY,
    CONF_IR_ONLY_OUTSIDE_SCHEDULE,
    CONF_MAX_OFFSET,
    CONF_DESK_PRESENCE,
    CONF_ECO_TEMP,
    CONF_HEATER,
    CONF_HYSTERESIS,
    CONF_IR_MAX_RUNTIME,
    CONF_NAME,
    CONF_PERSONS,
    CONF_SCHEDULE,
    CONF_TEMP_SENSOR,
    DEFAULT_AWAY_TEMP,
    DEFAULT_BOOST,
    DEFAULT_COMPENSATION,
    DEFAULT_DESK_OFF_DELAY,
    DEFAULT_DESK_ON_DELAY,
    DEFAULT_IR_ONLY_OUTSIDE_SCHEDULE,
    DEFAULT_MAX_OFFSET,
    DEFAULT_ECO_TEMP,
    DEFAULT_HYSTERESIS,
    DEFAULT_IR_MAX_RUNTIME,
    DEFAULT_NAME,
    DOMAIN,
)

OPTIONAL_ENTITY_KEYS = (CONF_DESK_PRESENCE, CONF_PERSONS, CONF_SCHEDULE, CONF_TEMP_SENSOR)


def _entity(domain: str | list[str], **kwargs: Any) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain, **kwargs))


def _number(minimum: float, maximum: float, step: float, unit: str) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


ENTITIES_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLIMATE): _entity("climate"),
        vol.Required(CONF_HEATER): _entity(["switch", "input_boolean", "light"]),
        vol.Optional(CONF_DESK_PRESENCE): _entity(["binary_sensor", "input_boolean"]),
        vol.Optional(CONF_PERSONS): _entity(
            ["person", "device_tracker", "zone", "binary_sensor", "input_boolean"], multiple=True
        ),
        vol.Optional(CONF_SCHEDULE): _entity(["schedule", "input_boolean", "binary_sensor"]),
        vol.Optional(CONF_TEMP_SENSOR): _entity("sensor", device_class="temperature"),
    }
)

SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_AWAY_TEMP, default=DEFAULT_AWAY_TEMP): _number(5, 25, 0.5, "°C"),
        vol.Required(CONF_ECO_TEMP, default=DEFAULT_ECO_TEMP): _number(5, 25, 0.5, "°C"),
        vol.Required(CONF_HYSTERESIS, default=DEFAULT_HYSTERESIS): _number(0.1, 2, 0.1, "K"),
        vol.Required(CONF_DESK_ON_DELAY, default=DEFAULT_DESK_ON_DELAY): _number(0, 30, 1, "min"),
        vol.Required(CONF_DESK_OFF_DELAY, default=DEFAULT_DESK_OFF_DELAY): _number(0, 60, 1, "min"),
        vol.Required(CONF_IR_MAX_RUNTIME, default=DEFAULT_IR_MAX_RUNTIME): _number(0, 600, 5, "min"),
        vol.Required(
            CONF_IR_ONLY_OUTSIDE_SCHEDULE, default=DEFAULT_IR_ONLY_OUTSIDE_SCHEDULE
        ): selector.BooleanSelector(),
        vol.Required(CONF_COMPENSATION, default=DEFAULT_COMPENSATION): selector.BooleanSelector(),
        vol.Required(CONF_BOOST, default=DEFAULT_BOOST): selector.BooleanSelector(),
        vol.Required(CONF_MAX_OFFSET, default=DEFAULT_MAX_OFFSET): _number(0.5, 5, 0.5, "K"),
    }
)


def _fill_optional(user_input: dict[str, Any]) -> dict[str, Any]:
    """Nicht ausgefüllte optionale Entitäten explizit auf None setzen."""
    data = dict(user_input)
    for key in OPTIONAL_ENTITY_KEYS:
        if not data.get(key):
            data[key] = None
    return data


class HybridHeatingConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_CLIMATE] == user_input[CONF_HEATER]:
                errors["base"] = "same_entity"
            else:
                await self.async_set_unique_id(f"{user_input[CONF_CLIMATE]}|{user_input[CONF_HEATER]}")
                self._abort_if_unique_id_configured()
                self._data = _fill_optional(user_input)
                return await self.async_step_settings()

        schema = vol.Schema(
            {vol.Required(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector()}
        ).extend(ENTITIES_SCHEMA.schema)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            name = self._data.pop(CONF_NAME)
            return self.async_create_entry(title=name, data=self._data, options=user_input)
        return self.async_show_form(step_id="settings", data_schema=SETTINGS_SCHEMA)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HybridHeatingOptionsFlow()


class HybridHeatingOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            if user_input[CONF_CLIMATE] == user_input[CONF_HEATER]:
                errors["base"] = "same_entity"
            else:
                return self.async_create_entry(data=_fill_optional(user_input))

        schema = ENTITIES_SCHEMA.extend(SETTINGS_SCHEMA.schema)
        suggested = {k: v for k, v in current.items() if v is not None}
        if user_input:
            suggested.update(user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
