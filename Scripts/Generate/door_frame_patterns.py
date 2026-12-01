#!/usr/bin/env python3
"""Compile editable MC door compositions (.json -> *_door_patterns.asm)."""
import argparse
import json
from pathlib import Path
import re

MC_KITS_DIR = Path(__file__).resolve().parents[2] / "Dungeons/Data/mc_kits"
# These sizes and offsets are the contract of the native copy and redraw hooks.
FACES = {
    "N": ([-1, 0], [6, 4], [0, 2]),
    "S": ([-1, 0], [6, 4], [0, -2]),
    "W": ([0, -1], [4, 6], [2, 0]),
    "E": ([0, -1], [4, 6], [-2, 0]),
}

KIT_SPECS = {
    "glacia_estate_timber": {
        "json": "estate_door_frames.json",
        "asm": "estate_door_patterns.asm",
        "prefix": "EstateArt_",
        "lookup": "EstateDoor_PatternLookup",
        "require_grandexit": True,
    },
    "d8_spire_marble": {
        "json": "spire_door_frames.json",
        "asm": "spire_door_patterns.asm",
        "prefix": "SpireArt_",
        "lookup": "SpireDoor_PatternLookup",
        "require_grandexit": False,
    },
}


def compile_frames(spec, prefix="EstateArt_", lookup_label="EstateDoor_PatternLookup", require_grandexit=True):
    if spec["format_version"] != 1 or spec["floor_word"] != "FFFF":
        raise ValueError("Unsupported frame format or floor instruction")
    for face, contract in FACES.items():
        entry = spec["regular_faces"][face]
        if tuple(entry[key] for key in ("origin", "size", "floor_sample")) != contract:
            raise ValueError(f"Unsupported native geometry for {face}")

    fancy = spec.get("south_fancy_exit")
    fancy_stamp = fancy["stamp"] if fancy else None
    if require_grandexit:
        expected = dict(door_type="0A", stamp=f"{prefix}Grandexit_S", origin=[-3, -2], size=[10, 6])
        if fancy != expected:
            raise ValueError("Unsupported grand exit placement")

    lines = []
    stamps = spec["stamps"]
    pat = re.compile(rf"{re.escape(prefix)}[A-Za-z]+_[NSWE]")
    for label, stamp in stamps.items():
        if not pat.fullmatch(label):
            raise ValueError(f"Invalid assembly label {label}")
        w, h = stamp["width"], stamp["height"]
        size = fancy["size"] if fancy and label == fancy_stamp else FACES[label[-1]][1]
        words = stamp["words"]
        if [w, h] != size or len(words) != w * h:
            raise ValueError(f"Bad footprint or word count for {label}")
        if any(not re.fullmatch(r"[0-9A-F]{4}", word) for word in words):
            raise ValueError(f"Invalid tile word in {label}")
        lines.append(label + ":")
        for y in range(h):
            lines.append("  dw " + ", ".join("$" + word for word in words[y * w:(y + 1) * w]))

    # Native animation refreshes the center four tile8s. The two outer wings
    # must match across a transition, including palette, priority and flip bits.
    for face in FACES:
        states = ["Passage", "Key", "Shutter", "Movingkey", "Movingshutter", "Sealed", "Blasted"]
        if face == "N":
            states.append("Bigkey")
        by_state = {state: stamps[f"{prefix}{state}_{face}"]["words"] for state in states}
        if len({tuple(words) for words in by_state.values()}) != len(states):
            raise ValueError(f"Indistinguishable door states on the {face} face")
        w, h = FACES[face][1]
        wings = [i for i in range(w * h)
                 if (i % w in (0, w - 1) if w == 6 else i // w in (0, h - 1))]
        for state, words in by_state.items():
            reference = by_state["Sealed" if state in ("Sealed", "Blasted") else "Passage"]
            if any(words[i] != reference[i] for i in wings):
                raise ValueError(f"{state} changes tiles outside the native {face} redraw")

    lookup = spec["native_patterns"]
    expected_labels = set(stamps) - ({fancy_stamp} if fancy_stamp else set())
    if set(lookup.values()) != expected_labels:
        raise ValueError("Unknown or unreachable door pattern")
    lines.append(f"{lookup_label}:")
    for offset, label in sorted(lookup.items(), key=lambda pair: (pair[1][-1], pair[0])):
        if not re.fullmatch(r"[0-9A-F]{4}", offset) or offset == "FFFF":
            raise ValueError(f"Invalid native pattern offset {offset}")
        lines.append(f"  dw ${offset}, {label}")
    lines.append("  dw $FFFF")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", choices=sorted(KIT_SPECS), default="glacia_estate_timber")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    cfg = KIT_SPECS[args.kit]
    kit_dir = MC_KITS_DIR / args.kit
    text = compile_frames(
        json.loads((kit_dir / cfg["json"]).read_text()),
        prefix=cfg["prefix"],
        lookup_label=cfg["lookup"],
        require_grandexit=cfg["require_grandexit"],
    )
    path = kit_dir / cfg["asm"]
    if args.check:
        if not path.exists() or path.read_text() != text:
            parser.exit(1, f"Door assembly {path.name} differs from its editable composition\n")
    else:
        path.write_text(text)


if __name__ == "__main__":
    main()
