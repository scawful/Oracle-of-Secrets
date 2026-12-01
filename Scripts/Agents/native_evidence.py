"""Bounded passive Mesen evidence and paired native bookmarks."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

PNG = b"\x89PNG\r\n\x1a\n"
PROVENANCE = ("natural", "fixture", "warp", "unknown")
PROVENANCE_RANK = {"natural": 0, "fixture": 1, "warp": 2, "unknown": 3}
SAMPLE_INTERVAL = 10
SAMPLE_LIMIT = 120
PAUSED_REFRESH = 60


def validate_provenance(provenance: str) -> str:
    """Validate and return a canonical provenance tag."""
    if not isinstance(provenance, str) or provenance not in PROVENANCE:
        raise ValueError(f"invalid provenance {provenance!r}; expected one of {PROVENANCE}")
    return provenance


def combine_provenance(*tags: str) -> str:
    """Merge provenance tags conservatively (natural < fixture < warp < unknown)."""
    if not tags:
        return "unknown"
    validated = [validate_provenance(tag) for tag in tags]
    return max(validated, key=lambda tag: PROVENANCE_RANK[tag])


def provenance_record(
    provenance: str,
    *,
    reason: str = "",
    fixtures: list[str] | None = None,
    metadata: dict | None = None,
) -> dict:
    """Build a structured provenance tag record for QA runs and state libraries."""
    tag = validate_provenance(provenance)
    record = {
        "schema": "oracle.provenance.v1",
        "provenance": tag,
        "reason": str(reason or ""),
        "fixtures": list(fixtures or []),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if metadata:
        record["metadata"] = dict(metadata)
    return record


def tag_run_provenance(
    run_dir: Path | str,
    provenance: str,
    *,
    reason: str = "",
    fixtures: list[str] | None = None,
    metadata: dict | None = None,
) -> Path:
    """Write or conservatively merge provenance.json inside a run directory."""
    directory = Path(run_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "provenance.json"
    tag = validate_provenance(provenance)
    merged_fixtures: list[str] = []
    merged_reasons: list[str] = []
    merged_metadata: dict = {}
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}
        if isinstance(existing, dict):
            prev_tag = existing.get("provenance")
            if prev_tag in PROVENANCE:
                tag = combine_provenance(prev_tag, tag)
            for item in existing.get("fixtures", []) or []:
                if isinstance(item, str) and item not in merged_fixtures:
                    merged_fixtures.append(item)
            prev_reason = existing.get("reason")
            if isinstance(prev_reason, str) and prev_reason.strip():
                merged_reasons.append(prev_reason.strip())
            if isinstance(existing.get("metadata"), dict):
                merged_metadata.update(existing["metadata"])
    for item in fixtures or []:
        if item not in merged_fixtures:
            merged_fixtures.append(item)
    if reason and reason.strip() and reason.strip() not in merged_reasons:
        merged_reasons.append(reason.strip())
    if metadata:
        merged_metadata.update(metadata)
    payload = provenance_record(
        tag,
        reason="; ".join(merged_reasons),
        fixtures=merged_fixtures,
        metadata=merged_metadata or None,
    )
    replace_sample_file(target, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    return target


def connect(socket):
    source = Path(os.environ.get("MESEN2_OOS_ROOT") or Path.home() / "src/hobby/mesen2-oos")
    client = str(source / "tools/oos_client")
    if client not in sys.path:
        sys.path.insert(0, client)
    from mesen2_client_lib.bridge import MesenBridge
    return MesenBridge(str(socket), auto_reconnect=False, ping_timeout=0.75)


def command(client, name, *, timeout=2.0, **parameters):
    if name in ("STATE", "ROMINFO", "SCREENSHOT", "GAMESTATE", "READBLOCK"):
        parameters["observer"] = "spectator"
    reply = client.send_command(name, parameters, timeout=timeout)
    if not reply.get("success"):
        raise ValueError(f"Mesen {name} failed")
    data = reply.get("data")
    if isinstance(data, str) and name != "SCREENSHOT":
        return json.loads(data) if data.startswith(("{", "[")) else data
    return data


def screenshot(client, *, timeout=2.0):
    data = command(client, "SCREENSHOT", timeout=timeout)
    if not isinstance(data, str) or len(data) > 4 * 1024 * 1024:
        raise ValueError("Mesen returned an invalid screenshot")
    decoded = base64.b64decode(data.strip('"'), validate=True)
    if not decoded.startswith(PNG):
        raise ValueError("Mesen returned an invalid screenshot")
    return decoded


def artifact(path):
    data = path.read_bytes()
    if not data:
        raise ValueError(f"empty evidence file {path.name}")
    return {"path": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def paused_frame(state):
    frame = state.get("frame")
    if state.get("paused") is not True or type(frame) is not int or frame < 0:
        raise ValueError("bookmark requires a paused owned Mesen with a reported frame")
    return frame



def game_observation(client, *, wram=False):
    if not wram:
        try:
            observed = command(client, "GAMESTATE")
            if isinstance(observed, dict) and observed:
                return observed
        except ValueError:
            pass
    # Pinned builds predating GAMESTATE can still report one compact WRAM window.
    raw = command(client, "READBLOCK", addr="0x7E0000", len="162")
    if not isinstance(raw, str):
        raise ValueError("owned Mesen did not report a measurable scene")
    ram = bytes.fromhex(raw.strip('"'))
    if len(ram) != 162:
        raise ValueError("owned Mesen returned an incomplete scene window")
    def word(address):
        return int.from_bytes(ram[address:address + 2], "little")

    return {"source": "paused_wram", "link": {"x": word(0x22), "y": word(0x20)},
            "game": {"mode": ram[0x10], "submode": ram[0x11], "indoors": bool(ram[0x1B]),
                     "room_id": word(0xA0), "overworld_area": ram[0x8A]}}

def bookmark(client, folder, *, name, provenance, session, endpoint, at, still_owned, rom_path=None):
    basename = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()[:48]
    if not basename or not name.strip() or len(name) > 120 or provenance not in PROVENANCE:
        raise ValueError("invalid bookmark name or provenance")
    before = command(client, "STATE")
    frame = paused_frame(before)
    rom = command(client, "ROMINFO")
    sha1 = rom.get("sha1", "")
    if not isinstance(sha1, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", sha1):
        raise ValueError("owned Mesen did not report a ROM hash")
    if rom_path is not None:
        rom_path = rom_path.resolve(strict=True)
        raw = rom_path.read_bytes()
        if hashlib.sha1(raw).hexdigest() != sha1.lower():
            raise ValueError("provided ROM bytes differ from owned Mesen ROM SHA-1")
        rom.update(source=str(rom_path), sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    observed = game_observation(client)
    folder.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".capture-", dir=folder))
    target = folder / (basename + "-" + staging.name.removeprefix(".capture-"))
    try:
        visual = screenshot(client)
        (staging / "scene.png").write_bytes(visual)
        save = staging / "scene.mss"
        command(client, "SAVESTATE", path=str(save), allow_external="true", timeout=8)
        after = command(client, "STATE")
        after_frame = paused_frame(after)
        if after_frame != frame:
            raise ValueError(f"owned Mesen frame changed during bookmark ({frame} to {after_frame})")
        if game_observation(client, wram=observed.get("source") == "paused_wram") != observed:
            raise ValueError("measured game scene changed during bookmark")
        if screenshot(client) != visual or paused_frame(command(client, "STATE")) != frame:
            raise ValueError("rendered picture changed during bookmark")
        if command(client, "ROMINFO").get("sha1", "").lower() != sha1.lower() or not still_owned():
            raise ValueError("owned Mesen identity changed during bookmark")
        binary = Path(endpoint["binary"])
        runtime = {"engine": "Mesen2-OOS", "id": endpoint["runtime"],
                   "binary": str(binary), "executable": artifact(binary)}
        core = binary.with_name("MesenCore.dylib")
        if core.is_file():
            runtime["core"] = artifact(core)
        scene = {key: observed.get("link", {}).get(key) for key in ("x", "y")}
        for source, key in (("mode", "module"), ("submode", "sub"), ("indoors", "indoors"),
                            ("room_id", "room"), ("overworld_area", "area")):
            value = observed.get("game", {}).get(source)
            scene[key] = int(value, 16) if isinstance(value, str) and value.startswith("0x") else value
        recording = session.get("recording") or next(iter(session.get("native_samples", {}).values()), {})
        manifest = {"schema": "oracle.playtest-bookmark.v1", "name": name, "provenance": provenance,
                    "session": session["id"], "owner": session["owner"], "at": at, "frame": frame,
                    "engine": "mesen2-oos", "rom": rom, "runtime": runtime,
                    "runtime_sha256": runtime.get("core", runtime["executable"])["sha256"],
                    "scene": scene, "observer": observed, "emulator_state": before,
                    "recording": recording.get("path"),
                    "screenshot": artifact(staging / "scene.png"),
                    "state": {**artifact(save), "format": "Mesen2 MSS"}}
        (staging / "bookmark.json").write_text(json.dumps(manifest, indent=2) + "\n")
        staging.rename(target)
        return target / "bookmark.json"
    finally:
        if staging.exists() and not staging.is_symlink():
            shutil.rmtree(staging)


def replace_sample_file(path, contents):
    """Publish a live file without exposing partial reads."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".sample-", delete=False) as staging:
        pending = Path(staging.name)
        try:
            staging.write(contents)
            staging.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def sample(client, directory, number, at, *, identity=None, state=None, previous_image=None):
    """Retain early samples, then replace only the explicitly live observation."""
    started = time.monotonic()
    if state is None:
        state = command(client, "STATE", timeout=0.75)
    data = screenshot(client, timeout=0.75)
    digest = hashlib.sha256(data).hexdigest()
    if previous_image is not None and digest == previous_image:
        return None
    directory.mkdir(parents=True, exist_ok=True)
    archived = number <= SAMPLE_LIMIT
    image = f"frame-{number:04d}.png" if archived else "live.png"
    entry = {"at": at, "state": state, "image": image, "kind": "non_atomic_sample",
             "sample_number": number, "retention": "archived" if archived else "live_only",
             "image_sha256": digest, "sample_seconds": round(time.monotonic() - started, 3)}
    if identity:
        entry["identity"] = identity
    if archived:
        (directory / image).write_bytes(data)
        with (directory / "samples.jsonl").open("a", encoding="utf-8") as journal:
            journal.write(json.dumps(entry, separators=(",", ":")) + "\n")
    else:
        # This digest lets a reader detect rollover between separate JSON and PNG reads.
        replace_sample_file(directory / image, data)
        replace_sample_file(directory / "live.json", (json.dumps(entry, separators=(",", ":")) + "\n").encode())
    return entry
