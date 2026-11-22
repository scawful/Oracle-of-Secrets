#!/usr/bin/env python3
"""Stage Zora Temple D4 ($37 Open Dive + $26 High-Water Landing) in an isolated workspace."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Rooms"))
import sky_d8_room_writer as room_writer  # noqa: E402

EXPECTED_26_HIGH_BEFORE_SHA256 = (
    "9cb09e66d137fef4bfb62b9ba821a6488932d2868a69c81fe9682708496630e3"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_asar() -> str:
    candidates = [
        os.environ.get("ASAR_BIN"),
        shutil.which("asar"),
        "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar",
        shutil.which("z3asm"),
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(cand)
    raise ValueError("asar binary not found")


def ensure_safe_stage_dir(stage_dir: Path | None) -> Path | None:
    if stage_dir is None:
        return None
    resolved = stage_dir.resolve()
    for part in resolved.parts:
        low = part.casefold()
        if low in ("roms", "devbuilds") or low.endswith(".yazeproj"):
            raise ValueError(
                f"refusing protected stage directory outside private workspace: {resolved}"
            )
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def tile(asset: int, x: int, y: int, size: int = 0) -> bytes:
    return bytes((x * 4 + size // 4, y * 4 + size % 4, asset))


def stair(asset: int, x: int, y: int) -> bytes:
    return bytes((0xFC + (x >> 4), (x & 15) * 16 + (y >> 2), (y & 3) * 64 + asset - 0x100))


def replace_exact_stream_item(rows: list[bytes], before: bytes, after: list[bytes]) -> None:
    count = rows.count(before)
    if count != 1:
        raise ValueError(f"expected single match for object {before.hex()}, found {count}")
    idx = rows.index(before)
    rows[idx : idx + 1] = after


def build_26_high_stone_passage(raw_26_high: bytes) -> bytes:
    """Transform Data/Rooms/d4_water/26-high.bin (443 -> 449 B) for Warden stair landing."""
    if sha256_bytes(raw_26_high) != EXPECTED_26_HIGH_BEFORE_SHA256:
        raise ValueError("Data/Rooms/d4_water/26-high.bin does not match expected baseline SHA-256")
    source = room_writer.parse_object_stream(raw_26_high, 0, len(raw_26_high))
    layers = [list(layer) for layer in source.lists]

    # Continue reservoir stone bed beneath opened dam gap + open southern retaining wall.
    bed_anchor = tile(0xC5, 41, 47, 5)
    replace_exact_stream_item(layers[0], bed_anchor, [bed_anchor, tile(0xC5, 43, 43)])
    replace_exact_stream_item(
        layers[0],
        tile(3, 41, 47, 6),
        [tile(3, 41, 47, 0), tile(3, 47, 47, 3)],
    )
    # Move finishing water ladder (40,41) -> (43,41) aligned to Warden spiral (43,36).
    replace_exact_stream_item(
        layers[1],
        tile(0xC9, 40, 41),
        [tile(0xD9, 43, 41, 1), tile(0xC9, 43, 41, 1)],
    )
    # Remove redundant lower stair at (43,47) and move finishing stair (40,41) -> (43,41).
    replace_exact_stream_item(layers[2], stair(0x133, 43, 47), [])
    replace_exact_stream_item(layers[2], stair(0x133, 40, 41), [stair(0x133, 43, 41)])

    encoded, _ = room_writer.encode_object_stream(source.header, layers, source.doors)
    reparsed = room_writer.parse_object_stream(encoded, 0, len(encoded))
    if reparsed.lists != layers or reparsed.header != source.header or reparsed.doors != source.doors:
        raise ValueError("re-parsed 26-high.bin mismatched expected structure")
    if len(encoded) != 449:
        raise ValueError(f"expected 449-byte 26-high.bin, got {len(encoded)}")
    return encoded


def replace_once(text: str, old: str, new: str, *, label: str) -> str:
    cnt = text.count(old)
    if cnt != 1:
        raise ValueError(f"{label}: expected 1 anchor match, found {cnt}")
    return text.replace(old, new, 1)


def apply_remove_37_inlet_transforms(shadow: Path, source_root: Path) -> list[str]:
    """Apply the $37 closed-inlet retirement cleanly inside isolated shadow copy."""
    diffs: list[str] = []

    def record_edit(rel_path: str, transform) -> None:
        orig_text = (source_root / rel_path).read_text(encoding="utf-8")
        new_text = transform(orig_text)
        target = shadow / rel_path
        if target.is_symlink():
            target.unlink()
        target.write_text(new_text, encoding="utf-8")
        diffs.extend(
            difflib.unified_diff(
                orig_text.splitlines(True),
                new_text.splitlines(True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
            )
        )

    def edit_alloc(txt: str) -> str:
        txt = replace_once(
            txt,
            '"owner": "Private D4 reservoir service and one-time inlet controller",',
            '"owner": "D4 reservoir service and paired valve controller",',
            label="alloc_owner",
        )
        txt = replace_once(
            txt,
            '"reset": "Both native room-stream reads select25/26Low/High by04 and37closed/original by10.08 remains maintenanceReleased.",',
            '"reset": "Both native room-stream reads select rooms 25/26 Low/High by bit 04. Room 37 always loads its native flooded layout and collision.",',
            label="alloc_reset",
        )
        txt = replace_once(
            txt,
            '"save": "WaterGateStates04 reservoirHigh,08 maintenanceReleased,10 inletReleased; preserve01/02. No automatic220/221-save migration to10.",',
            '"save": "WaterGateStates04 reservoirHigh,08 maintenanceReleased. Preserve 01/02 and the retired 10 bit on existing saves.",',
            label="alloc_save",
        )
        return txt

    def edit_sram(txt: str) -> str:
        return replace_once(
            txt,
            "; 01/02: legacy gates27/25. Private D4:04 reservoirHigh,08 serviceReleased\n"
            "; (same meaning as prototype220/221),10 inletReleased; no automatic migration.",
            "; 01/02: legacy gates27/25. D4:04 reservoirHigh,08 serviceReleased.\n"
            "; 10 was the retired room37 inlet. Preserve the stored bit on older saves.",
            label="sram_comment",
        )

    def edit_d4_water_asm(txt: str) -> str:
        txt = replace_once(
            txt,
            "; Private reservoir/service bay and one-time inlet. Default off.\n"
            "; Preserve legacy bits01/02.08 retains the earlier maintenance-latch meaning;\n"
            "; 220/221 prototype04/08 saves do not grant inlet10 until a new High release.\n"
            "!D4Water_High = $04\n"
            "!D4Water_Latch = $08\n"
            "!D4Water_Inlet = $10",
            "; Paired reservoir controls own rooms $25 and $26. Room $37 always uses its flooded layout.\n"
            "!D4Water_High = $04\n"
            "!D4Water_Latch = $08",
            label="d4_header",
        )
        txt = replace_once(
            txt,
            "  CMP.w #$0026 : BEQ .reservoir\n  CMP.w #$0037 : BEQ .spillway\n  .original",
            "  CMP.w #$0026 : BEQ .reservoir",
            label="d4_sel_branch",
        )
        txt = replace_once(
            txt,
            "  LDA.w #D4Water26Low : STA.b $B7\n"
            "  RTL\n"
            "  .spillway\n"
            "  SEP #$20\n"
            "  LDA.l WaterGateStates : AND.b #!D4Water_Inlet : BNE .spill_open\n"
            "  REP #$20\n"
            "  LDA.w #D4Water37Closed>>8 : STA.b $B8\n"
            "  LDA.w #D4Water37Closed : STA.b $B7\n"
            "  RTL\n"
            "  .spill_open\n"
            "  REP #$20\n"
            "  JMP .original ; restore the original flooded room, not another water state",
            "  LDA.w #D4Water26Low : STA.b $B7\n  RTL",
            label="d4_spillway",
        )
        txt = replace_once(
            txt,
            "  CMP.w #$0026 : BEQ .collision_only\n  CMP.w #$0037 : BEQ .collision_only",
            "  CMP.w #$0026 : BEQ .collision_only",
            label="d4_tick_37",
        )
        txt = replace_once(
            txt,
            "  .check26\n"
            "  CMP.w #$0026 : BNE .room37\n"
            "  SEP #$20\n"
            "  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .low26\n"
            "  JMP .done ; High26 keeps freshly loaded native collision\n"
            "  .low26\n"
            "  REP #$20\n"
            "  LDA.w #D4Water26LowCollision : BRA .pointer\n"
            "  .room37\n"
            "  SEP #$20\n"
            "  LDA.l WaterGateStates : AND.b #!D4Water_Inlet : BEQ .closed37\n"
            "  JMP .done ; open37 uses the original stream and native collision unchanged\n"
            "  .closed37\n"
            "  REP #$20\n"
            "  LDA.w #D4Water37ClosedCollision",
            "  .check26\n"
            "  CMP.w #$0026 : BNE .done\n"
            "  SEP #$20\n"
            "  LDA.l WaterGateStates : AND.b #!D4Water_High : BEQ .low26\n"
            "  JMP .done ; High26 keeps freshly loaded native collision\n"
            "  .low26\n"
            "  REP #$20\n"
            "  LDA.w #D4Water26LowCollision",
            label="d4_apply_collision",
        )
        txt = replace_once(
            txt,
            'D4Water25HighCollision: incbin "Dungeons/generated/d4_water/25-high-collision.bin"\n'
            'D4Water37ClosedCollision: incbin "Data/Rooms/d4_water/37-closed-collision.bin"',
            'D4Water25HighCollision: incbin "Dungeons/generated/d4_water/25-high-collision.bin"',
            label="d4_incbin_coll",
        )
        txt = replace_once(
            txt,
            'D4Water25High: incbin "Dungeons/generated/d4_water/25-high.bin"\n'
            'D4Water37Closed: incbin "Data/Rooms/d4_water/37-closed.bin"',
            'D4Water25High: incbin "Dungeons/generated/d4_water/25-high.bin"',
            label="d4_incbin_obj",
        )
        txt = replace_once(
            txt,
            "  LDA.l WaterGateStates : EOR.b #!D4Water_High\n"
            "  BIT.b #!D4Water_High : BEQ .store_water\n"
            "  ORA.b #!D4Water_Inlet ; monotonic: lowering never clears the released inlet\n"
            "  .store_water\n"
            "  STA.l WaterGateStates",
            "  LDA.l WaterGateStates : EOR.b #!D4Water_High\n  STA.l WaterGateStates",
            label="d4_toggle_reload",
        )
        txt = replace_once(
            txt,
            "  ; First completion visibly raises High; preserve legacy01/02 and inlet10.\n  AND.b #$FB",
            "  ; First completion raises High. Preserve unrelated save bits.\n  AND.b #$FB",
            label="d4_unlocked_comment",
        )
        txt = replace_once(
            txt,
            "  BRA .done                ; only unlock08 is earned; no level or inlet mutation",
            "  BRA .done                ; only unlock08 is earned; keep the current level",
            label="d4_await_comment",
        )
        return txt

    def edit_gen_wall_profiles(txt: str) -> str:
        return replace_once(
            txt,
            '        layouts = (("AF A0 00 7E C9 25 00 F0 12 C9 37 00 F0 35", {0x25, 0x37}),\n'
            '                   ("AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59", {0x25, 0x26, 0x37}))',
            '        layouts = (("AF A0 00 7E C9 25 00 F0 12 C9 37 00 F0 35", {0x25, 0x37}),\n'
            '                   ("AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59", {0x25, 0x26, 0x37}),\n'
            '                   ("AF A0 00 7E C9 25 00 F0 12 C9 26 00 F0 35", {0x25, 0x26}))',
            label="gen_wall_profiles",
        )

    def edit_wall_kit_test(txt: str) -> str:
        return replace_once(
            txt,
            "    def test_compiled_d4_fallback_and_state_room_refusal(self):",
            "    def test_flooded_room_37_uses_fallback_while_valves_select_variants(self):\n"
            "        data = bytearray(0x300000)\n"
            "        data[0x8745:0x8751] = bytes.fromhex('22 00 80 50 EA EA EA EA EA EA EA EA')\n"
            "        dispatch = bytes.fromhex('AF A0 00 7E C9 25 00 F0 12 C9 26 00 F0 35')\n"
            "        fallback = bytes.fromhex('BF 01 80 1F 85 B8 BF 00 80 1F 85 B7 6B')\n"
            "        data[0x280000:0x280000 + len(dispatch) + len(fallback)] = dispatch + fallback\n"
            "        self.assertEqual(profiles.room_object_table(data, [0x37]), 0x1F8000)\n"
            "        for room in (0x25, 0x26):\n"
            "            with self.subTest(room=room), self.assertRaisesRegex(ValueError, 'state-specific'):\n"
            "                profiles.room_object_table(data, [room])\n\n"
            "    def test_compiled_d4_fallback_and_state_room_refusal(self):",
            label="test_wall_kit_palette_mask",
        )

    def edit_d4_water_collision(txt: str) -> str:
        return replace_once(
            txt,
            "    closed = {}\n"
            "    rectangle(closed, 22, 32, 24, 3, 1)\n"
            "    result['37-closed'] = closed, 33 * 64 + 30  # original underwater floor00\n"
            "    return result",
            "    return result",
            label="d4_water_collision",
        )

    def edit_d4_water_rooms(txt: str) -> str:
        return replace_once(
            txt,
            "    '37-closed': 'da2fbd2b7d47a4011ea0dd099563be1140b937d4d1645fa04cd70ae971e1ca5b',\n",
            "",
            label="d4_water_rooms_hash",
        )

    record_edit("Config/allocation_ownership.json", edit_alloc)
    record_edit("Core/sram.asm", edit_sram)
    record_edit("Dungeons/d4_water_control.asm", edit_d4_water_asm)
    record_edit("Scripts/Generate/gen_wall_profiles.py", edit_gen_wall_profiles)
    record_edit("Scripts/Generate/tests/test_wall_kit_palette_mask.py", edit_wall_kit_test)
    record_edit("Scripts/Rooms/d4_water_collision.py", edit_d4_water_collision)
    record_edit("Scripts/Rooms/d4_water_rooms.py", edit_d4_water_rooms)

    for obsolete in (
        "Data/Rooms/d4_water/37-closed.bin",
        "Data/Rooms/d4_water/37-closed-collision.bin",
    ):
        ob_path = shadow / obsolete
        if ob_path.exists() or ob_path.is_symlink():
            ob_path.unlink()
        diffs.append(f"--- a/{obsolete}\n+++ /dev/null\n(deleted in staged shadow)\n")

    return diffs


def audit_37_flippers_bypass(z3ed: str, rom: Path, dive_gate_asm: Path) -> dict:
    """Record Map A dry access vs Map B swim stairs on room $37 and flag missing mask gate."""
    desc = json.loads(
        subprocess.check_output(
            [
                z3ed,
                "dungeon-describe-room",
                f"--rom={rom}",
                "--room=0x37",
                "--include-objects",
                "--format=json",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    )
    stairs = sorted(
        (obj["x"], obj["y"])
        for obj in desc["objects"]
        if obj["object_id"].lower() == "0x133"
    )
    upper_rows = json.loads(
        subprocess.check_output(
            [z3ed, "dungeon-tile-types", f"--rom={rom}", "--room=0x37", "--layer=upper", "--format=json"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    )["layers"][0]["rows"]
    lower_rows = json.loads(
        subprocess.check_output(
            [z3ed, "dungeon-tile-types", f"--rom={rom}", "--room=0x37", "--layer=lower", "--format=json"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    )["layers"][0]["rows"]
    upper = [[int(c, 16) for c in row.split()] for row in upper_rows]
    lower = [[int(c, 16) for c in row.split()] for row in lower_rows]

    dive_src = dive_gate_asm.read_text(encoding="utf-8")
    checks_room37 = "$37" in dive_src or "0037" in dive_src
    return {
        "room": "0x37",
        "swim_stairs_tile8": stairs,
        "pot_tile8": [25, 46],
        "pot_upper_tile": f"0x{upper[46][25]:02X}",
        "chest_tile8": [39, 12],
        "chest_upper_tile": f"0x{upper[12][39]:02X}",
        "chest_approach_y14_upper": f"0x{upper[14][39]:02X}",
        "pot_lower_tile": f"0x{lower[46][25]:02X}",
        "dive_gate_covers_room37": checks_room37,
        "guard_note": (
            "Dungeons/dive_gate.asm currently checks room $44 only; Flippers-only human Link "
            "can climb swim stairs at (12,37) and (47,51) onto Map A dry cells reaching pot "
            "(25,46) and small-key chest (39,12) unless guarded on !ZoraDiving or ZoraMaskOwned."
        ),
    }


def make_shadow_tree(source_root: Path, shadow: Path) -> None:
    for p in source_root.iterdir():
        if p.name in (".git", ".cache", "Dungeons", "Roms", "Data", "Scripts", "Core", "Config"):
            continue
        (shadow / p.name).symlink_to(p)
    (shadow / "Roms").mkdir()
    (shadow / ".cache").mkdir()

    for top in ("Core", "Config"):
        (shadow / top).mkdir()
        for child in (source_root / top).iterdir():
            (shadow / top / child.name).symlink_to(child)

    # Writable Dungeons/ & Dungeons/generated/
    (shadow / "Dungeons").mkdir()
    for p in (source_root / "Dungeons").iterdir():
        if p.name == "generated":
            continue
        (shadow / "Dungeons" / p.name).symlink_to(p)
    (shadow / "Dungeons" / "generated").mkdir()
    for p in (source_root / "Dungeons" / "generated").iterdir():
        if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
            continue
        (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
    wgr = source_root / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
    if wgr.is_file():
        shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)

    # Writable Data/Rooms/d4_water/
    (shadow / "Data").mkdir()
    for p in (source_root / "Data").iterdir():
        if p.name != "Rooms":
            (shadow / "Data" / p.name).symlink_to(p)
    (shadow / "Data" / "Rooms").mkdir()
    for p in (source_root / "Data" / "Rooms").iterdir():
        if p.name != "d4_water":
            (shadow / "Data" / "Rooms" / p.name).symlink_to(p)
    shutil.copytree(source_root / "Data" / "Rooms" / "d4_water", shadow / "Data" / "Rooms" / "d4_water")

    # Writable Scripts/Rooms & Scripts/Generate
    (shadow / "Scripts").mkdir()
    for p in (source_root / "Scripts").iterdir():
        if p.name not in ("Rooms", "Generate"):
            (shadow / "Scripts" / p.name).symlink_to(p)
    for sub in ("Rooms", "Generate"):
        (shadow / "Scripts" / sub).mkdir()
        for child in (source_root / "Scripts" / sub).iterdir():
            if child.name == "tests":
                (shadow / "Scripts" / sub / "tests").mkdir()
                for t in child.iterdir():
                    (shadow / "Scripts" / sub / "tests" / t.name).symlink_to(t)
            else:
                (shadow / "Scripts" / sub / child.name).symlink_to(child)


def stage(args: argparse.Namespace, folder: Path) -> tuple[Path, bytes, str, dict]:
    source_root = args.root.resolve(strict=True)
    shadow = folder / "src"
    shadow.mkdir()
    make_shadow_tree(source_root, shadow)

    # 1. Stage 26-high.bin landing edit in shadow tree.
    orig_26_high = (source_root / "Data/Rooms/d4_water/26-high.bin").read_bytes()
    new_26_high = build_26_high_stone_passage(orig_26_high)
    (shadow / "Data/Rooms/d4_water/26-high.bin").write_bytes(new_26_high)

    # 2. Apply remove_37_inlet source transformations in shadow tree.
    diffs = apply_remove_37_inlet_transforms(shadow, source_root)
    patch_text = "".join(diffs)

    # 3. Verify D4 room-object dispatcher unit tests inside shadow tree.
    wt_res = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "Scripts.Generate.tests.test_wall_kit_palette_mask.WallKitMaskSchemaTest.test_flooded_room_37_uses_fallback_while_valves_select_variants",
            "Scripts.Generate.tests.test_wall_kit_palette_mask.WallKitMaskSchemaTest.test_compiled_d4_fallback_and_state_room_refusal",
        ],
        cwd=str(shadow),
        capture_output=True,
        text=True,
    )
    if wt_res.returncode != 0:
        raise ValueError(f"shadow wall_kit_palette_mask D4 test failed:\n{wt_res.stdout}\n{wt_res.stderr}")

    # 4. Assemble isolated staged ROM inside folder.
    staged_rom = folder / "zora-37-26.sfc"
    sym_path = folder / "zora-37-26.sym"
    shutil.copyfile(args.rom, staged_rom)

    subprocess.run(
        [
            sys.executable,
            str(shadow / "Scripts/Build/lyra_native_loaders.py"),
            "--rom",
            str(staged_rom),
            "--constants",
            str(shadow / ".cache/special_overworld_reader_constants.asm"),
            "--build-cache",
            str(shadow / ".cache"),
            "--z3ed",
            args.z3ed,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            sys.executable,
            str(shadow / "Scripts/Rooms/d4_water_rooms.py"),
            "--derive-saved",
            "--root",
            str(shadow),
            "--source",
            str(staged_rom),
            "--output",
            str(shadow / "Dungeons/generated"),
            "--z3ed",
            args.z3ed,
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    asar_res = subprocess.run(
        [
            args.asar,
            "--no-title-check",
            "-I" + str(shadow),
            "--symbols=wla",
            f"--symbols-path={sym_path}",
            str(shadow / "Oracle_main.asm"),
            str(staged_rom),
        ],
        cwd=str(shadow),
        check=True,
        capture_output=True,
        text=True,
    )
    bank2b_match = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", asar_res.stdout)
    if not bank2b_match or int(bank2b_match.group(1)) != 516:
        raise ValueError(f"Bank2B free space check failed:\n{asar_res.stdout}")

    # Verify compiled D4Water26High bytes match new_26_high and D4Water37Closed symbol is absent.
    sym_text = sym_path.read_text(encoding="utf-8", errors="ignore")
    if "D4Water37Closed" in sym_text:
        raise ValueError("retired symbol D4Water37Closed still present in staged ROM")
    m26 = re.search(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(?:Oracle_)?D4Water26High$", sym_text, re.M)
    if not m26:
        raise ValueError("missing D4Water26High symbol in staged ROM")
    snes26 = (int(m26.group(1), 16) << 16) | int(m26.group(2), 16)
    pc26 = ((snes26 >> 16) & 0x7F) * 0x8000 + (snes26 & 0x7FFF)
    rom_bytes = staged_rom.read_bytes()
    if rom_bytes[pc26 : pc26 + len(new_26_high)] != new_26_high:
        raise ValueError("compiled D4Water26High bytes do not match staged 26-high.bin")

    # Verify dispatcher no longer checks $0037 (matches updated gen_wall_profiles pattern).
    m_sel = re.search(
        r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(?:Oracle_)?D4Water_SelectObjects$",
        sym_text,
        re.M,
    )
    if not m_sel:
        raise ValueError("missing D4Water_SelectObjects symbol")
    snes_sel = (int(m_sel.group(1), 16) << 16) | int(m_sel.group(2), 16)
    pc_sel = ((snes_sel >> 16) & 0x7F) * 0x8000 + (snes_sel & 0x7FFF)
    sig_no37 = bytes.fromhex("AF A0 00 7E C9 25 00 F0 12 C9 26 00 F0 35")
    if rom_bytes[pc_sel : pc_sel + len(sig_no37)] != sig_no37:
        raise ValueError("D4Water_SelectObjects compiled bytes still branch on $0037")

    flippers_audit = audit_37_flippers_bypass(
        args.z3ed, args.rom, source_root / "Dungeons/dive_gate.asm"
    )

    summary = {
        "sha256": sha256_bytes(rom_bytes),
        "26_high_before_sha256": sha256_bytes(orig_26_high),
        "26_high_after_sha256": sha256_bytes(new_26_high),
        "26_high_before_bytes": len(orig_26_high),
        "26_high_after_bytes": len(new_26_high),
        "37_closed_retired": True,
        "bank2b_free_bytes": int(bank2b_match.group(1)),
        "d4_select_objects_pc": hex(pc_sel),
        "flippers_bypass_guard": flippers_audit,
    }
    return staged_rom, new_26_high, patch_text, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only oos168 base ROM")
    parser.add_argument("--root", type=Path, default=ROOT, help="Oracle repo root")
    parser.add_argument("--z3ed", default="z3ed")
    parser.add_argument("--asar", default=None)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="destination for staged Zora 37/26 artifacts")
    args = parser.parse_args()
    try:
        if args.asar is None:
            args.asar = find_asar()
        out = ensure_safe_stage_dir(args.stage_dir)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            staged, stream26, patch_text, summary = stage(args, Path(tmp))
            digest = summary["sha256"]
            if out is not None:
                target = out / staged.name
                if target.is_symlink() or target.resolve() == args.rom.resolve():
                    raise ValueError(f"invalid stage target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or sha256_bytes(target.read_bytes()) != digest:
                        raise ValueError(f"stage target already contains different data: {target}")
                (out / "26-high.bin").write_bytes(stream26)
                (out / "zora-37-26.patch").write_text(patch_text, encoding="utf-8")
                (out / "zora-37-26.summary.json").write_text(
                    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
                )
            print(json.dumps(summary, indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
