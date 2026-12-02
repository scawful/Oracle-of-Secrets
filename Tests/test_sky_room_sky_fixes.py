#!/usr/bin/env python3
"""D8 sky-fill transfer and BG1 placement checks.

Models SkyRoom_Classify, SkyRoom_ArmLayer and the two-pass BG1 fill in
Dungeons/sky_room_sky.asm. The model is pinned to the source lists, the
subscreen table and the cloud lattice, so a drift in those bytes fails here.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKY = (ROOT / "Dungeons" / "sky_room_sky.asm").read_text(encoding="utf-8")
DATA = (ROOT / "Dungeons" / "sky_room_sky_data.asm").read_text(encoding="utf-8")

OPEN_ROOMS = (0x93, 0x94, 0x95, 0xA0, 0xB0, 0xA7, 0xA6, 0x96, 0xF7, 0x12E, 0x13B, 0x13F)
ENCLOSED_ROOMS = (0x8C, 0x90, 0x91, 0x92, 0x9B, 0x9C, 0x9D, 0x59, 0xC8)
# Header layer type ($0414) after Underworld_LoadHeader, before ArmLayer.
# Taken from the read-only yaze ROM audit (dungeon-room-header) + Room $00F7 Wind Tribe Temple.
HEADER_LAYER = {
    0x59: 0x06,
    0x8C: 0x03,
    0x90: 0x00, 0x91: 0x00, 0x92: 0x00, 0x93: 0x01, 0x94: 0x01, 0x95: 0x01,
    0x96: 0x06,
    0x9B: 0x00, 0x9C: 0x00, 0x9D: 0x00,
    0xA0: 0x01, 0xA6: 0x01, 0xA7: 0x01, 0xB0: 0x01,
    0xC8: 0x06,
    0xF7: 0x01, 0x12E: 0x01, 0x13B: 0x01, 0x13F: 0x01,
}
PLAIN_SKY = 0x1D00
BLANK = 0x01E9
PIT = 0x01E9


def _dw_list(label: str, end: str) -> tuple[int, ...]:
    body = SKY.split(f"{label}:", 1)[1].split(f"{end}:", 1)[0]
    code = "\n".join(line.split(";", 1)[0] for line in body.splitlines())
    words = [int(tok, 16) for tok in re.findall(r"\$([0-9A-Fa-f]+)", code)]
    return tuple(words)


def _subscreen() -> tuple[int, ...]:
    body = SKY.split("SkyRoom_Subscreen:", 1)[1].split("SkyRoom_List:", 1)[0]
    return tuple(int(tok, 16) for tok in re.findall(r"\$([0-9A-Fa-f]+)", body))


def _clouds() -> list[tuple[int, int]]:
    rows = []
    for line in DATA.splitlines():
        match = re.search(r"dw\s+\$([0-9A-Fa-f]+)\s*:\s*db\s+\$([0-9A-Fa-f]+)", line)
        if match:
            rows.append((int(match.group(1), 16), int(match.group(2), 16)))
    return rows


OPEN = _dw_list("SkyRoom_List", "SkyRoom_List_end")
ENCLOSED = _dw_list("SkyRoom_Enclosed", "SkyRoom_Enclosed_end")
CLIFF_REMAP = _dw_list("SkyRoom_CliffRemap", "SkyRoom_CliffRemap_end")
SUBSCREEN = _subscreen()
CLOUDS = _clouds()


def classify(room: int) -> int:
    if room in OPEN:
        return 1
    if room in ENCLOSED:
        return 2
    return 0


def cloud_word(tile_byte: int) -> int:
    return (PLAIN_SKY | (tile_byte & 0x3F)) | ((tile_byte & 0xC0) << 8)


def _is_sky_word(word: int) -> bool:
    char = word & 0x03FF
    return (
        char == PIT
        or 0x01DA <= char <= 0x01DF
        or 0x00C7 <= char <= 0x00CA
        or 0x00D4 <= char <= 0x00DB
        or 0x00E9 <= char <= 0x00EA
        or char == 0x00F9
    )


def _pipe_backing(bg2: list[int], index: int) -> int:
    # Step A: immediate cardinal neighbors (-64, +64, -1, +1 cells) -> sky
    for delta in (-64, 64, -1, 1):
        ni = index + delta
        if 0 <= ni < 0x1000 and _is_sky_word(bg2[ni]):
            return PLAIN_SKY
    # Step B: 2-tile even-parity neighbors (-2, +2, -128, +128 cells) -> first non-pipe
    for delta in (-2, 2, -128, 128):
        ni = index + delta
        if 0 <= ni < 0x1000:
            nw = bg2[ni]
            nc = nw & 0x03FF
            if nc < 0x0180 or nc >= 0x01A8:
                return PLAIN_SKY if _is_sky_word(nw) else nw
    return BLANK


def fill_bg1(bg2: list[int]) -> list[int]:
    """Two-pass fill. bg2 is 0x1000 tilemap words (the $7E2000 buffer; mutated in-place for $1DA-$1DF)."""
    bg1 = [0] * 0x1000
    for index in range(0x0FFF, -1, -1):
        word = bg2[index]
        char = word & 0x03FF
        if 0x01DA <= char <= 0x01DF:
            if char == 0x01DF and (word & 0x8000):
                bg2[index] = (word & 0x6000) | 0x0CF9
            else:
                bg2[index] = (word & 0xE000) | CLIFF_REMAP[char - 0x01DA]
            bg1[index] = PLAIN_SKY
        elif (
            char == PIT
            or 0x00C7 <= char <= 0x00CA
            or 0x00D4 <= char <= 0x00DB
            or 0x00E9 <= char <= 0x00EA
            or char == 0x00F9
        ):
            bg1[index] = PLAIN_SKY
        elif 0x0180 <= char <= 0x01A7:
            bg1[index] = _pipe_backing(bg2, index)
        else:
            bg1[index] = BLANK
    for offset, tile_byte in CLOUDS:
        stamped = cloud_word(tile_byte)
        cursor = offset
        for delta in (0x0000, 0x0040, 0x0FC0, 0x0040):
            cursor += delta
            if not 0 <= cursor < 0x2000 or cursor & 1:
                raise AssertionError(f"cloud copy ${cursor:04X} leaves the BG1 buffer")
            cell = cursor >> 1
            if bg1[cell] == PLAIN_SKY:
                bg1[cell] = stamped
    return bg1


class LayerState:
    def __init__(self, **kw):
        self.layer = kw.get("layer", 1)
        self.cgwsel = kw.get("cgwsel", 0x00)
        self.cgadsub = kw.get("cgadsub", 0x60)
        self.tm = kw.get("tm", 0x17)
        self.ts = kw.get("ts", 0x00)
        self.e2 = kw.get("e2", 0x0000)
        self.e0 = kw.get("e0", 0x0000)
        self.e8 = kw.get("e8", 0x0000)
        self.e6 = kw.get("e6", 0x0000)
        self.bg1_h = kw.get("bg1_h", 0x0000)
        self.bg1_v = kw.get("bg1_v", 0x0000)
        self.frac_x = kw.get("frac_x", 0x4000)
        self.frac_y = kw.get("frac_y", 0x4000)
        self.effect = kw.get("effect", 0x05)
        self.off_x = kw.get("off_x", 0x0010)
        self.off_y = kw.get("off_y", 0x0020)

    def arm(self, kind: int) -> None:
        """SkyRoom_ArmLayer, including the open-room promote to layer 6."""
        if kind == 1:
            self.layer = 0x06
        layer = self.layer & 0xFF
        if layer < 8:
            sub = SUBSCREEN[layer]
            if sub & 0x80:
                self.tm, self.ts = 0x17, 0x00
            else:
                self.tm, self.ts = 0x16, sub
        self.cgwsel = 0x02
        if layer == 0x00:
            self.cgadsub = 0x20
        elif layer == 0x07:
            self.cgadsub = 0x32
        elif layer == 0x04:
            self.cgadsub = 0x62
        else:
            self.cgadsub = 0x20
        self.frac_x = 0
        self.frac_y = 0
        if kind == 1:
            self.effect = 0
            self.off_x = 0
            self.off_y = 0
        self.e0 = self.e2
        self.bg1_h = self.e2
        self.e6 = self.e8
        self.bg1_v = self.e8


def load_room(room: int, state: LayerState, bg2: list[int] | None, bg1: list[int]) -> int:
    """What SkyRoom_LoadRoom does after Underworld_LoadRoom returns."""
    kind = classify(room)
    if kind == 0:
        return kind
    # LoadHeader has already stored the header layer.
    state.layer = HEADER_LAYER[room]
    state.arm(kind)
    if kind == 1:
        filled = fill_bg1(bg2 or [0] * 0x1000)
        bg1[:] = filled
    return kind


class SkyRoomSourceTests(unittest.TestCase):
    def test_room_lists_match_the_d8_split(self):
        self.assertEqual(OPEN, OPEN_ROOMS)
        self.assertEqual(ENCLOSED, ENCLOSED_ROOMS)
        self.assertEqual(set(OPEN) & set(ENCLOSED), set())

    def test_subscreen_table_matches_vanilla(self):
        self.assertEqual(SUBSCREEN, (0x00, 0x01, 0x01, 0xFF, 0x01, 0x01, 0x01, 0x01))

    def test_arm_layer_is_on_the_load_path(self):
        body = SKY.split("SkyRoom_LoadRoom:", 1)[1].split("SkyRoom_Classify:", 1)[0]
        self.assertIn("JSR SkyRoom_Classify", body)
        self.assertIn("JSR SkyRoom_ArmLayer", body)
        arm = SKY.split("SkyRoom_ArmLayer:", 1)[1].split("SkyRoom_Subscreen:", 1)[0]
        self.assertIn("STA.l $7E0414", arm)
        self.assertIn("LDA.b #$06", arm)
        self.assertIn("STA.b $9A", arm)
        self.assertIn("STA.b $E0", arm)
        self.assertIn("STA.l $7E0120", arm)
        self.assertIn("STA.l $7E0620", arm)

    def test_callers_still_jsl_the_same_hook(self):
        for site in ("$028CE5", "$029407", "$02C583"):
            self.assertIn(f"org {site} : JSL SkyRoom_LoadRoom", SKY)
        followers = (ROOT / "Sprites" / "NPCs" / "followers.asm").read_text(encoding="utf-8")
        self.assertIn("JML SkyRoom_LoadRoom", followers)


class SkyRoomFillTests(unittest.TestCase):
    def test_cloud_lattice_stays_inside_four_quadrants(self):
        self.assertEqual(len(CLOUDS), 370)
        for offset, _tile in CLOUDS:
            cursor = offset
            for delta in (0x0000, 0x0040, 0x0FC0, 0x0040):
                cursor += delta
                self.assertLess(cursor, 0x2000)
                self.assertEqual(cursor & 1, 0)

    def test_pit_and_pit_lip_get_plain_sky_and_floor_is_cleared(self):
        bg2 = [0x0000] * 0x1000
        bg2[0] = PIT
        bg2[1] = 0x09DB
        bg2[2] = 0x49DE
        bg2[3] = 0x89DF  # SW bottom-outer convex corner (V=1 -> unflipped $0CF9)
        bg2[4] = 0xC9DF  # SE bottom-outer convex corner (V=1,H=1 -> $4CF9)
        bg2[5] = 0x01D9  # one below the $1DA-$1DF cliff-lip range
        bg2[6] = 0x01E0  # one above the lip range
        bg2[7] = 0x11E9  # $1E9 with palette bits
        bg2[9] = 0x49DA  # NE inner cliff corner ($1DA H-flip)
        bg2[10] = 0x09DC # SW inner cliff corner ($1DC)
        bg2[11] = 0x09DD # S cliff lip ($1DD)
        bg2[12] = 0x09DF # NW top-outer convex corner (V=0 -> $0CEA)
        bg2[13] = 0x69DF # NE top-outer with O+H (V=0 -> $6CEA)
        bg1 = fill_bg1(bg2)
        for index in (0, 1, 2, 3, 4, 7, 9, 10, 11, 12, 13):
            self.assertNotEqual(bg1[index], BLANK, hex(index))
        self.assertEqual(bg1[5], BLANK)
        self.assertEqual(bg1[6], BLANK)
        self.assertEqual(bg1[8], BLANK)
        # Verify BG2 vanilla cliff edges remapped to sunlit $E9 sandstone cliff chars
        self.assertEqual(bg2[1], 0x0CDA)
        self.assertEqual(bg2[2], 0x4CDB)
        self.assertEqual(bg2[3], 0x0CF9)
        self.assertEqual(bg2[4], 0x4CF9)
        self.assertEqual(bg2[9], 0x4CD9)
        self.assertEqual(bg2[10], 0x0CE9)
        self.assertEqual(bg2[11], 0x0CC7)
        self.assertEqual(bg2[12], 0x0CEA)
        self.assertEqual(bg2[13], 0x6CEA)

    def test_clouds_stamp_only_sky_cells_and_all_four_copies(self):
        bg2 = [0x0000] * 0x1000
        offset, tile_byte = CLOUDS[0]
        copies = []
        cursor = offset
        for delta in (0x0000, 0x0040, 0x0FC0, 0x0040):
            cursor += delta
            copies.append(cursor >> 1)
        covered = set()
        for base, _tile in CLOUDS:
            cursor = base
            for delta in (0x0000, 0x0040, 0x0FC0, 0x0040):
                cursor += delta
                covered.add(cursor >> 1)
        for cell in copies:
            bg2[cell] = PIT
        plain = next(index for index in range(0x1000) if index not in covered)
        bg2[plain] = PIT
        bg1 = fill_bg1(bg2)
        stamped = cloud_word(tile_byte)
        for cell in copies:
            self.assertEqual(bg1[cell], stamped)
        self.assertEqual(bg1[plain], PLAIN_SKY)

    def test_enclosed_load_does_not_rewrite_bg1(self):
        sentinel = [0xABCD] * 0x1000
        state = LayerState()
        kind = load_room(0x8C, state, [PIT] * 0x1000, sentinel)
        self.assertEqual(kind, 2)
        self.assertEqual(sentinel, [0xABCD] * 0x1000)


class SkyRoomTransferTests(unittest.TestCase):
    def test_open_room_promotes_layer_and_syncs_scroll(self):
        state = LayerState(layer=0x01, cgadsub=0x60, cgwsel=0x00, tm=0x17, ts=0x00,
                           e2=0x0100, e0=0x0080, e8=0x0200, e6=0x0100)
        bg1 = [0] * 0x1000
        kind = load_room(0x93, state, [PIT] + [0] * 0x0FFF, bg1)
        self.assertEqual(kind, 1)
        self.assertEqual(state.layer, 0x06)
        self.assertEqual(state.cgwsel, 0x02)
        self.assertEqual(state.cgadsub, 0x20)
        self.assertEqual((state.tm, state.ts), (0x16, 0x01))
        self.assertEqual(state.e0, state.e2)
        self.assertEqual(state.e6, state.e8)
        self.assertEqual(state.bg1_h, state.e2)
        self.assertEqual(state.bg1_v, state.e8)
        self.assertEqual(state.frac_x, 0)
        self.assertEqual(state.frac_y, 0)
        self.assertEqual(state.effect, 0)
        self.assertEqual(state.off_x, 0)
        self.assertEqual(bg1[0] & 0x03FF, 0x0100)

    def test_every_open_room_uses_the_same_register_contract(self):
        for room in OPEN:
            state = LayerState(e2=0x0040, e8=0x0080, e0=0, e6=1)
            load_room(room, state, None, [0] * 0x1000)
            self.assertEqual(state.layer, 0x06, hex(room))
            self.assertEqual(state.cgadsub, 0x20, hex(room))
            self.assertEqual(state.ts, 0x01, hex(room))
            self.assertEqual(state.e0, 0x0040, hex(room))
            self.assertEqual(state.e6, 0x0080, hex(room))

    def test_open_to_enclosed_restores_layer3_main_screen(self):
        """$8C is layer 3 and $90/$9B are layer 0: BG1 returns to the main screen and the subscreen drops."""
        state = LayerState()
        load_room(0x93, state, None, [0] * 0x1000)
        self.assertEqual(state.ts, 0x01)
        load_room(0x8C, state, None, [0] * 0x1000)
        self.assertEqual(state.layer, 0x03)
        self.assertEqual((state.tm, state.ts), (0x17, 0x00))
        self.assertEqual(state.cgadsub, 0x20)
        self.assertEqual(state.cgwsel, 0x02)
        for enc_room in (0x90, 0x91, 0x92, 0x9B):
            kind = load_room(enc_room, state, None, [0] * 0x1000)
            self.assertEqual(kind, 2, hex(enc_room))
            self.assertEqual(state.layer, 0x00, hex(enc_room))
            self.assertEqual((state.tm, state.ts), (0x16, 0x00), hex(enc_room))

    def test_enclosed_to_open_clears_parallax_on_both_axes(self):
        """A stair or pit can arrive with only one axis already copied."""
        state = LayerState(e2=0x0300, e0=0x0300, e8=0x0180, e6=0x00C0, cgadsub=0xB3)
        state.effect = 0x05
        state.off_x = 0x0010
        load_room(0x9B, state, None, [0] * 0x1000)
        self.assertEqual(state.layer, 0x00)
        self.assertEqual(state.ts, 0x00)
        self.assertEqual(state.effect, 0x05)
        self.assertEqual(state.off_x, 0x0010)
        self.assertEqual(state.e6, 0x0180)
        # Open rooms $96 and $A7 clear any prior moving-floor effect and sync parallax.
        for open_room in (0x96, 0xA7):
            state.effect = 0x05
            state.off_x = 0x0010
            load_room(open_room, state, None, [0] * 0x1000)
            self.assertEqual(state.layer, 0x06, hex(open_room))
            self.assertEqual(state.effect, 0, hex(open_room))
            self.assertEqual(state.off_x, 0, hex(open_room))
            self.assertEqual(state.ts, 0x01, hex(open_room))
            self.assertEqual(state.e0, state.e2, hex(open_room))
            self.assertEqual(state.e6, state.e8, hex(open_room))

    def test_non_d8_room_is_left_alone(self):
        state = LayerState(cgadsub=0x62, e0=0x11, e2=0x22)
        bg1 = [0x1111] * 0x1000
        kind = load_room(0x00, state, [PIT] * 0x1000, bg1)
        self.assertEqual(kind, 0)
        self.assertEqual(state.cgadsub, 0x62)
        self.assertEqual(state.e0, 0x11)
        self.assertEqual(bg1[0], 0x1111)

    def test_entrance_bypass_still_arms_color_math(self):
        """Stairs, pits and door loads do not pass through entrance $29."""
        for room, caller in ((0x93, "special"), (0x95, "stairs"), (0xB0, "door"), (0x96, "boss")):
            state = LayerState(cgwsel=0x00, cgadsub=0xB3, tm=0x17, ts=0x00)
            load_room(room, state, None, [0] * 0x1000)
            self.assertEqual(state.cgwsel, 0x02, caller)
            self.assertEqual(state.cgadsub, 0x20, caller)
            self.assertEqual(state.ts, 0x01, caller)


class SkyCrackTileAndCustomObjectTests(unittest.TestCase):
    def test_pass1_source_guards_exact_sky_crack_ranges(self):
        pass1 = SKY.split("LDY.w #$1FFE", 1)[1].split("LDX.w #$0000", 1)[0]
        for token in (
            "#$01DA", "SkyRoom_CliffRemap", "#$0CF9",
            "#$00C7", "#$00CB", "#$00D4", "#$00DC", "#$00E9", "#$00EB", "#$00F9",
        ):
            self.assertIn(token, pass1)
        self.assertEqual(CLIFF_REMAP, (0x0CD9, 0x0CDA, 0x0CE9, 0x0CC7, 0x0CDB, 0x0CEA))

    def test_sky_crack_chars_get_sky_and_neighbors_stay_blank(self):
        bg2 = [0x0000] * 0x1000
        sky_chars = list(range(0x00C7, 0x00CB)) + list(range(0x00D4, 0x00DC)) + [0x00E9, 0x00EA, 0x00F9]
        non_sky = [0x00C6, 0x00CB, 0x00CC, 0x00D3, 0x00DC, 0x00E8, 0x00EB, 0x00EE, 0x00F8, 0x00FA, 0x00FF]
        flips = (0x0C00, 0x4C00, 0x8C00, 0xCC00)
        for i, ch in enumerate(sky_chars):
            bg2[i] = flips[i % len(flips)] | ch
        base_non = len(sky_chars)
        for j, ch in enumerate(non_sky):
            bg2[base_non + j] = 0x0C00 | ch
        bg1 = fill_bg1(bg2)
        for i, ch in enumerate(sky_chars):
            self.assertNotEqual(bg1[i], BLANK, f"crack char ${ch:03X} must reveal BG1 sky")
        for j, ch in enumerate(non_sky):
            self.assertEqual(bg1[base_non + j], BLANK, f"non-crack char ${ch:03X} must stay blank")

    def test_custom_object_0x32_sky_crack_subtypes_wired_and_valid(self):
        import struct
        import subprocess
        import sys

        obj_asm = (ROOT / "Dungeons" / "Objects" / "object_handler.asm").read_text(encoding="utf-8")
        expected = (
            ("SkyCrackHairline", "sky_crack_hairline.bin", "0C"),
            ("SkyCrackVent", "sky_crack_vent.bin", "0D"),
            ("SkyCrackFissure", "sky_crack_fissure.bin", "0E"),
            ("SkyCrackDiag", "sky_crack_diag.bin", "0F"),
        )
        allowed_chars = set(range(0x00C7, 0x00CC)) | set(range(0x00D4, 0x00DC)) | {0x00E9, 0x00EA, 0x00F9, PIT}
        for label, fname, subtype in expected:
            self.assertIn(f"dw .{label}-.ObjData ; {subtype}", obj_asm)
            self.assertIn(f"incbin Data/{fname}", obj_asm)
            raw = (ROOT / "Dungeons" / "Objects" / "Data" / fname).read_bytes()
            self.assertEqual(len(raw) % 2, 0)
            words = list(struct.unpack(f"<{len(raw)//2}H", raw))
            self.assertEqual(words[-1], 0x0000)
            idx = 0
            while idx < len(words) - 1:
                hdr = words[idx]
                self.assertEqual(hdr & 0xFF00, 0x8000, fname)
                cnt = hdr & 0x001F
                self.assertGreater(cnt, 0, fname)
                idx += 1
                for w in words[idx : idx + cnt]:
                    if w != 0:
                        self.assertIn(w & 0x03FF, allowed_chars, f"{fname}: ${w:04X}")
                idx += cnt
            self.assertEqual(idx, len(words) - 1, fname)

        check = subprocess.run(
            [sys.executable, str(ROOT / "Scripts" / "Generate" / "build_sky_crack_tiles.py"), "--check"],
            capture_output=True, text=True,
        )
        self.assertEqual(check.returncode, 0, check.stderr or check.stdout)

    def test_d8_pipe_wrapper_keeps_prepped_pipe_instances_during_room_exit(self):
        """SkyElev_D8Pipe_IsActiveRoomNear must keep prepped D8 pipes on $1E8B11 after $A0 flips (e.g. $A6->$96 sub=2)."""
        elev = (ROOT / "Dungeons" / "sky_elevation.asm").read_text(encoding="utf-8")
        body = elev.split("SkyElev_D8Pipe_IsActiveRoomNear:", 1)[1].split("SkyElev_D8SeaUrchin_Long:", 1)[0]
        self.assertIn("LDA.l $7E0E40, X : CMP.b #$80", body)
        self.assertIn("LDA.l $7E0E60, X : CMP.b #$C3", body)
        self.assertIn("LDA.l $7E0F60, X : CMP.b #$1B : BEQ .yes", body)

    def test_sky_pit_damage_wires_sky_elev_pit_rule_before_sky_elevation_include(self):
        """Compile sky_pit_damage.asm BEFORE sky_elevation.asm (Oracle_main order) and execute $07:94A5."""
        import shutil
        import struct
        import subprocess
        import sys
        import tempfile

        if str(ROOT / "Tests") not in sys.path:
            sys.path.insert(0, str(ROOT / "Tests"))
        from d4_compiled_fight_check import Fixture, load_lakesnes_lib

        asar = shutil.which("asar") or str(ROOT / "asar/asar")
        if not Path(asar).exists():
            self.skipTest("asar binary not available")

        # Parse the 52 base RoomsWithPitDamage words from sky_pit_damage.asm asserts.
        pit_src = (ROOT / "Dungeons" / "sky_pit_damage.asm").read_text(encoding="utf-8")
        self.assertIn("if !DISABLE_ITEMS == 0", pit_src)
        self.assertIn("JML SkyElev_PitRule", pit_src)

        rom = bytearray(0x400000)

        def write_snes(addr: int, data: bytes) -> None:
            pc = ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
            rom[pc : pc + len(data)] = data

        # Base table $00:990C..$00:9973
        for m in re.finditer(r"assert read2\(\$([0-9A-F]{6})\)\s*==\s*\$([0-9A-F]{4})", pit_src):
            write_snes(int(m.group(1), 16), struct.pack("<H", int(m.group(2), 16)))
        # $07:94A5..$07:94B3 vanilla pit-damage scan loop:
        #   LDX #$0070 : LDA $A0 : CMP.l $00990C,X : BEQ $079502 : DEX : DEX : BPL $0794AA
        write_snes(0x0794A5, bytes([0xA2, 0x70, 0x00, 0xA5, 0xA0, 0xDF, 0x0C, 0x99, 0x00, 0xF0, 0x52, 0xCA, 0xCA, 0x10, 0xF6]))

        # Preimages required by Dungeons/d6_hub_gate.asm & Dungeons/sky_elevation.asm
        for addr, data in (
            (0x01BEAF, bytes([0x9F, 0x41, 0x20, 0x7F, 0x9F, 0x81, 0x20, 0x7F])),
            (0x01BF47, bytes([0x9F, 0x41, 0x20, 0x7F])),
            (0x02BB7B, bytes([0xC2, 0x20, 0xA5, 0xE2, 0x85, 0xE0, 0xA5, 0xE8, 0x85, 0xE6, 0xE2, 0x20, 0x60])),
            (0x028EC3, bytes([0xC9, 0xA7, 0xF0, 0x11, 0xC6, 0xA4, 0xA9, 0x01, 0x8D, 0xA0, 0x04])),
            (0x078867, bytes([0xA9, 0x01, 0x85, 0x5D, 0xA9, 0x04, 0x85, 0x5E])),
            (0x079427, bytes([0x64, 0x50, 0x64, 0x46])),
            (0x079520, bytes([0x8B, 0x4B, 0xAB, 0x22, 0x8E, 0xA1, 0x0D])),
            (0x0987A0, bytes([0x22, 0xED, 0xD4, 0x00])),
            (0x07D998, bytes([0x54, 0xDC, 0x54, 0xDC, 0x54, 0xDC, 0x54, 0xDC])),
        ):
            write_snes(addr, data)

        wrapper = f"""lorom
incsrc "{ROOT / 'Config/feature_flags.asm'}"
!DISABLE_ITEMS = 0
!ENABLE_D5_GLACIA_CHUTES = 0
!ROCS_CAPE_BOOST_FRAMES = 52
namespace Oracle
{{
incsrc "{ROOT / 'Core/link.asm'}"
incsrc "{ROOT / 'Core/sram.asm'}"
incsrc "{ROOT / 'Core/symbols.asm'}"
incsrc "{ROOT / 'Core/sprite_macros.asm'}"
incsrc "{ROOT / 'Sprites/sprite_registry_ids.asm'}"
RocsCape_Bank65End = $65EB00
ItemReceipt_KeepGoldstar = $098650
org $098650 : RTL
org $02B5DC : RTL
org $0DA18E : RTL
org $1E8B11 : RTL
org $33F000
SkyRoom_BlankOrPipe:
  LDA.w #$1D00 : RTL
SkyRoom_CliffRemap:
  dw $0000
SkyRoom_Clouds:
  dw $0000, $0000
SkyRoom_CloudsEnd:
org $6C8000
OOSR2_WriteRoomFlags:
  RTL
org $65E000
RocsCape_ContextEligible_Long:
RocsCape_IsActive:
RocsCape_ApplyUpdraftBoost:
RocsCape_Clear:
  RTL
org $34F000
Sprite_SeaUrchin_Long:
Sprite_SeaUrchin_Prep:
Sprite_RotatingTrack_Long:
Sprite_RotatingTrack_Prep:
Sprite_LeverSwitch_Long:
Sprite_LeverSwitch_Prep:
  RTL
org $0794B4 : LDA.w #$1111 : STA.l $7F5FF0 : STP ; holewarp marker
org $079502 : LDA.w #$2222 : STA.l $7F5FF0 : STP ; pit-damage marker
; Match Oracle_main.asm include order: dungeons (sky_pit_damage) BEFORE sky_elevation!
incsrc "{ROOT / 'Dungeons/d6_hub_gate.asm'}"
incsrc "{ROOT / 'Dungeons/sky_pit_damage.asm'}"
incsrc "{ROOT / 'Dungeons/sky_elevation.asm'}"
}}
"""
        with tempfile.TemporaryDirectory(prefix="oos-pit-rule-test-") as td:
            rom_path = Path(td) / "test.sfc"
            asm_path = Path(td) / "wrap.asm"
            sym_path = Path(td) / "wrap.sym"
            rom_path.write_bytes(rom)
            asm_path.write_text(wrapper, encoding="utf-8")
            proc = subprocess.run(
                [asar, "--no-title-check", "--symbols=wla", f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, f"asar failed:\n{proc.stdout}\n{proc.stderr}")
            out_rom = rom_path.read_bytes()
            syms: dict[str, int] = {}
            for line in sym_path.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
                if m:
                    syms[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)

            sky_pit_rule = syms["Oracle_SkyElev_PitRule"]
            pc_94a5 = (0x07 * 0x8000) + (0x94A5 & 0x7FFF)
            self.assertEqual(out_rom[pc_94a5], 0x5C, "$07:94A5 must be JML")
            target = out_rom[pc_94a5 + 1] | (out_rom[pc_94a5 + 2] << 8) | (out_rom[pc_94a5 + 3] << 16)
            self.assertEqual(target, sky_pit_rule, "$07:94A5 must target SkyElev_PitRule when !DISABLE_ITEMS == 0")

            lib = load_lakesnes_lib()

            def _run_pit_rule(room_id: int, elev_flags: int) -> tuple[int, int]:
                fx = Fixture(lib, out_rom, {})
                fx.write(0x7E00A0, room_id & 0xFF)
                fx.write(0x7E00A1, (room_id >> 8) & 0xFF)
                fx.write(0x7F5FB3, elev_flags)
                fx.write(0x7F5FF0, 0x00)
                fx.write(0x7F5FF1, 0x00)
                fx.cpu.k = 0x07
                fx.cpu.pc = 0x94A5
                fx.cpu.mf = False  # M=16
                fx.cpu.xf = False  # X=16
                fx.cpu.db = 0x07
                fx.cpu.dp = 0
                fx.cpu.sp = 0x01FF
                fx.cpu.e = False
                fx.cpu.stopped = False
                for _ in range(5000):
                    if fx.cpu.stopped:
                        break
                    lib.cpu_runOpcode(fx.p)
                self.assertTrue(fx.cpu.stopped, "Pit rule did not reach holewarp or pit-damage marker")
                marker = fx.read(0x7F5FF0) | (fx.read(0x7F5FF1) << 8)
                return marker, fx.read(0x7F5FB3)

            # Case 1: Room $00A6 with ElevFlag_ForcedDropE3 ($08) set -> clears $08 and holewarps ($0794B4 -> $1111)
            marker, flags_after = _run_pit_rule(0x00A6, 0x08)
            self.assertEqual(marker, 0x1111, "$E3 forced drop in $A6 must reach $07:94B4 holewarp")
            self.assertEqual(flags_after & 0x08, 0, "ElevFlag_ForcedDropE3 must be cleared")

            # Case 2: Room $00A6 with ElevFlag_ForcedDropE3 == 0 -> pit damage ($079502 -> $2222)
            marker2, _ = _run_pit_rule(0x00A6, 0x00)
            self.assertEqual(marker2, 0x2222, "Regular $20 pit in $A6 must take pit-damage path")


if __name__ == "__main__":
    unittest.main()
