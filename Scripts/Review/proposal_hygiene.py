#!/usr/bin/env python3
"""Proposal Queue and Review Board v2 hygiene, preview rendering, and taste extraction.

Read-only toward the live .yazeproj ROM; rendered PNGs and sidecars live strictly
inside <workspace>/proposals/previews/.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Tools"))
import oracle_render

PREVIEW_SCHEMA = "yaze.proposal-preview.v1"
WAITING_STATES = ("queued", "in_review", "later")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
PREVIEW_SUBDIRS = ("captures", "renders", "renders_after", "media")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ROOM_TARGET_RE = re.compile(r"\bRoom\s+(?:\$|0x)([0-9A-Fa-f]{1,3})\b", re.IGNORECASE)
MAP_TARGET_RE = re.compile(r"\bMap\s+(?:\$|0x)([0-9A-Fa-f]{1,3})\b", re.IGNORECASE)


def default_project_path() -> Path:
    return Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.tmp-", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    text = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    atomic_write_bytes(path, text)


def parse_render_target(target: object) -> tuple[str, str, str] | None:
    """Return ('room'|'map', hex_arg, label) or None when unparseable."""
    text = str(target or "").strip()
    if not text:
        return None
    m_room = ROOM_TARGET_RE.search(text)
    if m_room:
        val = int(m_room.group(1), 16)
        return ("room", f"0x{val:03X}", f"Room ${val:03X}")
    m_map = MAP_TARGET_RE.search(text)
    if m_map:
        val = int(m_map.group(1), 16)
        return ("map", f"0x{val:02X}", f"Map ${val:02X}")
    return None


def _sidecar_valid(previews_dir: Path, rev_sha256: str) -> bool:
    sha = rev_sha256.strip().lower()
    if not SHA256_RE.fullmatch(sha):
        return False
    sidecar = previews_dir / f"{sha}.json"
    if not sidecar.is_file():
        return False
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    media_dir = previews_dir / "media"
    for item in data.get("images") or []:
        if not isinstance(item, dict):
            continue
        psha = str(item.get("sha256") or "").strip().lower()
        if SHA256_RE.fullmatch(psha) and (media_dir / f"{psha}.png").is_file():
            return True
    return False


def resolve_queue_path(raw: str, project_path: Path | None = None) -> Path:
    """Resolve proposal-queue paths the same way yaze stores them.

    ``z3ed proposal-offer --copy-packet`` writes project-relative paths such as
    ``.workspace/proposals/packets/<id>/r1``. Resolve those against the
    ``.yazeproj`` directory (``project_path.parent``), not the caller's CWD.
    Absolute paths stay absolute.
    """
    text = (raw or "").strip()
    if not text:
        return Path()
    p = Path(text).expanduser()
    if p.is_absolute():
        return p
    roots: list[Path] = []
    if project_path is not None:
        roots.append(project_path.parent)
    roots.append(Path.cwd())
    for root in roots:
        candidate = (root / p).resolve()
        if candidate.exists():
            return candidate
    if project_path is not None:
        return (project_path.parent / p).resolve()
    return (Path.cwd() / p).resolve()


def _packet_has_direct_preview(
    packet_path: str, project_path: Path | None = None
) -> bool:
    if not packet_path:
        return False
    p = resolve_queue_path(packet_path, project_path)
    pdir = p if p.is_dir() else p.parent
    if not pdir.is_dir():
        return False
    dirs = [pdir] + [pdir / sub for sub in PREVIEW_SUBDIRS if (pdir / sub).is_dir()]
    for d in dirs:
        try:
            for child in d.iterdir():
                if child.is_file() and child.suffix.lower() in IMAGE_EXTS and child.stat().st_size > 0:
                    return True
        except OSError:
            continue
    return False


def entry_has_preview(
    entry: dict[str, Any],
    previews_dir: Path,
    project_path: Path | None = None,
) -> bool:
    rev_sha = str(entry.get("revision_sha256") or "")
    if _sidecar_valid(previews_dir, rev_sha):
        return True
    pp = str(entry.get("packet_path") or entry.get("candidate_rom_path") or "").strip()
    return _packet_has_direct_preview(pp, project_path)


def load_queue_entries(queue_file: Path) -> list[dict[str, Any]]:
    if not queue_file.is_file():
        return []
    data = json.loads(queue_file.read_text(encoding="utf-8"))
    rows = data.get("entries") or data.get("proposals") or []
    return [r for r in rows if isinstance(r, dict)]


def run_audit(
    queue_file: Path,
    previews_dir: Path,
    boards_dir: Path,
    live_rom: Path,
    project_path: Path | None = None,
) -> dict[str, Any]:
    entries = load_queue_entries(queue_file)
    live_sha = sha256_file(live_rom) if live_rom.is_file() else ""

    stale_base_ids: list[str] = []
    same_base_cand_ids: list[str] = []
    missing_preview_ids: list[str] = []
    waiting_count = 0
    for e in entries:
        eid = str(e.get("id") or "")
        st = str(e.get("state") or "queued")
        if st in WAITING_STATES:
            waiting_count += 1
        base = str(e.get("baseline_sha256") or "").strip().lower()
        cand = str(e.get("candidate_sha256") or "").strip().lower()
        if base and live_sha and base != live_sha:
            stale_base_ids.append(eid)
        if base and cand and base == cand:
            same_base_cand_ids.append(eid)
        if st in WAITING_STATES and not entry_has_preview(
            e, previews_dir, project_path
        ):
            missing_preview_ids.append(eid)

    current_answered: dict[str, list[str]] = {"looks_good": [], "needs_changes": [], "other": []}
    current_waiting: list[str] = []
    if boards_dir.is_dir():
        for d in sorted(boards_dir.iterdir()):
            bj = d / "board.json"
            if not d.is_dir() or d.is_symlink() or not bj.is_file():
                continue
            try:
                bd = json.loads(bj.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if bd.get("status", "current") != "current":
                continue
            bid = str(bd.get("id") or d.name)
            fb = d / f"feedback-{bid}.json"
            if not fb.is_file():
                current_waiting.append(bid)
                continue
            try:
                fd = json.loads(fb.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                current_waiting.append(bid)
                continue
            hist = fd.get("history") or []
            dec = ""
            if hist and isinstance(hist[-1], dict):
                dec = str(hist[-1].get("decision") or "")
            if not dec:
                dec = str(fd.get("status") or "")
            if dec in ("looks_good", "needs_changes"):
                current_answered[dec].append(bid)
            else:
                current_answered["other"].append(bid)

    return {
        "total": len(entries),
        "waiting": waiting_count,
        "live_rom_sha256": live_sha,
        "stale_base_ids": stale_base_ids,
        "same_base_cand_ids": same_base_cand_ids,
        "missing_preview_ids": missing_preview_ids,
        "current_answered_boards": current_answered,
        "current_waiting_boards": current_waiting,
    }


def _packet_graphics_entrance(
    entry: dict[str, Any],
    cand_path: Path,
    project_path: Path | None = None,
) -> int | None:
    """Read graphics_entrance_slot from packet proposal.json when present."""
    candidates: list[Path] = []
    pp = str(entry.get("packet_path") or "").strip()
    if pp:
        p = resolve_queue_path(pp, project_path)
        candidates.append((p if p.is_dir() else p.parent) / "proposal.json")
    candidates.append(cand_path.parent.parent / "proposal.json")
    for cfg in candidates:
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        val = data.get("graphics_entrance_slot") if isinstance(data, dict) else None
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
    return None


def _invoke_render(
    z3ed_bin: str,
    kind: str,
    hex_arg: str,
    rom_path: Path,
    out_png: Path,
    project_path: Path,
    graphics_entrance: int | None = None,
    binding: dict | None = None,
    explicit_context: Path | None = None,
) -> tuple[bool, str]:
    sibling_project = rom_path.parent / "project.yaze"
    ctx_project: Path | None = None
    if sibling_project.is_file():
        live_rom = (project_path.parent / "rom")
        if sibling_project.resolve() != project_path.resolve() or (
            live_rom.exists() and rom_path.resolve() == live_rom.resolve()
        ):
            ctx_project = sibling_project

    native = oracle_render.native_rom(rom_path)
    if native:
        try:
            ctx_project, cfg = oracle_render.matched_project(
                rom_path, explicit_context or ctx_project or project_path)
            binary = oracle_render.resolve_tool(z3ed_bin)
            oracle_render.check_capabilities(binary, "dungeon-render" if kind == "room" else "overworld-render")
            inputs = (oracle_render.dungeon_input_digest(ctx_project, cfg) if kind == "room"
                      else oracle_render.check_overworld_binding(ctx_project, cfg))
            z3ed_bin = str(binary)
            if binding is not None:
                binding.update(z3ed=z3ed_bin, cli_sha256=oracle_render.digest(binary),
                               rom_sha256=oracle_render.digest(rom_path), project=str(ctx_project),
                               project_sha256=oracle_render.digest(ctx_project), inputs_sha256=inputs)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            return False, str(exc)
    z3ed_bin = z3ed_bin or "z3ed"
    if kind == "room":
        cmd = [
            z3ed_bin,
            "dungeon-render",
            f"--rom={rom_path}",
            f"--room={hex_arg}",
            f"--output={out_png}",
        ]
        if ctx_project is not None:
            cmd.append(f"--project-context={ctx_project}")
        if graphics_entrance is not None:
            cmd.append(f"--graphics-entrance=0x{graphics_entrance:X}")
    else:
        cmd = [
            z3ed_bin,
            "overworld-render",
            f"--rom={rom_path}",
            f"--screen={hex_arg}",
            f"--out={out_png}",
        ]
        if ctx_project is not None:
            cmd.append(f"--project-context={ctx_project}")
    if native:
        cmd.append("--format=json")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return False, err[:300]
    if not out_png.is_file() or out_png.stat().st_size <= 0:
        return False, "renderer produced empty output"
    if native:
        from PIL import Image
        try:
            data = json.loads(proc.stdout)
            with Image.open(out_png) as png:
                if png.size != (data["width"], data["height"]) or data.get("warnings"):
                    return False, "Invalid render geometry or renderer warnings"
                if kind != "room":
                    expected = {"small": (512,512), "wide": (1024,512), "tall": (512,1024),
                                "large": (1024,1024)}.get(data["area_size"])
                    if png.size != expected or int(hex_arg, 16) not in [int(i,16) for i in data["screens"]]:
                        return False, "Unexpected physical area geometry"
                png.verify()
        except (KeyError, ValueError, OSError) as exc:
            return False, str(exc)
    return True, ""


def run_render_missing_previews(
    queue_file: Path,
    previews_dir: Path,
    project_path: Path,
    live_rom: Path,
    z3ed_bin: str,
    dry_run: bool = False,
    limit: int = 0,
) -> dict[str, Any]:
    entries = load_queue_entries(queue_file)
    live_resolved = live_rom.resolve() if live_rom.exists() else live_rom

    rendered: list[dict[str, Any]] = []
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []

    processed = 0
    for e in entries:
        if limit > 0 and processed >= limit:
            break
        eid = str(e.get("id") or "")
        st = str(e.get("state") or "queued")
        if st not in WAITING_STATES:
            continue
        if entry_has_preview(e, previews_dir, project_path):
            continue

        rev_sha = str(e.get("revision_sha256") or "").strip().lower()
        if not SHA256_RE.fullmatch(rev_sha):
            skipped.append({"id": eid, "reason": "missing or invalid revision_sha256"})
            continue

        parsed = parse_render_target(e.get("target"))
        if parsed is None:
            skipped.append({"id": eid, "reason": f"unparseable target: {e.get('target')!r}"})
            continue
        kind, hex_arg, target_lbl = parsed

        cand_raw = str(e.get("candidate_rom_path") or "").strip()
        if not cand_raw:
            skipped.append({"id": eid, "reason": "missing candidate_rom_path"})
            continue
        cand_path = resolve_queue_path(cand_raw, project_path)
        if not cand_path.is_file():
            skipped.append({"id": eid, "reason": f"candidate_rom_path not found: {cand_raw}"})
            continue
        if live_rom.exists() and cand_path.resolve() == live_resolved:
            skipped.append({"id": eid, "reason": "refused live .yazeproj ROM as candidate"})
            continue

        base_raw = str(e.get("baseline_rom_path") or "").strip()
        base_path: Path | None = None
        if base_raw:
            bp = resolve_queue_path(base_raw, project_path)
            same_sha = (
                str(e.get("baseline_sha256") or "").strip().lower()
                == str(e.get("candidate_sha256") or "").strip().lower()
            )
            if bp.is_file() and (not live_rom.exists() or bp.resolve() != live_resolved) and not same_sha and bp.resolve() != cand_path.resolve():
                base_path = bp

        processed += 1
        if dry_run:
            planned.append({
                "id": eid,
                "kind": kind,
                "target": target_lbl,
                "hex": hex_arg,
                "candidate_rom": str(cand_path),
                "baseline_rom": str(base_path) if base_path else "",
            })
            continue

        graphics_entrance = (
            _packet_graphics_entrance(e, cand_path, project_path)
            if kind == "room"
            else None
        )
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp_dir = Path(tmp_str)
            jobs: list[tuple[str, Path]] = [("Candidate", cand_path)]
            if base_path is not None:
                jobs = [("Baseline", base_path), ("Candidate", cand_path)]

            images_meta: list[dict[str, str]] = []
            failed = False
            for idx_job, (role, rpath) in enumerate(jobs):
                out_png = tmp_dir / f"{idx_job}_{role.lower()}.png"
                binding = {}
                key = role.lower() + "_project_context"
                descriptor = resolve_queue_path(e[key], project_path) if e.get(key) else None
                expected = str(e.get(role.lower() + "_sha256") or "").lower()
                if expected and sha256_file(rpath) != expected:
                    errors.append({"id": eid, "role": role, "error": "ROM differs from queue hash"})
                    failed = True
                    break
                ok, err = _invoke_render(
                    z3ed_bin,
                    kind,
                    hex_arg,
                    rpath,
                    out_png,
                    project_path,
                    graphics_entrance=graphics_entrance, binding=binding, explicit_context=descriptor,
                )
                if not ok:
                    errors.append({"id": eid, "role": role, "error": err})
                    failed = True
                    break
                png_bytes = out_png.read_bytes()
                png_sha = hashlib.sha256(png_bytes).hexdigest()
                media_dst = previews_dir / "media" / f"{png_sha}.png"
                if not media_dst.is_file():
                    atomic_write_bytes(media_dst, png_bytes)
                images_meta.append({
                    "file": f"media/{png_sha}.png",
                    "sha256": png_sha,
                    "label": f"{role} · {target_lbl}",
                    "render_binding": binding,
                })
            if not failed and images_meta:
                sidecar = previews_dir / f"{rev_sha}.json"
                atomic_write_json(sidecar, {
                    "schema": PREVIEW_SCHEMA,
                    "revision_sha256": rev_sha,
                    "proposal_id": eid,
                    "images": images_meta,
                })
                rendered.append({
                    "id": eid,
                    "target": target_lbl,
                    "images": len(images_meta),
                    "sidecar": str(sidecar),
                })

    return {
        "dry_run": dry_run,
        "rendered": rendered,
        "planned": planned,
        "skipped": skipped,
        "errors": errors,
    }


def _parse_iso(ts: str) -> datetime | None:
    s = (ts or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def run_extract_taste(ledger_file: Path, boards_dir: Path, since: str = "") -> dict[str, Any]:
    cutoff = _parse_iso(since) if since else None
    tag_counts: Counter[str] = Counter()
    decision_counts: Counter[str] = Counter()
    notes: list[dict[str, str]] = []
    story_revisions: list[dict[str, Any]] = []

    if ledger_file.is_file():
        for line in ledger_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            if cutoff is not None:
                dt = _parse_iso(str(rec.get("at") or ""))
                if dt is not None and dt < cutoff:
                    continue
            dec = str(rec.get("decision") or "")
            if dec:
                decision_counts[f"proposal:{dec}"] += 1
            for tag in rec.get("tags") or []:
                if str(tag).strip():
                    tag_counts[str(tag).strip()] += 1
            cmt = str(rec.get("comment") or "").strip()
            if cmt:
                notes.append({
                    "source": "proposal",
                    "id": str(rec.get("id") or ""),
                    "decision": dec,
                    "at": str(rec.get("at") or ""),
                    "comment": cmt,
                })
            if rec.get("story_lines"):
                story_revisions.append({
                    "id": str(rec.get("id") or ""),
                    "at": str(rec.get("at") or ""),
                    "lines": rec["story_lines"],
                })

    if boards_dir.is_dir():
        for d in sorted(boards_dir.iterdir()):
            if not d.is_dir() or d.is_symlink():
                continue
            fb = d / f"feedback-{d.name}.json"
            if not fb.is_file():
                continue
            try:
                fd = json.loads(fb.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for h in fd.get("history") or []:
                if not isinstance(h, dict):
                    continue
                if cutoff is not None:
                    dt = _parse_iso(str(h.get("at") or ""))
                    if dt is not None and dt < cutoff:
                        continue
                dec = str(h.get("decision") or "")
                if dec:
                    decision_counts[f"board:{dec}"] += 1
                cmt = str(h.get("comment") or "").strip()
                if cmt:
                    notes.append({
                        "source": "review_board",
                        "id": d.name,
                        "decision": dec,
                        "at": str(h.get("at") or ""),
                        "comment": cmt,
                    })

    return {
        "decision_counts": dict(decision_counts),
        "tag_counts": dict(tag_counts.most_common()),
        "notes": notes,
        "story_revisions": story_revisions,
    }


def run_check_admission(
    queue_file: Path,
    previews_dir: Path,
    boards_dir: Path,
    live_rom: Path,
    target_id: str,
    allow_blank_sketchpad: bool = False,
    project_path: Path | None = None,
) -> dict[str, Any]:
    entries = load_queue_entries(queue_file)
    live_sha = sha256_file(live_rom) if live_rom.is_file() else ""
    if target_id == "__ALL__":
        targets = [e for e in entries if str(e.get("state") or "queued") in ("queued", "in_review")]
    else:
        targets = [e for e in entries if str(e.get("id") or "") == target_id]
        if not targets:
            return {
                "checked": 0,
                "passed": [],
                "rejected": [{"id": target_id, "reasons": ["proposal id not found in queue"]}],
                "ok": False,
            }

    passed: list[str] = []
    rejected: list[dict[str, Any]] = []
    for e in targets:
        eid = str(e.get("id") or "")
        reasons: list[str] = []
        base = str(e.get("baseline_sha256") or "").strip().lower()
        cand = str(e.get("candidate_sha256") or "").strip().lower()
        if base and live_sha and base != live_sha:
            reasons.append(f"stale_base ({base[:8]} != live {live_sha[:8]})")
        if base and cand and base == cand and not allow_blank_sketchpad:
            reasons.append("same_base_cand (baseline_sha256 == candidate_sha256)")
        has_prev = entry_has_preview(e, previews_dir, project_path)
        rb_id = str(e.get("review_board_id") or "").strip()
        if not has_prev and rb_id:
            bj = boards_dir / rb_id / "board.json"
            if bj.is_file():
                try:
                    bd = json.loads(bj.read_text(encoding="utf-8"))
                    has_prev = bool(bd.get("media"))
                except (OSError, json.JSONDecodeError):
                    pass
        if not has_prev:
            reasons.append("missing_preview (no sidecar json or packet preview png)")
        if reasons:
            rejected.append({"id": eid, "reasons": reasons})
        else:
            passed.append(eid)

    return {
        "checked": len(targets),
        "passed": passed,
        "rejected": rejected,
        "ok": len(rejected) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Proposal Queue and Review Board v2 hygiene tooling.")
    parser.add_argument("--project", default=str(default_project_path()), help="Path to project.yaze")
    parser.add_argument("--workspace", default="", help="Override .workspace directory")
    parser.add_argument("--queue", default="", help="Override proposal-queue.json path")
    parser.add_argument("--review-boards", default="", help="Override yaze/review_boards directory")
    parser.add_argument("--rom", default="", help="Override live bundle ROM path")
    parser.add_argument("--audit", action="store_true", help="Audit queue and review boards")
    parser.add_argument("--render-missing-previews", action="store_true", help="Render PNG sidecars for waiting entries without previews")
    parser.add_argument("--extract-taste", action="store_true", help="Summarize taste signals from feedback-ledger.jsonl and review boards")
    parser.add_argument("--check-admission", nargs="?", const="__ALL__", default=None, metavar="PROPOSAL_ID", help="Enforce Queue Owner admission gate on one proposal or all active entries")
    parser.add_argument("--allow-blank-sketchpad", action="store_true", help="Allow baseline==candidate in --check-admission for empty user sketchpads")
    parser.add_argument("--z3ed", default=None, help="Path to z3ed binary")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing previews")
    parser.add_argument("--limit", type=int, default=0, help="Max waiting entries to process during preview render")
    parser.add_argument("--since", default="", help="ISO timestamp lower bound for --extract-taste")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    project_path = Path(args.project).expanduser()
    workspace = Path(args.workspace).expanduser() if args.workspace else (project_path.parent / ".workspace")
    queue_file = Path(args.queue).expanduser() if args.queue else (workspace / "proposals/proposal-queue.json")
    previews_dir = queue_file.parent / "previews"
    ledger_file = queue_file.parent / "feedback-ledger.jsonl"
    boards_dir = Path(args.review_boards).expanduser() if args.review_boards else (workspace / "yaze/review_boards")
    live_rom = Path(args.rom).expanduser() if args.rom else (project_path.parent / "rom")

    do_audit = args.audit or not (args.render_missing_previews or args.extract_taste or args.check_admission is not None)
    out: dict[str, Any] = {}
    if do_audit:
        out["audit"] = run_audit(
            queue_file, previews_dir, boards_dir, live_rom, project_path=project_path
        )
    if args.render_missing_previews:
        out["render"] = run_render_missing_previews(
            queue_file, previews_dir, project_path, live_rom, args.z3ed, dry_run=args.dry_run, limit=args.limit
        )
    if args.extract_taste:
        out["taste"] = run_extract_taste(ledger_file, boards_dir, since=args.since)
    if args.check_admission is not None:
        out["admission"] = run_check_admission(
            queue_file,
            previews_dir,
            boards_dir,
            live_rom,
            args.check_admission,
            allow_blank_sketchpad=args.allow_blank_sketchpad,
            project_path=project_path,
        )

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        if "audit" in out:
            a = out["audit"]
            print(
                f"Audit: total={a['total']} waiting={a['waiting']} stale={len(a['stale_base_ids'])} "
                f"same_bc={len(a['same_base_cand_ids'])} missing_previews={len(a['missing_preview_ids'])} "
                f"boards_answered={sum(len(v) for v in a['current_answered_boards'].values())} "
                f"boards_waiting={len(a['current_waiting_boards'])}"
            )
        if "render" in out:
            r = out["render"]
            print(
                f"Render ({'dry-run' if r['dry_run'] else 'apply'}): "
                f"planned={len(r['planned'])} rendered={len(r['rendered'])} "
                f"skipped={len(r['skipped'])} errors={len(r['errors'])}"
            )
            for item in r["planned"]:
                print(f"  plan: {item['id']} ({item['target']}) base={bool(item['baseline_rom'])}")
            for item in r["rendered"]:
                print(f"  ok:   {item['id']} ({item['target']}) -> {item['images']} img(s)")
            for item in r["skipped"]:
                print(f"  skip: {item['id']} ({item['reason']})")
            for item in r["errors"]:
                print(f"  err:  {item['id']} [{item['role']}]: {item['error']}")
        if "taste" in out:
            t = out["taste"]
            print(
                f"Taste: decisions={t['decision_counts']} tags={t['tag_counts']} "
                f"notes={len(t['notes'])} story_revisions={len(t['story_revisions'])}"
            )
        if "admission" in out:
            adm = out["admission"]
            print(f"Admission: checked={adm['checked']} passed={len(adm['passed'])} rejected={len(adm['rejected'])}")
            for r in adm["rejected"]:
                print(f"  reject: {r['id']} -> {', '.join(r['reasons'])}")

    if "render" in out and out["render"]["errors"]:
        return 1
    if "admission" in out and not out["admission"]["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
