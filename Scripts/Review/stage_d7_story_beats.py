#!/usr/bin/env python3
"""Upsert Triage Deck cards (whole-ROM + interactive story_beat) and preview sidecars.

Keeps narrative dialogue text outside git by reading the proposal payload from
an external JSON file (--payload). Writes PNG sidecars into:
  <queue_dir>/previews/media/<sha256>.png
  <queue_dir>/previews/<revision_sha256>.json
and atomically updates `entries` in proposal-queue.json via tempfile + os.replace.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
from typing import Any

DEFAULT_QUEUE = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
    "/.workspace/proposals/proposal-queue.json"
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_SNES_LINE_LEN = 21
MAX_PREVIEW_SIDE = 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
VALID_KINDS = ("actor", "dungeon", "overworld", "workbench", "private_rom")


def png_dimensions(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
        raise ValueError(f"Invalid PNG image header: {path}")
    return struct.unpack(">II", header[16:24])


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def canonical_revision_sha(entry_core: dict[str, Any], image_shas: list[str]) -> str:
    blob = json.dumps(
        {"entry": entry_core, "image_sha256s": image_shas},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def validate_story_beat(entry_id: str, sb: Any) -> dict[str, Any]:
    if not isinstance(sb, dict):
        raise ValueError(f"{entry_id}: story_beat must be an object")
    lines = sb.get("lines")
    if not isinstance(lines, list) or len(lines) != 3 or not all(isinstance(x, str) for x in lines):
        raise ValueError(f"{entry_id}: story_beat.lines must be a list of 3 strings")
    for idx, line in enumerate(lines, 1):
        if len(line) > MAX_SNES_LINE_LEN:
            raise ValueError(
                f"{entry_id}: story_beat.lines[{idx}] exceeds {MAX_SNES_LINE_LEN} chars ({len(line)}: {line!r})"
            )
    out = dict(sb)
    out["lines"] = list(lines)
    return out


def validate_payload_item(item: dict[str, Any], base_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    eid = str(item.get("id") or "").strip()
    if not eid:
        raise ValueError("Payload item missing 'id'")
    images_in = item.get("preview_images") or []
    if not images_in:
        raise ValueError(f"{eid}: preview_images must list at least one PNG")

    resolved_imgs: list[dict[str, Any]] = []
    for idx, im in enumerate(images_in):
        if not isinstance(im, dict):
            raise ValueError(f"{eid}: preview_images[{idx}] must be an object")
        src = Path(str(im.get("path") or "")).expanduser()
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        if not src.is_file() or src.suffix.lower() != ".png":
            raise ValueError(f"{eid}: missing or non-PNG preview image {src}")
        w, h = png_dimensions(src)
        if max(w, h) > MAX_PREVIEW_SIDE:
            raise ValueError(
                f"{eid}: preview image {src.name} ({w}x{h}) exceeds {MAX_PREVIEW_SIDE}px max side"
            )
        label = str(im.get("label") or src.stem).strip()
        resolved_imgs.append({"src": src, "sha256": sha256_file(src), "label": label})

    kind = str(item.get("kind") or "private_rom")
    if kind not in VALID_KINDS:
        raise ValueError(f"{eid}: unsupported kind {kind!r}; expected one of {VALID_KINDS}")

    review_board_id = str(item.get("review_board_id") or "").strip()
    if not review_board_id:
        raise ValueError(f"{eid}: review_board_id must be non-empty")
    base_rom_raw = str(item.get("baseline_rom_path") or "").strip()
    cand_rom_raw = str(item.get("candidate_rom_path") or "").strip()
    base_sha = str(item.get("baseline_sha256") or "").strip().lower()
    cand_sha = str(item.get("candidate_sha256") or "").strip().lower()
    if not base_rom_raw or not Path(base_rom_raw).expanduser().is_file():
        raise ValueError(f"{eid}: baseline_rom_path must point to an existing ROM file ({base_rom_raw!r})")
    if not cand_rom_raw or not Path(cand_rom_raw).expanduser().is_file():
        raise ValueError(f"{eid}: candidate_rom_path must point to an existing ROM file ({cand_rom_raw!r})")
    if not SHA256_RE.fullmatch(base_sha):
        raise ValueError(f"{eid}: baseline_sha256 must be valid 64-char hex ({base_sha!r})")
    if not SHA256_RE.fullmatch(cand_sha):
        raise ValueError(f"{eid}: candidate_sha256 must be valid 64-char hex ({cand_sha!r})")
    if base_sha == cand_sha:
        raise ValueError(f"{eid}: baseline_sha256 == candidate_sha256 ({base_sha[:12]})")

    entry: dict[str, Any] = {
        "schema": str(item.get("schema") or "yaze.proposal_queue_entry.v1"),
        "id": eid,
        "kind": kind,
        "title": str(item.get("title") or eid),
        "summary": str(item.get("summary") or ""),
        "state": str(item.get("state") or "queued"),
        "author": str(item.get("author") or "Antigravity"),
        "branch": str(item.get("branch") or ""),
        "target": str(item.get("target") or ""),
        "revision": int(item.get("revision") or 1),
        "viewer_kind": str(item.get("viewer_kind") or ""),
        "review_board_id": review_board_id,
        "packet_path": str(item.get("packet_path") or cand_rom_raw),
        "baseline_rom_path": base_rom_raw,
        "baseline_sha256": base_sha,
        "candidate_rom_path": cand_rom_raw,
        "candidate_sha256": cand_sha,
        "previous_packet_paths": list(item.get("previous_packet_paths") or []),
    }
    if item.get("playtest") is not None:
        entry["playtest"] = item["playtest"]
    if item.get("verification") is not None:
        entry["verification"] = item["verification"]
    if item.get("variants") is not None:
        entry["variants"] = item["variants"]
    if item.get("depends_on") is not None:
        entry["depends_on"] = item["depends_on"]
    if item.get("story_beat") is not None or entry["viewer_kind"] == "story_beat":
        entry["story_beat"] = validate_story_beat(eid, item.get("story_beat"))

    rev_sha = str(item.get("revision_sha256") or "").strip().lower()
    if not rev_sha:
        rev_sha = canonical_revision_sha(entry, [im["sha256"] for im in resolved_imgs])
    if not SHA256_RE.fullmatch(rev_sha):
        raise ValueError(f"{eid}: invalid revision_sha256 {rev_sha!r}")

    now = utc_now_iso()
    entry["revision_sha256"] = rev_sha
    entry["offered_at"] = str(item.get("offered_at") or now)
    entry["updated_at"] = str(item.get("updated_at") or now)
    return entry, resolved_imgs


def stage_cards(
    payload_path: Path,
    queue_path: Path,
    backup_dir: Path | None,
    dry_run: bool,
) -> dict[str, Any]:
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    raw_cards = payload.get("cards") if isinstance(payload, dict) else payload
    if not isinstance(raw_cards, list) or not raw_cards:
        raise ValueError("Payload must define non-empty 'cards' list")

    built: list[tuple[dict[str, Any], list[dict[str, Any]]]] = [
        validate_payload_item(card, payload_path.parent.resolve()) for card in raw_cards
    ]

    if not queue_path.is_file():
        raise FileNotFoundError(f"Proposal queue file not found: {queue_path}")
    queue_doc = json.loads(queue_path.read_text(encoding="utf-8"))
    if not isinstance(queue_doc, dict) or not isinstance(queue_doc.get("entries"), list):
        raise ValueError(f"Unexpected proposal-queue schema in {queue_path}")

    existing_entries: list[dict[str, Any]] = list(queue_doc["entries"])
    new_by_id = {entry["id"]: entry for entry, _ in built}
    updated_entries: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    replaced_ids: list[str] = []
    added_ids: list[str] = []

    for old in existing_entries:
        oid = str(old.get("id") or "")
        if oid in new_by_id:
            if oid not in seen_ids:
                updated = dict(new_by_id[oid])
                if old.get("offered_at"):
                    updated["offered_at"] = old["offered_at"]
                updated_entries.append(updated)
                seen_ids.add(oid)
                replaced_ids.append(oid)
        else:
            updated_entries.append(old)

    for entry, _ in built:
        if entry["id"] not in seen_ids:
            updated_entries.append(entry)
            added_ids.append(entry["id"])

    previews_dir = queue_path.parent / "previews"
    media_dir = previews_dir / "media"

    receipt = {
        "dry_run": dry_run,
        "queue": str(queue_path),
        "existing_count": len(existing_entries),
        "final_count": len(updated_entries),
        "added": added_ids,
        "replaced": replaced_ids,
        "cards": [
            {
                "id": entry["id"],
                "viewer_kind": entry["viewer_kind"],
                "revision_sha256": entry["revision_sha256"],
                "preview_count": len(imgs),
            }
            for entry, imgs in built
        ],
    }
    if dry_run:
        return receipt

    if backup_dir is not None:
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(queue_path, backup_dir / "proposal-queue.pre.json")

    media_dir.mkdir(parents=True, exist_ok=True)
    for entry, imgs in built:
        sidecar_imgs = []
        for im in imgs:
            dest_png = media_dir / f"{im['sha256']}.png"
            if not dest_png.is_file():
                fd, tmp_name = tempfile.mkstemp(dir=media_dir, suffix=".png")
                os.close(fd)
                try:
                    shutil.copy2(im["src"], tmp_name)
                    os.replace(tmp_name, dest_png)
                finally:
                    Path(tmp_name).unlink(missing_ok=True)
            sidecar_imgs.append(
                {
                    "file": f"media/{im['sha256']}.png",
                    "sha256": im["sha256"],
                    "label": im["label"],
                }
            )
        sidecar_doc = {
            "schema": "yaze.proposal-preview.v1",
            "revision_sha256": entry["revision_sha256"],
            "images": sidecar_imgs,
        }
        sidecar_path = previews_dir / f"{entry['revision_sha256']}.json"
        fd, tmp_name = tempfile.mkstemp(dir=previews_dir, suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(sidecar_doc, fh, indent=2)
                fh.write("\n")
            os.replace(tmp_name, sidecar_path)
        finally:
            Path(tmp_name).unlink(missing_ok=True)

    out_doc = dict(queue_doc)
    out_doc["entries"] = updated_entries
    fd, tmp_name = tempfile.mkstemp(dir=queue_path.parent, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out_doc, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, queue_path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)

    return receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--payload", type=Path, required=True, help="External JSON file with card definitions.")
    ap.add_argument("--queue", type=Path, default=DEFAULT_QUEUE, help="Target proposal-queue.json path.")
    ap.add_argument("--backup-dir", type=Path, default=None, help="Optional dir for proposal-queue.pre.json backup.")
    ap.add_argument("--dry-run", action="store_true", help="Validate without modifying queue or previews.")
    args = ap.parse_args(argv)
    receipt = stage_cards(
        payload_path=args.payload.expanduser().resolve(),
        queue_path=args.queue.expanduser().resolve(),
        backup_dir=args.backup_dir.expanduser().resolve() if args.backup_dir else None,
        dry_run=args.dry_run,
    )
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
