"""
AC IR code generator (Midea/Hisense-family full-state protocol).

Reverse-engineered from Broadlink captures. Every command is synthesized from
scratch -- no lookup table -- by building the protocol state frame, appending
inverted-byte checksums, and re-modulating to Broadlink pulse-distance format.

Protocol (verified against all captured codes):

  Transmission = 3 frames of 7 bytes each, LSB-first per byte:
    Frame 1 (state):  28 61 3d  b3  ~b3  b5  ~b5
    Frame 2 (fixed):  28 61 6d  ff  00   ff  00
    Frame 3 (fixed):  28 61 cd  ff  00   ff  00

    b3 = 0x18 | fan | (0x04 if full-auto) | (0x40 if swing)
         fan:  auto=0b00, veryweak=0b01, weak=0b10, strong=0b11
    b5 = (mode << 6) | (transition << 4) | (temp - 16)
         mode:        hot=0b00, dry=0b01, cool=0b10, circulate=0b11
         transition:  state-change=0b01, off=0b10, on=0b11
         full-auto:   temp nibble fixed at 0x3

  Swing is a momentary toggle: the current state-change command with bit 6 of
  byte 3 set. byte4 = ~byte3, byte6 = ~byte5 (one's-complement checksums).
"""

import base64
from dataclasses import dataclass, replace

# --- Protocol field tables -------------------------------------------------

FAN = {"auto": 0b00, "veryweak": 0b01, "weak": 0b10, "strong": 0b11}
MODE = {"hot": 0b00, "dry": 0b01, "cool": 0b10, "circulate": 0b11}
TRANSITION = {"state": 0b01, "off": 0b10, "on": 0b11}

TEMP_MIN, TEMP_MAX = 17, 30
FULLAUTO_TEMP_NIBBLE = 0x3  # full-auto ignores temperature; nibble is fixed

# --- Broadlink pulse timings (ticks of ~32.84us), from canonical captures ---

LEAD_MARK = 110
LEAD_SPACE = 56
BIT_MARK = 12
ZERO_SPACE = 15
ONE_SPACE = 44
GAP_SPACE = 350     # gap between frames
END_SPACE = 3333    # gap after final frame (~109ms)
INTER_COMMAND_SPACE = 9100  # idle between bundled off+on commands (~300ms); tune on hardware

FIXED_FRAME_2 = [0x28, 0x61, 0x6d, 0xff, 0x00, 0xff, 0x00]
FIXED_FRAME_3 = [0x28, 0x61, 0xcd, 0xff, 0x00, 0xff, 0x00]
HEADER = [0x28, 0x61, 0x3d]


@dataclass
class ACState:
    mode: str                 # cool | hot | dry | circulate | fullauto
    temp: int = 24            # 17-30 (ignored for fullauto)
    fan: str = "auto"         # auto | veryweak | weak | strong
    transition: str = "on"    # on (off->on) | off (on->off) | state (already on)
    swing: bool = False       # momentary swing toggle


class ACIRGenerator:
    """Synthesizes Broadlink IR codes for any AC state."""

    def _state_bytes(self, s: ACState):
        """Build byte 3 and byte 5 of the state frame."""
        if s.fan not in FAN:
            raise ValueError(f"fan must be one of {list(FAN)}, got {s.fan!r}")
        if s.transition not in TRANSITION:
            raise ValueError(
                f"transition must be one of {list(TRANSITION)}, got {s.transition!r}"
            )

        fullauto = s.mode == "fullauto"

        # byte 3: base + fan + flags
        b3 = 0x18 | FAN[s.fan]
        if fullauto:
            b3 |= 0x04
        if s.swing:
            b3 |= 0x40

        # byte 5: mode + transition + temp
        if fullauto:
            mode_bits = MODE["cool"]
            temp_nibble = FULLAUTO_TEMP_NIBBLE
        else:
            if s.mode not in MODE:
                raise ValueError(
                    f"mode must be one of {list(MODE) + ['fullauto']}, got {s.mode!r}"
                )
            if not (TEMP_MIN <= s.temp <= TEMP_MAX):
                raise ValueError(
                    f"temp must be {TEMP_MIN}-{TEMP_MAX}, got {s.temp}"
                )
            mode_bits = MODE[s.mode]
            temp_nibble = (s.temp - 16) & 0xF

        b5 = (mode_bits << 6) | (TRANSITION[s.transition] << 4) | temp_nibble
        return b3, b5

    def frame_bytes(self, s: ACState):
        """Return the full 3-frame, 21-byte payload for the given state."""
        b3, b5 = self._state_bytes(s)
        frame1 = HEADER + [b3, (~b3) & 0xFF, b5, (~b5) & 0xFF]
        return frame1, list(FIXED_FRAME_2), list(FIXED_FRAME_3)

    def generate_hex(self, s: ACState) -> str:
        """Return the state frame as a space-separated hex string."""
        f1, _, _ = self.frame_bytes(s)
        return " ".join(f"{b:02x}" for b in f1)

    def _pulses(self, s: ACState):
        """Build the full Broadlink pulse-duration list."""
        frames = self.frame_bytes(s)
        pulses = []
        for idx, frame in enumerate(frames):
            pulses += [LEAD_MARK, LEAD_SPACE]
            for byte in frame:
                for bit in range(8):  # LSB first
                    pulses.append(BIT_MARK)
                    pulses.append(ONE_SPACE if (byte >> bit) & 1 else ZERO_SPACE)
            last = idx == len(frames) - 1
            pulses += [BIT_MARK, END_SPACE if last else GAP_SPACE]
        return pulses

    def _encode_packet(self, pulses) -> str:
        """Encode a pulse-duration list into a Broadlink base64 string."""
        payload = []
        for v in pulses:
            if v < 256:
                payload.append(v)
            else:
                payload += [0x00, (v >> 8) & 0xFF, v & 0xFF]
        n = len(payload)
        packet = [0x26, 0x00, n & 0xFF, (n >> 8) & 0xFF] + payload
        return base64.b64encode(bytes(packet)).decode("ascii")

    def generate_base64(self, s: ACState) -> str:
        """Return a single IR command as a Broadlink base64 string."""
        return self._encode_packet(self._pulses(s))

    def generate_resync_base64(self, s: ACState) -> str:
        """
        Return one packet that sends the ON then the STATE-CHANGE code for `s`.

        This is stateless and does not power-cycle: if the AC is off, the "on"
        code powers it to the target and the state-change is a no-op; if the AC
        is on, the "on" code is ignored and the state-change applies the target.
        Both halves carry the same mode/fan/temp. Use this for climate/SmartIR
        cells, since neither code alone works from both power states.
        """
        on_pulses = self._pulses(replace(s, transition="on", swing=False))
        state_pulses = self._pulses(replace(s, transition="state", swing=False))
        # replace ON's trailing end-gap with a longer inter-command idle
        pulses = on_pulses[:-1] + [INTER_COMMAND_SPACE] + state_pulses
        return self._encode_packet(pulses)


# Convenience constructors -------------------------------------------------

def command(mode, temp=24, fan="auto", transition="on", swing=False) -> str:
    """Build a Broadlink base64 command in one call."""
    return ACIRGenerator().generate_base64(
        ACState(mode=mode, temp=temp, fan=fan, transition=transition, swing=swing)
    )


if __name__ == "__main__":
    gen = ACIRGenerator()

    print("Cool, 24C, auto fan, turning on:")
    s = ACState(mode="cool", temp=24, fan="auto", transition="on")
    print("  state frame:", gen.generate_hex(s))
    print("  base64:", gen.generate_base64(s))

    print("\nSwing toggle while in hot/weak/26:")
    s = ACState(mode="hot", temp=26, fan="weak", transition="state", swing=True)
    print("  state frame:", gen.generate_hex(s))
    print("  base64:", gen.generate_base64(s))
