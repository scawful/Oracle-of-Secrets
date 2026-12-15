#!/usr/bin/env python3
"""Contract & compiled LakeSNES proof for Glacia 5-room ice chutes + $BF west retreat."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402
from test_bosses_sfx_polish import get_lakesnes_lib  # noqa: E402
from bank_budgets import BANK2B_FREE_FLOOR  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / "Scripts" / "Proposals" / "stage_glacia_ice_chutes.py"
MANIFEST_GEN = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"
WEST_PATCH = ROOT / "Data" / "rom_patches" / "glacia_bf_west_retreat_2026-11-21.json"


class GlaciaIceChutesTests(unittest.TestCase):
    """Verify Glacia five-room chutes staging, sky_pit_damage reconciliation, and IceBlock guard."""

    def test_west_retreat_patch_dry_run_on_ro_copy(self):
        base_rom = pb1.find_base_rom_readonly()
        if not base_rom:
            raise unittest.SkipTest("RO oos168.sfc missing")
        doc = json.loads(WEST_PATCH.read_text(encoding="utf-8"))
        self.assertEqual(len(doc["edits"]), 3)
        with tempfile.TemporaryDirectory(prefix="oos-glacia-bf-") as td:
            ro_copy = Path(td) / "oos168_ro.sfc"
            shutil.copyfile(base_rom, ro_copy)
            ro_copy.chmod(0o444)
            # Check preimage bytes at $052B95 (West door 0x18 -> 0x00) cleanly
            rom = ro_copy.read_bytes()
            self.assertEqual(rom[0x00B6CC:0x00B6CF], bytes.fromhex("C0 83 1F"))
            self.assertEqual(rom[0x0F85FD:0x0F8600], bytes.fromhex("95 AB 8A"))
            self.assertEqual(rom[0x052B95:0x052B9B], bytes.fromhex("22 18 81 38 FF FF"))

    def test_stage_chutes_and_compile_enabled_flag_with_lakesnes_probe(self):
        base_rom = pb1.find_base_rom_readonly()
        asar = pb1.find_asar()
        z3ed = pb1.find_z3ed()
        lib = get_lakesnes_lib()
        if not base_rom or not asar or not z3ed or not lib:
            raise unittest.SkipTest("asar, RO oos168.sfc, z3ed, or lakesnes missing")

        with tempfile.TemporaryDirectory(prefix="oos-glacia-chutes-") as td:
            tpath = Path(td)
            ro_copy = tpath / "oos168_ro.sfc"
            shutil.copyfile(base_rom, ro_copy)
            ro_copy.chmod(0o444)

            mf = tpath / "hack_manifest.json"
            subprocess.run(
                [
                    sys.executable,
                    str(MANIFEST_GEN),
                    "--root",
                    str(ROOT),
                    "--dev-rom",
                    str(ro_copy),
                    "--rom",
                    str(ro_copy),
                    "--hook-source",
                    "python-scan",
                    "--experimental-page-tile16",
                    "-o",
                    str(mf),
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            stage_out = tpath / "staged"
            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(mf),
                    "--z3ed",
                    z3ed,
                    "--dry-run",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            r_stage = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(mf),
                    "--z3ed",
                    z3ed,
                    "--stage-dir",
                    str(stage_out),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            staged_rom = stage_out / "glacia-ice-chutes.sfc"
            self.assertTrue(staged_rom.is_file())
            self.assertEqual(r_dry.stdout.strip(), r_stage.stdout.strip())

            # Shadow-compile Oracle_main.asm with !ENABLE_D5_GLACIA_CHUTES = 1 on staged ROM.
            shadow = tpath / "src"
            shadow.mkdir()
            for p in ROOT.iterdir():
                if p.name in (".git", ".cache", "Dungeons", "Roms", "Config"):
                    continue
                (shadow / p.name).symlink_to(p)
            (shadow / "Roms").mkdir()
            (shadow / ".cache").mkdir()
            (shadow / "Config").mkdir()
            for child in (ROOT / "Config").iterdir():
                if child.name != "feature_flags.asm":
                    (shadow / "Config" / child.name).symlink_to(child)
            cfg = (ROOT / "Config" / "feature_flags.asm").read_text(encoding="utf-8")
            self.assertIn("!ENABLE_D5_GLACIA_CHUTES           = 0", cfg)
            (shadow / "Config" / "feature_flags.asm").write_text(
                cfg.replace("!ENABLE_D5_GLACIA_CHUTES           = 0", "!ENABLE_D5_GLACIA_CHUTES           = 1", 1),
                encoding="utf-8",
            )
            (shadow / "Dungeons").mkdir()
            for p in (ROOT / "Dungeons").iterdir():
                if p.name == "generated":
                    continue
                (shadow / "Dungeons" / p.name).symlink_to(p)
            (shadow / "Dungeons" / "d4_water_control.asm").unlink()
            shutil.copy2(
                ROOT / "Dungeons" / "d4_water_control.asm",
                shadow / "Dungeons" / "d4_water_control.asm",
            )
            (shadow / "Dungeons" / "generated").mkdir()
            for p in (ROOT / "Dungeons" / "generated").iterdir():
                if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
                    continue
                (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
            wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
            if wgr.is_file():
                shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)

            compiled_rom = tpath / "glacia_compiled.sfc"
            sym_path = tpath / "glacia_compiled.sym"
            shutil.copyfile(staged_rom, compiled_rom)

            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Build/lyra_native_loaders.py"),
                    "--rom",
                    str(compiled_rom),
                    "--constants",
                    str(shadow / ".cache/special_overworld_reader_constants.asm"),
                    "--build-cache",
                    str(shadow / ".cache"),
                    "--z3ed",
                    z3ed,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "Scripts/Rooms/d4_water_rooms.py"),
                    "--derive-saved",
                    "--root",
                    str(shadow),
                    "--source",
                    str(compiled_rom),
                    "--output",
                    str(shadow / "Dungeons/generated"),
                    "--z3ed",
                    z3ed,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            res = subprocess.run(
                [
                    asar,
                    "--no-title-check",
                    "-I" + str(shadow),
                    "--symbols=wla",
                    f"--symbols-path={sym_path}",
                    str(shadow / "Oracle_main.asm"),
                    str(compiled_rom),
                ],
                cwd=str(shadow),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            m = re.search(r"Bank2B Free Space:\s*(\d+)\s+bytes", res.stdout)
            self.assertIsNotNone(m)
            self.assertGreaterEqual(int(m.group(1)), BANK2B_FREE_FLOOR)

            labels = pb1.parse_wla_symbols(sym_path)
            rom_bytes = compiled_rom.read_bytes()

            # Verify RoomsWithPitDamage_Ext holds >= 68 words including $0079 + all 5 Glacia bays.
            ext_addr = labels.get("Oracle_RoomsWithPitDamage_Ext") or labels["RoomsWithPitDamage_Ext"]
            ext_end = labels.get("Oracle_RoomsWithPitDamage_Ext_end") or labels["RoomsWithPitDamage_Ext_end"]
            ext_size = ext_end - ext_addr
            self.assertGreaterEqual(ext_size, 136)
            self.assertEqual(ext_size % 2, 0)
            pc_ext = ((ext_addr >> 16) & 0x7F) * 0x8000 + (ext_addr & 0x7FFF)
            words = [
                int.from_bytes(rom_bytes[pc_ext + i : pc_ext + i + 2], "little")
                for i in range(0, ext_size, 2)
            ]
            self.assertIn(0x0079, words)
            for glacia_room in (0x00AE, 0x00AF, 0x00BF, 0x00CF, 0x00DD):
                self.assertIn(glacia_room, words)

            # LakeSNES probe of IceBlock_CheckChuteCollision ($0CAA |= $08 only when $0FA5 == $20).
            chute_fn = labels["Oracle_IceBlock_CheckChuteCollision"]
            sprite_check_tile_coll = labels.get("Sprite_CheckTileCollision", 0x06E496)
            sprite_get_tile_attr = labels.get("Sprite_GetTileAttr", 0x06E87B)

            cpu = pb1.FullRomCpu(lib, rom_bytes, labels)
            observed_0caa = []
            tile_attr_val = 0x20

            def stub_tile_attr(c):
                c.put(0x0FA5, tile_attr_val)

            def stub_tile_coll(c):
                observed_0caa.append(c.get(0x0CAA))

            cpu.add_rtl_stub(sprite_get_tile_attr, "Sprite_GetTileAttr", stub_tile_attr)
            cpu.add_rtl_stub(sprite_check_tile_coll, "Sprite_CheckTileCollision", stub_tile_coll)

            # Note: IceBlock_CheckChuteCollision is near/RTS inside Bank $3A -> push RTL in $3A
            b3a_lo = 0x3A * 0x8000
            rtl3a = 0x3A8000 + rom_bytes[b3a_lo : b3a_lo + 0x8000].index(0x6B)

            def call_chute(attr: int, defl: int = 0x84) -> int:
                nonlocal tile_attr_val
                tile_attr_val = attr
                observed_0caa.clear()
                cpu.clear_ram()
                cpu.put(0x0D80, 0xBF)   # SprAction = active chute room
                cpu.put(0x0D50, 0x10)   # SprXSpeed != 0 (moving right)
                cpu.put(0x0CAA, defl)   # SprDefl ($0CAA)
                c = cpu.cpu
                c.mf = True
                c.xf = True
                c.dp = 0
                c.db = 0x3A
                c.x = 0
                cpu.put(0x01FF, 0x3A)
                cpu.put(0x01FE, 0x6F)
                cpu.put(0x01FD, 0xFF)
                cpu.put(0x01FC, ((rtl3a - 1) >> 8) & 0xFF)
                cpu.put(0x01FB, (rtl3a - 1) & 0xFF)
                c.sp = 0x01FA
                c.k = 0x3A
                c.pc = chute_fn & 0xFFFF
                for _ in range(5000):
                    if ((c.k << 16) | c.pc) == 0x3A7000:
                        break
                    cpu.lib.cpu_runOpcode(cpu.ptr)
                else:
                    raise AssertionError("IceBlock_CheckChuteCollision did not return")
                self.assertEqual(len(observed_0caa), 1)
                self.assertEqual(cpu.get(0x0CAA), defl, "$0CAA must be restored after call")
                return observed_0caa[0]

            # 1px ahead pit ($20): $0CAA |= $08 -> projectile collision table
            self.assertEqual(call_chute(0x20, 0x84), 0x8C)
            # 1px ahead rail ($02), pot ($70), crystal pegs ($66/$67): $0CAA unchanged
            for attr in (0x02, 0x70, 0x66, 0x67):
                self.assertEqual(call_chute(attr, 0x84), 0x84, f"attr {attr:#x}")

            # 1) Statue_BlockSprites must skip $D5 and call Sprite_ProjectSpeedTowardsEntityLong ($06EA22).
            pcpu = pb1.FullRomCpu(lib, rom_bytes, labels)
            proj_calls = []

            def stub_proj(c):
                proj_calls.append((c.cpu.y & 0xFF, c.cpu.a & 0xFF))
                c.put(0x00, 0xFB)
                c.put(0x01, 0x05)

            pcpu.add_rtl_stub(0x06EA22, "Sprite_ProjectSpeedTowardsEntityLong", stub_proj)
            pcpu.add_rtl_stub(0x06E8FD, "Sprite_CheckSlopedTileCollision_BAD", lambda c: None)
            pcpu.clear_ram()
            pcpu.put(0x0FA0, 0)         # SprSlot = 0
            pcpu.put(0x0E20, 0xD5)      # Slot 0 = IceBlock
            pcpu.put(0x0D10, 0x40)      # SprX[0]
            pcpu.put(0x0D00, 0x40)      # SprY[0]
            pcpu.put(0x0FD8, 0x40)      # SprCachedX (16-bit low)
            pcpu.put(0x0FDA, 0x40)      # SprCachedY (16-bit low)
            pcpu.put(0x0E20 + 2, 0xD5)  # Slot 2 = sibling IceBlock (must be skipped)
            pcpu.put(0x0DD0 + 2, 0x09)
            pcpu.put(0x0D10 + 2, 0x40)
            pcpu.put(0x0D00 + 2, 0x40)
            pcpu.put(0x0E20 + 4, 0x9D)  # Slot 4 = Rat (must recoil via $06EA22)
            pcpu.put(0x0DD0 + 4, 0x09)
            pcpu.put(0x0D10 + 4, 0x40)
            pcpu.put(0x0D00 + 4, 0x40)
            pcpu.put(0x001A, 0x00)      # (slot 4 ^ $1A) & 1 == 0
            pcpu.call("Oracle_Statue_BlockSprites", x=0, long_call=False, db=0x3A)
            self.assertEqual(proj_calls, [(4, 0x20)])
            self.assertEqual(pcpu.get(0x0F30 + 4), 0xFB)
            self.assertEqual(pcpu.get(0x0F40 + 4), 0x05)
            self.assertNotIn("Sprite_CheckSlopedTileCollision_BAD", pcpu.stub_hits)

            # 2) Multi-block & Statue $0642 guard: higher active $D5 or $1C preserves $0642.
            pcpu.clear_ram()
            pcpu.put(0x0642, 0x01)
            pcpu.put(0x0E20 + 9, 0xD5)
            pcpu.put(0x0DD0 + 9, 0x09)
            pcpu.put(0x0FA0, 5)
            pcpu.call("Oracle_IceBlock_ResetHoldSwitchIfFirst", x=5, long_call=False, db=0x3A)
            self.assertEqual(pcpu.get(0x0642), 0x01)
            pcpu.put(0x0FA0, 9)
            pcpu.call("Oracle_IceBlock_ResetHoldSwitchIfFirst", x=9, long_call=False, db=0x3A)
            self.assertEqual(pcpu.get(0x0642), 0x00)

            pcpu.put(0x0642, 0x01)
            pcpu.put(0x0E20 + 8, 0x1C)  # Slot 8 = Statue
            pcpu.put(0x0DD0 + 8, 0x09)
            pcpu.put(0x0FA0, 7)
            pcpu.call("Oracle_IceBlock_ResetHoldSwitchIfFirst", x=7, long_call=False, db=0x3A)
            self.assertEqual(pcpu.get(0x0642), 0x01)

            # Falling block preserves $0642 if another active $D5 exists, else clears it.
            pcpu.put(0x0642, 0x01)
            pcpu.put(0x0DB0 + 5, 0x01)  # Slot 5 falling
            pcpu.put(0x0FA0, 5)
            pcpu.call("Oracle_IceBlock_ClearHoldSwitchIfOnly", x=5, long_call=False, db=0x3A)
            self.assertEqual(pcpu.get(0x0642), 0x01)
            pcpu.put(0x0DD0 + 9, 0x00)
            pcpu.put(0x0DD0 + 8, 0x00)
            pcpu.call("Oracle_IceBlock_ClearHoldSwitchIfOnly", x=5, long_call=False, db=0x3A)
            self.assertEqual(pcpu.get(0x0642), 0x00)

            # 3) Reset feedback (poof + SFX3 $13) must run under !ENABLE_D5_GLACIA_CHUTES = 1.
            poofs = []
            sfx3 = []
            pcpu = pb1.FullRomCpu(lib, rom_bytes, labels)
            pcpu.add_rtl_stub(0x06EA22, "Sprite_ProjectSpeedTowardsEntityLong", lambda c: None)
            pcpu.add_rtl_stub(0x06F2AA, "Sprite_CheckDamageFromPlayer", lambda c: setattr(c.cpu, "c", True))
            pcpu.add_rtl_stub(0x05AB9C, "Sprite_SpawnPoofGarnish", lambda c: poofs.append(c.cpu.x & 0xFF))
            pcpu.add_rtl_stub(0x0DBB8A, "SpriteSFX_QueueSFX3WithPan", lambda c: sfx3.append(c.cpu.a & 0xFF))
            pcpu.add_rtl_stub(sprite_get_tile_attr, "Sprite_GetTileAttr", lambda c: None)
            pcpu.add_rtl_stub(sprite_check_tile_coll, "Sprite_CheckTileCollision", lambda c: None)
            pcpu.add_rtl_stub(labels.get("Oracle_Sprite_Move", 0x06865A), "Sprite_Move", lambda c: None)
            pcpu.add_rtl_stub(0x0684BD, "Sprite_Get_16_bit_Coords", lambda c: None)
            pcpu.add_rtl_stub(0x06F129, "Sprite_CheckDamageToPlayerSameLayer", lambda c: None)
            pcpu.add_rtl_stub(0x06EAA0, "Sprite_DirectionToFacePlayer", lambda c: None)
            pcpu.clear_ram()
            pcpu.put(0x0E90, 0x33)  # cached SprMiscD (spawn X)
            pcpu.put(0x0EB0, 0x44)  # cached SprMiscE (spawn Y)
            pcpu.put(0x0D10, 0x80)  # current X
            pcpu.put(0x0D00, 0x90)  # current Y
            pcpu.call("Oracle_Sprite_IceBlock_Main", x=0, long_call=False, db=0x3A)
            self.assertEqual(poofs, [0])
            self.assertEqual(sfx3, [0x13])
            self.assertEqual(pcpu.get(0x0D10), 0x33)
            self.assertEqual(pcpu.get(0x0D00), 0x44)

            # 4) .sink Y carry: $02=$FC + 4px sink -> $02=$00, $03=$01, hidden ($F0).
            dcpu = pb1.FullRomCpu(lib, rom_bytes, labels)

            def stub_prep(c):
                c.put(0x00, 0x40)
                c.put(0x01, 0x00)
                c.put(0x02, 0xFC)
                c.put(0x03, 0x00)
                c.cpu.c = True

            def stub_alloc(c):
                c.put(0x90, 0x00)
                c.put(0x91, 0x08)
                c.put(0x92, 0x00)
                c.put(0x93, 0x0A)

            dcpu.add_rtl_stub(0x06E416, "Sprite_PrepOamCoord", stub_prep)
            dcpu.add_rtl_stub(0x06F864, "Sprite_OAM_AllocateDeferToPlayer", stub_alloc)
            dcpu.clear_ram()
            dcpu.put(0x0DB0, 1)     # SprMiscB = falling
            dcpu.put(0x0E10, 8)     # SprTimerC = 8 -> sink depth = (16 - 8) >> 1 = 4
            dcpu.call("Oracle_Sprite_IceBlock_Draw", x=0, long_call=False, db=0x3A)
            self.assertEqual(dcpu.get(0x02), 0x00)
            self.assertEqual(dcpu.get(0x03), 0x01)
            for off in (1, 5, 9, 13):
                self.assertEqual(dcpu.get(0x0800 + off), 0xF0)


if __name__ == "__main__":
    unittest.main()
