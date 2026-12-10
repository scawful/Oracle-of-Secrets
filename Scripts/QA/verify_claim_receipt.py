#!/usr/bin/env python3
"""Read-only mechanical gate verifying agent claim receipts against raw disk evidence.

Validates emulator, build, and ground-truth receipts so summary prose cannot
contradict raw JSON metrics, missing/corrupt screenshots or clips, SNES PPU
OAM/VBlank hardware limits, or mismatched ROM / .build.json SHA-256 digests.

Strictly read-only: never writes or mutates ROMs, receipts, or artifacts.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

# SNES PPU hardware limits
SNES_MAX_SLIVERS_PER_SCANLINE = 34
SNES_MAX_SPRITES_PER_SCANLINE = 32

# Historical/baseline comparison blocks excluded from live pass/fail threshold scans
SKIP_SUBTREES = frozenset({
    "baseline_reference",
    "baseline",
    "prior",
    "before",
    "negative_control",
    "negative_controls",
    "expected_failures",
})

# Raw emulator/run booleans that MUST be True when present in active receipt data
REQUIRED_TRUE_BOOLEANS = frozenset({
    "passed",
    "all_passed",
    "exited_cleanly_to_ow",
    "cold_reopen_match",
    "south_exit_returned_ow0f",
    "east_to_west_returned",
    "armed",
    "saw_gameover",
    "reloaded_7b",
    "returned_to_orbit_after_dive",
    "orbit_captured",
})

# Raw emulator/run booleans that MUST be False when present in active receipt data
REQUIRED_FALSE_BOOLEANS = frozenset({
    "west_door_leaked_to_0112",
    "softlock",
    "softlocked",
    "crashed",
    "corrupt_tiles",
    "oam_overflow",
    "vblank_overflow",
})

# Climb/door/stair private-pass claims must attach oos.dungeon_proof.v1 (QA-016).
DUNGEON_PROOF_SCHEMA = "oos.dungeon_proof.v1"
CLIMB_DOOR_MARKERS = frozenset({
    "climb_proven",
    "door_crossed",
    "stair_crossed",
    "transition_proven",
})
CLIMB_DOOR_STEP_TOKENS = frozenset({"climb", "door", "stair", "transition"})
CLIMB_DOOR_TEXT_RE = re.compile(
    r"\b(climb[_ ]?proven|door[_ ]?(crossed|proven)|stair[_ ]?(crossed|proven)|"
    r"transition[_ ]?proven)\b",
    re.IGNORECASE,
)

# Numeric metrics that MUST equal 0 when present in active receipt data
MUST_EQUAL_ZERO_KEYS = frozenset({
    "oam_time_over_frames",
    "oam_time_over_samples",
    "oam_range_over_frames",
    "oam_range_over_samples",
    "vblank_black_lines",
    "vblank_overflow_frames",
    "vblank_overrun_frames",
    "vblank_nmi_overrun_frames",
    "midframe_forced_blank_events",
    "midframe_forced_blank_lines_total",
    "midframe_black_band_max_rows",
    "active_display_ppu_dma_count",
    "active_display_ppu_dma_bytes",
    "active_display_ppu_dma_bytes_total",
    "active_display_vram_writes",
    "error_count",
    "critical_count",
    "failed_count",
    "rc",
    "exit_code",
    "returncode",
})

# Numeric metrics bounded by SNES PPU hardware limits
MAX_VALUE_LIMITS: dict[str, int] = {
    "overall_max_slivers": SNES_MAX_SLIVERS_PER_SCANLINE,
    "max_slivers": SNES_MAX_SLIVERS_PER_SCANLINE,
    "scanline_max_slivers": SNES_MAX_SLIVERS_PER_SCANLINE,
    "gale_dive_full_armor_pad_max_slivers": SNES_MAX_SLIVERS_PER_SCANLINE,
    "gale_dive_3cue_max_slivers": SNES_MAX_SLIVERS_PER_SCANLINE,
    "overall_max_sprites": SNES_MAX_SPRITES_PER_SCANLINE,
    "max_sprites": SNES_MAX_SPRITES_PER_SCANLINE,
    "scanline_max_sprites": SNES_MAX_SPRITES_PER_SCANLINE,
}

# Preferred receipt discovery order inside --dir
RECEIPT_CANDIDATE_NAMES = (
    "RECEIPT.json",
    "proof_receipt.json",
    "gale-dive-proof.json",
    "contact-result.json",
    "result.json",
    "summary.json",
)

PNG_EXTS = frozenset({".png"})
CLIP_EXTS = frozenset({".mp4", ".webm", ".gif", ".mov", ".mkv"})
MEDIA_EXTS = PNG_EXTS | CLIP_EXTS
MEDIA_CONTAINER_KEYS = frozenset({
    "shots",
    "screenshots",
    "images",
    "pngs",
    "clips",
    "videos",
    "media",
    "artifacts",
    "filmstrip",
    "filmstrips",
    "contact_sheet",
    "contact_sheets",
    "mp4",
    "video",
    "frames",
})


@dataclass
class MediaRef:
    source_key: str
    raw_path: str
    resolved_path: Path
    expected_sha256: str | None = None


@dataclass
class VerificationReport:
    receipt_path: str
    passed: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_media: list[dict[str, Any]] = field(default_factory=list)
    checked_rom: dict[str, Any] | None = None
    checked_claims: int = 0
    checked_ground_truth: bool = False

    def fail(self, message: str) -> None:
        self.passed = False
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "receipt_path": self.receipt_path,
            "error_count": len(self.errors),
            "errors": self.errors,
            "warnings": self.warnings,
            "checked_media_count": len(self.checked_media),
            "checked_media": self.checked_media,
            "checked_rom": self.checked_rom,
            "checked_claims": self.checked_claims,
            "checked_ground_truth": self.checked_ground_truth,
        }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_receipt(run_dir: Path) -> Path:
    """Locate the primary receipt JSON inside a run directory."""
    if not run_dir.is_dir():
        raise FileNotFoundError(f"Run directory not found: {run_dir}")
    for name in RECEIPT_CANDIDATE_NAMES:
        direct = run_dir / name
        if direct.is_file():
            return direct
    for sub in ("proof",):
        for name in RECEIPT_CANDIDATE_NAMES:
            nested = run_dir / sub / name
            if nested.is_file():
                return nested
    for pattern in ("*_receipt.json", "*-receipt.json", "*-proof.json", "*_proof.json"):
        matches = sorted(run_dir.glob(pattern))
        if matches:
            return matches[0]
    raise FileNotFoundError(f"No receipt JSON found in run directory: {run_dir}")


def _resolve_media_path(raw: str, base_dir: Path) -> Path:
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p
    return (base_dir / p).resolve()


def validate_png(path: Path) -> tuple[bool, str, tuple[int, int] | None]:
    """Validate PNG signature and IHDR dimensions strictly read-only."""
    if not path.is_file():
        return False, f"Missing PNG file: {path}", None
    size = path.stat().st_size
    if size < 24:
        return False, f"PNG file too small ({size} B): {path}", None
    with path.open("rb") as fh:
        head = fh.read(24)
    if head[:8] != PNG_SIGNATURE:
        return False, f"Invalid PNG magic header: {path}", None
    if head[12:16] != b"IHDR":
        return False, f"Missing PNG IHDR chunk: {path}", None
    width, height = struct.unpack(">II", head[16:24])
    if width <= 0 or height <= 0:
        return False, f"Invalid PNG dimensions ({width}x{height}): {path}", None
    return True, "ok", (width, height)


def validate_clip(path: Path) -> tuple[bool, str]:
    """Validate video/animation clip existence, non-empty size, and container magic."""
    if not path.is_file():
        return False, f"Missing clip file: {path}"
    size = path.stat().st_size
    if size < 16:
        return False, f"Clip file too small ({size} B): {path}"
    ext = path.suffix.lower()
    with path.open("rb") as fh:
        head = fh.read(16)
    if ext in (".mp4", ".mov") and b"ftyp" not in head[:12]:
        return False, f"Invalid MP4/MOV ftyp header: {path}"
    if ext == ".gif" and not (head.startswith(b"GIF87a") or head.startswith(b"GIF89a")):
        return False, f"Invalid GIF header: {path}"
    if ext in (".webm", ".mkv") and not head.startswith(b"\x1a\x45\xdf\xa3"):
        return False, f"Invalid EBML/WebM header: {path}"
    return True, "ok"


def _extract_media_refs(
    obj: Any,
    base_dir: Path,
    *,
    prefix: str = "",
    in_media_section: bool = False,
    sha_map: dict[str, str] | None = None,
) -> list[MediaRef]:
    refs: list[MediaRef] = []
    if isinstance(obj, dict):
        # Optional sibling sha map (e.g. shot_sha256s / screenshot_sha256s)
        local_shas: dict[str, str] = dict(sha_map or {})
        for sk in ("shot_sha256s", "screenshot_sha256s", "media_sha256s", "clip_sha256s"):
            if isinstance(obj.get(sk), dict):
                for mk, mv in obj[sk].items():
                    if isinstance(mv, str):
                        local_shas[str(mk)] = mv

        # Structured artifact dict: {"path": "...png", "sha256": "..."}
        if isinstance(obj.get("path"), str):
            raw_p = obj["path"]
            ext = Path(raw_p).suffix.lower()
            if ext in MEDIA_EXTS:
                exp_sha = obj.get("sha256") if isinstance(obj.get("sha256"), str) else None
                refs.append(MediaRef(prefix or "path", raw_p, _resolve_media_path(raw_p, base_dir), exp_sha))
                return refs

        for k, v in obj.items():
            kl = str(k).lower()
            if kl in SKIP_SUBTREES:
                continue
            key_path = f"{prefix}.{k}" if prefix else str(k)
            child_in_media = in_media_section or kl in MEDIA_CONTAINER_KEYS or kl.endswith(("_png", "_shot", "_clip", "_video", "_mp4", "_image"))
            if isinstance(v, str):
                ext = Path(v).suffix.lower()
                if ext in MEDIA_EXTS or (child_in_media and ("/" in v or "." in v) and not v.endswith((".json", ".sfc", ".sym", ".srm", ".log"))):
                    exp_sha = local_shas.get(str(k)) or local_shas.get(Path(v).name)
                    refs.append(MediaRef(key_path, v, _resolve_media_path(v, base_dir), exp_sha))
            else:
                refs.extend(
                    _extract_media_refs(
                        v, base_dir, prefix=key_path, in_media_section=child_in_media, sha_map=local_shas
                    )
                )
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            key_path = f"{prefix}[{i}]"
            if isinstance(item, str):
                ext = Path(item).suffix.lower()
                if ext in MEDIA_EXTS or (in_media_section and ("/" in item or "." in item)):
                    exp_sha = (sha_map or {}).get(Path(item).name)
                    refs.append(MediaRef(key_path, item, _resolve_media_path(item, base_dir), exp_sha))
            else:
                refs.extend(
                    _extract_media_refs(
                        item, base_dir, prefix=key_path, in_media_section=in_media_section, sha_map=sha_map
                    )
                )
    return refs


def _scan_raw_thresholds(obj: Any, report: VerificationReport, prefix: str = "") -> None:
    """Recursively enforce hard boolean and numeric thresholds across active receipt fields."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in SKIP_SUBTREES:
                continue
            key_path = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, bool):
                if kl in REQUIRED_TRUE_BOOLEANS or kl.endswith(("_passed", "_ok")):
                    if v is not True:
                        report.fail(f"Boolean gate failed: {key_path} == {v!r} (expected True)")
                elif kl in REQUIRED_FALSE_BOOLEANS:
                    if v is not False:
                        report.fail(f"Boolean gate failed: {key_path} == {v!r} (expected False)")
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                if kl in MUST_EQUAL_ZERO_KEYS:
                    if v != 0:
                        report.fail(f"Hard zero-threshold violated: {key_path} == {v} (expected 0)")
                elif kl in MAX_VALUE_LIMITS:
                    limit = MAX_VALUE_LIMITS[kl]
                    if v > limit:
                        report.fail(f"SNES PPU hardware limit exceeded: {key_path} == {v} > {limit}")
                elif kl == "passed" and v == 0:
                    report.fail(f"Pass flag failed: {key_path} == {v}")
            elif isinstance(v, (dict, list)):
                _scan_raw_thresholds(v, report, key_path)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, (dict, list)):
                _scan_raw_thresholds(item, report, f"{prefix}[{i}]")


def _find_build_receipt(rom_path: Path, explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit
    for cand in (
        rom_path.with_name(rom_path.name + ".build.json"),
        rom_path.with_suffix(".build.json"),
    ):
        if cand.is_file():
            return cand
    return None


def _extract_build_output_sha(build_data: dict[str, Any]) -> str | None:
    artifacts = build_data.get("artifacts")
    if isinstance(artifacts, dict):
        out_rom = artifacts.get("output_rom")
        if isinstance(out_rom, dict) and isinstance(out_rom.get("sha256"), str):
            return out_rom["sha256"]
    for key in ("output_sha256", "rom_sha256", "patched_sha256"):
        val = build_data.get(key)
        if isinstance(val, str):
            return val
    return None


def _verify_rom_and_build(
    receipt_data: dict[str, Any],
    report: VerificationReport,
    *,
    rom_override: Path | None = None,
    build_receipt_override: Path | None = None,
) -> None:
    rec_sha = receipt_data.get("rom_sha256")
    if rec_sha is not None and (not isinstance(rec_sha, str) or not SHA256_RE.match(rec_sha)):
        report.fail(f"Invalid rom_sha256 format in receipt: {rec_sha!r}")
        rec_sha = None

    rec_rom_raw = receipt_data.get("rom") or receipt_data.get("rom_path")
    rom_path: Path | None = rom_override
    explicit_rom = rom_override is not None
    if rom_path is None and isinstance(rec_rom_raw, str) and rec_rom_raw.strip():
        rom_path = Path(rec_rom_raw).expanduser()

    checked: dict[str, Any] = {
        "receipt_rom_sha256": rec_sha,
        "rom_path": str(rom_path) if rom_path else None,
        "actual_rom_sha256": None,
        "build_receipt_path": None,
        "build_output_sha256": None,
    }

    if rom_path is not None:
        if not rom_path.is_file():
            if explicit_rom:
                report.fail(f"Explicit --rom not found: {rom_path}")
            else:
                report.warn(f"Receipt ROM path not present on disk (skipped hash compare): {rom_path}")
        else:
            actual_sha = sha256_file(rom_path)
            checked["actual_rom_sha256"] = actual_sha
            if rec_sha is not None and actual_sha.lower() != rec_sha.lower():
                report.fail(
                    f"ROM SHA-256 mismatch: receipt={rec_sha.lower()} vs disk({rom_path})={actual_sha.lower()}"
                )
            build_path = _find_build_receipt(rom_path, build_receipt_override)
            if build_path is not None:
                checked["build_receipt_path"] = str(build_path)
                if not build_path.is_file():
                    report.fail(f"Explicit --build-receipt not found: {build_path}")
                else:
                    try:
                        bdata = json.loads(build_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError) as exc:
                        report.fail(f"Unreadable .build.json {build_path}: {exc}")
                    else:
                        bsha = _extract_build_output_sha(bdata)
                        checked["build_output_sha256"] = bsha
                        if bsha is not None:
                            if actual_sha.lower() != bsha.lower():
                                report.fail(
                                    f".build.json output_rom SHA-256 mismatch: build={bsha.lower()} vs rom={actual_sha.lower()}"
                                )
                            if rec_sha is not None and rec_sha.lower() != bsha.lower():
                                report.fail(
                                    f"Receipt rom_sha256 disagrees with .build.json: receipt={rec_sha.lower()} vs build={bsha.lower()}"
                                )
                        finish = bdata.get("finish")
                        if isinstance(finish, dict):
                            if finish.get("exit_code", 0) != 0:
                                report.fail(f".build.json finish.exit_code == {finish.get('exit_code')} != 0")
                            req_gaps = finish.get("required_gaps") or []
                            if req_gaps:
                                report.fail(f".build.json has unresolved required_gaps: {req_gaps}")
    elif build_receipt_override is not None:
        if not build_receipt_override.is_file():
            report.fail(f"Explicit --build-receipt not found: {build_receipt_override}")
        else:
            bdata = json.loads(build_receipt_override.read_text(encoding="utf-8"))
            bsha = _extract_build_output_sha(bdata)
            checked["build_receipt_path"] = str(build_receipt_override)
            checked["build_output_sha256"] = bsha
            if rec_sha and bsha and rec_sha.lower() != bsha.lower():
                report.fail(
                    f"Receipt rom_sha256 disagrees with .build.json: receipt={rec_sha.lower()} vs build={bsha.lower()}"
                )

    report.checked_rom = checked


def _lookup_dotted(data: Any, dotted_key: str) -> tuple[bool, Any]:
    cur = data
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _find_key_recursive(data: Any, target_key: str) -> list[tuple[str, Any]]:
    hits: list[tuple[str, Any]] = []

    def walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in SKIP_SUBTREES:
                    continue
                kp = f"{prefix}.{k}" if prefix else str(k)
                if k == target_key:
                    hits.append((kp, v))
                walk(v, kp)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{prefix}[{i}]")

    walk(data, "")
    return hits


def _values_equal(expected: Any, actual: Any) -> bool:
    if type(expected) is bool or type(actual) is bool:
        return type(expected) is type(actual) and expected == actual
    if isinstance(expected, str) and isinstance(actual, str):
        return expected == actual
    return expected == actual


def check_claims(receipt_data: dict[str, Any], claims: dict[str, Any], report: VerificationReport) -> None:
    """Compare every claimed key/value against raw receipt JSON."""
    if not isinstance(claims, dict):
        report.fail(f"--claims-json must be a JSON object, got {type(claims).__name__}")
        return
    for claim_key, expected in claims.items():
        report.checked_claims += 1
        found, actual = _lookup_dotted(receipt_data, claim_key)
        if not found and "." not in claim_key:
            hits = _find_key_recursive(receipt_data, claim_key)
            if len(hits) == 1:
                found, actual = True, hits[0][1]
            elif len(hits) > 1:
                matching = [h for h in hits if _values_equal(expected, h[1])]
                if not matching:
                    report.fail(
                        f"Claim mismatch for '{claim_key}': claimed={expected!r}, raw matches={[(p, v) for p, v in hits]!r}"
                    )
                continue
        if not found:
            report.fail(f"Claim key '{claim_key}' not present in raw receipt (claimed={expected!r})")
        elif not _values_equal(expected, actual):
            report.fail(f"Claim mismatch for '{claim_key}': claimed={expected!r} != raw={actual!r}")


def check_ground_truth(receipt_data: dict[str, Any], report: VerificationReport) -> None:
    """Verify live ground-truth readback block (live ROM SHA + decisions.org + story_canon timestamps)."""
    report.checked_ground_truth = True
    gt = receipt_data.get("ground_truth") or receipt_data.get("live_ground_truth")
    if not isinstance(gt, dict):
        report.fail("Missing required 'ground_truth' (or 'live_ground_truth') object in receipt")
        return

    live_sha = gt.get("live_rom_sha256") or gt.get("rom_readback_sha256") or gt.get("editable_rom_sha256")
    if not isinstance(live_sha, str) or not SHA256_RE.match(live_sha):
        report.fail(f"ground_truth missing valid 64-hex live_rom_sha256 / rom_readback_sha256: {live_sha!r}")
    else:
        live_path_raw = gt.get("live_rom_path") or gt.get("rom_path")
        if isinstance(live_path_raw, str) and live_path_raw.strip():
            lp = Path(live_path_raw).expanduser()
            if lp.is_file():
                actual = sha256_file(lp)
                if actual.lower() != live_sha.lower():
                    report.fail(
                        f"ground_truth live_rom_sha256 mismatch: receipt={live_sha.lower()} vs disk({lp})={actual.lower()}"
                    )

    dec_ts = gt.get("decisions_org_checked_at") or gt.get("decisions_checked_at")
    if not isinstance(dec_ts, str) or len(dec_ts.strip()) < 8:
        report.fail(f"ground_truth missing non-empty decisions_org_checked_at timestamp: {dec_ts!r}")

    canon_ts = (
        gt.get("story_canon_checked_at")
        or gt.get("story_canon_beat_sheet_checked_at")
        or gt.get("canon_checked_at")
    )
    if not isinstance(canon_ts, str) or len(canon_ts.strip()) < 8:
        report.fail(f"ground_truth missing non-empty story_canon_checked_at timestamp: {canon_ts!r}")

    # If file sha256s were recorded for decisions.org / story_canon_beat_sheet.md, validate format
    for sha_key in ("decisions_org_sha256", "story_canon_sha256"):
        if sha_key in gt and (not isinstance(gt[sha_key], str) or not SHA256_RE.match(gt[sha_key])):
            report.fail(f"ground_truth invalid {sha_key}: {gt[sha_key]!r}")


def _truthy_claim_bit(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, (int, float)) and value == 1:
        return True
    if isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "passed"}:
        return True
    return False


def receipt_needs_dungeon_proof(
    raw_data: dict[str, Any],
    claims: dict[str, Any] | None = None,
) -> bool:
    """True when climb/door/stair proven bits appear on the receipt or claim set."""
    if raw_data.get("schema") == DUNGEON_PROOF_SCHEMA:
        return True
    for key in CLIMB_DOOR_MARKERS:
        if _truthy_claim_bit(raw_data.get(key)):
            return True
    steps = raw_data.get("steps")
    if isinstance(steps, list):
        for step in steps:
            token = str(step).strip().lower()
            if token in CLIMB_DOOR_STEP_TOKENS:
                return True
    claim_type = str(raw_data.get("claim_type") or raw_data.get("kind") or "").lower()
    if any(tok in claim_type for tok in CLIMB_DOOR_STEP_TOKENS):
        return True
    blob = json.dumps(raw_data, sort_keys=True)
    if CLIMB_DOOR_TEXT_RE.search(blob):
        # Only trip when a proven/crossed bit is asserted true-ish in prose keys.
        for key, value in raw_data.items():
            if str(key).lower() in CLIMB_DOOR_MARKERS and _truthy_claim_bit(value):
                return True
    if claims:
        for key, value in claims.items():
            k = str(key).lower()
            if k in CLIMB_DOOR_MARKERS and _truthy_claim_bit(value):
                return True
            if any(tok in k for tok in CLIMB_DOOR_STEP_TOKENS) and _truthy_claim_bit(value):
                return True
    return False


def resolve_dungeon_proof_path(
    receipt_path: Path,
    raw_data: dict[str, Any],
    *,
    dungeon_proof_path: Path | None = None,
) -> Path | None:
    """Locate an oos.dungeon_proof.v1 JSON beside or referenced by the receipt."""
    if dungeon_proof_path is not None:
        return dungeon_proof_path.expanduser()
    for key in ("dungeon_proof_path", "dungeon_proof", "proof_receipt_path"):
        raw = raw_data.get(key)
        if isinstance(raw, str) and raw.strip():
            p = Path(raw).expanduser()
            if not p.is_file():
                alt = (receipt_path.parent / raw).expanduser()
                if alt.is_file():
                    return alt
            return p
    nested = raw_data.get("dungeon_proof_receipt")
    if isinstance(nested, dict) and nested.get("schema") == DUNGEON_PROOF_SCHEMA:
        return receipt_path  # embedded; caller validates nested object
    if raw_data.get("schema") == DUNGEON_PROOF_SCHEMA:
        return receipt_path
    base = receipt_path.parent
    for name in (
        "dungeon_proof.json",
        "oos_dungeon_proof.json",
        "proof_receipt.json",
        "dungeon_proof_receipt.json",
    ):
        cand = base / name
        if cand.is_file():
            return cand
    for cand in sorted(base.glob("**/*dungeon_proof*.json")):
        if cand.is_file():
            return cand
    return None


def check_dungeon_proof(
    report: VerificationReport,
    receipt_path: Path,
    raw_data: dict[str, Any],
    *,
    dungeon_proof_path: Path | None = None,
    force: bool = False,
) -> None:
    """Fail closed when climb/door claims lack a passing oos.dungeon_proof.v1 receipt."""
    needs = force or receipt_needs_dungeon_proof(raw_data)
    if not needs:
        return
    try:
        import dungeon_proof as _dungeon_proof
    except ImportError:
        qa_dir = Path(__file__).resolve().parent
        if str(qa_dir) not in sys.path:
            sys.path.insert(0, str(qa_dir))
        import dungeon_proof as _dungeon_proof  # type: ignore

    nested = raw_data.get("dungeon_proof_receipt")
    proof_obj: dict[str, Any] | None = None
    if isinstance(nested, dict) and nested.get("schema") == DUNGEON_PROOF_SCHEMA:
        proof_obj = nested
    elif raw_data.get("schema") == DUNGEON_PROOF_SCHEMA:
        proof_obj = raw_data
    else:
        path = resolve_dungeon_proof_path(
            receipt_path, raw_data, dungeon_proof_path=dungeon_proof_path
        )
        if path is None or not path.is_file():
            report.fail(
                "QA-016: climb/door/stair proven claim requires oos.dungeon_proof.v1 "
                "(set dungeon_proof_path or place dungeon_proof.json beside the receipt)"
            )
            return
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report.fail(f"QA-016: failed to read dungeon_proof receipt {path}: {exc}")
            return
        if not isinstance(loaded, dict):
            report.fail(f"QA-016: dungeon_proof receipt must be an object: {path}")
            return
        proof_obj = loaded
        report.checked_media.append(
            {
                "source_key": "dungeon_proof",
                "path": str(path),
                "ok": True,
                "schema": loaded.get("schema"),
            }
        )

    assert proof_obj is not None
    expected_shas = [raw_data.get("rom_sha256"), raw_data.get("rom_sha")]
    checked_rom = report.checked_rom or {}
    expected_shas.extend(checked_rom.get(key) for key in ("actual_rom_sha256", "build_output_sha256"))
    expected_shas = [sha for sha in expected_shas if sha is not None]
    if not expected_shas:
        report.fail("QA-016: claim must identify its ROM SHA-256 before attaching a dungeon proof")
    for expected in expected_shas:
        if not isinstance(expected, str) or not SHA256_RE.fullmatch(expected):
            report.fail("QA-016: claim ROM SHA-256 must be 64 hexadecimal characters")
        elif str(proof_obj.get("rom_sha", "")).lower() != expected.lower():
            report.fail(f"QA-016: dungeon proof ROM SHA mismatch: proof={proof_obj.get('rom_sha')} claim={expected}")
    if raw_data.get("lane") and proof_obj.get("lane") != raw_data["lane"]:
        report.fail("QA-016: dungeon proof lane does not match claim lane")
    for marker in ("climb_proven", "door_crossed"):
        if raw_data.get(marker) is True and proof_obj.get(marker) is not True:
            report.fail(f"QA-016: attached dungeon proof does not establish {marker}")
    verdict = _dungeon_proof.validate_receipt(proof_obj)
    if not verdict.get("passed"):
        reasons = verdict.get("fail_reasons") or ["validation failed"]
        report.fail("QA-016 dungeon_proof failed: " + "; ".join(str(r) for r in reasons))


def verify_receipt(
    receipt_path: Path,
    *,
    rom_path: Path | None = None,
    build_receipt_path: Path | None = None,
    claims: dict[str, Any] | None = None,
    require_clips: bool = False,
    require_ground_truth: bool = False,
    require_dungeon_proof: bool = False,
    dungeon_proof_path: Path | None = None,
) -> VerificationReport:
    """Run all mechanical checks against a receipt JSON and its referenced files."""
    report = VerificationReport(receipt_path=str(receipt_path))
    if not receipt_path.is_file():
        report.fail(f"Receipt file not found: {receipt_path}")
        return report

    try:
        raw_data = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.fail(f"Failed to parse receipt JSON {receipt_path}: {exc}")
        return report

    if not isinstance(raw_data, dict):
        report.fail(f"Receipt JSON root must be an object, got {type(raw_data).__name__}")
        return report

    base_dir = receipt_path.parent

    # 1. Extract and validate every claimed media file (screenshots/clips)
    media_refs = _extract_media_refs(raw_data, base_dir)
    seen_paths: set[Path] = set()
    valid_clip_count = 0
    valid_filmstrip_count = 0

    # If receipt did not explicitly enumerate shots/clips, discover sibling PNGs/clips beside it
    if not media_refs:
        for ext_pat in ("*.png", "*.mp4", "*.webm", "*.gif"):
            for fp in sorted(base_dir.glob(ext_pat)):
                media_refs.append(MediaRef(f"<dir>/{fp.name}", str(fp), fp.resolve()))
            shots_dir = base_dir / "shots"
            if shots_dir.is_dir():
                for fp in sorted(shots_dir.glob(ext_pat)):
                    media_refs.append(MediaRef(f"<dir>/shots/{fp.name}", str(fp), fp.resolve()))

    for ref in media_refs:
        if ref.resolved_path in seen_paths:
            continue
        seen_paths.add(ref.resolved_path)
        ext = ref.resolved_path.suffix.lower()
        entry: dict[str, Any] = {
            "source_key": ref.source_key,
            "path": str(ref.resolved_path),
            "ok": False,
        }
        if ext in PNG_EXTS:
            ok, msg, dims = validate_png(ref.resolved_path)
            entry["ok"] = ok
            entry["size"] = ref.resolved_path.stat().st_size if ref.resolved_path.is_file() else 0
            if dims:
                entry["width"], entry["height"] = dims
            if not ok:
                report.fail(f"Media check failed ({ref.source_key}): {msg}")
            else:
                name_l = ref.resolved_path.name.lower()
                if any(tok in name_l for tok in ("strip", "filmstrip", "contact", "sheet", "before_after")):
                    valid_filmstrip_count += 1
        elif ext in CLIP_EXTS:
            ok, msg = validate_clip(ref.resolved_path)
            entry["ok"] = ok
            entry["size"] = ref.resolved_path.stat().st_size if ref.resolved_path.is_file() else 0
            if not ok:
                report.fail(f"Clip check failed ({ref.source_key}): {msg}")
            else:
                valid_clip_count += 1
        else:
            if not ref.resolved_path.is_file() or ref.resolved_path.stat().st_size == 0:
                report.fail(f"Referenced artifact missing or empty ({ref.source_key}): {ref.resolved_path}")
            else:
                entry["ok"] = True
                entry["size"] = ref.resolved_path.stat().st_size

        if entry["ok"] and ref.expected_sha256:
            if not SHA256_RE.match(ref.expected_sha256):
                report.fail(f"Invalid expected sha256 for {ref.source_key}: {ref.expected_sha256!r}")
                entry["ok"] = False
            else:
                actual_sha = sha256_file(ref.resolved_path)
                entry["sha256"] = actual_sha
                if actual_sha.lower() != ref.expected_sha256.lower():
                    report.fail(
                        f"Media SHA-256 mismatch ({ref.source_key}): expected={ref.expected_sha256.lower()} vs actual={actual_sha.lower()}"
                    )
                    entry["ok"] = False

        report.checked_media.append(entry)

    if require_clips and (valid_clip_count == 0 and valid_filmstrip_count == 0):
        report.fail(
            "--require-clips failed: no valid video clip (.mp4/.webm/.gif) or filmstrip/contact-sheet PNG found"
        )

    # 2. Enforce hard raw emulator booleans & SNES PPU hardware metrics
    _scan_raw_thresholds(raw_data, report)

    # 3. Verify ROM SHA-256 and adjacent .build.json consistency
    _verify_rom_and_build(
        raw_data,
        report,
        rom_override=rom_path,
        build_receipt_override=build_receipt_path,
    )

    # 4. Optional claims comparison
    if claims is not None:
        check_claims(raw_data, claims, report)

    # 5. Optional live ground-truth check
    if require_ground_truth:
        check_ground_truth(raw_data, report)

    # 6. QA-016 climb/door private-pass dungeon_proof gate (auto or forced)
    check_dungeon_proof(
        report,
        receipt_path,
        raw_data,
        dungeon_proof_path=dungeon_proof_path,
        force=require_dungeon_proof,
    )

    return report


def _load_claims_arg(raw: str) -> dict[str, Any]:
    stripped = raw.strip()
    if stripped.startswith("{"):
        parsed = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise ValueError("--claims-json inline value must be a JSON object")
        return parsed
    p = Path(raw).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"--claims-json file not found: {p}")
    parsed = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"--claims-json file must contain a JSON object: {p}")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Mechanically verify an agent claim receipt against raw emulator/build evidence on disk."
    )
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--receipt", type=Path, help="Path to a raw receipt JSON file")
    src.add_argument("--dir", type=Path, help="Run directory containing a receipt JSON")
    ap.add_argument("--rom", type=Path, default=None, help="Optional compiled ROM path to verify SHA-256 against")
    ap.add_argument(
        "--build-receipt",
        type=Path,
        default=None,
        help="Optional explicit .build.json sidecar (auto-discovered beside ROM if omitted)",
    )
    ap.add_argument(
        "--claims-json",
        type=str,
        default=None,
        help="Path to JSON file (or inline JSON object) of claimed key/value assertions to check against raw receipt",
    )
    ap.add_argument(
        "--require-clips",
        action="store_true",
        help="Require at least one valid rendered clip (.mp4/.webm/.gif) or filmstrip/contact-sheet PNG",
    )
    ap.add_argument(
        "--require-ground-truth",
        "--ground-truth",
        dest="require_ground_truth",
        action="store_true",
        help="Require live ground_truth block (live_rom_sha256 + decisions.org + story_canon_beat_sheet timestamps)",
    )
    ap.add_argument(
        "--require-dungeon-proof",
        action="store_true",
        help="Always require a passing oos.dungeon_proof.v1 receipt (QA-016).",
    )
    ap.add_argument(
        "--dungeon-proof",
        type=Path,
        default=None,
        help="Explicit path to oos.dungeon_proof.v1 JSON (else auto-discover beside receipt).",
    )
    ap.add_argument("--json", action="store_true", help="Emit full JSON verdict to stdout")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        receipt_path = args.receipt.expanduser() if args.receipt else discover_receipt(args.dir.expanduser())
    except FileNotFoundError as exc:
        err = {"passed": False, "errors": [str(exc)]}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    claims: dict[str, Any] | None = None
    if args.claims_json is not None:
        try:
            claims = _load_claims_arg(args.claims_json)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            err = {"passed": False, "receipt_path": str(receipt_path), "errors": [str(exc)]}
            if args.json:
                print(json.dumps(err, indent=2))
            else:
                print(f"[FAIL] {exc}", file=sys.stderr)
            return 1

    report = verify_receipt(
        receipt_path,
        rom_path=args.rom.expanduser() if args.rom else None,
        build_receipt_path=args.build_receipt.expanduser() if args.build_receipt else None,
        claims=claims,
        require_clips=args.require_clips,
        require_ground_truth=args.require_ground_truth,
        require_dungeon_proof=bool(args.require_dungeon_proof),
        dungeon_proof_path=args.dungeon_proof.expanduser() if args.dungeon_proof else None,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        status = "PASS" if report.passed else "FAIL"
        print(
            f"[{status}] {report.receipt_path} "
            f"(media={len(report.checked_media)}, claims={report.checked_claims}, errors={len(report.errors)})"
        )
        for w in report.warnings:
            print(f"  WARN: {w}")
        for e in report.errors:
            print(f"  ERROR: {e}")

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
