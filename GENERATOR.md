# AC Blaster - IR Code Generator

A complete IR code generator for Midea-style AC units using captured Broadlink frames.

## What's Included

### 1. `decoder.py`
Converts base64-encoded IR codes from `capture.json` to human-readable hex format in `capture_hex.json`.

```bash
python3 decoder.py
# Outputs: capture_hex.json with hex-encoded codes
```

### 2. `generator.py`
Main IR code generator. Uses captured codes as templates to ensure 100% compatibility.

```python
from generator import ACIRGenerator, ACState

gen = ACIRGenerator()

# Generate a code
state = ACState(mode="cool", temp=24, fan="auto", power="on")
hex_code = gen.generate(state)  # Returns hex string
base64_code = gen.generate_base64(state)  # Returns base64 for Broadlink

# See what's available
print(gen.list_available())
```

### 3. `main.py`
Example usage and demonstration of the generator.

```bash
python3 main.py
# Shows available configs and generates example codes
```

## Available AC Configurations

Based on your captures, the generator supports:

**Cool Mode:**
- Fan: auto
- Temperature: 17-30°C (all temperatures)

**Heat Mode:**
- Temp 26°C:
  - Fan: auto
  - Fan: strong

**Power Control:**
- Turn AC off

## Why This Approach?

The Midea AC IR protocol is complex:
- Multiple timing sections with carrier on/off patterns
- ~350 bytes per command (not just state bytes)
- Protocol variations across different AC models

Rather than reverse-engineer the complete protocol, we use captured codes as templates. This guarantees compatibility with your specific AC remote.

## Output Formats

The generator returns codes in two formats:

### Hex Format
Human-readable space-separated bytes:
```
6f 38 0e 0d 0e 0e 0d 0f 0d 2a 0e 0e 0e 2a ... 00 0d 05
```

### Base64 Format
For use with Broadlink API and IR devices:
```
bzgODQ4ODQ8NKg4ODioNDg4ODSsNDg4ODQ8NDw0qDSsNDg4qDQ8NKg0rDSoOKg0PDQ...
```

## Expanding Captured Codes

To add support for combinations not yet captured (e.g., cool mode with "strong" fan or heat at other temperatures):

1. Use Broadlink app or remote to capture the code from your AC remote
2. Decode it to hex using `decoder.py`
3. Add it to `capture_hex.json` with the appropriate key:
   - Format: `{mode}_{fan}_{temp}` (e.g., `cool_strong_24`)
4. The generator will immediately recognize it

## Example Usage

```python
from generator import ACIRGenerator, ACState

gen = ACIRGenerator()

# Cool to 22°C on auto fan
cool = ACState(mode="cool", temp=22, fan="auto")
code = gen.generate_base64(cool)
# Send code to AC via Broadlink: broadlink.send(base64.b64decode(code))

# Heat to 26°C on strong fan
heat = ACState(mode="heat", temp=26, fan="strong")
code = gen.generate_base64(heat)

# Turn off
off = ACState(power="off")
code = gen.generate_base64(off)
```

## Error Handling

The generator validates all inputs and provides helpful error messages:

```python
# This will fail with helpful error
try:
    code = gen.generate(ACState(mode="cool", temp=26, fan="strong"))
except ValueError as e:
    print(f"Error: {e}")
    # Output: Error: Code 'cool_strong_26' not available in captures.
    #         Available combinations:
    #         cool + auto + 17-30°C
    #         heat + auto + 26°C
    #         heat + strong + 26°C
```

## Technical Details

### Code Structure (354 bytes)

Each IR code follows this pattern:

```
[0-115]      First timing section (header + data)
[115-119]    Separator (00 01 5e 6e or 00 01 5e 6d)
[119-233]    Second timing section
[233-237]    Separator (00 01 5e 6d or similar)
[237-351]    Third timing section
[351-354]    Terminator (00 0d 05)
```

Timing bytes encode IR carrier on/off durations. Different temperatures, modes, and fans result in subtle byte changes throughout all three sections.

### Captured Data Organization

```
capture.json          # Original: base64-encoded
├─ data
│  ├─ aircon
│  │  ├─ cool_auto_17..30
│  │  ├─ hot_auto_26
│  │  ├─ hot_strong_26
│  │  └─ off_0
│  └─ ac
│     └─ temp_capture

capture_hex.json      # Converted: hex-encoded
├─ aircon
│  └─ (same keys as above, hex format)
└─ ac
   └─ (same keys as above, hex format)
```

## Next Steps

1. Test the generator with your Broadlink device
2. Add missing temperature/mode combinations as needed
3. Consider creating a control interface (web UI, CLI, etc.)
