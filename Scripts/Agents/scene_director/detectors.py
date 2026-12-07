"""Deterministic anomaly detectors and minimal scene repro emitter.

Reusable across `scene.py`, `runner.py`, and Mesen2 socket diagnostics:
  - black_bar_detector(png_bytes)
  - stuck_movement_detector(positions, held_buttons, min_delta_px=2)
  - camera_mosaic_invariants(probe)
  - sprite_palette_oob_detector(cgram_or_oam_info)
  - minish_form_retention_detector(before_mask, after_mask, expected_preserved=True)
  - emit_scene_repro(name, initial_state, steps, failure_reason, out_path)
"""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path
from typing import Any

from .scenefile import Step, parse_scene

PLAYABLE_MODULES = frozenset({0x07, 0x09, 0x0B})
DIRECTION_BUTTONS = frozenset({"Up", "Down", "Left", "Right"})
MINISH_MASK = 0x05


def _result(
    name: str,
    passed: bool,
    reason: str = "",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "detector": name,
        "passed": bool(passed),
        "anomaly": not bool(passed),
        "reason": reason,
        "details": details or {},
    }


def _paeth(left: int, up: int, up_left: int) -> int:
    estimate = left + up - up_left
    distances = (abs(estimate - left), abs(estimate - up), abs(estimate - up_left))
    if distances[0] <= distances[1] and distances[0] <= distances[2]:
        return left
    if distances[1] <= distances[2]:
        return up
    return up_left


def decode_png(blob: bytes) -> tuple[int, int, list[bytes]]:
    """Return `(width, height, rgb_rows)` for 8-bit gray/RGB/RGBA PNG bytes."""
    if not isinstance(blob, (bytes, bytearray)) or not blob.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("screenshot is not a PNG")
    pos = 8
    ihdr = None
    idat: list[bytes] = []
    while pos + 8 <= len(blob):
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        tag = blob[pos + 4:pos + 8]
        if pos + 12 + length > len(blob):
            raise ValueError("truncated PNG chunk")
        data = blob[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            ihdr = data
        elif tag == b"IDAT":
            idat.append(data)
        elif tag == b"IEND":
            break
    if ihdr is None or len(ihdr) != 13 or not idat:
        raise ValueError("PNG is missing IHDR or IDAT")
    width, height, bit, color, _comp, _filt, inter = struct.unpack(">IIBBBBB", ihdr)
    if inter or bit != 8 or color not in (0, 2, 6):
        raise ValueError(f"unsupported PNG {width}x{height} color {color}")
    channels = {0: 1, 2: 3, 6: 4}[color]
    raw = zlib.decompress(b"".join(idat))
    stride = width * channels
    expected_len = height * (1 + stride)
    if len(raw) < expected_len:
        raise ValueError(f"truncated PNG image data ({len(raw)} < {expected_len})")
    rows: list[bytes] = []
    cursor = 0
    previous = bytearray(stride)
    for _ in range(height):
        filter_type = raw[cursor]
        cursor += 1
        row = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        for x in range(stride):
            left = row[x - channels] if x >= channels else 0
            up = previous[x]
            up_left = previous[x - channels] if x >= channels else 0
            if filter_type == 0:
                extra = 0
            elif filter_type == 1:
                extra = left
            elif filter_type == 2:
                extra = up
            elif filter_type == 3:
                extra = (left + up) // 2
            elif filter_type == 4:
                extra = _paeth(left, up, up_left)
            else:
                raise ValueError(f"bad PNG filter {filter_type}")
            row[x] = (row[x] + extra) & 0xFF
        previous = row
        rgb = bytearray()
        for x in range(0, stride, channels):
            pixel = row[x:x + 3] if channels > 1 else bytes((row[x], row[x], row[x]))
            rgb += pixel
        rows.append(bytes(rgb))
    return width, height, rows


def leading_black_scanlines(blob: bytes, threshold: int = 12) -> tuple[int, bool]:
    """Return `(leading_dark_rows, whole_frame_dark)` matching `suite_runner`."""
    _w, height, rows = decode_png(blob)
    count = 0
    for row in rows:
        if all(channel <= threshold for channel in row):
            count += 1
        else:
            break
    return count, height > 0 and count == height


def _interior_black_band(rows: list[bytes], leading: int, threshold: int) -> tuple[int, int]:
    """Return `(max_contiguous_dark_rows, start_y)` for dark bands strictly between lit rows."""
    height = len(rows)
    last_lit = height - 1
    while last_lit >= leading and all(channel <= threshold for channel in rows[last_lit]):
        last_lit -= 1
    max_run = 0
    max_y = -1
    run = 0
    run_y = -1
    for y in range(leading, last_lit + 1):
        if all(channel <= threshold for channel in rows[y]):
            if run == 0:
                run_y = y
            run += 1
            if run > max_run:
                max_run = run
                max_y = run_y
        else:
            run = 0
    return max_run, max_y


def black_bar_detector(
    png_bytes: bytes,
    *,
    threshold: int = 12,
    max_black_scanlines: int = 0,
    max_midframe_black_band: int = 2,
) -> dict[str, Any]:
    """Detect solid-black frames, leading black scanlines, or interior mid-frame black bands."""
    if not png_bytes:
        return _result("black_bar", False, "empty screenshot PNG", {"leading_black_scanlines": 0, "all_black": True})
    try:
        width, height, rows = decode_png(png_bytes)
    except (ValueError, zlib.error, struct.error) as exc:
        return _result("black_bar", False, f"invalid PNG: {exc}", {})

    count = 0
    for row in rows:
        if all(channel <= threshold for channel in row):
            count += 1
        else:
            break
    solid = height > 0 and count == height
    mid_band_rows, mid_band_y = (0, -1) if solid else _interior_black_band(rows, count, threshold)
    details = {
        "width": width,
        "height": height,
        "leading_black_scanlines": count,
        "midframe_black_band_max_rows": mid_band_rows,
        "midframe_black_band_y": mid_band_y,
        "all_black": solid,
        "max_black_scanlines": max_black_scanlines,
        "max_midframe_black_band": max_midframe_black_band,
        "threshold": threshold,
    }
    if solid:
        return _result("black_bar", False, f"entire {width}x{height} frame is dark/blank", details)
    if count > max_black_scanlines:
        return _result(
            "black_bar",
            False,
            f"{count} leading black scanlines exceed limit {max_black_scanlines}",
            details,
        )
    if max_midframe_black_band >= 0 and mid_band_rows > max_midframe_black_band:
        return _result(
            "black_bar",
            False,
            f"mid-frame black band of {mid_band_rows} scanlines at y={mid_band_y} exceeds limit {max_midframe_black_band}",
            details,
        )
    return _result("black_bar", True, "", details)


def _extract_xy(item: Any) -> tuple[int, int]:
    if isinstance(item, dict):
        if "x" in item and "y" in item:
            return int(item["x"]), int(item["y"])
        if "lx" in item and "ly" in item:
            return int(item["lx"]), int(item["ly"])
        raise ValueError(f"position dict missing x/y: {item!r}")
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        return int(item[0]), int(item[1])
    raise ValueError(f"invalid position sample: {item!r}")


def _split_buttons(raw: Any) -> set[str]:
    if not raw:
        return set()
    if isinstance(raw, str):
        tokens = [part.strip() for part in raw.replace("+", ",").split(",") if part.strip()]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        tokens = [str(part).strip() for part in raw if str(part).strip()]
    else:
        return set()
    normalized = set()
    for token in tokens:
        cap = token.capitalize()
        if cap in DIRECTION_BUTTONS:
            normalized.add(cap)
        else:
            normalized.add(token)
    return normalized


def stuck_movement_detector(
    positions: list[Any] | tuple[Any, ...],
    held_buttons: str | list[Any] | tuple[Any, ...],
    min_delta_px: int = 2,
) -> dict[str, Any]:
    """Flag movement stalls where directional input was held without displacement."""
    pts = [_extract_xy(p) for p in positions]
    if len(pts) < 2:
        return _result(
            "stuck_movement",
            True,
            "",
            {"samples": len(pts), "min_delta_px": min_delta_px, "runs_checked": 0},
        )

    runs: list[tuple[int, int, set[str]]] = []
    if isinstance(held_buttons, str):
        dirs = _split_buttons(held_buttons) & DIRECTION_BUTTONS
        if dirs:
            runs.append((0, len(pts) - 1, dirs))
    elif isinstance(held_buttons, (list, tuple)):
        n_btn = len(held_buttons)
        if n_btn == len(pts) - 1:
            idx = 0
            while idx < n_btn:
                dirs = _split_buttons(held_buttons[idx]) & DIRECTION_BUTTONS
                if not dirs:
                    idx += 1
                    continue
                end = idx
                while end + 1 < n_btn and (_split_buttons(held_buttons[end + 1]) & DIRECTION_BUTTONS) == dirs:
                    end += 1
                runs.append((idx, end + 1, dirs))
                idx = end + 1
        elif n_btn == len(pts):
            idx = 0
            while idx < n_btn:
                dirs = _split_buttons(held_buttons[idx]) & DIRECTION_BUTTONS
                if not dirs:
                    idx += 1
                    continue
                end = idx
                while end + 1 < n_btn and (_split_buttons(held_buttons[end + 1]) & DIRECTION_BUTTONS) == dirs:
                    end += 1
                start_pos_idx = idx - 1 if idx > 0 else idx
                if end > start_pos_idx:
                    runs.append((start_pos_idx, end, dirs))
                idx = end + 1
        else:
            raise ValueError(
                f"held_buttons length ({n_btn}) must match positions ({len(pts)}) or transitions ({len(pts) - 1})"
            )
    else:
        raise ValueError(f"unsupported held_buttons type: {type(held_buttons).__name__}")

    if not runs:
        return _result(
            "stuck_movement",
            True,
            "",
            {"samples": len(pts), "min_delta_px": min_delta_px, "runs_checked": 0},
        )

    worst_delta: int | None = None
    failures: list[dict[str, Any]] = []
    for start_idx, end_idx, dirs in runs:
        x0, y0 = pts[start_idx]
        max_excursion = max(
            max(abs(x - x0), abs(y - y0))
            for x, y in pts[start_idx:end_idx + 1]
        )
        if worst_delta is None or max_excursion < worst_delta:
            worst_delta = max_excursion
        if max_excursion < min_delta_px:
            failures.append({
                "start_index": start_idx,
                "end_index": end_idx,
                "directions": sorted(dirs),
                "origin": [x0, y0],
                "end": list(pts[end_idx]),
                "max_excursion_px": max_excursion,
            })

    details = {
        "samples": len(pts),
        "min_delta_px": min_delta_px,
        "runs_checked": len(runs),
        "min_observed_delta_px": worst_delta if worst_delta is not None else 0,
        "stalled_runs": failures,
    }
    if failures:
        first = failures[0]
        return _result(
            "stuck_movement",
            False,
            (
                f"movement stalled while holding {'+'.join(first['directions'])}: "
                f"max excursion {first['max_excursion_px']}px < {min_delta_px}px at {first['origin']}"
            ),
            details,
        )
    return _result("stuck_movement", True, "", details)


def _probe_lookup(probe: dict[Any, Any], *aliases: Any) -> int | None:
    lower_map: dict[str, Any] = {}
    for k, v in probe.items():
        if isinstance(k, int):
            lower_map[f"{k:04x}"] = v
            lower_map[f"0x{k:06x}"] = v
        else:
            s = str(k).strip().lower()
            lower_map[s] = v
            if s.startswith("$"):
                lower_map[s[1:]] = v
    for alias in aliases:
        if isinstance(alias, int):
            candidates = (f"{alias:04x}", f"0x{alias:06x}", f"{alias & 0xFFFF:04x}")
        else:
            s = str(alias).strip().lower()
            candidates = (s, s[2:] if s.startswith("0x") else s)
        for cand in candidates:
            if cand in lower_map and lower_map[cand] is not None:
                val = lower_map[cand]
                return int(val, 0) if isinstance(val, str) else int(val)
    return None


def camera_mosaic_invariants(probe: dict[Any, Any]) -> dict[str, Any]:
    """Verify `$011C == 0`, `($95 & 0xF0) == 0`, `$4B == 0`, and `$0FFC == 0` in playable modules."""
    module = _probe_lookup(probe, "module", "mod", 0x7E0010, "0010")
    submodule = _probe_lookup(probe, "submodule", "sub", 0x7E0011, "0011")

    if module is not None and module not in PLAYABLE_MODULES:
        return _result(
            "camera_mosaic",
            True,
            "",
            {"skipped": f"non-playable module 0x{module:02X}", "module": module},
        )
    if submodule is not None and submodule != 0:
        return _result(
            "camera_mosaic",
            True,
            "",
            {"skipped": f"transition submodule 0x{submodule:02X}", "module": module, "submodule": submodule},
        )

    bg1_shake_h = _probe_lookup(probe, "011C", "0x011C", "0x7E011C", 0x7E011C, "bg1_shake_h", "shake_h")
    mosaic = _probe_lookup(probe, "95", "0095", "0x0095", "0x7E0095", 0x7E0095, "mosaic", "mosaicq")
    visible = _probe_lookup(probe, "4B", "004B", "0x004B", "0x7E004B", 0x7E004B, "visible", "visibility")
    nomenu = _probe_lookup(probe, "0FFC", "FFC", "0x0FFC", "0x7E0FFC", 0x7E0FFC, "nomenu", "no_menu")

    violations: list[str] = []
    checked: dict[str, int] = {}
    if bg1_shake_h is not None:
        checked["011C"] = bg1_shake_h
        if bg1_shake_h != 0:
            violations.append(f"$011C BG1SHAKEH={bg1_shake_h:#04x} != 0")
    if mosaic is not None:
        checked["0095"] = mosaic
        if (mosaic & 0xF0) != 0:
            violations.append(f"$95 MOSAICQ={mosaic:#04x} (upper nibble {(mosaic & 0xF0):#04x} != 0)")
    if visible is not None:
        checked["004B"] = visible
        if visible != 0:
            violations.append(f"$4B VISIBLE={visible:#04x} != 0 (Link hidden/locked)")
    if nomenu is not None:
        checked["0FFC"] = nomenu
        if nomenu != 0:
            violations.append(f"$0FFC NOMENU={nomenu:#04x} != 0 (menu locked in playable module)")

    details = {"module": module, "submodule": submodule, "checked": checked, "violations": violations}
    if violations:
        return _result("camera_mosaic", False, "; ".join(violations), details)
    return _result("camera_mosaic", True, "", details)


def _decode_cgram_words(raw: Any) -> list[int]:
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) % 2 != 0:
            raise ValueError(f"CGRAM byte length must be even, got {len(raw)}")
        return [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    if isinstance(raw, (list, tuple)):
        return [int(v, 0) if isinstance(v, str) else int(v) for v in raw]
    raise ValueError(f"unsupported CGRAM type: {type(raw).__name__}")


def _decode_oam_entries(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) not in (512, 544):
            raise ValueError(f"OAM buffer must be 512 or 544 bytes, got {len(raw)}")
        entries = []
        has_ext = len(raw) == 544
        for i in range(128):
            x, y, tile, props = raw[i * 4:i * 4 + 4]
            ext = (raw[512 + i // 4] >> ((i % 4) * 2)) & 0x03 if has_ext else 0
            entries.append({
                "index": i,
                "x": x,
                "y": y,
                "tile": tile,
                "props": props,
                "palette": (props >> 1) & 0x07,
                "large": bool(ext & 0x02),
                "x_msb": bool(ext & 0x01),
            })
        return entries
    if isinstance(raw, (list, tuple)):
        out = []
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ValueError(f"OAM entry {idx} must be a dict, got {type(item).__name__}")
            out.append(dict(item, index=item.get("index", idx)))
        return out
    raise ValueError(f"unsupported OAM type: {type(raw).__name__}")


def _oam_entry_visible(entry: dict[str, Any]) -> bool:
    if "visible" in entry:
        return bool(entry["visible"])
    y = entry.get("y")
    if y is None:
        return True
    y_int = int(y) & 0xFF
    if y_int < 0xE0:
        return True
    return bool(entry.get("large")) and y_int >= 0xF1


def sprite_palette_oob_detector(cgram_or_oam_info: Any) -> dict[str, Any]:
    """Detect out-of-range OAM palette selectors, CGRAM indices/words, or blank OBJ palettes."""
    violations: list[str] = []
    allowed_palettes = set(range(8))
    require_nonzero_cgram = True

    cgram_words: list[int] | None = None
    oam_entries: list[dict[str, Any]] = []
    extra_palettes: list[int] = []
    extra_indices: list[int] = []

    try:
        if isinstance(cgram_or_oam_info, (bytes, bytearray)):
            if len(cgram_or_oam_info) == 544:
                oam_entries = _decode_oam_entries(cgram_or_oam_info)
            elif len(cgram_or_oam_info) == 512:
                cgram_words = _decode_cgram_words(cgram_or_oam_info)
            else:
                return _result(
                    "sprite_palette_oob",
                    False,
                    f"unexpected raw OAM/CGRAM byte length {len(cgram_or_oam_info)}",
                    {"byte_length": len(cgram_or_oam_info)},
                )
        elif isinstance(cgram_or_oam_info, (list, tuple)):
            oam_entries = _decode_oam_entries(cgram_or_oam_info)
        elif isinstance(cgram_or_oam_info, dict):
            if "allowed_palettes" in cgram_or_oam_info and cgram_or_oam_info["allowed_palettes"] is not None:
                allowed_palettes = {int(p) for p in cgram_or_oam_info["allowed_palettes"]}
                for p in sorted(allowed_palettes):
                    if not 0 <= p <= 7:
                        violations.append(f"allowed_palettes contains invalid OBJ palette {p}")
            if "require_nonzero_cgram" in cgram_or_oam_info:
                require_nonzero_cgram = bool(cgram_or_oam_info["require_nonzero_cgram"])
            if "cgram" in cgram_or_oam_info and cgram_or_oam_info["cgram"] is not None:
                cgram_words = _decode_cgram_words(cgram_or_oam_info["cgram"])
            raw_oam = (
                cgram_or_oam_info.get("oam")
                if cgram_or_oam_info.get("oam") is not None
                else cgram_or_oam_info.get("entries")
                if cgram_or_oam_info.get("entries") is not None
                else cgram_or_oam_info.get("sprites")
            )
            if raw_oam is not None:
                oam_entries = _decode_oam_entries(raw_oam)
            if "palettes" in cgram_or_oam_info and cgram_or_oam_info["palettes"] is not None:
                extra_palettes.extend(int(p) for p in cgram_or_oam_info["palettes"])
            if "spr_oamprop" in cgram_or_oam_info and cgram_or_oam_info["spr_oamprop"] is not None:
                for b in cgram_or_oam_info["spr_oamprop"]:
                    val = int(b)
                    if not 0 <= val <= 0xFF:
                        violations.append(f"spr_oamprop byte {val} out of 0..255")
                    else:
                        extra_palettes.append((val >> 1) & 0x07)
            if "cgram_indices" in cgram_or_oam_info and cgram_or_oam_info["cgram_indices"] is not None:
                extra_indices.extend(int(i) for i in cgram_or_oam_info["cgram_indices"])
        else:
            raise ValueError(f"unsupported input type: {type(cgram_or_oam_info).__name__}")
    except ValueError as exc:
        return _result("sprite_palette_oob", False, str(exc), {})

    if cgram_words is not None:
        if len(cgram_words) not in (128, 256):
            violations.append(f"CGRAM must have 128 (OBJ) or 256 words, got {len(cgram_words)}")
        else:
            for idx, word in enumerate(cgram_words):
                if not 0 <= word <= 0x7FFF:
                    violations.append(f"CGRAM[{idx}]={word:#06x} outside 15-bit RGB555 range 0..0x7FFF")
                    break

    for p in extra_palettes:
        if not 0 <= p <= 7:
            violations.append(f"sprite palette {p} out of 0..7 bounds")
        elif p not in allowed_palettes:
            violations.append(f"sprite palette {p} outside allowed {sorted(allowed_palettes)}")

    for cidx in extra_indices:
        if not 128 <= cidx <= 255:
            violations.append(f"OBJ CGRAM index {cidx} outside 128..255")

    checked_sprites = 0
    for entry in oam_entries:
        if not _oam_entry_visible(entry):
            continue
        checked_sprites += 1
        idx = entry.get("index", "?")
        if "cgram_index" in entry and entry["cgram_index"] is not None:
            cidx = int(entry["cgram_index"])
            if not 128 <= cidx <= 255:
                violations.append(f"OAM[{idx}] cgram_index={cidx} outside OBJ range 128..255")
        pal = entry.get("palette", entry.get("pal"))
        props = entry.get("props", entry.get("attr"))
        if props is not None:
            props_i = int(props)
            if not 0 <= props_i <= 0xFF:
                violations.append(f"OAM[{idx}] props={props_i} outside 0..255")
                continue
            if pal is None:
                pal = (props_i >> 1) & 0x07
        if pal is not None:
            pal_i = int(pal)
            if not 0 <= pal_i <= 7:
                violations.append(f"OAM[{idx}] palette={pal_i} outside 0..7")
                continue
            if pal_i not in allowed_palettes:
                violations.append(f"OAM[{idx}] palette={pal_i} outside allowed {sorted(allowed_palettes)}")
                continue
            if cgram_words is not None and require_nonzero_cgram and len(cgram_words) in (128, 256):
                obj_base = 128 if len(cgram_words) == 256 else 0
                slot_words = cgram_words[obj_base + pal_i * 16: obj_base + (pal_i + 1) * 16]
                if len(slot_words) == 16 and not any(w != 0 for w in slot_words[1:]):
                    violations.append(
                        f"OAM[{idx}] uses OBJ palette {pal_i} whose CGRAM colors 1..15 are all zero"
                    )

    details = {
        "checked_visible_sprites": checked_sprites,
        "cgram_words": len(cgram_words) if cgram_words is not None else 0,
        "violations": violations,
    }
    if violations:
        return _result("sprite_palette_oob", False, "; ".join(violations), details)
    return _result("sprite_palette_oob", True, "", details)


def minish_form_retention_detector(
    before_mask: int | str,
    after_mask: int | str,
    expected_preserved: bool = True,
) -> dict[str, Any]:
    """Check whether Minish form (`$02B2 == 0x05`) was preserved or exited as expected."""
    before = int(before_mask, 0) if isinstance(before_mask, str) else int(before_mask)
    after = int(after_mask, 0) if isinstance(after_mask, str) else int(after_mask)
    details = {
        "before_mask": before,
        "after_mask": after,
        "expected_preserved": bool(expected_preserved),
        "minish_mask": MINISH_MASK,
    }

    if before == MINISH_MASK:
        if expected_preserved and after != MINISH_MASK:
            return _result(
                "minish_form_retention",
                False,
                f"Minish form lost across transition (before=0x{before:02X}, after=0x{after:02X})",
                details,
            )
        if not expected_preserved and after == MINISH_MASK:
            return _result(
                "minish_form_retention",
                False,
                f"Minish form unexpectedly retained (before=0x{before:02X}, after=0x{after:02X})",
                details,
            )
        return _result("minish_form_retention", True, "", details)

    if expected_preserved and after == MINISH_MASK:
        return _result(
            "minish_form_retention",
            False,
            f"unexpected transition into Minish form (before=0x{before:02X}, after=0x{after:02X})",
            details,
        )
    return _result("minish_form_retention", True, "", details)


def _load_oam_analyzer():
    import sys
    qa_dir = str(Path(__file__).resolve().parents[2] / "QA")
    if qa_dir not in sys.path:
        sys.path.insert(0, qa_dir)
    from video_pixel_inspector import analyze_oam_frame
    return analyze_oam_frame


def oam_hole_detector(
    raw_oam: Any,
    *,
    link_screen_xy: tuple[int, int] | None = None,
    oam_ext: bytes | bytearray | None = None,
) -> dict[str, Any]:
    """Promoted HOLEPROBE: flag lower-index, lower-priority OAM entries overlapping Link."""
    analyze = _load_oam_analyzer()
    info = analyze(raw_oam, oam_ext=oam_ext, link_screen_xy=link_screen_xy)
    risks = info["hole_risks"]
    details = {
        "visible_count": info["visible_count"],
        "link_count": info["link_count"],
        "hole_risks": risks,
    }
    if risks:
        r0 = risks[0]
        return _result(
            "oam_hole",
            False,
            (
                f"OAM hole over Link: OAM[{r0['offender_index']}] tile {r0['offender_tile']} "
                f"(prio={r0['offender_priority']}) < Link OAM[{r0['link_index']}] (prio={r0['link_priority']})"
            ),
            details,
        )
    return _result("oam_hole", True, "", details)


def oam_overflow_detector(
    raw_oam: Any,
    *,
    oam_ext: bytes | bytearray | None = None,
    bgset1: int | None = None,
    prev_bgset1: int | None = None,
    maingfx: int | None = None,
    prev_maingfx: int | None = None,
    oam_region_b_cursor: int | None = None,
    oam_region_c_cursor: int | None = None,
    same_room: bool = True,
) -> dict[str, Any]:
    """Flag OAM >128 overflow, $0AA0/$0AA1 clobber, Region B/C spillover, or scanline Range/Time Over."""
    analyze = _load_oam_analyzer()
    info = analyze(
        raw_oam,
        oam_ext=oam_ext,
        bgset1=bgset1,
        prev_bgset1=prev_bgset1,
        maingfx=maingfx,
        prev_maingfx=prev_maingfx,
        oam_region_b_cursor=oam_region_b_cursor,
        oam_region_c_cursor=oam_region_c_cursor,
        same_room=same_room,
    )
    violations: list[str] = []
    if info["count_overflow"]:
        violations.append(f"OAM count overflow ({info['visible_count']}/128)")
    if info["overflow_0aa1"]:
        violations.append(info["overflow_0aa1_reason"])
    violations.extend(info.get("region_overflow_reasons") or ())
    if info["range_over_scanlines"]:
        worst = max(info["range_over_scanlines"], key=lambda r: r["sprites"])
        violations.append(f"Range Over: {worst['sprites']} sprites (>32) on scanline y={worst['scanline']}")
    if info["time_over_scanlines"]:
        worst = max(info["time_over_scanlines"], key=lambda r: r["slivers"])
        violations.append(f"Time Over: {worst['slivers']} tile slivers (>34) on scanline y={worst['scanline']}")
    details = {
        "visible_count": info["visible_count"],
        "scanline_max_sprites": info["scanline_max_sprites"],
        "scanline_max_slivers": info["scanline_max_slivers"],
        "violations": violations,
    }
    if violations:
        return _result("oam_overflow", False, "; ".join(violations), details)
    return _result("oam_overflow", True, "", details)


def _format_load_dict(initial_state: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    extra_steps: list[dict[str, Any]] = []
    if initial_state is None:
        return {"srm": "save.srm"}, extra_steps
    if isinstance(initial_state, (str, Path)):
        text = str(initial_state)
        return ({"state": text} if text.endswith(".mss") else {"srm": text}), extra_steps
    if not isinstance(initial_state, dict):
        raise ValueError(f"unsupported initial_state type: {type(initial_state).__name__}")

    src = initial_state.get("load") if isinstance(initial_state.get("load"), dict) else initial_state
    load: dict[str, Any] = {}
    state_ref = src.get("state") or src.get("mss") or src.get("mss_path")
    if state_ref:
        load["state"] = str(state_ref)
    else:
        load["srm"] = str(src.get("srm") or "save.srm")
    if src.get("fixtures"):
        load["fixtures"] = [str(f) for f in src["fixtures"]]
    if "entrance" in src and src["entrance"] is not None:
        entrance = int(src["entrance"], 0) if isinstance(src["entrance"], str) else int(src["entrance"])
        if 0 <= entrance <= 0x84:
            load["entrance"] = f"0x{entrance:02X}"

    writes = initial_state.get("writes") or initial_state.get("pokes")
    if isinstance(writes, list) and writes:
        extra_steps.append({"poke": {"writes": writes}})
    return load, extra_steps


def _step_to_dict(step: Any) -> dict[str, Any] | None:
    if isinstance(step, Step):
        k, a = step.kind, step.args
        if k == "load":
            return None
        if k == "walk_to":
            out = {"x": a["x"], "y": a["y"]}
            if a.get("allow_doors"):
                out["allow_doors"] = True
            if a.get("allow_hazard_edge"):
                out["allow_hazard_edge"] = True
            if a.get("blocked"):
                out["blocked"] = [list(pair) for pair in a["blocked"]]
            return {"walk_to": out}
        if k == "face":
            return {"face": a["dir"]}
        if k == "equip":
            if "button" in a or "method" in a:
                out_e: dict[str, Any] = {"item": f"0x{int(a['item']):02X}"}
                if "button" in a:
                    out_e["button"] = a["button"]
                if "method" in a:
                    out_e["method"] = a["method"]
                return {"equip": out_e}
            return {"equip": f"0x{int(a['item']):02X}"}
        if k == "poke":
            return {
                "poke": {
                    "writes": [
                        {"addr": f"0x{addr:06X}", "type": kind, "value": value}
                        for addr, kind, value in a["writes"]
                    ]
                }
            }
        if k == "press":
            btn = a["button"].split(",") if "," in a["button"] else a["button"]
            return {"press": {"button": btn, "frames": a["frames"]}}
        if k == "wait_until":
            return {"wait_until": {"expr": a["expr"].text, "max_frames": a["max_frames"], "label": a["label"]}}
        if k == "check":
            return {"check": {"expr": a["expr"].text, "label": a["label"]}}
        if k == "hold":
            out_h: dict[str, Any] = {"frames": a["frames"]}
            if a.get("button"):
                out_h["button"] = a["button"].split(",") if "," in a["button"] else a["button"]
            return {"hold": out_h}
        if k == "record":
            return {"record": a["action"]}
        if k == "snap":
            return {"snap": a["name"]}
        if k in ("rocs_cape_jump", "rocs_cape_glide", "gust_jar_suck", "gust_jar_fire", "face_target"):
            out_act = {key: val for key, val in a.items() if val is not None}
            if "puff_watch_addr" in out_act:
                out_act["puff_watch_addr"] = f"0x{int(out_act['puff_watch_addr']):06X}"
            return {k: out_act}
        raise ValueError(f"unknown step kind: {k!r}")
    if isinstance(step, dict):
        if "load" in step and len(step) == 1:
            return None
        if len(step) == 1:
            return step
        if "button" in step or "frames" in step:
            out_h = {"frames": int(step.get("frames", 1))}
            if step.get("button"):
                out_h["button"] = step["button"]
            return {"hold": out_h}
    raise ValueError(f"cannot serialize scene step: {step!r}")


def emit_scene_repro(
    name: str,
    initial_state: Any,
    steps: list[Any] | tuple[Any, ...] | None,
    failure_reason: str,
    out_path: Path | str,
) -> Path:
    """Write a valid `scene.py` JSON repro file when an anomaly fires."""
    target = Path(out_path)
    scene_name = str(name).strip() or "anomaly-repro"
    load_dict, extra_steps = _format_load_dict(initial_state)

    body_steps: list[dict[str, Any]] = [{"load": load_dict}, *extra_steps]
    for raw in steps or ():
        converted = _step_to_dict(raw)
        if converted is not None:
            body_steps.append(converted)
    if len(body_steps) == 1:
        body_steps.append({"hold": {"frames": 1}})

    payload: dict[str, Any] = {
        "version": 1,
        "scene": scene_name,
        "description": f"Repro ({scene_name}): {failure_reason}",
        "steps": body_steps,
    }
    # Validate strictly against scenefile parser so `scene.py check` always accepts it.
    parse_scene(payload, target)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target
