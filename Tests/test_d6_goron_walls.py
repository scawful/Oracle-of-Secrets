#!/usr/bin/env python3
"""Schema, art-guard, and compiled 65816 CPU tests for D6 Goron Mines split walls/doors + Ash & Ochre sand."""
from __future__ import annotations

import ctypes as C
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

from test_abyss_gbc_interiors import seed_abyss_hook_sites  # noqa: E402
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import audit_wall_kit_combos as aw  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402

PROFILES_DIR = ROOT / "Dungeons" / "Data" / "wall_profiles"
KITS_DIR = ROOT / "Dungeons" / "Data" / "kits"
WALLSEL_BUFFER = 0x7E1EA9
D6_F1_ROOMS = (0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099)
D6_LOWER_ROOMS = (0x069, 0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA)
D6_EXCLUDED_ROOM = 0x080
D6_SAND_WORDS = ["$25B0", "$2DF2", "$3634", "$3A77"]

LAKESNES_CANDIDATES = [
    Path(os.environ["LAKESNES_DIR"]) if "LAKESNES_DIR" in os.environ else None,
    ROOT.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
]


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


def _assemble_d6_full_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Compile Core/gfx_sheet_table + wall_profile_selector + wall_profile_gfx + abyss_gbc_interiors."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # wall_profile_selector.asm vanilla hook assertions
    image[_snes_to_pc(0x018979):_snes_to_pc(0x01897E)] = bytes([0xBF, 0x00, 0x80, 0x01, 0xAA])
    image[_snes_to_pc(0x0189AE):_snes_to_pc(0x0189B3)] = bytes([0xBF, 0xF0, 0x83, 0x01, 0xAA])
    image[_snes_to_pc(0x00E636):_snes_to_pc(0x00E63C)] = bytes([0xA6, 0x0F, 0xE0, 0x04, 0xB0, 0xF7])
    struct.pack_into("<I", image, _snes_to_pc(0x00DF1A), 0x02857EA9)
    image[_snes_to_pc(0x0E97F5):_snes_to_pc(0x0E97FD)] = bytes([0xBF, 0x19, 0x97, 0x0E, 0x9F, 0xC0, 0xFE, 0x7E])
    image[_snes_to_pc(0x01B641):_snes_to_pc(0x01B647)] = bytes([0xC8, 0xB7, 0x0D, 0x8D, 0xA2, 0x0A])
    image[_snes_to_pc(0x028E1D):_snes_to_pc(0x028E24)] = bytes([0xA9, 0x0A, 0x85, 0x17, 0x8D, 0x10, 0x07])
    # beach_table_rock.asm vanilla hook assertion (included by kits.asm)
    struct.pack_into("<I", image, _snes_to_pc(0x0193FF), 0x0E85B2A5)

    # Vanilla sub1 / sub2 word-table offsets
    for obj in range(0xF8):
        struct.pack_into("<H", image, _snes_to_pc(0x018000) + obj * 2, 0x1000 + obj * 2)
    for obj in range(0x40):
        struct.pack_into("<H", image, _snes_to_pc(0x0183F0) + obj * 2, 0x2000 + obj * 2)

    # Vanilla UnderworldTileTypes table ($0E9719 read3($0E97F6))
    for i in range(0x200):
        image[_snes_to_pc(0x0E9719) + i] = (0xA0 + (i & 0x1F)) & 0xFF
    struct.pack_into("<I", image, _snes_to_pc(0x0E97F5), 0x0E9719BF & 0xFFFFFFFF)
    image[_snes_to_pc(0x0E97F5)] = 0xBF
    image[_snes_to_pc(0x0E97F6)] = 0x19
    image[_snes_to_pc(0x0E97F7)] = 0x97
    image[_snes_to_pc(0x0E97F8)] = 0x0E
    image[_snes_to_pc(0x0E97F9)] = 0x9F
    image[_snes_to_pc(0x0E97FA)] = 0xC0
    image[_snes_to_pc(0x0E97FB)] = 0xFE
    image[_snes_to_pc(0x0E97FC)] = 0x7E

    # Private blockset rows + private palette offsets asserted by kits.asm
    for r, vb in gw.PRIVATE_ROWS.items():
        row_pc = _snes_to_pc(gw.AA2_ROWS + r * 4)
        image[row_pc:row_pc + 4] = bytes(vb)
    for pid, off in gw.PRIVATE_PALETTES.items():
        struct.pack_into("<H", image, _snes_to_pc(gw.PAL_INDEX + pid), off)

    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])

    # Vanilla GfxSheet pointer tables ($00CF80, $00D05F, $00D13E)
    for sid in range(0xDF):
        addr = 0x108000 + sid * 0x100
        image[_snes_to_pc(0x00CF80) + sid] = (addr >> 16) & 0xFF
        image[_snes_to_pc(0x00D05F) + sid] = (addr >> 8) & 0xFF
        image[_snes_to_pc(0x00D13E) + sid] = addr & 0xFF

    # Vanilla palette index ($1BEC4B..$1BEC72) + base palette $0E ($1BDC20) words
    for idx, off in ((0, 0x0000), (2, 0x00B4), (4, 0x0168), (8, 0x02D0), (10, 0x0384),
                     (14, 0x04EC), (16, 0x05A0), (22, 0x07BC), (24, 0x0870), (26, 0x0924),
                     (34, 0x0BF4), (36, 0x0CA8), (38, 0x0D5C)):
        struct.pack_into("<H", image, _snes_to_pc(0x1BEC4B + idx), off)
    for i in range(90):
        struct.pack_into("<H", image, _snes_to_pc(0x1BDC20) + i * 2, 0x3100 + i)

    profiles, _, room_profile, _ = gw.load_config()
    pid_of = {p["name"]: p["id"] for p in profiles}
    kits = gw.load_kits()

    pal_set_for_pid = {
        0x02: 0, 0x08: 1, 0x0E: 2, 0x10: 3, 0x0A: 4, 0x16: 5, 0x18: 6, 0x00: 7,
    }
    for k in kits:
        pal_src = k.get("palette") or k.get("_inherited_palette") or k.get("expanded_palette")
        if pal_src is None:
            continue
        cp = gw.hx(pal_src["copy_of"])
        cp_off = gw.hx(pal_src["copy_offset"])
        if cp not in pal_set_for_pid:
            pal_set_for_pid[cp] = max(pal_set_for_pid.values()) + 1
        struct.pack_into("<H", image, _snes_to_pc(gw.PAL_INDEX + cp), cp_off)
        if cp != 0x0E:
            for i in range(90):
                struct.pack_into("<H", image, _snes_to_pc(gw.PAL_DATA + cp_off) + i * 2, ((cp << 8) & 0x7F00) + i)

    routed_kits = [
        k for k in kits
        if k["_row"] is not None or k.get("palette") or k.get("share_row_kit") or (k.get("sync_style") is not None and k.get("sheets"))
    ]
    room_hdr_reqs: dict[int, tuple[int | None, int | None]] = {}
    for k in routed_kits:
        sk = k.get("_shared_kit")
        base_bs = gw.hx(k.get("base_blockset") or (sk.get("base_blockset") if sk else None))
        pal_src = k.get("palette") or k.get("_inherited_palette") or k.get("expanded_palette")
        base_pal = gw.hx(pal_src["copy_of"]) if pal_src else None
        if k["_row"] is not None or k.get("sheets"):
            for s in k.get("sheets") or []:
                slot = int(s["slot"])
                cp = gw.hx(s["copy_of"])
                if slot < 3 and base_bs in gw.MAIN_GROUP_REWRITES:
                    image[_snes_to_pc(gw.MAIN_GROUPS + base_bs * 8 + slot)] = gw.MAIN_GROUP_REWRITES[base_bs][0][slot]
                elif slot < 3:
                    image[_snes_to_pc(gw.MAIN_GROUPS + base_bs * 8 + slot)] = cp
                else:
                    image[_snes_to_pc(gw.AA2_ROWS + base_bs * 4 + (slot - 3))] = cp
        pid = pid_of[k["profile"]]
        req_bs = base_bs if (k["_row"] is not None or sk is not None or k.get("sheets")) else None
        for r in range(gw.ROOM_COUNT):
            if room_profile[r] == pid:
                room_hdr_reqs[r] = (req_bs, base_pal)

    for k in kits:
        for rs in k.get("room_sheets") or []:
            r = gw.hx(rs["room"])
            bs = gw.hx(k["base_blockset"])
            rf = gw.hx(rs["remap_from"])
            slot = int(rs["slot"])
            image[_snes_to_pc(gw.AA2_ROWS + bs * 4 + (slot - 3))] = rf
            _, prev_pal = room_hdr_reqs.get(r, (None, None))
            room_hdr_reqs[r] = (bs, prev_pal)

    for pid, ps in pal_set_for_pid.items():
        image[_snes_to_pc(0x0ED460) + ps * 4] = pid

    for r in range(gw.ROOM_COUNT):
        hdr_off = 0x8400 + r * 4
        if r >= gw.OOSR2_ROOM_BASE:
            struct.pack_into("<H", image, _snes_to_pc(0x22FE00) + (r - gw.OOSR2_ROOM_BASE) * 2, hdr_off)
        else:
            struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_off)
        req_bs, req_pal = room_hdr_reqs.get(r, (None, None))
        blk = req_bs if req_bs is not None else 0x01
        ps = pal_set_for_pid[req_pal] if req_pal is not None else pal_set_for_pid[0x02]
        image[_snes_to_pc(0x220000 | hdr_off) + 1] = ps
        image[_snes_to_pc(0x220000 | hdr_off) + 2] = blk

    seed_abyss_hook_sites(image)

    # estate_door_frames.asm vanilla hook assertions (included by abyss_gbc_interiors.asm)
    for site, target in (
        (0x01A97F, 0x01A968),
        (0x01AAD2, 0x01AABB),
        (0x01AB94, 0x01AB78),
        (0x01AC36, 0x01AC1A),
        (0x01FB06, 0x01FAE9),
        (0x01FBBD, 0x01FBA0),
        (0x01FC7B, 0x01FC57),
        (0x01FD39, 0x01FD15),
    ):
        disp = (target - (site + 4)) & 0xFF
        image[_snes_to_pc(site):_snes_to_pc(site) + 4] = bytes([0xC6, 0x0E, 0xD0, disp])

    image[_snes_to_pc(0x0187EE):_snes_to_pc(0x0187F4)] = bytes([0xA2, 0x1E, 0x00, 0x9C, 0x60, 0x04])
    image[_snes_to_pc(0x01B967):_snes_to_pc(0x01B96C)] = bytes([0xC2, 0x30, 0xAE, 0x32, 0x04])
    image[_snes_to_pc(0x01A9DB):_snes_to_pc(0x01A9E4)] = bytes([0xA0, 0x56, 0x26, 0xA9, 0x0A, 0x00, 0x4C, 0xA2, 0x9D])
    image[_snes_to_pc(0x01A563):_snes_to_pc(0x01A569)] = bytes([0xA9, 0x04, 0x00, 0x20, 0x80, 0x8D])
    image[_snes_to_pc(0x01A583)] = 0x60

    rom_path = folder / "d6_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        f'incsrc "{(ROOT / "Config" / "feature_flags.asm").as_posix()}"\n'
        "!DISABLE_SPRITES = 0\n"
        "!DISABLE_DUNGEON = 0\n"
        "org $2C8E00 : RoomState_TestRoom_Long: CLC : RTL\n"
        "!SHRINE_POWER_LAVA_ANIM = 0\n"
        f"WallSel_Buffer = ${WALLSEL_BUFFER:06X}\n"
        "Dungeon_LoadCustomTileAttr = $0E9430\n"
        "SourceGlobalSheet_E6_w3 = $44A000\n"
        "MinishVillage_Sheet58 = $44A000\n"
        "org $0E9430 : RTL\n"
        "org $0E9500\n"
        "Dodongo_LoadLavaPalette: RTL\n"
        "Oracle_EonOwl_ArrivalSheet: RTL\n"
        "Oracle_AbyssGbc_SprTail: LDA.b $02 : PLD : REP #$10 : PLX : PLP : RTL\n"
        "Oracle_RoomState_TestRoom_Long: CLC : RTL\n"
        "org $1BEE79\n"
        "VanillaPalLoad:\n"
        "  REP #$30\n"
        "  LDA.l $7E0AA8 : CLC : ADC.w #$0042 : TAX\n"
        "  LDA.w #$0005 : STA.b $08\n"
        ".vrow:\n"
        "  PHX : LDA.w #$000E : STA.b $06\n"
        ".vcol:\n"
        "  LDA.w #$2468 : STA.l $7EC300,X : INX #2 : DEC.b $06 : BPL .vcol\n"
        "  PLA : CLC : ADC.w #$0020 : TAX : DEC.b $08 : BPL .vrow\n"
        "  SEP #$30 : RTL\n"
        "org $00E221 : SEP #$30 : PLB : RTL\n"
        "org $00D337 : RTL\n"
        "org $02811E : db $5D, $5D, $5D, $5D, $5D, $5D, $5D, $5F\n"
        "namespace Oracle\n"
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_selector.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "abyss_gbc_interiors.asm").as_posix()}"\n'
        "namespace off\n"
        f'incsrc "{(ROOT / "Core" / "gfx_sheet_table.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_gfx.asm").as_posix()}"\n',
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            "asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
            f"-I{ROOT.as_posix()}", str(asm_path), str(rom_path),
        ],
        capture_output=True, text=True, cwd=ROOT,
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
    f: Fixture, entry: str, *, long_return: bool = True,
    m8: bool = True, x8: bool = True, a: int = 0, x: int = 0, y: int = 0,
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


class D6GoronSchemaAndDataTests(unittest.TestCase):
    def test_partition_guardrails_and_zero_global_sheets(self) -> None:
        cfg = json.loads((PROFILES_DIR / "wall_profiles.json").read_text())
        groups = {g["name"]: g for g in cfg["groups"]}
        self.assertEqual(groups["d6_goron_f1"]["profile"], "d6_goron_timber")
        self.assertEqual([int(r, 16) for r in groups["d6_goron_f1"]["rooms"]], list(D6_F1_ROOMS))
        self.assertEqual(groups["d6_goron_lower"]["profile"], "d6_goron_faceted")
        self.assertEqual([int(r, 16) for r in groups["d6_goron_lower"]["rooms"]], list(D6_LOWER_ROOMS))

        d6_grouped = {int(r, 16) for r in groups["d6_goron_f1"]["rooms"] + groups["d6_goron_lower"]["rooms"]}
        all_grouped = {int(r, 16) for g in cfg["groups"] for r in g["rooms"]}
        self.assertNotIn(D6_EXCLUDED_ROOM, d6_grouped)
        self.assertNotIn(0x105, d6_grouped)
        self.assertNotIn(0x115, d6_grouped)
        self.assertIn(0x105, {int(r, 16) for r in groups["zora_jabu_chambers"]["rooms"]})
        self.assertIn(0x115, {int(r, 16) for r in groups["kalyxo_regional_caves_p02"]["rooms"]})
        self.assertNotIn(0x129, all_grouped)
        self.assertNotIn("mc_earth_boulders", (PROFILES_DIR / "wall_profiles.json").read_text())

        f1_kit = json.loads((KITS_DIR / "d6_goron_timber.kit.json").read_text())
        lo_kit = json.loads((KITS_DIR / "d6_goron_faceted.kit.json").read_text())
        for kit, ledges in (
            (f1_kit, (("0E9", "0x28"), ("0EA", "0x28"), ("0EB", "0x2A"), ("0F5", "0x2A"))),
            (lo_kit, (("0D3", "0x28"), ("0D4", "0x28"), ("0D5", "0x2A"), ("0D6", "0x2A"))),
        ):
            self.assertEqual(kit["stream_bank"], "0x63")
            slots = [s["slot"] for s in kit["sheets"]]
            self.assertEqual(slots, [0, 1, 2, 3, 5], f"Slot 6/4 must stay untouched in {kit['kit']}")
            self.assertTrue(all(s["sheet"] is None and s["remap_from"] for s in kit["sheets"]))
            for ch, tt in ledges:
                self.assertEqual(kit["tile_types"][ch], tt)

        self.assertEqual(f1_kit["private_row"], "0x19")
        self.assertEqual(f1_kit["sync_style"], "0x83")
        self.assertEqual(f1_kit["palette"]["id"], "0x1A")
        self.assertEqual(f1_kit["palette"]["splices"][-2], {"first": 68, "words": D6_SAND_WORDS})

        self.assertEqual(lo_kit["private_row"], "0x1A")
        self.assertEqual(lo_kit["sync_style"], "0x84")
        self.assertIsNone(lo_kit["palette"])
        self.assertEqual(lo_kit["expanded_palette"]["copy_of"], "0x0E")
        self.assertEqual(lo_kit["expanded_palette"]["splices"][-2], {"first": 68, "words": D6_SAND_WORDS})

        # Walkable 0x00 inner wall-lips (e625641d), crumble char exclusion, carpet trim, and cart_stop.bin
        f1_words = json.loads((PROFILES_DIR / "d6_goron_timber.words.json").read_text())["classes"]
        lo_words = json.loads((PROFILES_DIR / "d6_goron_faceted.words.json").read_text())["classes"]
        lip_slots = (
            ("001", (3, 7)), ("002", (0, 4)), ("061", (3, 7)),
            ("100", (15,)), ("101", (12,)), ("102", (3,)), ("103", (0,)),
            ("104", (3, 7, 11, 12, 13, 14, 15)),
            ("105", (0, 4, 8, 12, 13, 14, 15)),
            ("106", (0, 1, 2, 3, 7, 11, 15)),
            ("107", (0, 1, 2, 3, 4, 8, 12)),
        )
        for kit, wmap in ((f1_kit, f1_words), (lo_kit, lo_words)):
            for crumble_ch in ("062", "063", "0CC", "0CD", "0DC", "0DD"):
                self.assertNotIn(crumble_ch, kit["in_place"], kit["kit"])
            for trim_id in ("034", "071"):
                self.assertEqual(wmap[trim_id], ["$1573"])
            lip_chars = {
                f"{int(wmap[cid][idx][1:], 16) & 0x3FF:03X}"
                for cid, idxs in lip_slots for idx in idxs
            }
            for ch in sorted(lip_chars):
                self.assertEqual(kit["tile_types"][ch], "0x00", f"{kit['kit']} ${ch}")

        self.assertEqual(lo_kit["free_chars_left"], 2)
        for ch in ("0DF", "0EB", "0F5", "0FB"):
            self.assertIn(ch, lo_kit["in_place"])
            self.assertEqual(lo_kit["tile_types"][ch], "0x00")
        self.assertEqual(
            (ROOT / "Dungeons" / "Objects" / "Data" / "cart_stop.bin").read_bytes(),
            struct.pack("<7H", 0x8002, 0x14DF, 0x14EB, 0x8002, 0x14F5, 0x14FB, 0x0000),
        )

    def test_slot5_minecart_tracks_identical_between_f1_and_lower(self) -> None:
        # Both Slot 5 sheets derive from base $29 (0x31 tracks); only door frame tiles (cols 0..1, rows 0..3) differ.
        import sheet_codec
        g_f1 = sheet_codec.text_to_grid((KITS_DIR / "d6_goron_timber.slot5.txt").read_text())
        g_lo = sheet_codec.text_to_grid((KITS_DIR / "d6_goron_faceted.slot5.txt").read_text())
        for ty in range(4):
            for tx in range(2, 16):
                for py in range(8):
                    r = ty * 8 + py
                    self.assertEqual(
                        g_f1[r][tx * 8:(tx + 1) * 8],
                        g_lo[r][tx * 8:(tx + 1) * 8],
                        f"Non-door tile ({tx},{ty}) in Slot 5 diverged between F1 and Lower",
                    )

    def test_generators_and_combo_audit_zero_d6_errors(self) -> None:
        for script in ("Scripts/Generate/build_d6_goron_kits.py", "Scripts/Generate/gen_wall_profiles.py"):
            args = [sys.executable, str(ROOT / script)]
            if "gen_wall_profiles" in script:
                args += ["build", "--check"]
            else:
                args += ["--check"]
            res = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        sync = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/sync_yaze_editable_art.py"), "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(sync.returncode, 0, sync.stdout + sync.stderr)

        report = aw.audit_kits()
        d6_errs = [
            f for f in report["findings"]
            if f["severity"] == "error" and "d6_goron" in json.dumps(f)
        ]
        self.assertEqual(d6_errs, [], f"D6 audit errors: {d6_errs}")


class D6GoronCompiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-d6-cpu-")
        td = Path(cls._td.name)
        cls.lib = _build_cpu_lib(td)
        cls.rom, cls.labels = _assemble_d6_full_module(td)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _fixture(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def _read_words(self, f: Fixture, n_words: int) -> list[int]:
        out = []
        for i in range(n_words):
            lo = f.ram[(WALLSEL_BUFFER & 0x1FFFF) + i * 2]
            hi = f.ram[(WALLSEL_BUFFER & 0x1FFFF) + i * 2 + 1]
            out.append(lo | (hi << 8))
        return out

    def _expected_kit_palette(self, kit_path: Path, pal_section_key: str) -> list[int]:
        kit = json.loads(kit_path.read_text())
        pal_section = kit[pal_section_key]
        words = [0x3100 + i for i in range(90)]
        for sp in pal_section["splices"]:
            for i, w in enumerate(sp["words"]):
                words[sp["first"] + i] = int(w.lstrip("$"), 16)
        return words

    def test_header_sub_collision_for_f1_lower_and_controls(self) -> None:
        f1_words = {
            int(k, 16): [int(v.lstrip("$"), 16) for v in ws]
            for k, ws in json.loads((PROFILES_DIR / "d6_goron_timber.words.json").read_text())["classes"].items()
        }
        lo_words = {
            int(k, 16): [int(v.lstrip("$"), 16) for v in ws]
            for k, ws in json.loads((PROFILES_DIR / "d6_goron_faceted.words.json").read_text())["classes"].items()
        }
        f = self._fixture()
        try:
            for room in D6_F1_ROOMS + D6_LOWER_ROOMS:
                is_f1 = room in D6_F1_ROOMS
                want_row = 0x19 if is_f1 else 0x1A
                want_pal = 0x1A if is_f1 else 0x0E
                want_words = f1_words if is_f1 else lo_words
                with self.subTest(room=f"0x{room:03X}", tier="F1" if is_f1 else "Lower"):
                    # WallSel_HeaderGfx: sets $0AA2 and $0AB6
                    f.put(0x00A0, room & 0xFF)
                    f.put(0x00A1, (room >> 8) & 0xFF)
                    f.put(0x000D, 0x00)
                    f.put(0x000E, 0x80)
                    f.put(0x000F, 0x7E)
                    f.put(0x7E8002, 0x04)
                    f.put(0x0AB6, 0x0E)
                    f.put(0x0AA2, 0x04)
                    _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
                    self.assertEqual(f.get(0x0AA2), want_row)
                    self.assertEqual(f.get(0x0AB6), want_pal)

                    # WallSel_Sub1 / Sub2 sample wall, door, and carpet trim classes
                    for oid, expected in ((0x001, want_words[0x001]), (0x061, want_words[0x061]),
                                          (0x003, want_words[0x003]), (0x009, want_words[0x009]),
                                          (0x034, [0x1573]), (0x071, [0x1573])):
                        _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=oid * 2)
                        self.assertEqual(f.cpu.a, 0x8357)
                        self.assertEqual(self._read_words(f, len(expected)), expected)
                    for oid in (0x100, 0x108):
                        _run_call(f, "WallSel_Sub2", m8=False, x8=False, x=(oid & 0x3F) * 2)
                        self.assertEqual(f.cpu.a, 0x8357)
                        self.assertEqual(self._read_words(f, len(want_words[oid])), want_words[oid])

                    # WallSel_LoadTileAttr: dynamic jumpable rims $28/$2A + walkable inner wall lips $00
                    f.ram[0x1FE00:0x20000] = b"\x99" * 0x200
                    _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                    self.assertEqual(f.get(0x0AA2), want_row)
                    rim_chars = (0xE9, 0xEA, 0xEB, 0xF5) if is_f1 else (0xD3, 0xD4, 0xD5, 0xD6)
                    slope_chars = (0x64, 0x66) if is_f1 else (0x5E, 0x5F)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[0]), 0x28)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[1]), 0x28)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[2]), 0x2A)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[3]), 0x2A)
                    self.assertEqual(f.get(0x7EFE00 + slope_chars[0]), 0x18)
                    self.assertEqual(f.get(0x7EFE00 + slope_chars[1]), 0x10)
                    lip_slots = (
                        (0x001, (3, 7)), (0x002, (0, 4)), (0x061, (3, 7)),
                        (0x100, (15,)), (0x101, (12,)), (0x102, (3,)), (0x103, (0,)),
                        (0x104, (15,)), (0x105, (12,)), (0x106, (3,)), (0x107, (0,)),
                    )
                    for cid, idxs in lip_slots:
                        for idx in idxs:
                            ch = want_words[cid][idx] & 0x3FF
                            self.assertEqual(f.get(0x7EFE00 + ch), 0x00, f"0x{room:03X} ${ch:03X}")

            # Entering unported control room $0129 restores vanilla tile types & keeps header untouched;
            # ported non-D6 interiors ($0105, $0115) keep their own sync styles and never apply D6 tile attrs.
            for ctrl in (0x129,):
                f.put(0x00A0, ctrl & 0xFF)
                f.put(0x00A1, (ctrl >> 8) & 0xFF)
                f.put(0x0AA2, 0x04)
                f.put(0x0AB6, 0x0E)
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                self.assertEqual(f.get(0x7EFED3), self.rom[_snes_to_pc(0x0E9719) + 0xD3 - 0x80])
                _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=0x001 * 2)
                self.assertEqual(f.cpu.a, 0x1002)
            for ctrl, want_style in ((0x105, 0xA3), (0x115, 0x8D)):
                f.put(0x00A0, ctrl & 0xFF)
                f.put(0x00A1, (ctrl >> 8) & 0xFF)
                _run_call(f, "WallSel_GetSyncStyle", m8=True, x8=True)
                self.assertEqual(f.cpu.a & 0xFF, want_style)
                f.ram[0x1FE00:0x20000] = b"\x99" * 0x200
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                self.assertNotEqual(f.get(0x7EFED3), 0x28)
        finally:
            f.close()

    def test_remap_bg_slots_0_1_2_3_5_and_keep_slot6_and_outdoors(self) -> None:
        f = self._fixture()
        try:
            for row, kit_name in ((0x19, "d6_goron_timber"), (0x1A, "d6_goron_faceted")):
                f.put(0x001B, 0x01)
                f.put(0x0AA2, row)
                for slot, sheet in ((0, 0x02), (1, 0x03), (2, 0x12), (3, 0x09), (5, 0x29)):
                    f.put(0x00C8, 0x00)
                    f.put(0x00C9, 0x00)
                    f.put(0x00CA, 0x00)
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=sheet)
                    got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                    self.assertEqual(got, self.labels[f"WallSel_KitRemap_{kit_name}_slot{slot}"])
                    # stream_bank $63 kits may spill into WallSel tails outside bank $63
                    # (gen_wall_profiles.STREAM_BANK_RANGES[0x63], c2139256d)
                    self.assertTrue(
                        any(lo <= got < hi for lo, hi in gw.STREAM_BANK_RANGES[0x63]),
                        f"{kit_name} slot {slot} stream ${got:06X} outside stream bank $63 ranges",
                    )

                # Slot 6 ($C1) & Slot 4 ($27) stay native GfxSheet pointers
                for sheet in (0xC1, 0x27):
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=sheet)
                    got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                    self.assertEqual(got, 0x108000 + sheet * 0x100)

                # Outdoors ($1B=0) does NOT remap
                f.put(0x001B, 0x00)
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=0x09)
                got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got, 0x108000 + 0x09 * 0x100)
        finally:
            f.close()

    def test_sync_style_expanded_pal_and_floor_boundary_copy(self) -> None:
        exp_f1 = self._expected_kit_palette(KITS_DIR / "d6_goron_timber.kit.json", "palette")
        rom_f1 = [
            struct.unpack_from("<H", self.rom, _snes_to_pc(0x1BE058) + i * 2)[0]
            for i in range(90)
        ]
        self.assertEqual(rom_f1, exp_f1, "ROM Palette $1A bytes must match d6_goron_timber Ash & ochre palette")
        exp_lower = self._expected_kit_palette(KITS_DIR / "d6_goron_faceted.kit.json", "expanded_palette")

        f = self._fixture()
        try:
            # Enter F1 Rm $0098 ($1B=1, LW $7EF3CA=0)
            f.put(0x001B, 0x01)
            f.put(0x7EF3CA, 0x00)
            f.put(0x00A0, 0x98)
            f.put(0x00A1, 0x00)
            _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x83)

            f.put(0x0AA8, 0x00)
            f.put(0x0AA9, 0x00)
            f.put(0x0010, 0x07)
            f.put(0x0011, 0x00)
            f.put(0x7EC005, 0x00)
            f.put(0x7F5409, 0x00)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x83)
            # F1 uses WallSel Palette $1A directly (VanillaPalLoad writes $2468 untouched)
            self.assertEqual(f.get(0x7EC342) | (f.get(0x7EC343) << 8), 0x2468)

            # Same-floor door transition ($0098 -> $0088) keeps $15=0
            f.put(0x00A0, 0x88)
            f.put(0x0011, 0x02)
            f.put(0x0015, 0x00)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x83)
            self.assertEqual(f.get(0x0015), 0x00)

            # Floor transition F1 ($83) -> B1 Rm $00A8 ($84): loads expanded pal & copies aux->main CGRAM + INC $15
            f.put(0x00A0, 0xA8)
            f.put(0x0011, 0x02)
            f.put(0x0015, 0x00)
            _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x84)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x84)
            self.assertEqual(f.get(0x0015), 0x01)

            got_aux = []
            got_main = []
            for row in range(6):
                for col in range(15):
                    off = row * 0x20 + col * 2
                    got_aux.append(f.get(0x7EC342 + off) | (f.get(0x7EC343 + off) << 8))
                    got_main.append(f.get(0x7EC542 + off) | (f.get(0x7EC543 + off) << 8))
            self.assertEqual(got_aux, exp_lower)
            self.assertEqual(got_main, exp_lower)

            # Control rooms $001F / $0105 / $0115 return style 0 and keep vanilla sentinel $2468
            for ctrl in (0x01F, 0x105, 0x115):
                f.put(0x00A0, ctrl)
                f.put(0x0011, 0x00)
                _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x00)
                _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
                self.assertEqual(f.get(0x7F5409), 0x00)
                self.assertEqual(f.get(0x7EC342) | (f.get(0x7EC343) << 8), 0x2468)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
