"""Konstanten für die Hybridheizung."""

DOMAIN = "hybrid_heating"

CONF_NAME = "name"
CONF_CLIMATE = "climate_entity"
CONF_HEATER = "heater_entity"
CONF_DESK_PRESENCE = "desk_presence_entity"
CONF_PERSONS = "person_entities"
CONF_SCHEDULE = "schedule_entity"
CONF_TEMP_SENSOR = "temperature_sensor"

CONF_AWAY_TEMP = "away_temp"
CONF_ECO_TEMP = "eco_temp"
CONF_HYSTERESIS = "hysteresis"
CONF_DESK_OFF_DELAY = "desk_off_delay"
CONF_IR_MAX_RUNTIME = "ir_max_runtime"
CONF_DESK_ON_DELAY = "desk_on_delay"
CONF_IR_ONLY_OUTSIDE_SCHEDULE = "ir_only_outside_schedule"
CONF_COMPENSATION = "compensation"
CONF_BOOST = "boost"
CONF_MAX_OFFSET = "max_offset"

DEFAULT_NAME = "Arbeitszimmer"
DEFAULT_COMFORT_TEMP = 20.0
DEFAULT_AWAY_TEMP = 16.0
DEFAULT_ECO_TEMP = 18.0
DEFAULT_HYSTERESIS = 0.3
DEFAULT_DESK_OFF_DELAY = 5  # Minuten
DEFAULT_IR_MAX_RUNTIME = 120  # Minuten, 0 = unbegrenzt
DEFAULT_DESK_ON_DELAY = 2  # Minuten
DEFAULT_IR_ONLY_OUTSIDE_SCHEDULE = True
DEFAULT_COMPENSATION = True
DEFAULT_BOOST = True
DEFAULT_MAX_OFFSET = 3.0  # K

PRESET_AUTO = "auto"
PRESET_COMFORT = "comfort"
PRESET_ECO = "eco"
PRESET_AWAY = "away"
PRESETS = [PRESET_AUTO, PRESET_COMFORT, PRESET_ECO, PRESET_AWAY]

MODE_OFF = "off"
MODE_AWAY = "away"
MODE_ECO = "eco"
MODE_COMFORT = "comfort"
MODE_DESK = "desk"
SIGNAL_OVERRIDE = "hybrid_heating_override_{}"
SIGNAL_FEIERABEND = "hybrid_heating_feierabend_{}"
SIGNAL_STATE = "hybrid_heating_state_{}"

DEFAULT_HEAT_HOURS = 3.0
DEFAULT_ABSENT_OFF_MIN = 30

MODE_DESK_IR = "desk_ir"  # Schreibtisch außerhalb des Zeitplans: nur Infrarot
