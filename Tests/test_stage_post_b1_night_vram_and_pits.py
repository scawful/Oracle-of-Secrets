from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))

import stage_post_b1_night_vram_and_pits as stager  # noqa: E402
import check_sprite_sheet_compat as cssc  # noqa: E402

BASE_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
PROJ_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
ASAR_BIN = Path(shutil.which("asar") or "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar")


def _synthetic_rom() -> bytearray:
    """Create a synthetic LoROM image containing all addresses inspected by the stager."""
    buf = bytearray(0x200000)
    # Map $2F palettes: p0=$01, p1=$13, p2=$13
    buf[stager.OW_SPR_PAL_PC + 0x2F] = 0x01
    buf[stager.OW_SPR_PAL_PC + 0x40 + 0x2F] = 0x13
    buf[stager.OW_SPR_PAL_PC + 0x80 + 0x2F] = 0x13

    # Distinct p2 sprite pointers at OW_SPR_PTRS_EXPANDED[2] ($28:96B8) into Bank $09.
    p2_ptr_tbl = stager.OW_SPR_PTRS_EXPANDED[2]
    data_snes_cursor = 0xC000
    for m in range(0xA0):
        ptr16 = data_snes_cursor
        buf[p2_ptr_tbl + m * 2:p2_ptr_tbl + m * 2 + 2] = ptr16.to_bytes(2, "little")
        pc = stager.snes_to_pc(0x090000 | ptr16)
        payload = {
            0x1A: bytes([0x12, 0x2F, 0xA9, 0x0E, 0x0A, 0x08, 0x11, 0x06, 0x45, 0x14, 0x11, 0x41, 0x07, 0x16, 0xA9, 0xFF]),
            0x1B: bytes([0x19, 0x1A, 0x41, 0x12, 0x0F, 0xA9, 0x16, 0x13, 0xA9, 0xFF]),
            0x1C: bytes([0x13, 0x0F, 0x41, 0x0F, 0x08, 0xA9, 0x1C, 0x19, 0x45, 0x19, 0x16, 0xA9, 0x13, 0x16, 0x08, 0xFF]),
            0x32: bytes([0x0D, 0x13, 0x41, 0x04, 0x10, 0x41, 0x19, 0x06, 0x55, 0x19, 0x1B, 0x55, 0x16, 0x12, 0x58, 0x04, 0x16, 0xA9, 0xFF]),
            0x35: bytes([0x05, 0x12, 0xBA, 0x0E, 0x0A, 0x41, 0x18, 0x15, 0x58, 0x0D, 0x04, 0xA9, 0x0D, 0x13, 0x58, 0xFF]),
        }.get(m, bytes([0xFF]))
        buf[pc:pc + len(payload)] = payload
        data_snes_cursor += 0x20

    # Room header pointers ($01:B5E7 = bank $22, table at $22:8000 / PC 0x110000).
    buf[stager.ROOM_HDR_PTR_OPERAND_BANK_PC] = 0x22
    hw_initial = {0x0015: 0x00, 0x0079: 0x00, 0x00AF: 0x02, 0x00BF: 0x02, 0x00FA: 0x00}
    for rm, hw in hw_initial.items():
        addr16 = 0x9000 + rm * 14
        buf[stager.ROOM_HDR_PTR_TABLE_PC + rm * 2:stager.ROOM_HDR_PTR_TABLE_PC + rm * 2 + 2] = addr16.to_bytes(2, "little")
        hdr_pc = stager.snes_to_pc(0x220000 | addr16)
        buf[hdr_pc + 9] = hw

    # Base RoomsWithPitDamage scan operand at $07:94A6 / $07:94AB
    buf[0x394A6:0x394A8] = (0x0070).to_bytes(2, "little")
    buf[0x394AB:0x394AE] = (0x00990C).to_bytes(3, "little")
    return buf


def _make_shadow_src(root_dir: Path, glacia_flag: str = "0") -> Path:
    shadow = root_dir / "src"
    shadow.mkdir(parents=True)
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
    if glacia_flag != "0":
        cfg = cfg.replace("!ENABLE_D5_GLACIA_CHUTES           = 0", f"!ENABLE_D5_GLACIA_CHUTES           = {glacia_flag}", 1)
    (shadow / "Config" / "feature_flags.asm").write_text(cfg, encoding="utf-8")

    (shadow / "Dungeons").mkdir()
    for p in (ROOT / "Dungeons").iterdir():
        if p.name == "generated":
            continue
        (shadow / "Dungeons" / p.name).symlink_to(p)
    (shadow / "Dungeons" / "d4_water_control.asm").unlink()
    shutil.copy2(ROOT / "Dungeons" / "d4_water_control.asm", shadow / "Dungeons" / "d4_water_control.asm")
    (shadow / "Dungeons" / "generated").mkdir()
    for p in (ROOT / "Dungeons" / "generated").iterdir():
        if p.name in ("d4_water", "water_gate_runtime_tables.asm"):
            continue
        (shadow / "Dungeons" / "generated" / p.name).symlink_to(p)
    wgr = ROOT / "Dungeons" / "generated" / "water_gate_runtime_tables.asm"
    if wgr.is_file():
        shutil.copy2(wgr, shadow / "Dungeons" / "generated" / wgr.name)
    return shadow


class NightVramAndPitsStagerTest(unittest.TestCase):
    def test_protected_paths_are_rejected(self):
        self.assertIsNotNone(stager.is_protected_write_target(stager.LIVE_YAZE_DIR))
        self.assertIsNotNone(stager.is_protected_write_target(stager.LIVE_YAZE_DIR / "rom"))
        self.assertIsNotNone(stager.is_protected_write_target(stager.LIVE_ROMS_DIR / "oos168.sfc"))
        self.assertIsNotNone(stager.is_protected_write_target(stager.REPO_ROMS_DIR / "oos168x.sfc"))
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            self.assertIsNone(stager.is_protected_write_target(tdp / "staged.sfc"))
            link = tdp / "sneaky_link"
            os.symlink(stager.LIVE_ROMS_DIR, link)
            self.assertIsNotNone(stager.is_protected_write_target(link / "oos168.sfc"))

    def test_dry_run_default_never_modifies_input(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            rom_path = tdp / "in.sfc"
            raw = bytes(_synthetic_rom())
            rom_path.write_bytes(raw)
            before_sha = stager.sha256_bytes(raw)

            rc = stager.main(["--rom", str(rom_path), "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(stager.sha256_bytes(rom_path.read_bytes()), before_sha)

            # Staging into protected path must fail with exit code 3.
            rc_blocked = stager.main(["--rom", str(rom_path), "--stage-dir", str(stager.REPO_ROMS_DIR)])
            self.assertEqual(rc_blocked, 3)

    def test_stage_dir_fixes_night_vram_map2f_and_holewarps_idempotently(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            rom_path = tdp / "in.sfc"
            rom_path.write_bytes(_synthetic_rom())
            stage_dir = tdp / "out"

            rc = stager.main(["--rom", str(rom_path), "--stage-dir", str(stage_dir)])
            self.assertEqual(rc, 0)
            staged_path = stage_dir / "staged_night_vram_and_pits.sfc"
            self.assertTrue(staged_path.is_file())
            staged = staged_path.read_bytes()

            # Check Map $2F parity + holewarps.
            self.assertEqual(staged[stager.MAP_2F_P0_PAL_PC], 0x13)
            for room_id, expected_hw, _ in stager.HOLEWARP_SELF_RESET_ROOMS:
                hdr_pc = stager.resolve_room_header_pc(staged, room_id)
                self.assertEqual(staged[hdr_pc + 9], expected_hw)

            # Check Night Phase sprite lists on all 5 maps:
            # Castle maps keep Wolfos ($A9) with zero guards/Octoroks; Coast maps drop $A9 cleanly.
            for m in stager.CASTLE_QUEST_NIGHT_MAPS:
                _, list_pc = stager._decode_ow_sprite_list_pc(staged, m, 2)
                sids = {e[3] for e in stager._read_ow_sprite_entries(staged, list_pc)}
                self.assertIn(0xA9, sids)
                self.assertFalse(sids & {0x08, 0x41, 0x45})
            for m in stager.COAST_NIGHT_MAPS:
                _, list_pc = stager._decode_ow_sprite_list_pc(staged, m, 2)
                sids = {e[3] for e in stager._read_ow_sprite_entries(staged, list_pc)}
                self.assertNotIn(0xA9, sids)

            # Re-running on staged ROM is 100% idempotent (0 applied patches, identical SHA).
            res2 = subprocess.run(
                [sys.executable, str(ROOT / "Scripts/Proposals/stage_post_b1_night_vram_and_pits.py"),
                 "--rom", str(staged_path), "--json"],
                check=True, capture_output=True, text=True,
            )
            payload = json.loads(res2.stdout)
            self.assertEqual(payload["patch_count"], 0)
            self.assertEqual(payload["input_sha256"], payload["output_sha256"])

    @unittest.skipUnless(
        BASE_ROM.is_file() and ASAR_BIN.is_file(),
        "Local RO base ROM and asar required for compiled pit/stager verification",
    )
    def test_compiled_rom_includes_rm0079_and_compatible_with_glacia_chutes(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            stage_dir = tdp / "staged"
            rc = stager.main(["--rom", str(BASE_ROM), "--stage-dir", str(stage_dir)])
            self.assertEqual(rc, 0)
            staged_rom = stage_dir / "staged_night_vram_and_pits.sfc"

            z3ed = shutil.which("z3ed") or str(Path.home() / ".local" / "bin" / "z3ed")
            has_z3ed = Path(z3ed).is_file()
            z3ed_args = ["--z3ed", z3ed] if has_z3ed else []

            def _compile_shadow(tag: str, input_rom: Path, glacia_flag: str) -> bytes:
                shadow = _make_shadow_src(tdp / tag, glacia_flag=glacia_flag)
                comp = tdp / f"{tag}.sfc"
                sym = tdp / f"{tag}.sym"
                shutil.copyfile(input_rom, comp)
                subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "Scripts" / "Build" / "lyra_native_loaders.py"),
                        "--rom",
                        str(comp),
                        "--constants",
                        str(shadow / ".cache" / "special_overworld_reader_constants.asm"),
                        "--build-cache",
                        str(shadow / ".cache"),
                        *z3ed_args,
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                if has_z3ed:
                    subprocess.run(
                        [
                            sys.executable,
                            str(ROOT / "Scripts" / "Rooms" / "d4_water_rooms.py"),
                            "--derive-saved",
                            "--root",
                            str(shadow),
                            "--source",
                            str(comp),
                            "--output",
                            str(shadow / "Dungeons" / "generated"),
                            "--z3ed",
                            z3ed,
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                else:
                    d4_water = ROOT / "Dungeons" / "generated" / "d4_water"
                    if d4_water.exists():
                        (shadow / "Dungeons" / "generated" / "d4_water").symlink_to(d4_water)
                res = subprocess.run(
                    [
                        str(ASAR_BIN),
                        "--no-title-check",
                        "-I" + str(shadow),
                        "--symbols=wla",
                        f"--symbols-path={sym}",
                        str(shadow / "Oracle_main.asm"),
                        str(comp),
                    ],
                    cwd=shadow,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                return comp.read_bytes()

            # 1) Compile default flags -> Rm $0079 in RoomsWithPitDamage_Ext and stager audit passes.
            comp0_bytes = _compile_shadow("s0", staged_rom, glacia_flag="0")
            audit_0079 = stager.audit_rm_0079_pit_damage(comp0_bytes)
            self.assertEqual(audit_0079["status"], "already_clean", audit_0079)
            self.assertIn("has_0079=True", audit_0079["before"])

            # 2) Stage Glacia chutes onto our staged ROM + compile with ENABLE_D5_GLACIA_CHUTES=1
            #    -> zero collision with staged $00AF/$00BF holewarps and Rm $0079 + Glacia rooms present.
            if has_z3ed:
                mf = tdp / "hack_manifest.json"
                subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"),
                        "--root",
                        str(ROOT),
                        "--dev-rom",
                        str(staged_rom),
                        "--rom",
                        str(staged_rom),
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
                glacia_stage = tdp / "glacia_stage"
                subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "Scripts" / "Proposals" / "stage_glacia_ice_chutes.py"),
                        "--rom",
                        str(staged_rom),
                        "--manifest",
                        str(mf),
                        "--z3ed",
                        z3ed,
                        "--stage-dir",
                        str(glacia_stage),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                glacia_rom = glacia_stage / "glacia-ice-chutes.sfc"
                comp1_bytes = _compile_shadow("s1", glacia_rom, glacia_flag="1")
                audit_glacia = stager.audit_rm_0079_pit_damage(comp1_bytes)
                self.assertEqual(audit_glacia["status"], "already_clean", audit_glacia)
                self.assertIn("count=68", audit_glacia["before"])
                self.assertIn("has_0079=True", audit_glacia["before"])
                # Verify our staged holewarps ($0015/$00AF/$00BF/$00FA) survived Glacia staging + compile.
                comp1_path = tdp / "comp1_recheck.sfc"
                comp1_path.write_bytes(comp1_bytes)
                recheck = subprocess.run(
                    [sys.executable, str(ROOT / "Scripts" / "Proposals" / "stage_post_b1_night_vram_and_pits.py"),
                     "--rom", str(comp1_path), "--json"],
                    check=True, capture_output=True, text=True,
                )
                payload = json.loads(recheck.stdout)
                self.assertEqual(payload["patch_count"], 0, payload)

    @unittest.skipUnless(
        PROJ_ROM.is_file(),
        "Local RO PROJ_ROM required for full 192-map sprite compatibility check",
    )
    def test_staged_proj_rom_passes_sprite_sheet_compat_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            stage_dir = tdp / "staged_proj"
            rc = stager.main(["--rom", str(PROJ_ROM), "--stage-dir", str(stage_dir)])
            self.assertEqual(rc, 0)
            staged = (stage_dir / "staged_night_vram_and_pits.sfc").read_bytes()
            compat = cssc.scan_rom_sprite_compat(staged, root=ROOT)
            self.assertEqual(compat["summary"]["ow_palette_oob"], 0)
            self.assertEqual(compat["summary"]["ow_invalid_sheet_fmt"], 0)
            self.assertEqual(compat["summary"]["ow_sheet_mismatches"], 0)
            self.assertEqual(compat["summary"]["ow_phase_palette_parity_warns"], 0)


if __name__ == "__main__":
    unittest.main()
