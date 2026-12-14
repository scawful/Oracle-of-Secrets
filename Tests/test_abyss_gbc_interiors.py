#!/usr/bin/env python3
"""Unit and compiled 65816 CPU tests for Eon Abyss GBC Interiors (Q327-1A / Q328 A4).

Verifies:
1. Declarative Dungeons/Data/abyss_gbc/styles.json schema, room parity (all 31
   live Abyss entrance targets + connected Fortress/Finale/Volcanic/Cave rooms,
   excluding Lyra Sea pendant shrines), and deterministic --check drift detection.
2. Pure-Python --preview-room fallback contact sheet generation.
3. Compiled 65816 execution (Asar + LakeSnes CPU) of the real
   Dungeons/abyss_gbc_interiors.asm + Dungeons/Data/abyss_gbc/abyss_gbc.asm:
   - Every styled room activates GBC sheets & palettes when $1B=1, $7EF3CA=$40.
   - All shared rooms ($102/$107/$10E/$114/$11E/$122/$124) and newly styled rooms
     stay 100% vanilla SNES when $7EF3CA=$00 (Kalyxo LW), $7EF3CA=$80 (Special OW),
     or $1B=0 (outdoors).
   - Unstyled and out-of-range rooms stay vanilla SNES even in Eon Abyss.
   - Style-boundary sync (AbyssGbc_FullLoadEntry, AbyssGbc_SyncStyle, door-scroll
     aux->main palette copy) preserves registers, stack, and brightness ($13).
   - Bank $5A and Bank $5B end addresses remain strictly inside $5A8000-$5AFFFF
     and $5B8000-$5BFFFF (zero Bank $5A/$5B overflow).
"""
from __future__ import annotations

import ctypes as C
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import gen_abyss_gbc as gag  # noqa: E402

ABYSS_DIR = ROOT / "Dungeons" / "Data" / "abyss_gbc"
LAKESNES_CANDIDATES = [
    Path(os.environ["LAKESNES_DIR"]) if "LAKESNES_DIR" in os.environ else None,
    ROOT.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
]

SHARED_KALYXO_ABYSS_ROOMS = (0x102, 0x107, 0x10E, 0x114, 0x11E, 0x122, 0x124)
LIVE_ABYSS_ENTRANCE_TARGET_ROOMS = {
    # Finale
    0x002, 0x010,
    # Palace
    0x005, 0x116,
    # Fortress entrance
    0x00C,
    # Houses (b3 + b17; Archery $111 relocated to Light World Toadstool Woods)
    0x00F, 0x0C9, 0x0F4, 0x0F5, 0x100, 0x102, 0x107, 0x110, 0x11C, 0x122,
    # Volcanic (b13)
    0x014, 0x015, 0x023, 0x024,
    # Caves (b6 + b20)
    0x0D0, 0x0D1, 0x0F6, 0x10E, 0x112, 0x114, 0x117, 0x11E, 0x123, 0x124, 0x125,
}
EXCLUDED_LYRA_SHRINE_ROOMS = (0x053, 0x073, 0x074, 0x075, 0x076, 0x083, 0x084, 0x085, 0x086, 0x0CA)


def _find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def _build_cpu_lib(temp_dir: Path) -> C.CDLL:
    del temp_dir
    lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
    assert lib is not None
    return lib


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def seed_abyss_hook_sites(image: bytearray) -> None:
    # Seed exact vanilla hook assertion bytes expected by Dungeons/abyss_gbc_interiors.asm
    struct.pack_into("<I", image, _snes_to_pc(0x00E219), 0x00A930C2)
    struct.pack_into("<I", image, _snes_to_pc(0x00E21D), 0x21168D20)
    struct.pack_into("<I", image, _snes_to_pc(0x028A63), 0x00D6F922)
    struct.pack_into("<I", image, _snes_to_pc(0x028CED), 0x00D66E22)
    struct.pack_into("<I", image, _snes_to_pc(0x02940F), 0x00D66E22)
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE74), 0x21C2)
    image[_snes_to_pc(0x1BEE76)] = 0xAE
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE77), 0x0AB6)
    # Seed vanilla Bank $01 hook bytes expected by Dungeons/estate_door_frames.asm
    for snes_addr, raw_bytes in (
        (0x01A97F, b"\xC6\x0E\xD0\xE5"),
        (0x01AAD2, b"\xC6\x0E\xD0\xE5"),
        (0x01AB94, b"\xC6\x0E\xD0\xE0"),
        (0x01AC36, b"\xC6\x0E\xD0\xE0"),
        (0x01FB06, b"\xC6\x0E\xD0\xDF"),
        (0x01FBBD, b"\xC6\x0E\xD0\xDF"),
        (0x01FC7B, b"\xC6\x0E\xD0\xD8"),
        (0x01FD39, b"\xC6\x0E\xD0\xD8"),
        (0x0187EE, b"\xA2\x1E\x00\x9C\x60\x04"),
        (0x01B967, b"\xC2\x30\xAE\x32\x04"),
        (0x01A9DB, b"\xA0\x56\x26"),
        (0x01A9E1, b"\x4C\xA2\x9D"),
        (0x01AA42, b"\xA2\xF6\x26\xA9\x0A\x00\x4C\xED\x97"),
        (0x01A563, b"\xA9\x04\x00\x20\x80\x8D"),
        (0x01852C, b"\xA8\x11\xC8\x11\xE8\x11\x08\x12"),
        (0x018540, b"\x68\x12\x88\x12"),
        (0x018464, b"\x78\x11\x90\x11"),
        (0x01A65F, b"\xC6\x0E\xD0\xD8\x60"),
        (0x01A796, b"\xC6\x0E\xD0\xD4\xA5\x08"),
        (0x01A5B1, b"\xA9\x04\x00\x20\x80\x8D"),
    ):
        pc = _snes_to_pc(snes_addr)
        image[pc : pc + len(raw_bytes)] = raw_bytes
    image[_snes_to_pc(0x01A583)] = 0x60
    image[_snes_to_pc(0x01A5D1)] = 0x60


def _assemble_real_abyss_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Compile the actual Dungeons/abyss_gbc_interiors.asm + abyss_gbc.asm into a 4MB LoROM image."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    seed_abyss_hook_sites(image)

    rom_path = folder / "abyss_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        # Minimal external stubs used by abyss_gbc_interiors.asm and estate_door_frames.asm
        "org $2C8E00\n"
        "RoomState_TestRoom_Long:\n"
        "  CLC\n"
        "  RTL\n"
        "WallSel_D4SpillwayStyle:\n"
        "Dodongo_LoadLavaPalette:\n"
        "DoorFrame_StoreTerrain:\n"
        # Row 628: lives in wall_profile_selector.asm; exercised in test_d4_water_stair_arrival.
        "AnimBg_UploadVramForceBlank:\n"
        "  RTL\n"
        # Minimal vanilla Palettes_Load_UnderworldSet body at $1BEE79:
        # writes sentinel word $2468 across aux BG rows 2-7 ($7EC342..$7EC3FE),
        # then exits via SEP #$30 : RTL just like vanilla $1BEEA7.
        "org $1BEE79\n"
        "VanillaPalLoad:\n"
        "  REP #$30\n"
        "  LDA.l $7E0AA8 : CLC : ADC.w #$0042 : TAX\n"
        "  LDA.w #$0005 : STA.b $08\n"
        ".vrow:\n"
        "  PHX\n"
        "  LDA.w #$000E : STA.b $06\n"
        ".vcol:\n"
        "  LDA.w #$2468 : STA.l $7EC300,X\n"
        "  INX #2\n"
        "  DEC.b $06 : BPL .vcol\n"
        "  PLA : CLC : ADC.w #$0020 : TAX\n"
        "  DEC.b $08 : BPL .vrow\n"
        "  SEP #$30\n"
        "  RTL\n"
        # Minimal InitializeTilesets BG-load tail at $00E221: AbyssGbc_FullLoadEntry
        # returns with REP #$30, so drop back to SEP #$30 before writing breadcrumb,
        # popping PHB (vanilla PLB at $00E2CE), and returning via RTL.
        "org $00E221\n"
        "  SEP #$30\n"
        "  LDA.b #$5A : STA.l $7E0270\n"  # breadcrumb proving full BG reload executed
        "  PLB\n"
        "  RTL\n"
        "org $00D337\n"
        "  TYA : STA.l $7E0271\n"  # breadcrumb proving animated tiles refresh executed
        "  RTL\n"
        "org $02811E\n"
        "  db $5D, $5D, $5D, $5D, $5D, $5D, $5D, $5F, $5D, $5D, $5F, $5D, $5D, $5D, $5E, $5D\n"
        "SourceGlobalSheet_E6_w3 = $44A000\n"
        f'incsrc "{(ROOT / "Dungeons" / "abyss_gbc_interiors.asm").as_posix()}"\n',
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT.as_posix()}",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return rom_path.read_bytes(), labels


def _run_call(
    f: Fixture,
    entry: str,
    *,
    long_return: bool = True,
    m8: bool = True,
    x8: bool = True,
    a: int = 0,
    x: int = 0,
    y: int = 0,
) -> None:
    c = f.cpu
    addr = f.addr(entry)
    sp = c.sp
    c.k = addr >> 16
    c.pc = addr & 0xFFFF
    c.mf = m8
    c.xf = x8
    c.a = a & (0xFF if m8 else 0xFFFF)
    c.x = x & (0xFF if x8 else 0xFFFF)
    c.y = y & (0xFF if x8 else 0xFFFF)
    ret_addr = (addr & 0xFF0000) | 0x7000
    if long_return:
        f.put(sp, addr >> 16)
        f.put(sp - 1, 0x6F)
        f.put(sp - 2, 0xFF)
        c.sp -= 3
    else:
        f.put(sp, 0x6F)
        f.put(sp - 1, 0xFF)
        c.sp -= 2
    for _ in range(50000):
        pc = (c.k << 16) | c.pc
        if pc == ret_addr:
            assert c.sp == sp, f"Unbalanced stack in {entry}: {c.sp:#x} != {sp:#x}"
            return
        if pc in f.stubs:
            f.stub(f.stubs[pc])
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction ceiling reached in {entry}")


class AbyssGbcToolingTests(unittest.TestCase):
    def test_styles_json_schema_and_full_abyss_parity(self) -> None:
        _, defaults, styles, _ = gag.load_styles_config(ABYSS_DIR / "styles.json")
        self.assertEqual([s["name"] for s in styles], [
            "onox", "fire", "rites", "kydreeok", "finale", "palace", "house", "windmill", "volcanic", "cave", "frost", "minish_house", "maku_inside", "jabu"
        ])
        self.assertEqual(defaults["diagonal"], "slope45")
        self.assertTrue(defaults["skip_unchanged_sheets"])
        self.assertIn(0xB, defaults["skip_floors"])

        room_to_style = {}
        for style in styles:
            for r in style["rooms"] + style["more_rooms"]:
                room_to_style[r] = style["name"]

        # Every one of the 30 live Abyss entrance/hole target rooms must be styled
        missing = sorted(LIVE_ABYSS_ENTRANCE_TARGET_ROOMS - set(room_to_style))
        self.assertEqual(missing, [], f"Unstyled live Abyss entrance rooms: {[hex(r) for r in missing]}")

        # Spot-check exact style mapping for all families (incl. 3-beat Finale + Hybrid Houses)
        self.assertEqual(room_to_style[0x00D], "rites")
        self.assertEqual(room_to_style[0x01D], "rites")
        self.assertEqual(room_to_style[0x002], "kydreeok")
        self.assertEqual(room_to_style[0x000], "finale")
        self.assertEqual(room_to_style[0x010], "finale")
        self.assertEqual(room_to_style[0x0C9], "windmill")
        self.assertEqual(room_to_style[0x14B], "windmill")
        self.assertEqual(room_to_style[0x14C], "maku_inside")
        self.assertEqual(room_to_style[0x14D], "minish_house")
        for jabu_room in range(0x130, 0x135):
            self.assertEqual(room_to_style[jabu_room], "jabu")
        for r in (0x00F, 0x0F4, 0x0F5, 0x100, 0x102, 0x107, 0x110, 0x11C, 0x122):
            self.assertEqual(room_to_style[r], "house", f"Room 0x{r:03X} expected house")
        self.assertNotIn(0x111, room_to_style, "Archery $111 relocated to Light World Toadstool Woods")
        for r in (0x004, 0x013, 0x014, 0x015, 0x023, 0x024):
            self.assertEqual(room_to_style[r], "volcanic", f"Room 0x{r:03X} expected volcanic")
        for r in (0x0D0, 0x0D1, 0x0D2, 0x0F6, 0x10E, 0x112, 0x114, 0x117, 0x11E, 0x123, 0x124, 0x125):
            self.assertEqual(room_to_style[r], "cave", f"Room 0x{r:03X} expected cave")
        self.assertEqual(room_to_style[0x005], "palace")
        self.assertEqual(room_to_style[0x116], "palace")
        for r in (0x08B, 0x08C, 0x09B, 0x09C, 0x09D):
            self.assertEqual(room_to_style[r], "frost", f"Room 0x{r:03X} expected frost")

        # Lyra Sea pendant shrines remain SNES (unmapped)
        for r in EXCLUDED_LYRA_SHRINE_ROOMS:
            self.assertNotIn(r, room_to_style, f"Pendant shrine room 0x{r:03X} must not be GBC-styled")

    def test_slope45_diagonal_wall_geometry_across_dungeon_styles(self) -> None:
        import sheet_codec as sc

        cov = json.loads((ABYSS_DIR / "coverage.json").read_text(encoding="utf-8"))["styles"]
        for sname in ("onox", "fire", "rites", "kydreeok", "finale", "palace", "volcanic", "cave", "frost"):
            centry = cov[sname]
            slot2_sheets = [
                sh for sh, info in centry["sheets"].items()
                if isinstance(info, dict) and info.get("slot") == 2 and info.get("remapped", True)
            ]
            self.assertTrue(slot2_sheets, f"{sname} missing remapped slot-2 sheet")
            stem = centry["sheets"][slot2_sheets[0]].get("stream", f"{sname}.{slot2_sheets[0]}")
            g = sc.text_to_grid((ABYSS_DIR / f"{stem}.txt").read_text(encoding="utf-8"))

            def tile_px(char_id: int) -> list[list[int]]:
                t = char_id - 0x80
                tx, ty = (t % 16) * 8, (t // 16) * 8
                return [[g[ty + y][tx + x] for x in range(8)] for y in range(8)]

            t80 = tile_px(0x080)
            t81 = tile_px(0x081)
            t9a = tile_px(0x09A)
            t9b = tile_px(0x09B)

            # $080 (d=0..14) must be 100% solid void shade (no protruding jagged tooth)
            void_vals = {v for row in t80 for v in row}
            self.assertEqual(len(void_vals), 1, f"{sname} $080 must be pure solid void")
            void_pix = next(iter(void_vals))

            # $081 upper-left triangle (d = 8+x+y <= 15) must be void/outer-outline,
            # while lower-right (d >= 16) must contain bright diagonal bevel != void_pix
            for y in range(8):
                for x in range(8):
                    if 8 + x + y <= 15:
                        self.assertEqual(t81[y][x], void_pix, f"{sname} $081 ({x},{y}) expected void/rim")
            self.assertTrue(
                any(t81[y][x] != void_pix for y in range(8) for x in range(8) if 8 + x + y >= 16),
                f"{sname} $081 missing diagonal wall pixels",
            )
            # $09A diagonal (16+x+y == 30 -> (7,7)) and $09B (24+x+y == 30) must carry crisp black inner outline
            self.assertEqual(t9a[7][7], void_pix, f"{sname} $09A (7,7) expected inner outline")
            for y in range(8):
                for x in range(8):
                    if 24 + x + y == 30:
                        self.assertEqual(t9b[y][x], void_pix, f"{sname} $09B ({x},{y}) expected inner outline")
            # Ensure $081 is genuinely 45-degree sloped, not horizontal stripes (top-left void != diagonal bevel at (4,4))
            self.assertNotEqual(t81[0][0], t81[4][4], f"{sname} $081 appears horizontally flat")

    def test_animated_sheets_gbc_doors_and_void_safety(self) -> None:
        import sheet_codec as sc

        cov = json.loads((ABYSS_DIR / "coverage.json").read_text(encoding="utf-8"))["styles"]
        wp_doc = json.loads((ROOT / "Dungeons/Data/wall_profiles/abyss_gbc_ee_p5.words.json").read_text(encoding="utf-8"))
        wp_chars = {int(w.lstrip("$"), 16) & 0x3FF for ws in wp_doc["classes"].values() for w in ws}

        expected_anim = {
            "onox": ("5C", "5E"),
            "fire": ("5C", "5E"),
            "rites": ("5C", "5E"),
            "kydreeok": ("5C", "5D"),
            "finale": ("5C", "5D"),
            "palace": ("5C", "5D"),
            "house": ("5C", "5D", "5E"),
            "windmill": ("5C", "5D"),
            "volcanic": ("5C", "5D"),
            "cave": ("5C", "5D"),
            "frost": ("5C", "5E", "5F"),
        }
        for sname, anim_sheets in expected_anim.items():
            centry = cov[sname]
            for ash in anim_sheets:
                info = centry["sheets"][ash]
                self.assertEqual(info["slot"], 7, f"{sname} {ash} expected slot 7")
                self.assertTrue(info["remapped"], f"{sname} {ash} expected remapped")
                stem = info.get("stream", f"{sname}.{ash}")
                g = sc.text_to_grid((ABYSS_DIR / f"{stem}.txt").read_text(encoding="utf-8"))
                # Row 3 (t=48..63) unused by $00D337 must be all zeroed
                self.assertTrue(all(g[24 + y][x] == 0 for y in range(8) for x in range(128)))
                if ash == "5C":
                    # Single 10px centered flame on ($1C0,$1C1) & ($1C2,$1C3) (left != right)
                    left_torch = [r[0:8] for r in g[0:8]]
                    right_torch = [r[8:16] for r in g[0:8]]
                    self.assertNotEqual(left_torch, right_torch, f"{sname} 5C $1C0/$1C1 must not double-flame")
                    self.assertTrue(any(v != 0 for r in left_torch for v in r))
                    self.assertTrue(any(v != 0 for r in right_torch for v in r))

            # Slot 0 void ($013/$015) pure solid shade; door chars present & wall_profiles-clean
            s0_items = [(sh, info) for sh, info in centry["sheets"].items() if isinstance(info, dict) and info.get("slot") == 0]
            self.assertTrue(s0_items, f"{sname} missing slot 0")
            for sh0, info0 in s0_items:
                self.assertTrue(info0["remapped"], f"{sname} slot 0 {sh0} expected remapped")
                for req in ("008", "013", "015", "018", "025"):
                    self.assertIn(req, info0["donor_chars"], f"{sname} {sh0} missing GBC door/void ${req}")
                stem0 = info0.get("stream", f"{sname}.{sh0}")
                g0 = sc.text_to_grid((ABYSS_DIR / f"{stem0}.txt").read_text(encoding="utf-8"))
                for vch in (0x013, 0x015):
                    tx, ty = (vch % 16) * 8, (vch // 16) * 8
                    vals = {g0[ty + y][tx + x] for y in range(8) for x in range(8)}
                    self.assertEqual(len(vals), 1, f"{sname}.{sh0} ${vch:03X} must be solid void")

            s2_items = [(sh, info) for sh, info in centry["sheets"].items() if isinstance(info, dict) and info.get("slot") == 2]
            for sh2, info2 in s2_items:
                for req in ("082", "088", "08A", "08C", "0BC"):
                    self.assertIn(req, info2["donor_chars"], f"{sname} {sh2} missing Slot 2 door ${req}")

            # wall_profiles-owned Slot 2/5 chars must stay intact in donor_chars without door collision
            if sname not in ("house", "windmill"):
                s5_items = [(sh, info) for sh, info in centry["sheets"].items() if isinstance(info, dict) and info.get("slot") == 5]
                for sh5, info5 in s5_items:
                    for req in ("141", "14D", "14E", "16E", "17E"):
                        self.assertIn(req, info5["donor_chars"], f"{sname} {sh5} missing Slot 5 GBC exit/void ${req}")
                    for wp_c in (0x145, 0x152, 0x153, 0x155, 0x162, 0x163, 0x164, 0x165):
                        if wp_c in wp_chars:
                            self.assertNotIn(f"{wp_c:03X}", info5["donor_chars"], f"{sname} {sh5} overwrote wall_profile ${wp_c:03X}")

    def test_check_mode_passes_clean_and_detects_all_drift_vectors(self) -> None:
        self.assertEqual(gag.main(["--check"]), 0)

        with tempfile.TemporaryDirectory(prefix="oos-abyss-drift-") as td:
            base_copy = Path(td) / "abyss_gbc"
            shutil.copytree(ABYSS_DIR, base_copy)
            self.assertEqual(gag.main(["--check", "--out-dir", str(base_copy)]), 0)

            # 1. styles.json drift
            d1 = Path(td) / "drift_styles"
            shutil.copytree(base_copy, d1)
            cfg = json.loads((d1 / "styles.json").read_text(encoding="utf-8"))
            cfg["styles"][0]["notes"] += " DRIFT"
            (d1 / "styles.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
            self.assertNotEqual(gag.main(["--check", "--out-dir", str(d1)]), 0)

            # 2. .lz2 drift
            d2 = Path(td) / "drift_lz2"
            shutil.copytree(base_copy, d2)
            lz = bytearray((d2 / "cave.03.lz2").read_bytes())
            lz[0] ^= 0xFF
            (d2 / "cave.03.lz2").write_bytes(bytes(lz))
            self.assertNotEqual(gag.main(["--check", "--out-dir", str(d2)]), 0)

            # 3. .txt drift
            d3 = Path(td) / "drift_txt"
            shutil.copytree(base_copy, d3)
            txt = (d3 / "volcanic.03.txt").read_text(encoding="utf-8")
            mutated = ("1" if txt[0] != "1" else "2") + txt[1:]
            (d3 / "volcanic.03.txt").write_text(mutated, encoding="utf-8")
            self.assertNotEqual(gag.main(["--check", "--out-dir", str(d3)]), 0)

            # 4. abyss_gbc.asm drift
            d4 = Path(td) / "drift_asm"
            shutil.copytree(base_copy, d4)
            (d4 / "abyss_gbc.asm").write_text(
                (d4 / "abyss_gbc.asm").read_text(encoding="utf-8") + "; drift\n",
                encoding="utf-8",
            )
            self.assertNotEqual(gag.main(["--check", "--out-dir", str(d4)]), 0)

            # 5. Orphan .lz2 file drift
            d5 = Path(td) / "drift_orphan"
            shutil.copytree(base_copy, d5)
            (d5 / "orphan.FF.lz2").write_bytes(b"\xFF")
            self.assertNotEqual(gag.main(["--check", "--out-dir", str(d5)]), 0)

    def test_preview_room_fallback_renders_png_without_z3ed(self) -> None:
        live_rom = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
        if not live_rom.is_file():
            self.skipTest("Live authoring ROM not present in this environment")
        with tempfile.TemporaryDirectory(prefix="oos-abyss-prev-") as td:
            out_png = Path(td) / "preview_002_014.png"
            rc = gag.main([
                "--preview-room", "0x002,0x014",
                "--rom", str(live_rom),
                "--no-z3ed",
                "--panel-size", "192",
                "--out", str(out_png),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 2000)

    def test_dungeon_sheet_ptr_honors_oosg_world3_for_window_sheets(self) -> None:
        rom = bytearray(0x2F0000)
        # Mark bank-$23 sheet table as relocated ($00:E772 JSL opcode)
        rom[gag.st.pc(0x00E772)] = 0x22

        stale_grid = [[0] * 128 for _ in range(32)]
        world3_grid = [[0] * 128 for _ in range(32)]
        for y in range(16, 24):
            for x in range(64, 72):
                stale_grid[y][x] = 2
                world3_grid[y][x] = (y - 16) % 4 + 1
        for y in range(24, 32):
            for x in range(64, 72):
                stale_grid[y][x] = 3
                world3_grid[y][x] = (y - 24) % 4 + 1

        stale_blob = gag.lz2.stored(gag.sc.grid_to_sheet(stale_grid))
        world3_blob = gag.lz2.stored(gag.sc.grid_to_sheet(world3_grid))
        stale_snes, world3_snes, sheet0e_snes = 0x408000, 0x409000, 0x40A000
        rom[gag.st.pc(stale_snes):gag.st.pc(stale_snes) + len(stale_blob)] = stale_blob
        rom[gag.st.pc(world3_snes):gag.st.pc(world3_snes) + len(world3_blob)] = world3_blob

        for sid, snes in ((0xEB, stale_snes), (0xEC, stale_snes), (0x0E, sheet0e_snes)):
            rom[gag.st.pc(gag.st.NEW_BANK) + sid] = (snes >> 16) & 0xFF
            rom[gag.st.pc(gag.st.NEW_HIGH) + sid] = (snes >> 8) & 0xFF
            rom[gag.st.pc(gag.st.NEW_LOW) + sid] = snes & 0xFF

        # Populate OOSG v2 header at $0F:FED0 and World-3 $EB at $5D:FC00 (stride $A0)
        hdr_pc = gag.st.pc(gag.OOSG_HEADER_SNES)
        tables_snes = 0x5DFC00
        plane_stride = 5 * 32
        rom[hdr_pc:hdr_pc + 16] = (
            b"OOSG"
            + struct.pack("<H", 2)
            + bytes([0xDF, 32, 5, 0])
            + struct.pack("<H", plane_stride)
            + struct.pack("<I", tables_snes)
        )
        tables_pc = gag.st.pc(tables_snes)
        eb_idx = 3 * 32 + (0xEB - 0xDF)
        rom[tables_pc + eb_idx] = (world3_snes >> 16) & 0xFF
        rom[tables_pc + plane_stride + eb_idx] = (world3_snes >> 8) & 0xFF
        rom[tables_pc + 2 * plane_stride + eb_idx] = world3_snes & 0xFF

        # Failing example before fix: st.ptr($EB) read stale bank-$23 Sky OW 2-color sheet
        self.assertEqual(gag.st.ptr(rom, 0xEB), stale_snes)
        self.assertEqual(gag.dungeon_sheet_ptr(rom, 0xEB), world3_snes)
        raw, _ = gag.st.decomp(rom, gag.dungeon_sheet_ptr(rom, 0xEB))
        grid = gag.sc.sheet_to_grid(bytes(raw[:0x600]))
        pot_colors = {grid[y][x] for y in range(16, 32) for x in range(64, 72)}
        self.assertEqual(pot_colors, {1, 2, 3, 4})

        # Controls: non-window sheet (< $DF), empty World-3 slot, and non-OOSG ROM fall back to st.ptr
        self.assertEqual(gag.dungeon_sheet_ptr(rom, 0x0E), sheet0e_snes)
        self.assertEqual(gag.dungeon_sheet_ptr(rom, 0xEC), stale_snes)
        rom[hdr_pc:hdr_pc + 4] = b"\x00\x00\x00\x00"
        self.assertEqual(gag.dungeon_sheet_ptr(rom, 0xEB), stale_snes)

    def test_render_abyss_asm_spills_overflow_into_bank5e_and_bank41_without_perturbing_checked_in(self) -> None:
        _, _, styles, _ = gag.load_styles_config(ABYSS_DIR / "styles.json")
        cov_doc = json.loads((ABYSS_DIR / "coverage.json").read_text(encoding="utf-8"))
        streams = list(cov_doc["streams"])
        stream_index = {stem: idx for idx, stem in enumerate(streams, 1)}
        sheet_map: list[dict[int, int]] = []
        palettes: list[list[int]] = []
        for style in styles:
            centry = cov_doc["styles"][style["name"]]
            palettes.append([int(w, 16) for w in centry["palette_words"]])
            smap: dict[int, int] = {}
            for shex, sinfo in centry["sheets"].items():
                if isinstance(sinfo, dict) and sinfo.get("remapped", True):
                    stem = sinfo.get("stream", f"{style['name']}.{shex}")
                    smap[int(shex, 16)] = stream_index[stem]
            sheet_map.append(smap)
        stream_sizes = {stem: (ABYSS_DIR / f"{stem}.lz2").stat().st_size for stem in streams}

        # Control: rendering from checked-in coverage matches checked-in abyss_gbc.asm and bank_metrics
        ctrl_asm, ctrl_metrics = gag.render_abyss_asm(styles, sheet_map, streams, palettes, stream_sizes)
        self.assertEqual(ctrl_asm, (ABYSS_DIR / "abyss_gbc.asm").read_text(encoding="utf-8"))
        self.assertEqual(ctrl_metrics, cov_doc["bank_metrics"])
        self.assertGreater(ctrl_metrics["bank5e_stream_bytes"], 0)
        self.assertLessEqual(ctrl_metrics["bank5e_stream_bytes"], gag.BANK5E_CAPACITY)
        self.assertEqual(
            ctrl_metrics["bank5e_free_bytes"],
            gag.BANK5E_CAPACITY - ctrl_metrics["bank5e_stream_bytes"],
        )
        self.assertEqual(ctrl_metrics["bank41_stream_bytes"], 0)
        self.assertEqual(ctrl_metrics["bank41_free_bytes"], gag.BANK41_CAPACITY)
        self.assertIn(f"org ${gag.BANK5E_START:06X}", ctrl_asm)
        self.assertIn(f"assert pc() <= ${gag.BANK5E_END:06X}", ctrl_asm)
        self.assertNotIn(f"org ${gag.BANK41_START:06X}", ctrl_asm)

        # Spill example: growing one stream past the combined 7-segment slack forces spill into $41 within capacity
        seven_seg_slack = (
            (ctrl_metrics["bank5a_stream_budget"] - gag.BANK5A_FIRST_FIT_MARGIN - ctrl_metrics["bank5a_stream_bytes"])
            + ctrl_metrics["bank5b_free_bytes"]
            + ctrl_metrics["bank56_free_bytes"]
            + ctrl_metrics["bank72_free_bytes"]
            + ctrl_metrics["bank7c_free_bytes"]
            + ctrl_metrics["bank7d_free_bytes"]
            + ctrl_metrics["bank5e_free_bytes"]
        )
        grown_41 = dict(stream_sizes)
        grown_41["frost.EB"] += seven_seg_slack + 100
        asm_41, metrics_41 = gag.render_abyss_asm(styles, sheet_map, streams, palettes, grown_41)
        self.assertGreater(metrics_41["bank5e_stream_bytes"], 0)
        self.assertLessEqual(metrics_41["bank5e_stream_bytes"], gag.BANK5E_CAPACITY)
        self.assertGreater(metrics_41["bank41_stream_bytes"], 0)
        self.assertLessEqual(metrics_41["bank41_stream_bytes"], gag.BANK41_CAPACITY)
        self.assertIn(f"org ${gag.BANK41_START:06X}", asm_41)
        self.assertIn(f"assert pc() <= ${gag.BANK41_END:06X}", asm_41)

    def test_only_sheets_validation_and_surgical_frost_eb_regeneration(self) -> None:
        with self.assertRaises(ValueError):
            gag.generate_artifacts(b"", ABYSS_DIR / "styles.json", None, None, only_sheets={0xEB})
        parsed = gag.build_parser().parse_args(["--only-styles", "frost", "--only-sheets", "EB"])
        self.assertEqual(parsed.only_styles, "frost")
        self.assertEqual(parsed.only_sheets, "EB")

        built_rom = ROOT / "Roms" / "oos168x.sfc"
        if not built_rom.is_file() or not gag.DEFAULT_DISASM.is_dir():
            self.skipTest("Compiled oos168x.sfc or oracles-disasm donor not present in this environment")
        rom = built_rom.read_bytes()
        if gag.dungeon_sheet_ptr(rom, 0xEB) == gag.st.ptr(rom, 0xEB):
            self.skipTest("Compiled ROM does not carry an OOSG World-3 $EB override")

        # Control: surgical rebuild against checked-in ABYSS_DIR is idempotent and leaves sibling sheets untouched
        artifacts, metrics = gag.generate_artifacts(
            rom,
            ABYSS_DIR / "styles.json",
            None,
            gag.DEFAULT_DISASM,
            sodacoma_root=gag.DEFAULT_SODACOMA if gag.DEFAULT_SODACOMA.is_dir() else None,
            only_styles={"frost"},
            only_sheets={0xEB},
            existing_out_dir=ABYSS_DIR,
        )
        self.assertEqual(artifacts["frost.E9.lz2"], (ABYSS_DIR / "frost.E9.lz2").read_bytes())
        self.assertEqual(artifacts["frost.E9.txt"], (ABYSS_DIR / "frost.E9.txt").read_text(encoding="utf-8"))
        self.assertEqual(artifacts["frost.00.lz2"], (ABYSS_DIR / "frost.00.lz2").read_bytes())
        self.assertEqual(artifacts["frost.EB.lz2"], (ABYSS_DIR / "frost.EB.lz2").read_bytes())
        self.assertEqual(artifacts["frost.EB.txt"], (ABYSS_DIR / "frost.EB.txt").read_text(encoding="utf-8"))
        self.assertEqual(artifacts["abyss_gbc.asm"], (ABYSS_DIR / "abyss_gbc.asm").read_text(encoding="utf-8"))
        eb_grid = gag.sc.text_to_grid(artifacts["frost.EB.txt"])
        pot_colors = {eb_grid[y][x] for y in range(16, 32) for x in range(64, 72)} - {0}
        self.assertGreaterEqual(len(pot_colors), 3, "World-3 frost.EB pot tiles ($28/$38) should not collapse to flat 2-color Sky cloud")
        # Tall-torch $03D base tiles ($2C/$3C: cols 96..103, rows 16..31) match vanilla Sheet $0E posterized in palace.0E
        palace_0e_grid = gag.sc.text_to_grid((ABYSS_DIR / "palace.0E.txt").read_text(encoding="utf-8"))
        eb_torch_base = [[eb_grid[y][x] for x in range(96, 104)] for y in range(16, 32)]
        palace_torch_base = [[palace_0e_grid[y][x] for x in range(96, 104)] for y in range(16, 32)]
        self.assertEqual(eb_torch_base, palace_torch_base)
        self.assertLessEqual(metrics["bank5e_stream_bytes"], gag.BANK5E_CAPACITY)
        self.assertLessEqual(metrics["bank41_stream_bytes"], gag.BANK41_CAPACITY)

        # Stale-input recovery: corrupt frost.EB in a temp copy is rebuilt cleanly without disturbing sibling sheets
        with tempfile.TemporaryDirectory(prefix="oos-abyss-eb-stale-") as td:
            stale_dir = Path(td) / "abyss_gbc"
            shutil.copytree(ABYSS_DIR, stale_dir)
            stale_lz2 = b"\x00\xFF"
            (stale_dir / "frost.EB.lz2").write_bytes(stale_lz2)
            (stale_dir / "frost.EB.txt").write_text("." * 128 + "\n", encoding="utf-8")
            rebuilt, _ = gag.generate_artifacts(
                rom,
                stale_dir / "styles.json",
                None,
                gag.DEFAULT_DISASM,
                sodacoma_root=gag.DEFAULT_SODACOMA if gag.DEFAULT_SODACOMA.is_dir() else None,
                only_styles={"frost"},
                only_sheets={0xEB},
                existing_out_dir=stale_dir,
            )
            self.assertNotEqual(rebuilt["frost.EB.lz2"], stale_lz2)
            self.assertEqual(rebuilt["frost.EB.lz2"], (ABYSS_DIR / "frost.EB.lz2").read_bytes())
            self.assertEqual(rebuilt["frost.E9.lz2"], (ABYSS_DIR / "frost.E9.lz2").read_bytes())
            self.assertEqual(rebuilt["frost.00.lz2"], (ABYSS_DIR / "frost.00.lz2").read_bytes())


class AbyssGbcCompiled65816Tests(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str]
    _lib: C.CDLL
    _rom: bytes
    _labels: dict[str, int]
    _styles: list[dict]
    _coverage: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="oos-abyss-65816-")
        base = Path(cls._tmpdir.name)
        cls._lib = _build_cpu_lib(base)
        cls._rom, cls._labels = _assemble_real_abyss_module(base / "asm")
        _, _, cls._styles, _ = gag.load_styles_config(ABYSS_DIR / "styles.json")
        cls._coverage = json.loads((ABYSS_DIR / "coverage.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def _new_fixture(self) -> Fixture:
        return Fixture(self._lib, self._rom, self._labels)

    def test_bank_5a_and_5b_headroom_no_overflow(self) -> None:
        bank5a_syms = [(name, addr) for name, addr in self._labels.items() if (addr >> 16) == 0x5A]
        abyss_5b_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x5B and name.startswith("AbyssGbc_")
        ]
        glacia_5b_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x5B and name.startswith("GlaciaCave_")
        ]
        bank56_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x56 and name.startswith("AbyssGbc_")
        ]
        bank72_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x72 and name.startswith("AbyssGbc_")
        ]
        bank7c_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x7C and name.startswith("AbyssGbc_")
        ]
        bank7d_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x7D and name.startswith("AbyssGbc_")
        ]
        bank5e_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x5E and name.startswith("AbyssGbc_")
        ]
        bank41_syms = [
            (name, addr) for name, addr in self._labels.items()
            if (addr >> 16) == 0x41 and name.startswith("AbyssGbc_")
        ]
        bank6d_syms = [(name, addr) for name, addr in self._labels.items() if (addr >> 16) == 0x6D]
        self.assertTrue(bank5a_syms, "Expected Bank $5A symbols")
        self.assertTrue(abyss_5b_syms, "Expected Bank $5B AbyssGbc symbols")
        self.assertTrue(glacia_5b_syms, "Expected Bank $5B GlaciaCave symbols")
        self.assertTrue(bank56_syms, "Expected Bank $56 upper-tail AbyssGbc symbols")
        self.assertEqual(bank6d_syms, [], "AbyssGbc must never allocate in Bank $6D")
        self.assertLess(max(addr for _, addr in bank5a_syms), 0x5B0000)
        self.assertLess(max(addr for _, addr in abyss_5b_syms), 0x5BEE00)
        self.assertGreaterEqual(min(addr for _, addr in glacia_5b_syms), 0x5BEE00)
        self.assertLess(max(addr for _, addr in glacia_5b_syms), 0x5C0000)
        self.assertGreaterEqual(min(addr for _, addr in bank56_syms), gag.BANK56_START)
        self.assertLess(max(addr for _, addr in bank56_syms), gag.BANK56_END)
        if bank72_syms:
            self.assertGreaterEqual(min(addr for _, addr in bank72_syms), gag.BANK72_START)
            self.assertLess(max(addr for _, addr in bank72_syms), gag.BANK72_END)
        if bank7c_syms:
            self.assertGreaterEqual(min(addr for _, addr in bank7c_syms), gag.BANK7C_START)
            self.assertLess(max(addr for _, addr in bank7c_syms), gag.BANK7C_END)
        if bank7d_syms:
            self.assertGreaterEqual(min(addr for _, addr in bank7d_syms), gag.BANK7D_START)
            self.assertLess(max(addr for _, addr in bank7d_syms), gag.BANK7D_END)
        if bank5e_syms:
            self.assertGreaterEqual(min(addr for _, addr in bank5e_syms), gag.BANK5E_START)
            self.assertLess(max(addr for _, addr in bank5e_syms), gag.BANK5E_END)
        if bank41_syms:
            self.assertGreaterEqual(min(addr for _, addr in bank41_syms), gag.BANK41_START)
            self.assertLess(max(addr for _, addr in bank41_syms), gag.BANK41_END)
        metrics = self._coverage["bank_metrics"]
        self.assertLessEqual(metrics["bank5a_stream_bytes"], metrics["bank5a_stream_budget"])
        self.assertLessEqual(metrics["bank5b_stream_bytes"], gag.BANK5B_CAPACITY)
        self.assertLessEqual(metrics["bank56_stream_bytes"], gag.BANK56_CAPACITY)
        self.assertLessEqual(metrics.get("bank72_stream_bytes", 0), gag.BANK72_CAPACITY)
        self.assertLessEqual(metrics.get("bank7c_stream_bytes", 0), gag.BANK7C_CAPACITY)
        self.assertLessEqual(metrics.get("bank7d_stream_bytes", 0), gag.BANK7D_CAPACITY)
        self.assertLessEqual(metrics.get("bank5e_stream_bytes", 0), gag.BANK5E_CAPACITY)
        self.assertLessEqual(metrics.get("bank41_stream_bytes", 0), gag.BANK41_CAPACITY)
        tail_free = (
            metrics["bank56_free_bytes"]
            + metrics.get("bank72_free_bytes", 0)
            + metrics.get("bank7c_free_bytes", 0)
            + metrics.get("bank7d_free_bytes", 0)
            + metrics.get("bank5e_free_bytes", 0)
            + metrics.get("bank41_free_bytes", 0)
        )
        self.assertGreater(tail_free, 512)

    def test_every_styled_room_activates_gbc_sheets_and_palettes_in_abyss(self) -> None:
        f = self._new_fixture()
        try:
            for sid, style in enumerate(self._styles, 1):
                sname = style["name"]
                centry = self._coverage["styles"][sname]
                expected_pal = [int(w, 16) for w in centry["palette_words"]]
                remapped_sheets = [
                    int(shex, 16)
                    for shex, sinfo in centry["sheets"].items()
                    if isinstance(sinfo, dict) and sinfo.get("remapped", True)
                ]
                passthrough_sheets = [
                    int(shex, 16)
                    for shex, sinfo in centry["sheets"].items()
                    if isinstance(sinfo, dict) and not sinfo.get("remapped", True)
                ]
                rooms = style["rooms"] + style["more_rooms"]

                for room in rooms:
                    with self.subTest(style=sname, room=f"0x{room:03X}"):
                        f.put(0x001B, 0x01)
                        f.put(0x7EF3CA, 0x40)  # Eon Abyss
                        f.put(0x00A0, room & 0xFF)
                        f.put(0x00A1, (room >> 8) & 0xFF)

                        # 1. AbyssGbc_GetStyle returns exact style ID
                        _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                        self.assertEqual(f.cpu.a & 0xFF, sid)

                        # 2. AbyssGbc_RemapBg remaps every modified sheet for this style
                        for sheet in remapped_sheets:
                            sinfo = centry["sheets"][f"{sheet:02X}"]
                            stem = sinfo.get("stream", f"{sname}.{sheet:02X}")
                            f.put(0x00C8, 0x11)
                            f.put(0x00C9, 0x22)
                            f.put(0x00CA, 0x33)
                            _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=sheet)
                            got_ptr = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                            expected_ptr = self._labels[f"AbyssGbc_{stem.replace('.', '_')}"]
                            self.assertEqual(got_ptr, expected_ptr)
                            self.assertEqual(f.cpu.x, sheet)

                        # 3. Slot 7 ($0F) loads E6 prop sheet in $14B/$14D, custom chest/arch sheet in $14C
                        #    (verified in loop 2 above), and stays vanilla elsewhere; passthrough sheets stay vanilla.
                        check_vanilla = ([0x0F] if 0x0F not in remapped_sheets else []) + passthrough_sheets
                        for sheet in check_vanilla:
                            f.put(0x00C8, 0x44)
                            f.put(0x00C9, 0x55)
                            f.put(0x00CA, 0x66)
                            _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=sheet)
                            got_ptr = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                            expected_unchanged = 0x44A000 if (sheet == 0x0F and room in (0x14B, 0x14D)) else 0x665544
                            self.assertEqual(got_ptr, expected_unchanged)
                            self.assertEqual(f.cpu.x, sheet)

                        # 4. AbyssGbc_PalWrap overwrites aux BG rows 2-7 with style palette
                        f.put(0x0AA8, 0x00)
                        f.put(0x0AA9, 0x00)
                        f.put(0x0010, 0x07)
                        f.put(0x0011, 0x00)
                        f.put(0x7EC005, 0x00)
                        f.put(0x7F5409, 0x00)
                        f.put(0x027F, 0xA5)  # Gust Jar !GustJarFlags sentinel must stay untouched
                        _run_call(f, "AbyssGbc_PalWrap", long_return=True, m8=True, x8=True)
                        self.assertEqual(f.get(0x7F5409), sid)
                        self.assertEqual(f.get(0x027F), 0xA5, "AbyssGbc_PalWrap must not clobber Gust Jar $027F")
                        got_words = []
                        for row in range(6):
                            base_addr = 0x7EC342 + row * 0x20
                            for col in range(15):
                                lo = f.get(base_addr + col * 2)
                                hi = f.get(base_addr + col * 2 + 1)
                                got_words.append(lo | (hi << 8))
                        self.assertEqual(got_words, expected_pal)
        finally:
            f.close()

    def test_shared_and_new_rooms_stay_vanilla_snes_outside_abyss(self) -> None:
        test_rooms = sorted(set(SHARED_KALYXO_ABYSS_ROOMS) | {0x002, 0x00F, 0x0F4, 0x014, 0x08C, 0x0D0, 0x111, 0x116})
        # Non-Abyss states: Kalyxo LW ($00), Special OW ($80), arbitrary non-$40 ($C0), and Outdoors ($1B=0)
        non_abyss_states = [
            ("kalyxo_lw", 0x01, 0x00),
            ("special_ow", 0x01, 0x80),
            ("other_world_flag", 0x01, 0xC0),
            ("abyss_outdoors", 0x00, 0x40),
        ]
        f = self._new_fixture()
        try:
            for label, indoor, world_flag in non_abyss_states:
                for room in test_rooms:
                    with self.subTest(state=label, room=f"0x{room:03X}"):
                        f.put(0x001B, indoor)
                        f.put(0x7EF3CA, world_flag)
                        f.put(0x00A0, room & 0xFF)
                        f.put(0x00A1, (room >> 8) & 0xFF)

                        _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                        self.assertEqual(f.cpu.a & 0xFF, 0)

                        # Test static and animated sheets commonly remapped across styles
                        for sheet in (0x01, 0x03, 0x07, 0x0B, 0x10, 0x12, 0x13, 0x5C, 0x5D, 0x5E, 0x5F):
                            f.put(0x00C8, 0xAA)
                            f.put(0x00C9, 0xBB)
                            f.put(0x00CA, 0xCC)
                            _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=sheet)
                            got_ptr = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                            self.assertEqual(got_ptr, 0xCCBBAA)

                        # PalWrap keeps vanilla sentinel $2468 untouched across all 6 BG rows
                        f.put(0x0AA8, 0x00)
                        f.put(0x0AA9, 0x00)
                        f.put(0x0010, 0x07)
                        f.put(0x0011, 0x00)
                        f.put(0x7F5409, 0x00)
                        f.put(0x027F, 0x5A)
                        _run_call(f, "AbyssGbc_PalWrap", long_return=True, m8=True, x8=True)
                        self.assertEqual(f.get(0x7F5409), 0)
                        self.assertEqual(f.get(0x027F), 0x5A)
                        for row in range(6):
                            base_addr = 0x7EC342 + row * 0x20
                            for col in range(15):
                                word = f.get(base_addr + col * 2) | (f.get(base_addr + col * 2 + 1) << 8)
                                self.assertEqual(word, 0x2468)
        finally:
            f.close()

    def test_unstyled_and_out_of_range_rooms_stay_vanilla_even_in_abyss(self) -> None:
        f = self._new_fixture()
        try:
            for room in (0x001, 0x053, 0x073, 0x0CA, 0x111, 0x128, 0x01FF):
                with self.subTest(room=f"0x{room:03X}"):
                    f.put(0x001B, 0x01)
                    f.put(0x7EF3CA, 0x40)
                    f.put(0x00A0, room & 0xFF)
                    f.put(0x00A1, (room >> 8) & 0xFF)
                    _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                    self.assertEqual(f.cpu.a & 0xFF, 0)
                    f.put(0x00C8, 0x12)
                    f.put(0x00C9, 0x34)
                    f.put(0x00CA, 0x56)
                    _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=0x01)
                    self.assertEqual(f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16), 0x563412)
        finally:
            f.close()

    def test_full_load_sync_style_and_door_scroll_palette_copy(self) -> None:
        style_ids = {s["name"]: i for i, s in enumerate(self._styles, 1)}
        volcanic_id = style_ids["volcanic"]
        cave_id = style_ids["cave"]
        f = self._new_fixture()
        try:
            # 1. AbyssGbc_FullLoadEntry records volcanic style for room $014
            #    without clobbering Gust Jar WRAM ($027E/$027F).
            f.put(0x001B, 0x01)
            f.put(0x7EF3CA, 0x40)
            f.put(0x00A0, 0x14)
            f.put(0x00A1, 0x00)
            f.put(0x7F5408, 0x00)
            f.put(0x027E, 0xCC)
            f.put(0x027F, 0x33)
            _run_call(f, "AbyssGbc_FullLoadEntry", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x7F5408), volcanic_id)
            self.assertEqual(f.get(0x027E), 0xCC, "AbyssGbc_FullLoadEntry must not clobber Gust Jar $027E")
            self.assertEqual(f.get(0x027F), 0x33, "AbyssGbc_FullLoadEntry must not clobber Gust Jar $027F")

            # 2. Same-style transition ($014 -> $023, both volcanic): SyncStyle skips reload
            f.put(0x00A0, 0x23)
            f.put(0x00A1, 0x00)
            f.put(0x0013, 0x0F)
            f.put(0x0270, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x0270), 0x00, "Same-style transition must not force-blank reload")
            self.assertEqual(f.get(0x0013), 0x0F)
            self.assertEqual(f.get(0x7F5408), volcanic_id)
            self.assertEqual(f.get(0x027E), 0xCC)

            # 3. Cross-style transition (volcanic -> cave, room $0D0): SyncStyle reloads and restores $13
            f.put(0x00A0, 0xD0)
            f.put(0x00A1, 0x00)
            f.put(0x0013, 0x0F)
            f.put(0x0270, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x0270), 0x5A, "Cross-style transition must invoke full BG reload")
            self.assertEqual(f.get(0x0013), 0x0F, "Brightness $13 must be restored after reload")
            self.assertEqual(f.get(0x7F5408), cave_id, "!AbyssGbc_LoadedStyle must update to cave")
            self.assertEqual(f.get(0x027E), 0xCC)

            # 4. Door scroll across style boundary copies aux ($7EC342) -> main ($7EC542) and sets $15
            f.put(0x0010, 0x07)  # Dungeon module
            f.put(0x0011, 0x02)  # Door scroll submodule
            f.put(0x7EC005, 0x00)
            f.put(0x0AA8, 0x00)
            f.put(0x0AA9, 0x00)
            f.put(0x0015, 0x00)
            f.put(0x7F5409, volcanic_id)  # Previous palette was volcanic, now entering cave
            for off in range(0x42, 0x100, 2):
                f.put(0x7EC500 + off, 0x00)
                f.put(0x7EC500 + off + 1, 0x00)
            _run_call(f, "AbyssGbc_PalWrap", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), cave_id)
            self.assertEqual(f.get(0x027F), 0x33)
            self.assertEqual(f.get(0x0015), 0x01)
            expected_cave_first = int(self._coverage["styles"]["cave"]["palette_words"][0], 16)
            live_first = f.get(0x7EC542) | (f.get(0x7EC543) << 8)
            self.assertEqual(live_first, expected_cave_first)

            # 5. Cross-style transition into FOS frost b10 ($08C, blockset 10) refreshes $5F anim sheet
            frost_id = style_ids["frost"]
            f.put(0x00A0, 0x8C)
            f.put(0x00A1, 0x00)
            f.put(0x0AA1, 10)
            f.put(0x0013, 0x0F)
            f.put(0x0270, 0x00)
            f.put(0x0271, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x0270), 0x5A)
            self.assertEqual(f.get(0x0271), 0x5F, "Cross-style transition to $08C b10 must refresh $5F anim")
            self.assertEqual(f.get(0x7F5408), frost_id)
        finally:
            f.close()

    def test_d5_glacia_caves_81_and_estate_82_remap_and_sync(self) -> None:
        estate_rooms = (0x0AC, 0x0AD, 0x0BB, 0x0BC, 0x0BD, 0x0CB, 0x0CC, 0x0DB, 0x0DC)
        b1_blue_rooms = (0x0AE, 0x0AF, 0x0BE, 0x0BF, 0x0CD, 0x0CE, 0x0CF, 0x0DD)
        b2_red_rooms = (0x09E, 0x09F)
        f = self._new_fixture()
        try:
            for room in estate_rooms:
                f.put(0x001B, 0x01)
                f.put(0x7EF3CA, 0x00)
                f.put(0x00A0, room & 0xFF)
                f.put(0x00A1, 0x00)
                _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x82, f"Estate room ${room:03X} must be $82")

                for sheet, label in (
                    (0x61, "GlaciaEstate_Slot0_61"),
                    (0x14, "GlaciaEstate_Slot2_14"),
                    (0x27, "GlaciaEstate_Slot5_27"),
                ):
                    f.put(0x00C8, 0x11); f.put(0x00C9, 0x22); f.put(0x00CA, 0x33)
                    _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=sheet)
                    got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                    self.assertEqual(got, self._labels[label])
                    self.assertEqual(f.cpu.x, sheet)

                # $5D anim sheet must stay vanilla in Estate rooms ($82)
                f.put(0x00C8, 0xAA); f.put(0x00C9, 0xBB); f.put(0x00CA, 0xCC)
                _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=0x5D)
                self.assertEqual(f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16), 0xCCBBAA)

            for expected_style, group in ((0x81, b1_blue_rooms), (0x89, b2_red_rooms)):
                for room in group:
                    f.put(0x001B, 0x01)
                    f.put(0x7EF3CA, 0x00)
                    f.put(0x00A0, room & 0xFF)
                    f.put(0x00A1, 0x00)
                    _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                    self.assertEqual(f.cpu.a & 0xFF, expected_style, f"Cave room ${room:03X} must be ${expected_style:02X}")
                    for sheet, label in (
                        (0x61, "GlaciaCave_Slot0_61"),
                        (0x14, "GlaciaCave_Slot2_14"),
                        (0x27, "GlaciaCave_Slot5_27"),
                        (0x5D, "GlaciaCave_Anim_5D"),
                    ):
                        f.put(0x00C8, 0x11); f.put(0x00C9, 0x22); f.put(0x00CA, 0x33)
                        _run_call(f, "AbyssGbc_RemapBg", long_return=True, m8=True, x8=False, x=sheet)
                        self.assertEqual(f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16), self._labels[label])

            # High-byte $01DB must stay unstyled ($00)
            f.put(0x00A0, 0xDB); f.put(0x00A1, 0x01)
            _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x00)

            # Door transition $CC ($82 Estate) <-> $DD ($81 Blue) <-> $9E ($89 Red) reloads BG & refreshes $5D
            f.put(0x00A1, 0x00)
            f.put(0x00A0, 0xCC)
            f.put(0x7F5408, 0x00)
            _run_call(f, "AbyssGbc_FullLoadEntry", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x7F5408), 0x82)

            f.put(0x00A0, 0xDD)
            f.put(0x0013, 0x0F)
            f.put(0x0AA1, 0x00)
            f.put(0x0270, 0x00)
            f.put(0x0271, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x0270), 0x5A)
            self.assertEqual(f.get(0x0271), 0x5D)
            self.assertEqual(f.get(0x0013), 0x0F)
            self.assertEqual(f.get(0x7F5408), 0x81)

            f.put(0x00A0, 0x9E)
            f.put(0x0270, 0x00)
            f.put(0x0271, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x7F5408), 0x89)

            f.put(0x00A0, 0xCC)
            f.put(0x0270, 0x00)
            f.put(0x0271, 0x00)
            _run_call(f, "AbyssGbc_SyncStyle", long_return=True, m8=True, x8=True)
            self.assertEqual(f.get(0x0270), 0x5A)
            self.assertEqual(f.get(0x0271), 0x5D)
            self.assertEqual(f.get(0x7F5408), 0x82)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
