"""
Export a SmartIR climate device file (JSON) from the AC IR generator.

SmartIR (https://github.com/smartHomeHub/SmartIR) drives a Home Assistant
`climate` entity from a JSON table of Broadlink base64 codes. This script fills
that table for every mode / fan / temperature using generator.py.

Run:  python smartir_export.py
Out:  9999.json  (copy to <config>/custom_components/smartir/codes/climate/)

Transition handling:
  SmartIR sends one code per (mode, fan, temp) and a single "off" code -- it has
  no concept of "currently on vs off". This AC needs DIFFERENT codes depending on
  current power: an "on" code only works from off, a state-change code only works
  while on. So every active cell bundles BOTH (generate_resync_base64): whichever
  applies for the current power state takes effect and the other is a no-op. This
  is stateless and does not power-cycle the unit.
"""

import json
from generator import ACIRGenerator, ACState

gen = ACIRGenerator()

# Home Assistant standard HVAC mode  ->  this AC's protocol mode
MODE_MAP = {
    "cool": "cool",
    "heat": "hot",
    "dry": "dry",
    "fan_only": "circulate",
    "auto": "fullauto",
}

# Home Assistant fan mode label  ->  this AC's protocol fan speed
FAN_MAP = {
    "auto": "auto",
    "low": "veryweak",
    "medium": "weak",
    "high": "strong",
}

TEMP_MIN, TEMP_MAX = 17, 30


def active_code(mode, fan, temp):
    """Stateless on+state-change code for an active state. Full-auto ignores fan/temp."""
    if mode == "fullauto":
        st = ACState(mode="fullauto", fan="auto")
    else:
        st = ACState(mode=mode, fan=fan, temp=temp)
    return gen.generate_resync_base64(st)


def off_code():
    """Single off command (canonical state)."""
    return gen.generate_base64(ACState(mode="cool", fan="auto", temp=24, transition="off"))


def build_commands():
    commands = {"off": off_code()}
    for ha_mode, mode in MODE_MAP.items():
        commands[ha_mode] = {}
        for ha_fan, fan in FAN_MAP.items():
            commands[ha_mode][ha_fan] = {
                str(t): active_code(mode, fan, t)
                for t in range(TEMP_MIN, TEMP_MAX + 1)
            }
    return commands


def main():
    device = {
        "manufacturer": "Generic",
        "supportedModels": ["broadlink_remote_1cd1d72762b2"],
        "supportedController": "Broadlink",
        "commandsEncoding": "Base64",
        "temperatureUnit": "C",
        "minTemperature": float(TEMP_MIN),
        "maxTemperature": float(TEMP_MAX),
        "precision": 1.0,
        "operationModes": list(MODE_MAP.keys()),
        "fanModes": list(FAN_MAP.keys()),
        "commands": build_commands(),
    }

    out = "9999.json"
    with open(out, "w") as f:
        json.dump(device, f, indent=2)
    print(f"Wrote {out}")
    print(f"  modes: {device['operationModes']}")
    print(f"  fans:  {device['fanModes']}")
    print(f"  temps: {TEMP_MIN}-{TEMP_MAX}")
    total = sum(
        len(t) for m in device["commands"].values()
        if isinstance(m, dict) for t in m.values()
    )
    print(f"  total active codes: {total} (+1 off)")


if __name__ == "__main__":
    main()
