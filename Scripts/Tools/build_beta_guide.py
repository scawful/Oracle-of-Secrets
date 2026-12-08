#!/usr/bin/env python3
"""Build (and optionally deploy) the spoiler-guarded Oracle of Secrets Beta Guide.

Reads live game progression & 3-world atlas data from:
  - ~/.context/projects/oracle-of-secrets/scratchpad/planning_board/atlas.json
  - ~/.context/projects/oracle-of-secrets/scratchpad/planning_board/atlas/index.json
  - ~/.context/projects/oracle-of-secrets/scratchpad/planning_board/atlas/ow/*.png
  - ~/.context/projects/oracle-of-secrets/scratchpad/planning_board/regions.json
  - Docs/Dev/Planning/oracle_resource_labels.json
  - Data/guide/beta_guide_overrides.json

Outputs a self-contained, CSP-safe static site suitable for
https://alttphacking.net/oracle/guide/ on halext-nj.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLANNING_DIR = (
    Path.home() / ".context/projects/oracle-of-secrets/scratchpad/planning_board"
)
DEFAULT_OVERRIDES = REPO_ROOT / "Data/guide/beta_guide_overrides.json"
DEFAULT_LABELS = REPO_ROOT / "Docs/Dev/Planning/oracle_resource_labels.json"
ASSETS_DIR = Path(__file__).resolve().parent / "beta_guide_assets"
DEFAULT_OUT = REPO_ROOT / "scratch/beta_guide_site"
DEFAULT_REMOTE = "halext-nj:/www/alttphacking.net/public/oracle/guide/"

KIND_META = {
    "required": {"label": "Main Story", "group": "story"},
    "song": {"label": "Song", "group": "songs"},
    "optional_mini": {"label": "Mini-Dungeon", "group": "side"},
    "optional": {"label": "Side Quest / Mask", "group": "side"},
    "ring": {"label": "Magic Ring", "group": "rings"},
    "magic": {"label": "Magic Upgrade", "group": "upgrades"},
    "bottle": {"label": "Bottle", "group": "bottles"},
    "maple": {"label": "Maple Encounter", "group": "side"},
}

WIP_RE = re.compile(
    r"\b(OPEN|TBD|Awaits|Planned|FLAGGED|tentative|prototype|not picked|check scawful)\b",
    re.IGNORECASE,
)


def sanitize_text(text: str) -> str:
    """Strip internal developer jargon, hex IDs, commit SHAs, and file paths."""
    if not text:
        return ""
    s = str(text)

    # Remove parentheticals that are purely dev/hex/commit/file notes
    dev_paren_patterns = [
        r"\s*\([^)]*(?:LANDED|OOSD|OOSI_|Core/|Items/|Sprites/|Data/|agy/|master|decisions\.org|scawful|OPEN|TBD|FLAGGED|Awaits|live ROM|0x[0-9A-Fa-f]{2,4}|\$7EF|c352ef94|2e30ae28f|6c8ac5f4a|1a477406d|eb13d7a46|2026-\d\d-\d\d)[^)]*\)",
        r"\s*\((?:0x[0-9A-Fa-f]+(?:\s*(?:sm|BIG))?|\$[0-9A-Fa-f]{2,4}(?:[,/\s]+\$[0-9A-Fa-f]{2,4})*)\)",
        r"\s*\(Separate Slot!?\)",
        r"\s*\(Earned in D1!\)",
        r"\s*\(LANDED[^)]*\)",
        r"\s*\(was [^)]+\)",
    ]
    for pat in dev_paren_patterns:
        s = re.sub(pat, "", s, flags=re.IGNORECASE)

    # Strip inline dev prefixes and tokens
    inline_patterns = [
        r"\b(?:Ruling #\d+|DECIDED(?:\s+\d{4}-\d{2}-\d{2})?|Option [A-Z]\s*[^:]*):?\s*",
        r"\bLANDED(?:\s+on\s+(?:live\s+ROM|\S+))?(?:\s+[0-9a-f]{7,10})?[!.;]*\s*",
        r"\blive-verified\s+on\s+\S+\.?\s*",
        r"\bOOSI_[A-Za-z0-9_]+:?\s*",
        r"\bin\s+agy/\S+\s*",
        r"\bagy/\S+\s*",
        r"\b(?:Trigger|Required or optional|Use is|upgrade chest/NPC placement still|placement still)\s*[:\-]?\s*OPEN[^.]*\.?\s*",
        r"\bOPEN:\s*[^.]+\.?\s*",
        r"\bRetires Beta \d+ Rule \d+\.?\s*",
        r"\bRemove premature [^.]+\.?\s*",
        r"\bActive live drop\.?\s*",
        r"\bLive ROM currently [^.]+\.?\s*",
        r"\bLive prototype [^.]+\.?\s*",
        r"\bGate:\s*[^.]+\.?\s*",
        r"\bOwn slot [^.]+\.?\s*",
        r"\bPlanned\s*\([^)]+\)\.?\s*",
        r"\bcheck scawful!?\s*",
        r"\b(?:OW|SW|Rm)\s*\$?[0-9A-Fa-f]{2,4}(?:\s*/\s*\$?[0-9A-Fa-f]{2,4})*",
        r"\b0x[0-9A-Fa-f]{2,4}(?:\s*(?:sm|BIG))?\b",
        r"\$[0-9A-Fa-f]{2,6}(?:/\$?[0-9A-Fa-f]{2,4})*",
        r"\b(?:sm|BIG)\b",
        r"\b(?:clerk|entrance)\s*,\s*",
        r"\b[0-9a-f]{7,10}\b",
    ]
    for pat in inline_patterns:
        s = re.sub(pat, " ", s, flags=re.IGNORECASE)

    # Clean up punctuation / whitespace artifacts
    s = re.sub(r"\(\s*(?:->|→)?\s*\)", "", s)
    s = re.sub(r"\s*,\s*,+", ", ", s)
    s = re.sub(r"\s*;\s*;+", "; ", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"([,;:])\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = re.sub(r"^(?:->|→|;|,)\s*", "", s).strip()
    return s


def sanitize_name(name: str) -> str:
    s = sanitize_text(name)
    # Strip dev-label parentheticals, numbering, and plot-spoiler suffixes from item names
    s = re.sub(r"\s*→\s*.*$", "", s)
    s = re.sub(
        r"\s*\((?:#\d+[^)]*|Required[^)]*|Optional[^)]*|Stolen[^)]*|Fortress[^)]*|Story Grant|Song #\d+[^)]*|Zelda memory-dream|Eon Goron Feast!|Post-D4[^)]*|All 8!|UFO!|Shiro Quest!|Lv\d+|L\d+|Sword L\d+|Heavy Sword L\d+)\)",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s*!\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def make_item_nudge(entry: dict, beat_info: dict, clean_loc: str) -> str:
    kind_label = KIND_META.get(entry.get("kind", ""), {}).get("label", "Item")
    safe_chapter = beat_info.get("safe_title", "Main Adventure")
    act_label = beat_info.get("act_label", f"Act {entry.get('act', 1)}")

    # Extract a very high-level region clue without spoiling exact room/method
    region_hints = [
        ("Mushroom Grotto", "Look inside the first dungeon in Toadstool Woods."),
        ("Tail Palace", "Found in the second dungeon near Tail Pond."),
        ("Kalyxo Castle", "Found in or around Kalyxo Castle."),
        ("Zora Temple", "Found inside the water temple at Zora Sanctuary."),
        ("Glacia Estate", "Found in the icy estate atop Snowpeak."),
        ("Goron Mines", "Found deep inside the mines in the volcanic region."),
        ("Dread Galleon", "Found aboard the ghost ship out on the sea."),
        ("Aether Spire", "Found in the sky dungeon above the clouds."),
        ("Fortress of Secrets", "Found inside the final fortress."),
        ("Shrine of Wisdom", "Seek out the Shrine of Wisdom across the Lyra Sea."),
        ("Shrine of Power", "Seek out the Shrine of Power in the volcanic desert region."),
        ("Shrine of Courage", "Seek out the Shrine of Courage across rough sea currents."),
        ("Wayward", "Check around Wayward Village and talk to the locals."),
        ("Library", "Search the buildings in Wayward Village."),
        ("Toto Ranch", "Visit the ranch in northwest Kalyxo."),
        ("Graveyard", "Investigate the Graveyard in northeast Kalyxo."),
        ("Root Nexus", "Explore the underground roots beneath the Hall of Secrets."),
        ("Garrison", "Look around the Hyrule Garrison in East Kalyxo."),
        ("Wind Tribe", "Explore the temples floating in the Sky Islands."),
        ("Lyra", "Explore the islands and villages of the Lyra Sea."),
        ("Abyss", "Explore the Eon Abyss (Dark World)."),
        ("Maple", "Keep defeating enemies across the overworld to trigger Maple encounters."),
        ("Great Fairy", "Look for a hidden Great Fairy Fountain."),
        ("Archery", "Try your luck at a minigame in central-west Kalyxo."),
        ("Loom Beach", "Search the southern beaches of Kalyxo."),
        ("Volcanic", "Explore the volcanic ridge in the southeast."),
        ("Wolfos", "Look for a cave in the snowy or wooded outskirts."),
        ("Jabu-Jabu", "Dive beneath the waters after clearing the water temple."),
        ("Smith", "Visit the blacksmiths after clearing the volcanic mines."),
        ("Tail Pond", "Explore the pond area in southeast Kalyxo."),
        ("Potion Shop", "Visit the witch's shop near Toadstool Woods."),
        ("Docks", "Check the coastal caves along Kalyxo's shore."),
        ("Spike Cave", "Brave a hazardous cave in the mountain/volcanic area."),
    ]
    loc_raw = entry.get("location", "")
    for needle, hint in region_hints:
        if needle.lower() in loc_raw.lower():
            return f"{act_label} · {safe_chapter} ({kind_label}). {hint}"
    return f"{act_label} · {safe_chapter} ({kind_label}). Explore the areas unlocked during this chapter."


def build_guide_data(
    planning_dir: Path, overrides_path: Path, labels_path: Path
) -> dict:
    atlas_json = json.loads((planning_dir / "atlas.json").read_text(encoding="utf-8"))
    atlas_index = json.loads(
        (planning_dir / "atlas/index.json").read_text(encoding="utf-8")
    )
    overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
    labels_doc = json.loads(labels_path.read_text(encoding="utf-8"))
    ow_labels: dict[str, str] = labels_doc.get("overworld_map", {})

    regions_path = planning_dir / "regions.json"
    regions_raw = (
        json.loads(regions_path.read_text(encoding="utf-8"))
        if regions_path.exists()
        else []
    )
    map_to_region: dict[str, str] = {}
    for reg in regions_raw:
        rname = reg.get("name", "")
        for mid in reg.get("maps", []):
            map_to_region[mid.upper()] = rname

    tracker = atlas_json.get("tracker", {})
    raw_beats = tracker.get("beats", [])
    raw_entries = tracker.get("entries", [])
    icons = atlas_json.get("icons", {})

    beat_overrides = overrides.get("beats", {})
    entry_overrides = overrides.get("entries", {})
    screen_px = atlas_index.get("screen", 512)
    area_by_id = {a["id"].upper(): a for a in atlas_index.get("areas", [])}

    beats_out = []
    beat_index_by_id: dict[str, int] = {}

    for idx, b in enumerate(raw_beats):
        bid = b["id"]
        beat_index_by_id[bid] = idx
        ov = beat_overrides.get(bid, {})
        act_num = b.get("act", 1)
        act_roman = {1: "Act I", 2: "Act II", 3: "Act III"}.get(act_num, f"Act {act_num}")
        resolved_stops = []
        for st in ov.get("route_stops", []):
            mid = st["map"].upper()
            area = area_by_id.get(mid)
            if not area:
                raise ValueError(f"Beat {bid}: route_stop references unknown map {mid}")
            cx = int(st["x"]) if "x" in st else int((area["col"] + area["w"] / 2) * screen_px)
            cy = int(st["y"]) if "y" in st else int((area["row"] + area["h"] / 2) * screen_px)
            x0, y0 = area["col"] * screen_px, area["row"] * screen_px
            x1, y1 = (area["col"] + area["w"]) * screen_px, (area["row"] + area["h"]) * screen_px
            if not (x0 <= cx < x1 and y0 <= cy < y1):
                raise ValueError(
                    f"Beat {bid}: route_stop {st.get('label')!r} on map {mid} "
                    f"({cx},{cy}) outside bounds ({x0}..{x1}, {y0}..{y1})"
                )
            stop_world = st.get("world", area["world"])
            if stop_world != area["world"]:
                raise ValueError(
                    f"Beat {bid}: route_stop {st.get('label')!r} on map {mid} "
                    f"world={stop_world!r} != area world={area['world']!r}"
                )
            resolved_stops.append(
                {
                    "map": mid,
                    "world": stop_world,
                    "label": st.get("label", ow_labels.get(f"0x{mid}", mid)),
                    "x": cx,
                    "y": cy,
                }
            )
        beats_out.append(
            {
                "id": bid,
                "index": idx,
                "act": act_num,
                "act_label": act_roman,
                "safe_title": ov.get("safe_title", f"Chapter {idx + 1}"),
                "spoiler_title": ov.get("spoiler_title", sanitize_text(b.get("label", bid))),
                "world_unlock": ov.get("world_unlock", "kalyxo" if act_num == 1 else "special"),
                "prereq": ov.get("prereq", ""),
                "route": ov.get("route", sanitize_text(b.get("subtitle", ""))),
                "route_world": ov.get("route_world", "kalyxo"),
                "route_stops": resolved_stops,
            }
        )

    entries_out = []
    used_icons: set[str] = set()
    for e in raw_entries:
        eid = e["id"]
        eov = entry_overrides.get(eid, {})
        bid = eov.get("beat", e.get("beat", "B01_INTRO"))
        b_idx = beat_index_by_id.get(bid, 0)
        resolved_act = beats_out[b_idx]["act"] if 0 <= b_idx < len(beats_out) else e.get("act", 1)
        raw_loc = e.get("location", "")
        raw_note = e.get("note", "")
        raw_name = e.get("name", eid)
        wip = eov["beta_wip"] if "beta_wip" in eov else bool(WIP_RE.search(f"{raw_name} {raw_loc} {raw_note}"))

        clean_name = eov.get("name", sanitize_name(raw_name))
        clean_loc = eov.get("location", sanitize_text(raw_loc))
        clean_note = eov.get("detail", sanitize_text(raw_note))
        kind = eov.get("kind", e.get("kind", "optional"))

        icon_key = e.get("icon", "")
        if icon_key in icons:
            used_icons.add(icon_key)

        entries_out.append(
            {
                "id": eid,
                "name": clean_name,
                "icon": icon_key if icon_key in icons else "",
                "act": eov.get("act", resolved_act),
                "beat": bid,
                "beat_index": b_idx,
                "kind": kind,
                "kind_label": KIND_META.get(kind, {}).get("label", "Item"),
                "beta_wip": wip,
                "location": clean_loc,
                "detail": clean_note,
            }
        )

    # Build sanitized 3-world map data
    areas_out = []
    for a in atlas_index.get("areas", []):
        aid = a["id"].upper()
        hex_key = f"0x{aid}"
        friendly = ow_labels.get(hex_key) or map_to_region.get(aid) or ""
        areas_out.append(
            {
                "id": aid,
                "world": a["world"],
                "col": a["col"],
                "row": a["row"],
                "w": a["w"],
                "h": a["h"],
                "img": a["img"],
                "name": friendly,
                "region": map_to_region.get(aid, ""),
            }
        )

    allowed_layers = {"entrance", "heart", "secret", "hole", "warp"}
    markers_out = []
    for m in atlas_index.get("markers", []):
        layer = m.get("layer", "")
        if layer not in allowed_layers:
            continue
        label = sanitize_text(m.get("label", ""))
        # Avoid misleading vanilla table guesses for secret items
        if layer == "secret":
            label = "Hidden Secret"
        elif layer == "heart":
            label = "Piece of Heart"
        elif layer == "hole":
            label = "Drop-in Hole / Grotto"
        elif layer == "warp":
            label = "Special Warp"
        elif not label:
            label = "Entrance"
        markers_out.append(
            {
                "layer": layer,
                "world": m["world"],
                "map": m.get("map", "").upper(),
                "x": m["x"],
                "y": m["y"],
                "label": label,
            }
        )

    data = {
        "schema_version": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "tracker_updated": tracker.get("updated", ""),
        "atlas_built": atlas_index.get("built", ""),
        "beats": beats_out,
        "entries": entries_out,
        "icons": {k: icons[k] for k in sorted(used_icons)},
        "map": {
            "screen": atlas_index.get("screen", 512),
            "worlds": [
                {
                    "id": "kalyxo",
                    "label": "Kalyxo (Light World)",
                    "spoiler_default": False,
                    "unlock_beat": 0,
                },
                {
                    "id": "island",
                    "label": "Kalyxo + Lyra Sea",
                    "spoiler_default": True,
                    "unlock_beat": 5,
                },
                {
                    "id": "abyss",
                    "label": "Eon Abyss (Dark World)",
                    "spoiler_default": True,
                    "unlock_beat": 1,
                },
                {
                    "id": "special",
                    "label": "East Kalyxo & Lyra Sea",
                    "spoiler_default": True,
                    "unlock_beat": 5,
                },
            ],
            "areas": areas_out,
            "markers": markers_out,
        },
    }
    validate_guide_data(data)
    return data


FORBIDDEN_TEXT_PATTERNS = [
    (re.compile(r"\$7EF[0-9A-Fa-f]*", re.I), "SRAM address ($7EF)"),
    (re.compile(r"\b0x[0-9A-Fa-f]{2,4}\b"), "hex literal (0x...)"),
    (re.compile(r"\$[0-9A-Fa-f]{2,4}\b"), "hex literal ($...)"),
    (re.compile(r"\b(?:LANDED|DECIDED|OOSD|OOSI_|FLAGGED|GameState|scawful|decisions\.org)\b", re.I), "dev jargon"),
    (re.compile(r"\bRuling\s*#\d+\b", re.I), "Ruling # dev note"),
    (re.compile(r"\b[a-z0-9_]+\.(?:asm|json|py|org)\b", re.I), "source file path"),
    (re.compile(r"\bagy/"), "branch path"),
    (re.compile(r"\b[0-9a-f]{7,10}\b"), "commit SHA"),
    (re.compile(r"\b(?:Zelda-is-Impa|Old Maku Tree dies|Phantom Ganon|Kydreeok|Beast Ganon|Twinrova)\b", re.I), "plot-twist spoiler"),
]


def validate_guide_data(data: dict) -> None:
    """Fail the build if dev jargon, hex IDs, or plot-twist spoilers leak into public copy."""
    errors: list[str] = []
    for b in data["beats"]:
        for field in ("safe_title", "spoiler_title", "prereq", "route"):
            val = b.get(field, "")
            for pat, reason in FORBIDDEN_TEXT_PATTERNS:
                if pat.search(val):
                    errors.append(f"beat {b['id']}.{field}: {reason} in {val!r}")
        for st in b.get("route_stops", []):
            val = st.get("label", "")
            for pat, reason in FORBIDDEN_TEXT_PATTERNS:
                if pat.search(val):
                    errors.append(f"beat {b['id']}.stop: {reason} in {val!r}")
    for e in data["entries"]:
        for field in ("name", "location", "detail"):
            val = e.get(field, "")
            for pat, reason in FORBIDDEN_TEXT_PATTERNS:
                if pat.search(val):
                    errors.append(f"entry {e['id']}.{field}: {reason} in {val!r}")
    if errors:
        raise ValueError("Guide validation failed:\n  - " + "\n  - ".join(errors))


def build_site(
    out_dir: Path, planning_dir: Path, overrides_path: Path, labels_path: Path
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = build_guide_data(planning_dir, overrides_path, labels_path)

    # Copy static frontend assets
    for fname in ("index.php", "guide.css", "guide.js"):
        src = ASSETS_DIR / fname
        if not src.exists():
            raise FileNotFoundError(f"Missing guide asset: {src}")
        shutil.copy2(src, out_dir / fname)
    stale_html = out_dir / "index.html"
    if stale_html.exists():
        stale_html.unlink()

    # Write compact JSON payload
    (out_dir / "guide-data.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # Sync overworld map PNGs (prefer complete newer atlas.work/ow if a full room render aborted late)
    src_ow = planning_dir / "atlas/ow"
    work_ow = planning_dir / "atlas.work/ow"
    wanted = {Path(a["img"]).name for a in data["map"]["areas"]}
    rom_sha256 = None
    if work_ow.is_dir():
        work_pngs = {p.name for p in work_ow.glob("*.png")}
        if wanted.issubset(work_pngs):
            idx_mtime = (planning_dir / "atlas/index.json").stat().st_mtime
            if work_ow.stat().st_mtime >= idx_mtime:
                src_ow = work_ow
                work_rom = planning_dir / "atlas.work/rom.sfc"
                if work_rom.is_file():
                    rom_sha256 = hashlib.sha256(work_rom.read_bytes()).hexdigest()
    if rom_sha256 is None:
        idx_doc = json.loads((planning_dir / "atlas/index.json").read_text(encoding="utf-8"))
        rom_sha256 = idx_doc.get("rom_sha256", "")

    dst_ow = out_dir / "ow"
    dst_ow.mkdir(parents=True, exist_ok=True)
    copied = 0
    for png in src_ow.glob("*.png"):
        if png.name in wanted:
            dst = dst_ow / png.name
            if not dst.exists() or png.stat().st_mtime > dst.stat().st_mtime or png.stat().st_size != dst.stat().st_size:
                shutil.copy2(png, dst)
            copied += 1
    # Remove any orphaned PNGs in dst_ow
    for existing in dst_ow.glob("*.png"):
        if existing.name not in wanted:
            existing.unlink()

    return {
        "out_dir": str(out_dir),
        "ow_source": str(src_ow),
        "rom_sha256": rom_sha256,
        "beats": len(data["beats"]),
        "entries": len(data["entries"]),
        "areas": len(data["map"]["areas"]),
        "markers": len(data["map"]["markers"]),
        "ow_pngs": copied,
        "generated_at": data["generated_at"],
    }


def deploy_site(out_dir: Path, remote: str, dry_run: bool = False) -> None:
    host, remote_path = remote.split(":", 1)
    # Ensure remote directory exists and take a backup if replacing an existing deploy
    if not dry_run:
        backup_cmd = (
            f"mkdir -p '{remote_path}' ~/deploy-backups && "
            f"if [ -f '{remote_path.rstrip('/')}/index.php' ] || [ -f '{remote_path.rstrip('/')}/index.html' ]; then "
            f"tar -czf ~/deploy-backups/oracle-guide-$(date +%Y%m%d-%H%M%S).tgz -C '{remote_path}' .; fi"
        )
        subprocess.run(["ssh", host, backup_cmd], check=True)

    rsync_cmd = [
        "rsync",
        "-avz",
        "--delete",
        f"{str(out_dir).rstrip('/')}/",
        f"{remote.rstrip('/')}/",
    ]
    if dry_run:
        rsync_cmd.insert(2, "--dry-run")
    subprocess.run(rsync_cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--planning-dir", type=Path, default=DEFAULT_PLANNING_DIR)
    ap.add_argument("--overrides", type=Path, default=DEFAULT_OVERRIDES)
    ap.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument(
        "--rebuild-atlas",
        action="store_true",
        help="Run planning_board/atlas_build.py first to re-render fresh maps from the live ROM",
    )
    ap.add_argument("--deploy", action="store_true", help="Deploy built site to halext-nj")
    ap.add_argument("--remote", default=DEFAULT_REMOTE, help="rsync destination (host:path)")
    ap.add_argument("--dry-run", action="store_true", help="Dry-run rsync when --deploy is set")
    args = ap.parse_args()

    if args.rebuild_atlas:
        atlas_script = args.planning_dir / "atlas_build.py"
        if not atlas_script.exists():
            raise FileNotFoundError(f"Missing atlas builder: {atlas_script}")
        subprocess.run([sys.executable, str(atlas_script)], check=True)

    summary = build_site(args.out, args.planning_dir, args.overrides, args.labels)
    print(json.dumps(summary, indent=2))

    if args.deploy:
        deploy_site(args.out, args.remote, dry_run=args.dry_run)
        print(f"Deployed to {args.remote}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
