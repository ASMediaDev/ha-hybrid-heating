# Hybrid Heating for Home Assistant

[![hacs](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz/)
[![Validate](https://github.com/asmediadev/ha-hybrid-heating/actions/workflows/validate.yml/badge.svg)](https://github.com/asmediadev/ha-hybrid-heating/actions/workflows/validate.yml)

Combines a **radiator thermostat** (e.g. tado via HomeKit) as base load with an **infrared panel** on a smart plug as a fast booster at the desk. Schedule, geofencing and desk presence all run locally in Home Assistant – no vendor app or cloud schedule needed.

*Deutsche Beschreibung weiter unten.*

## How it works

| Situation | Radiator | Infrared panel |
|---|---|---|
| Nobody home | away temperature | off |
| Home, schedule off | eco temperature | off |
| Home, schedule on | setpoint (+ compensation) | off |
| At the desk, schedule on | setpoint (+ compensation) | on until setpoint |
| At the desk, outside schedule\* | eco temperature | on until setpoint |
| …with **evening override** | setpoint (+ compensation) | on until setpoint |
| **After work** switch on | eco temperature | off |
| **Vacation** switch on | like outside schedule (eco) | at the desk only |
| **Timed heating** switch on | setpoint (+ compensation) | at the desk |

\* only with "outside schedule infrared only" enabled (default).

- **Presence delays** – desk presence must last a few minutes before heating starts; after leaving, the desk counts as occupied for a while.
- **Thermostat compensation** – a radiator thermostat measures warmer than the room. The difference to your room sensor is added to its setpoint (0.5 K steps, limited, changed at most every 10 min).
- **Warm-up boost** – while the room is more than 1 K below the setpoint, the thermostat gets 25 °C so its valve opens fully.
- **Sensor dropouts** – if the room sensor goes unavailable, its last value is held for 30 min, then estimated from the thermostat minus compensation.
- **Evening override** (switch) – the radiator also heats at the desk outside the schedule. Resets at midnight.
- **After work** (switch) – radiator to eco and panel off until the schedule starts next time.
- **Vacation** (switch + date) – the schedule is ignored until the *last vacation day* (inclusive) or until you switch it off; the desk still gets the infrared panel.
- **Timed heating** (switch) – comfort for the configured *heating duration* (default 3 h), regardless of schedule, vacation and after-work mode.
- **Off without presence** – evening override and timed heating switch off when the desk has been empty for the configured time (default 30 min, 0 = never).
- **Safety** – maximum continuous infrared runtime; the panel stays locked until you leave the desk.
- **Gentle on batteries** – the thermostat is only written when its target changes.

Presets: auto (default), comfort (ignore schedule), eco, away. *Off* turns off thermostat and panel.

State attributes for dashboards: `betriebsart` (`away`, `eco`, `comfort`, `desk`, `desk_ir`, `off`), `heizkoerper_soll`, `tado_ausgleich_k`, `temperatur_quelle`, `aufheiz_boost`, `abend_override`, `feierabend`, `urlaub`, `heizen_auf_zeit`, `infrarot_aktiv`, `infrarot_laufzeit_min`, `infrarot_gesperrt`, `schreibtisch_belegt`, `jemand_zuhause`, `zeitplan_aktiv`.

## Installation

### HACS (recommended)

1. HACS → ⋮ → *Custom repositories* → `https://github.com/asmediadev/ha-hybrid-heating`, type *Integration*.
2. Install **Hybrid Heating**, restart Home Assistant.

### Manual

Copy `custom_components/hybrid_heating` into your `config/custom_components` folder and restart.

### Setup

Settings → Devices & services → Add integration → **Hybridheizung**. Select thermostat, infrared plug, presence sensor, persons (geofencing), schedule helper and a room temperature sensor outside the panel's radiation. Everything can be changed later via *Configure*.

### tado locally via HomeKit

Without Auto-Assist tado allows only 100 cloud requests per day. Add tado through the *HomeKit Device* integration instead and set "Manual control on tado device" to *Until you resume schedule* in the tado app for the room, otherwise the tado schedule overrides Home Assistant.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

---

## Deutsch

Heizkörper (z. B. tado über HomeKit) als Grundlast, Infrarotpanel als schneller Booster am Schreibtisch. Zeitplan, Geofencing und Präsenz laufen komplett in Home Assistant.

- **Regelung:** siehe Tabelle oben. Am Schreibtisch heizt das Panel, bis das Soll erreicht ist; außerhalb des Zeitplans bleibt der Heizkörper auf Eco.
- **tado-Ausgleich:** Das Thermostat misst am Heizkörper zu warm, die Differenz zum Raumsensor wird auf sein Soll aufgeschlagen.
- **Aufheiz-Boost:** Liegt der Raum mehr als 1 K unter dem Soll, bekommt das Thermostat 25 °C, damit das Ventil ganz öffnet.
- **Abend-Override:** Schalter, mit dem abends am Schreibtisch auch der Heizkörper mitheizt. Geht um Mitternacht aus.
- **Feierabend:** Schalter, der Heizkörper auf Eco und Panel aus stellt, bis der Zeitplan das nächste Mal startet.
- **Urlaub:** Schalter plus Datum „Letzter Urlaubstag“. Der Zeitplan ruht bis einschließlich dieses Tages, am Schreibtisch heizt nur das Panel.
- **Heizen auf Zeit:** Schalter für Komfort über die eingestellte Heizdauer (Standard 3 h), z. B. zum Basteln im Urlaub.
- **Aus ohne Präsenz:** Abend-Override und Heizen auf Zeit gehen aus, wenn der Schreibtisch länger als die eingestellte Zeit leer ist (Standard 30 min).
- **Installation:** über HACS als benutzerdefiniertes Repository (siehe oben) oder Ordner manuell kopieren. Danach Einstellungen → Geräte & Dienste → Integration hinzufügen → „Hybridheizung“.

## License

MIT – see [LICENSE](LICENSE).

## Changelog

- **0.3.0** – Urlaub (Schalter + letzter Urlaubstag), Heizen auf Zeit (Schalter + Heizdauer), automatisches Ausschalten von Override und Heizen auf Zeit ohne Präsenz; neue Attribute `urlaub`, `heizen_auf_zeit`.
- **0.2.3** – Neuer Schalter „Feierabend“: Heizkörper auf Eco und Infrarot aus, bis der Zeitplan das nächste Mal startet (ohne Zeitplan: bis Mitternacht). Übersteht Neustarts; neues Attribut `feierabend`.
- **0.2.2** – Aufheiz-Boost: Liegt der Raum mehr als 1 K unter dem Soll, bekommt das Thermostat 25 °C (Ventil ganz offen); Ausstieg bei Soll − 0,5 K. Abschaltbar in den Optionen; neues Attribut `aufheiz_boost`.
- **0.2.1** – Raumsensor-Ausfall: letzter Wert wird 30 min gehalten, danach Schätzung aus tado minus Ausgleich (kein Flattern mehr); tado-Ausgleich ändert sich höchstens alle 10 min; neues Attribut `temperatur_quelle`.
- **0.2.0** – Einschaltverzögerung Präsenz, „Außerhalb des Zeitplans nur Infrarot“, Abend-Override mit Mitternachts-Reset, automatischer tado-Ausgleich.
- **0.1.0** – Erste Version.
