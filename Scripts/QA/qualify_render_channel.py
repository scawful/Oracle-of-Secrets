#!/usr/bin/env python3
"""Check a staged channel against a local manifest of frozen Oracle pixels."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
import oracle_render


def qualify(binary, fixtures):
    rom, descriptor = Path(fixtures["rom"]), Path(fixtures["project"])
    if oracle_render.digest(rom) != fixtures["rom_sha256"]:
        raise ValueError(f"Frozen ROM changed: {rom}")
    project, cfg = oracle_render.matched_project(rom, descriptor)
    oracle_render.check_overworld_binding(project, cfg)
    for cmd in oracle_render.CAPABILITIES:
        oracle_render.check_capabilities(binary, cmd)
    with tempfile.TemporaryDirectory() as folder:
        png = Path(folder) / "render.png"
        binding = [f"--rom={rom}", f"--project-context={project}", "--format=json"]
        results = []
        for case in fixtures["cases"]:
            cmd = case["command"]
            output = "--out" if cmd == "overworld-render" else "--output"
            png.unlink(missing_ok=True)
            proc = subprocess.run([binary, cmd, *case["args"], *binding, f"{output}={png}"],
                                  capture_output=True, text=True)
            if proc.returncode:
                raise ValueError(f"{case['name']}: {proc.stderr.strip()}")
            info = json.loads(proc.stdout)
            for key, expected in case.get("fields", {}).items():
                if info.get(key) != expected:
                    raise ValueError(f"{case['name']}: expected {key}={expected}, got {info.get(key)}")
            with Image.open(png) as image:
                if list(image.size) != case["size"]:
                    raise ValueError(f"{case['name']}: invalid PNG size {image.size}")
                pixels = image.convert("RGB")
                if "crop" in case:
                    pixels = pixels.crop(case["crop"])
                actual = hashlib.sha256(pixels.tobytes()).hexdigest()
            if actual != case["rgb_sha256"]:
                raise ValueError(f"{case['name']}: expected RGB {case['rgb_sha256']}, got {actual}")
            results.append({"name": case["name"], "rgb_sha256": actual})
    return {"z3ed": str(binary), "binary_sha256": oracle_render.digest(binary),
            "rom": str(rom), "project": str(project), "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("fixtures", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(qualify((args.release / "z3ed").resolve(strict=True),
                                 json.loads(args.fixtures.read_text())), indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
