# ac_blaster

Reverse-engineering a Broadlink-learned air-conditioner IR remote into a fully
**synthesizable protocol**, plus everything needed to drive the AC from Home
Assistant.

Starting from a handful of `broadlink_remote_*_codes` captures, this project
demonstrates that the AC uses a clean **full-state IR protocol** — so every
command (any mode × fan × temperature × power transition × swing) can be
generated from scratch instead of being learned one button at a time.

**AC unit:** TOCHIO CORONA CSH-U2819R. The decoded protocol below was
reverse-engineered specifically from this unit's remote, though the same
full-state structure is common across CORONA / OEM-rebranded Japanese AC models.

![TOCHIO CORONA CSH-U2819R](aircon.jpg)

---

## TL;DR

- `decoder.py` — decode Broadlink base64 captures to hex.
- `generator.py` — synthesize **any** command from `(mode, temp, fan, transition, swing)`.
- `smartir_export.py` — emit a [SmartIR](https://github.com/litinoveweedle/SmartIR) device file (`9999.json`) for Home Assistant.
- `main.py` — demo of the generator.

```bash
python generator.py        # show example synthesized codes
python smartir_export.py   # (re)generate 9999.json for Home Assistant
```

---

## 1. The data

The remote was learned through a Broadlink device and exported from Home
Assistant as `capture.json` (`broadlink_remote_1cd1d72762b2_codes`). Each value
is a base64 Broadlink IR packet.

`decoder.py` reads `capture.json` and writes `capture_hex.json`, converting each
packet to space-separated hex bytes for inspection.

> **Note:** `chatgpt_out.txt` contains an earlier analysis that concluded the AC
> was a "Midea-style full-state protocol" and produced a generator operating on
> the **raw Broadlink timing bytes**. That analysis was wrong — see below.

## 2. The key insight (what the first analysis missed)

The raw Broadlink bytes (`6f 38 0e 0d ...`) are **pulse-timing durations**, not
protocol state bytes. This is **pulse-distance-modulated** IR:

- every value is a duration in Broadlink ticks (~32.84 µs),
- a short gap (~15 ticks) = bit `0`, a long gap (~44 ticks) = bit `1`,
- the lead-in is ~3.6 ms mark / ~1.8 ms space (classic AC header).

The "monotonic byte shifts" the earlier analysis saw across temperatures were
mostly **capture jitter** layered on the real signal. You have to *demodulate*
the pulses into bits before the protocol appears.

## 3. The decoded protocol

After demodulation, every transmission is **3 frames of 7 bytes** (56 bits each,
**LSB-first**):

```
Frame 1 (state):  28 61 3d  b3  ~b3  b5  ~b5
Frame 2 (fixed):  28 61 6d  ff  00   ff  00
Frame 3 (fixed):  28 61 cd  ff  00   ff  00
```

Only **bytes 3 and 5** of frame 1 carry information; bytes 4 and 6 are their
one's-complement checksums (`b4 = ~b3`, `b6 = ~b5`), and `28 61 3d` is a fixed
header. Frames 2 and 3 are constant across every capture.

### Byte 3 — fan / flags

```
b3 = 0x18 | fan | (0x04 if full-auto) | (0x40 if swing)
     fan:  auto=0b00, veryweak=0b01, weak=0b10, strong=0b11
```

### Byte 5 — mode / transition / temperature

```
b5 = (mode << 6) | (transition << 4) | (temp - 16)
     mode:        hot=0b00, dry=0b01, cool=0b10, circulate=0b11
     transition:  state-change=0b01, off=0b10, on=0b11
     temp:        low nibble = temp - 16  (17 -> 0x1 ... 30 -> 0xe)
     full-auto:   temp nibble fixed at 0x3
```

This model was validated against **all** captures with valid checksums and a
perfectly linear temperature mapping — see `generator.py`'s docstring.

### Power transitions matter (hardware behaviour)

The AC distinguishes three transition types, and **enforces** them:

- **off → on:** only an `on` (transition `11`) code turns the unit on.
- **changing while on:** only a `state-change` (transition `01`) code applies; an
  `on` code received while already running is **ignored**.
- **on → off:** an `off` (transition `10`) code.

So no single code changes state from both power conditions. The robust,
**stateless** solution (see `generate_resync_base64`) bundles the `on` code
followed by the `state-change` code into one packet: whichever applies for the
current power state takes effect and the other is a harmless no-op — no power
cycling.

### Swing

Swing is a **standalone toggle**, confirmed by testing: it is byte 3 bit 6
(`0x40`) layered onto the *current* state-change command (transition `01`). It is
**independent** of the main state — normal commands (bit 6 clear) do not affect
it, so changing temperature while swinging leaves the swing running. Each swing
press sends "current mode/fan/temp + bit 6," and the AC flips its own swing state;
there is no separate on/off code (verified: `swing_to_no_swing_0` decodes to the
same form as the start-swing captures, just for whatever state the unit was in).

Because a swing command re-asserts the current mode/fan/temp, a swing toggle must
be built from the AC's *current* state — otherwise it would also change the
unit's settings. The generator reproduces it exactly with
`transition="state", swing=True`.

## 4. The generator

`generator.py` builds the protocol frame, appends the checksums, and
re-modulates to Broadlink pulse-distance format.

```python
from generator import ACIRGenerator, ACState

gen = ACIRGenerator()

# any combination, captured or not:
gen.generate_base64(ACState(mode="dry", temp=28, fan="strong", transition="on"))

# stateless on+state-change bundle (use this for climate control):
gen.generate_resync_base64(ACState(mode="cool", temp=24, fan="auto"))
```

`ACState` fields:

| field | values | notes |
|---|---|---|
| `mode` | `cool`, `hot`, `dry`, `circulate`, `fullauto` | |
| `temp` | `17`–`30` | ignored for `fullauto` |
| `fan` | `auto`, `veryweak`, `weak`, `strong` | |
| `transition` | `on`, `off`, `state` | `on` = off→on, `state` = change while on |
| `swing` | `True` / `False` | sets byte 3 bit 6 |

Key methods: `generate_hex`, `generate_base64` (single command),
`generate_resync_base64` (stateless on+state-change bundle). The
`INTER_COMMAND_SPACE` constant (~300 ms) sets the gap between the two bundled
presses and may need tuning on hardware.

This fully supersedes the lookup-table approach described in the older
`GENERATOR.md`.

## 5. Home Assistant (SmartIR)

`smartir_export.py` generates `9999.json`, a SmartIR climate device file, using
`generate_resync_base64` for every active cell (so state changes work whether the
AC is on or off, without power-cycling).

Mappings:

| HA HVAC mode | protocol mode |   | HA fan | protocol fan |
|---|---|---|---|---|
| `cool` | cool |   | `auto` | auto |
| `heat` | hot |   | `low` | veryweak |
| `dry` | dry |   | `medium` | weak |
| `fan_only` | circulate |   | `high` | strong |
| `auto` | fullauto | | | |

### Installing in Home Assistant

This uses the **litinoveweedle/SmartIR** fork, which is a **YAML `climate`
platform** (not a UI integration, and *not* configured with a top-level
`smartir:` key — that key belongs only to the original smartHomeHub version).

1. Copy `9999.json` to the fork's codes folder, e.g.
   `config/custom_components/smartir/codes/climate/9999.json`.
2. Add the platform to `configuration.yaml` (no `smartir:` key):

   ```yaml
   climate:
     - platform: smartir
       name: Kitchen AC
       unique_id: kitchen_ac_ir
       device_code: 9999
       controller_data:
         controller_type: Broadlink
         remote_entity: remote.kitchen_blaster
       temperature_sensor: sensor.kitchen_temperature   # optional, display only
       humidity_sensor: sensor.kitchen_humidity          # optional
       power_sensor: binary_sensor.kitchen_ac_power      # optional, real on/off feedback
   ```

3. Check configuration and restart. It appears as the **entity**
   `climate.kitchen_ac` (a YAML platform creates an entity, not a device).

Notes from setting this up:
- `controller_data` must be a **dict** in this fork (not a string), and it does
  **not** accept a `delay` key.
- The device-code JSON requires a `temperatureUnit` field (`"C"`).

## 6. Temperature + humidity control

Home Assistant has no built-in integration for temp + humidity multi-mode logic.
Build it from four `input_number` setpoint helpers + one decision automation:

1. `temp < heat-below` → **heat**
2. `temp > cool-above` → **cool**
3. temp in range and `humidity > dry-above` → **dry**
4. temp in range and `humidity < off-below` → **off**
5. otherwise → hold (the humidity band gives hysteresis)

A `power_sensor` keeps HA's view of on/off accurate (IR is open-loop with no
feedback). For real Python control logic, **pyscript** or **AppDaemon** can
replace the Jinja automation; for a single cohesive *device* you'd write a custom
`custom_components/` integration that owns the sensors and drives the IR directly
via `generator.py`.

## 7. Swing toggle in Home Assistant

Swing is a toggle that re-asserts the current state, so it can't be a SmartIR
swing-mode on the climate entity. Instead it's a separate **button** that sends
the swing code matching the AC's *current* mode/fan/temp.

`swing_export.py` generates:

- `swing_codes.json` — a lookup of swing-toggle codes keyed by
  `"<hvac_mode>_<fan_mode>_<temp>"` (matching the `climate` entity's attributes).
- `swing_script.yaml` — a ready-to-include Home Assistant script (codes embedded,
  no extra integrations needed) that reads `climate.kitchen_ac`, builds the key,
  and sends the matching code via `remote.send_command`.

```bash
python swing_export.py
```

Include the script and add a dashboard button:

```yaml
# configuration.yaml  (merge with your existing scripts)
script: !include swing_script.yaml
```

```yaml
# dashboard
type: button
name: Swing
icon: mdi:weather-windy
tap_action:
  action: perform-action
  perform_action: script.ac_swing_toggle
```

Edit the `climate` / `remote` entity IDs at the top of `swing_export.py` before
generating if yours differ from `climate.kitchen_ac` / `remote.kitchen_blaster`.

---

## Files

| File | Purpose |
|---|---|
| `capture.json` | Raw Broadlink captures exported from Home Assistant |
| `capture_hex.json` | Captures decoded to hex (output of `decoder.py`) |
| `decoder.py` | Decode base64 captures → hex |
| `generator.py` | Synthesize any command; encode to Broadlink base64 |
| `main.py` | Generator demo |
| `smartir_export.py` | Generate the SmartIR device file |
| `9999.json` | Generated SmartIR climate device file |
| `swing_export.py` | Generate swing-toggle codes + HA swing script |
| `swing_codes.json` | Generated swing-toggle code lookup |
| `swing_script.yaml` | Generated HA swing-toggle script |
| `chatgpt_out.txt` | Earlier (incorrect) analysis, kept for reference |
| `GENERATOR.md` | Notes on the superseded lookup-table generator |
