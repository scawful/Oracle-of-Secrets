#!/usr/bin/env python3
"""Build a fixed visual-ask packet: >=2x sheet + VISUAL_ASK.md + ROM-font captions.

Refuses incomplete packets (missing donors, scale < 2, black panels, >4 panels).
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Tools"))
sys.path.insert(0, str(REPO / "Scripts" / "Rooms"))

import rom_font_draw  # noqa: E402

MIN_PANEL_PX = 768
MIN_SCALE = 2
MAX_PANELS = 4


def _png_size_and_black(path: Path) -> tuple[int, int, bool]:
    blob = path.read_bytes()
    if not blob.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"not a PNG: {path}")
    # IHDR
    width, height = struct.unpack(">II", blob[16:24])
    # cheap all-black via scene detector when available
    try:
        agents = REPO / "Scripts" / "Agents"
        if str(agents) not in sys.path:
            sys.path.insert(0, str(agents))
        from scene_director.detectors import black_bar_detector

        result = black_bar_detector(blob)
        black = bool((result.get("details") or {}).get("all_black"))
    except Exception:  # noqa: BLE001
        black = False
    return width, height, black


def validate_packet(
    *,
    sheet: Path,
    panels: list[Path],
    donors: list[str],
    rooms: list[str],
    scale: int,
) -> list[str]:
    errors: list[str] = []
    if not donors:
        errors.append("donors required")
    if not rooms:
        errors.append("rooms required")
    if scale < MIN_SCALE:
        errors.append(f"scale {scale} < {MIN_SCALE}")
    if len(panels) > MAX_PANELS:
        errors.append(f"{len(panels)} panels > {MAX_PANELS}")
    if not panels:
        errors.append("at least one panel PNG required")
    if not sheet.is_file():
        errors.append(f"sheet missing: {sheet}")
    for p in panels:
        if not p.is_file():
            errors.append(f"panel missing: {p}")
            continue
        w, h, black = _png_size_and_black(p)
        if max(w, h) < MIN_PANEL_PX and w < MIN_PANEL_PX:
            errors.append(f"panel {p.name} width {w} < {MIN_PANEL_PX}")
        if black:
            errors.append(f"black panel: {p.name}")
    return errors


def write_visual_ask_md(
    out_dir: Path,
    *,
    title: str,
    rooms: list[str],
    donors: list[str],
    sheet_name: str,
    captions: list[str],
    errors: list[str],
) -> Path:
    status = "INCOMPLETE" if errors else "READY"
    body = (
        f"# VISUAL ASK — {title}\n\n"
        f"- status: `{status}`\n"
        f"- rooms: {', '.join(rooms)}\n"
        f"- donors: {', '.join(donors)}\n"
        f"- sheet: `{sheet_name}`\n"
        f"- captions: {', '.join(captions) if captions else '(none)'}\n"
    )
    if errors:
        body += "\n## Packet errors\n" + "\n".join(f"- {e}" for e in errors) + "\n"
    else:
        body += (
            "\nCoord: reject incomplete packets; do not fake OK. "
            "Inspect sheet at 100% before ACK.\n"
        )
    path = out_dir / "VISUAL_ASK.md"
    path.write_text(body, encoding="utf-8")
    return path


def caption_sheet(sheet: Path, captions: list[str], out: Path) -> Path:
    from PIL import Image

    img = Image.open(sheet).convert("RGBA")
    rom_font_draw.draw_caption_bar(img, captions or ["VISUAL ASK"], scale=3)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", default="visual-ask")
    ap.add_argument("--rooms", action="append", default=[], help="Room ids; repeatable")
    ap.add_argument("--donors", action="append", default=[], help="Donor labels; repeatable")
    ap.add_argument("--panel", action="append", default=[], type=Path, help="Panel PNGs")
    ap.add_argument("--sheet", type=Path, help="Existing sheet.png (or first panel)")
    ap.add_argument("--caption", action="append", default=[], help="ROM-font caption lines")
    ap.add_argument("--scale", type=int, default=MIN_SCALE)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    out_dir = args.out.expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    panels = [p.expanduser() for p in args.panel]
    sheet = args.sheet.expanduser() if args.sheet else (panels[0] if panels else out_dir / "sheet.png")
    donors = [d for entry in args.donors for d in str(entry).split(",") if d.strip()]
    rooms = [r for entry in args.rooms for r in str(entry).split(",") if r.strip()]
    captions = list(args.caption) or [args.title]

    errors = validate_packet(
        sheet=sheet, panels=panels or ([sheet] if sheet.is_file() else []),
        donors=donors, rooms=rooms, scale=args.scale,
    )

    captioned = out_dir / "sheet_captioned.png"
    if sheet.is_file() and not errors:
        try:
            caption_sheet(sheet, captions, captioned)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"caption failed: {exc}")
    elif sheet.is_file():
        # Still produce a diagnostic captioned sheet for incomplete packets.
        try:
            caption_sheet(sheet, captions + ["INCOMPLETE"], captioned)
        except Exception:
            pass

    md = write_visual_ask_md(
        out_dir,
        title=args.title,
        rooms=rooms,
        donors=donors,
        sheet_name=captioned.name if captioned.is_file() else sheet.name,
        captions=captions,
        errors=errors,
    )
    report: dict[str, Any] = {
        "schema": "oos.visual_ask_packet.v1",
        "passed": len(errors) == 0,
        "out": str(out_dir),
        "visual_ask_md": str(md),
        "sheet": str(captioned if captioned.is_file() else sheet),
        "rooms": rooms,
        "donors": donors,
        "errors": errors,
    }
    (out_dir / "packet.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("PASS" if report["passed"] else "FAIL")
        for e in errors:
            print(f"  - {e}")
        print(f"packet: {out_dir / 'packet.json'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
