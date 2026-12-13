#!/usr/bin/env python3
"""Preview images for the Mesen2-OOS ROM library.

1. ROM previews: boots each DevBuild ROM in LakeSnes with the build's showcase save
   (file 1) and saves one gameplay frame to <previews-dir>/<key>.png, where key is the
   first 16 hex digits of SHA-1 over the ROM path (UTF-8), the same key Mesen uses.
   Builds without a showcase save borrow the newest one; a build that does not reach
   gameplay with it gets no preview.
2. Stop-save previews (--stop-saves): boots each stop save on --stop-rom, enters the
   stop's dungeon and saves stop_<id>_entry.png next to the saves.

Mesen also saves a frame per ROM path while you play, which replaces these.
Reads ROMs and saves; writes only the previews folder and stop-save folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_PREVIEWS = Path.home() / "Library/Application Support/Mesen2/LibraryPreviews"


def preview_key(rom_path: Path) -> str:
    return hashlib.sha1(str(rom_path).encode("utf-8")).hexdigest()[:16]


def build_rom(folder: Path) -> Path | None:
    for candidate in (folder / "oos168x.sfc", folder / "Roms" / "oos168x.sfc"):
        if candidate.is_file():
            return candidate
    return None


def rom_previews(devbuilds: Path, out: Path, force: bool) -> list[dict]:
    import lakesnes_gauntlet as g

    out.mkdir(parents=True, exist_ok=True)
    rows = []
    folders = sorted((p for p in devbuilds.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    fallback = None  # newest showcase save seen so far; builds without one borrow it
    for folder in folders:
        rom = build_rom(folder)
        saves = sorted(folder.glob("*showcase*.srm"), key=lambda p: len(p.name))
        if saves and fallback is None:
            fallback = saves[0]
        saves = saves or ([fallback] if fallback else [])
        if rom is None or not saves:
            continue
        dest = out / f"{preview_key(rom)}.png"
        row = {"build": folder.name, "rom": str(rom), "preview": str(dest), "save": str(saves[0])}
        if dest.exists() and not force:
            row["status"] = "kept"
            rows.append(row)
            continue
        rt = g.LakeSnesRuntime(rom.read_bytes())
        try:
            sram_bytes = saves[0].read_bytes()
            if not rt.load_sram(sram_bytes):
                raise RuntimeError(
                    f"emulator rejected showcase save {saves[0].name} "
                    f"(load_sram returned False, size={len(sram_bytes)})"
                )
            probe = rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
            rt.step(90, [])
            if rt.u8(g.WRAM_MODULE) not in (0x07, 0x09, 0x0B):
                row["status"] = f"not in gameplay (module 0x{rt.u8(g.WRAM_MODULE):02X})"
            else:
                rt.save_screenshot(dest)
                row["status"] = "made"
            row["boot_module"] = probe.get("module")
        except Exception as exc:  # older builds may not boot the same way
            row["status"] = f"error: {type(exc).__name__}: {exc}"[:200]
        finally:
            rt.close()
        rows.append(row)
        print(f"{folder.name}: {row['status']}", flush=True)
    return rows


def stop_previews(stop_dir: Path, rom_path: Path) -> list[dict]:
    import lakesnes_gauntlet as g
    import stop_saves as ss

    manifest = json.loads((stop_dir / "manifest.json").read_text())
    rt = g.LakeSnesRuntime(rom_path.read_bytes())
    rows = []
    try:
        for s in manifest["stops"]:
            sid = s["stop"]
            dest = stop_dir / f"stop_{sid.lower()}_entry.png"
            row = {"stop": sid, "preview": str(dest)}
            try:
                sram_bytes = (stop_dir / s["file"]).read_bytes()
                if not rt.load_sram(sram_bytes):
                    raise RuntimeError(
                        f"emulator rejected stop save {s['file']} "
                        f"(load_sram returned False, size={len(sram_bytes)})"
                    )
                rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
                rt.enter_entrance(ss.ENTRANCES[sid], ss.EXPECTED_ROOM[sid])
                rt.step(30, [])
                rt.save_screenshot(dest)
                row["status"] = "made"
            except Exception as exc:
                row["status"] = f"error: {type(exc).__name__}: {exc}"[:200]
            rows.append(row)
            print(f"{sid}: {row['status']}", flush=True)
    finally:
        rt.close()
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--devbuilds", type=Path, default=Path.home() / "Zelda/DevBuilds")
    ap.add_argument("--previews-dir", type=Path, default=DEFAULT_PREVIEWS)
    ap.add_argument("--force", action="store_true", help="Remake previews that already exist")
    ap.add_argument("--stop-saves", type=Path, help="Stop-save folder (with manifest.json)")
    ap.add_argument("--stop-rom", type=Path, help="ROM the stop saves were made for")
    ap.add_argument("--skip-roms", action="store_true")
    args = ap.parse_args(argv)

    report = {}
    if not args.skip_roms:
        report["roms"] = rom_previews(args.devbuilds, args.previews_dir, args.force)
    if args.stop_saves:
        if not args.stop_rom:
            ap.error("--stop-saves needs --stop-rom")
        report["stops"] = stop_previews(args.stop_saves, args.stop_rom)
    made = sum(r["status"] == "made" for rows in report.values() for r in rows)
    failed = [r for rows in report.values() for r in rows if r["status"].startswith(("error", "not"))]
    print(f"made={made} failed={len(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
