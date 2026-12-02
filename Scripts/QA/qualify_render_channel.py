#!/usr/bin/env python3
"""Check a staged channel against a local manifest of frozen Oracle pixels."""
import argparse
import hashlib
import json
import io
import os
import secrets
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
import oracle_render


def expected_pixels(image, case):
    if list(image.size) != case["size"]:
        raise ValueError(f"{case['name']}: invalid PNG size {image.size}")
    pixels = image.convert("RGB")
    if "crop" in case:
        pixels = pixels.crop(case["crop"])
    actual = hashlib.sha256(pixels.tobytes()).hexdigest()
    if actual != case["rgb_sha256"]:
        raise ValueError(f"{case['name']}: expected RGB {case['rgb_sha256']}, got {actual}")
    return actual


def qualify_entry_points(binary, folder, rom, project, cfg, cases, routes):
    # Isolate the watched project and use exactly the frozen source resources.
    bundle = folder / "Qualification.yazeproj"
    bundle.mkdir()
    snapshot = bundle / "rom"
    snapshot.symlink_to(rom.resolve(strict=True))
    for field in ("code_folder", "overworld_graphics_preview"):
        cfg["files"][field] = str((project.parent / cfg["files"][field]).resolve(strict=True))
    cfg["files"]["rom_filename"] = "rom"
    if not cfg.has_section("feature_flags"):
        cfg.add_section("feature_flags")
    cfg.set("feature_flags", "experimental_page_tile16", "true")
    descriptor = bundle / "project.yaze"
    with descriptor.open("w") as stream:
        cfg.write(stream, space_around_delimiters=False)
    # Ordinary invocation must bind its own descriptor, including outside a
    # shell that has the older machine-wide experimental override.
    env = dict(os.environ)
    env.pop("YAZE_EXPERIMENTAL_PAGE_TILE16", None)
    case = cases[routes["bundle"]]
    png = folder / "bare.png"
    proc = subprocess.run([binary, case["command"], *case["args"], f"--rom={snapshot}",
                           f"--out={png}", "--format=json"], env=env, capture_output=True)
    if proc.returncode:
        raise ValueError("Bundle invocation failed: " + proc.stderr.decode(errors="replace")[-400:])
    with Image.open(png) as image:
        result = {"bundle": expected_pixels(image, case)}
    token = secrets.token_urlsafe(32)
    secret = folder / "token"
    secret.touch(mode=0o600)
    secret.write_text(token)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    def fetch(route):
        request = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/{route}",
                                         headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read()
    cmd = [binary, f"--http_port={port}", "--http_host=127.0.0.1", "--enable_remote_api=true",
           f"--project={descriptor}", f"--auth_token_file={secret}"]
    server = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise ValueError("Qualification gateway exited before becoming ready")
            try:
                health = json.loads(fetch("health"))
                break
            except urllib.error.URLError:
                time.sleep(.1)
        else:
            raise ValueError("Qualification gateway did not become ready")
        if health.get("rom_sha1") != cfg["rom"]["expected_hash"] or health.get("stale") is not False:
            raise ValueError("Gateway opened a different or stale ROM")
        for route, name in routes["gateway"].items():
            with Image.open(io.BytesIO(fetch(route))) as image:
                result[route] = expected_pixels(image, cases[name])
        cfg.set("rom", "expected_hash", "0" * 40)
        with descriptor.open("w") as stream:
            cfg.write(stream, space_around_delimiters=False)
        try:
            fetch(next(iter(routes["gateway"])))
        except urllib.error.HTTPError as error:
            if error.code != 503 or not json.loads(fetch("health")).get("stale"):
                raise ValueError("Gateway did not signal the mismatched project") from error
            result["mismatched_project_http"] = error.code
        else:
            raise ValueError("Gateway rendered with a mismatched project")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
    return result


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
                actual = expected_pixels(image, case)
            results.append({"name": case["name"], "rgb_sha256": actual})
        entry_points = {}
        if fixtures.get("entry_points"):
            entry_points = qualify_entry_points(binary, Path(folder), rom, project, cfg,
                {c["name"]: c for c in fixtures["cases"]}, fixtures["entry_points"])
    return {"entry_points": entry_points, "z3ed": str(binary), "binary_sha256": oracle_render.digest(binary),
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
