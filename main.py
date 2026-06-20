#!/usr/bin/env python3
"""
AC Blaster - synthesize Broadlink IR commands for the AC from scratch.

Any combination of mode / temperature / fan / transition / swing can be
generated without having captured it -- see generator.py for the protocol.
"""

from generator import ACIRGenerator, ACState


def main():
    gen = ACIRGenerator()

    examples = [
        ("Cool 24C, auto fan, turn ON",
         ACState(mode="cool", temp=24, fan="auto", transition="on")),
        ("Cool 24C, auto fan, turn OFF",
         ACState(mode="cool", temp=24, fan="auto", transition="off")),
        ("Heat 26C, strong fan, change while on",
         ACState(mode="hot", temp=26, fan="strong", transition="state")),
        ("Dry 28C, strong fan, turn ON (never captured)",
         ACState(mode="dry", temp=28, fan="strong", transition="on")),
        ("Circulate, weak fan, turn ON",
         ACState(mode="circulate", temp=24, fan="weak", transition="on")),
        ("Full-auto, turn ON",
         ACState(mode="fullauto", transition="on")),
        ("Swing toggle (currently hot/weak/26)",
         ACState(mode="hot", temp=26, fan="weak", transition="state", swing=True)),
    ]

    for label, state in examples:
        print(label)
        print(f"  frame : {gen.generate_hex(state)}")
        print(f"  base64: {gen.generate_base64(state)}")
        print()


if __name__ == "__main__":
    main()
