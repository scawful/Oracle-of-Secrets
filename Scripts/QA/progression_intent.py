"""Load the reviewed D4 gameplay expectations used by replay and promotion."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = Path("Tests/progression/d4_key_intent.json")
# Update only with a separately reviewed intent change. A room packet cannot
# select its own spec or supply its own expected hash.
D4_INTENT_SHA256 = "60c5a54d2f77c260bc2909316827a57e454b33dd2650b3c366488afb077491c6"


def load_d4_intent() -> dict:
    content = (ROOT / CONTRACT).read_bytes()
    if hashlib.sha256(content).hexdigest() != D4_INTENT_SHA256:
        raise ValueError(f"Unreviewed D4 intent in {CONTRACT}. Check the cited ruling before changing the pin.")
    return json.loads(content)


def check_change(base: str) -> None:
    """Check the candidate against its review base, including deleted/renamed files."""
    names = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"], cwd=ROOT
    )
    paths = {Path(os.fsdecode(name)) for name in names.split(b"\0") if name}
    if CONTRACT not in paths:
        return

    # Cover the ROM inputs and the room/proposal scripts that can make the
    # same changes on a private base. Keep unrelated tool changes independent.
    game_roots = {
        "Config", "Core", "Data", "Dungeons", "Items", "Masks", "Menu", "Music",
        "Overworld", "Roms", "Sprites", "Util",
    }

    def changes_game(path: Path) -> bool:
        return (
            path.parts[0] in game_roots
            or path.suffix.lower() in {".sfc", ".smc", ".bps", ".ips", ".yaze"}
            or path.name == "Oracle_main.asm"
            or any(part.endswith(".yazeproj") for part in path.parts)
            or path.parts[:2] in {("Scripts", "Proposals"), ("Scripts", "Rooms"), ("Scripts", "Overworld")}
        )

    other = sorted(str(path) for path in paths if changes_game(path))
    if other:
        raise ValueError("Review the D4 expectation separately from changes to " + ", ".join(other))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-change", metavar="BASE", required=True, help="compare committed HEAD to this review base")
    args = parser.parse_args()
    try:
        load_d4_intent()
        check_change(args.check_change)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
