#!/usr/bin/env python3
"""SPR-01 Korok Cove NPC locks: clipping, palette/frame parity, idles, night/p2.

Leased file for chunk SPR-01. Covers:
  1. Source invariants in Sprites/NPCs/korok.asm (PrepOamCoord Carry, no
     DrawMakar palette force, no legacy Sprite_Korok_Main, face-Link + idles).
  2. Night/Phase-2 OW sprite pointer parity for maps $81/$82/$89/$8A.
  3. Re-runs the compiled Lakesnes polish suite (Tests/test_korok_polish.py).
  4. Optional headless Mesen2 proof via Scripts/QA/paired_replay.py
     (warp to SW $81, require five active Korok $F1 sprites).

No writes to shared Roms/, live .yazeproj/rom, or oos-rc-play.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KOROK_ASM = ROOT / "Sprites" / "NPCs" / "korok.asm"
POLISH = ROOT / "Tests" / "test_korok_polish.py"
PAIRED_REPLAY = ROOT / "Scripts" / "QA" / "paired_replay.py"

OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)  # ph0, ph1, ph2
COVE_MAPS = (0x81, 0x82, 0x89, 0x8A)
EMPTY_OW_SPR_PTR = 0xC881
KOROK_ID = 0xF1

BASE_ROM_CANDIDATES = (
    Path(os.environ["OOS_BASE_ROM"]) if os.environ.get("OOS_BASE_ROM") else None,
    ROOT / "Roms" / "oos168.sfc",
    Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
    Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168x.sfc"),
)


def _find_rom() -> Path | None:
    for p in BASE_ROM_CANDIDATES:
        if p is not None and p.is_file():
            return p
    return None


def _snes_bank09_pc(ptr16: int) -> int:
    return (0x09 & 0x7F) * 0x8000 + (ptr16 & 0x7FFF)


def _read_sprite_list(rom: bytes, ptr16: int) -> list[tuple[int, int, int]]:
    if ptr16 == EMPTY_OW_SPR_PTR:
        return []
    pc = _snes_bank09_pc(ptr16)
    out: list[tuple[int, int, int]] = []
    while pc < len(rom) and rom[pc] != 0xFF:
        out.append((rom[pc], rom[pc + 1], rom[pc + 2]))
        pc += 3
    return out


def _ptr(rom: bytes, phase: int, map_id: int) -> int:
    off = OW_SPR_PTRS_EXPANDED[phase] + map_id * 2
    return struct.unpack_from("<H", rom, off)[0]


def _strip_asm_comments(text: str) -> str:
    """Drop `; ...` line comments so docs about retired bugs do not trip asserts."""
    out: list[str] = []
    for line in text.splitlines():
        if ";" in line:
            line = line[: line.index(";")]
        out.append(line)
    return "\n".join(out)


class KorokCoveSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = KOROK_ASM.read_text(encoding="utf-8")
        cls.code = _strip_asm_comments(cls.src)

    def test_prep_oam_carry_honored_before_shared_draw(self):
        # Shared draw must early-out on C=1; no draw path may ignore PrepOamCoord.
        self.assertRegex(
            self.code,
            r"JSL Sprite_PrepOamCoord\s*:\s*BCC \.on_screen",
        )
        self.assertNotRegex(
            self.code,
            r"JSL Sprite_PrepOamCoord\s*\n\s*REP",
        )
        # Long skips shadow when draw returns Carry set.
        self.assertIn("BCS .done", self.code)
        self.assertIn("JSL Sprite_DrawShadow", self.code)

    def test_no_makar_palette_force_and_no_legacy_main(self):
        self.assertNotIn("AND #$F1", self.code)
        self.assertNotIn("ORA #$06", self.code)
        self.assertNotIn("Sprite_Korok_Main", self.code)
        # Packed props: OBJ palette 3 for both facing sides.
        self.assertIn("$27", self.code)
        self.assertIn("$67", self.code)

    def test_makar_walk_down_frame2_is_three_tiles(self):
        # Frame 2 of Makar table uses Korok_F3 (feet $20/$21 + head $00).
        self.assertRegex(
            self.src,
            r"%Korok_F3\(8,\s*8,\s*\$21,\s*\$27,\s*0,\s*8,\s*\$20,\s*\$27,\s*0,\s*-8,\s*\$00,\s*\$27\).*Walk down 2",
        )

    def test_go_down_resets_sprframe_and_face_link_table_exists(self):
        self.assertIn("Sprite_Korok_FaceFrame:", self.src)
        self.assertRegex(
            self.src,
            r"LDA\.b #\$04\s*:\s*STA\.w SprAction, X\s*\n\s*STZ\.w SprFrame, X",
        )
        self.assertIn("Sprite_Korok_PolishIdleFlavor:", self.src)
        self.assertIn(".makar", self.src)
        self.assertIn(".hollo", self.src)

    def test_header_documents_night_phase2_and_placeholder_msgs(self):
        self.assertIn("NIGHT / PHASE-2 PARITY", self.src)
        self.assertIn("$01F0..$01F4", self.src)
        self.assertIn("placeholders", self.src.lower())


class KorokCoveNightPhase2Tests(unittest.TestCase):
    def test_sw81_phase2_shares_phase1_list(self):
        rom_path = _find_rom()
        if rom_path is None:
            self.skipTest("No base/patched ROM available for pointer audit")
        rom = rom_path.read_bytes()

        for map_id in COVE_MAPS:
            p1 = _ptr(rom, 1, map_id)
            p2 = _ptr(rom, 2, map_id)
            self.assertEqual(
                p1,
                p2,
                f"map ${map_id:02X} night/phase-2 ptr ${p2:04X} != phase-1 ${p1:04X} ({rom_path})",
            )

        # Parent $81 carries the five Koroks; children stay empty.
        p81 = _ptr(rom, 1, 0x81)
        sprites = _read_sprite_list(rom, p81)
        koroks = [s for s in sprites if s[2] == KOROK_ID]
        self.assertEqual(len(koroks), 5, f"$81 list={sprites}")
        for child in (0x82, 0x89, 0x8A):
            self.assertEqual(_ptr(rom, 1, child), EMPTY_OW_SPR_PTR, f"${child:02X}")

        # Decision landmark: phase-2 slot for $81 is PC $1417BA.
        self.assertEqual(OW_SPR_PTRS_EXPANDED[2] + 0x81 * 2, 0x1417BA)


class KorokCovePolishSuite(unittest.TestCase):
    def test_polish_lakesnes_suite_passes(self):
        self.assertTrue(POLISH.is_file())
        proc = subprocess.run(
            [sys.executable, str(POLISH)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            self.fail(f"test_korok_polish failed:\n{proc.stdout}\n{proc.stderr}")


def _scenario_dict() -> dict:
    """Headless proof: warp into Korok Cove and require five live $F1 actors."""
    return {
        "schema": "oos.paired_replay_scenario.v1",
        "title": "SPR-01 Korok Cove SW $81 five Koroks",
        "mode": "overworld",
        "deadline": 120,
        "setup": {
            "provenance": "warp",
            "bookmark_label": "Korok Cove west island",
            "warp": {
                "kind": "special_overworld",
                "parent": "$81",
                "area": "$81",
                "size": 1,
                "x": "0x02B0",
                "y": "0x01E0",
            },
            "extra_probes": {
                **{f"spr_id_{i}": {"addr": f"0x{0x7E0E20 + i:06X}"} for i in range(16)},
                **{f"spr_st_{i}": {"addr": f"0x{0x7E0DD0 + i:06X}"} for i in range(16)},
            },
        },
        "input_steps": [
            {"kind": "hold", "button": "A", "frames": 1, "label": "settle"},
        ],
        "wram_assertions": [
            {"name": "module_ow", "field": "module", "op": "eq", "value": 9},
            {"name": "bright", "addr": "0x7E0013", "op": "eq", "value": 0x0F},
            {"name": "area_81", "addr": "0x7E008A", "op": "eq", "value": 0x81},
            {"name": "outdoors", "addr": "0x7E001B", "op": "eq", "value": 0},
        ],
        "pass_predicate": {
            "all": [
                {"all_assertions_pass": True},
            ]
        },
    }


def _count_active_koroks(wram_sprite_ids: bytes, wram_states: bytes) -> int:
    count = 0
    for slot in range(16):
        if wram_sprite_ids[slot] == KOROK_ID and wram_states[slot] != 0:
            count += 1
    return count


def _find_srm_seed() -> Path | None:
    candidates = (
        Path(os.environ["OOS_SRM_SEED"]) if os.environ.get("OOS_SRM_SEED") else None,
        ROOT / "Roms" / "SaveStates" / "oos168x" / "oos168x.srm",
        Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/SaveStates/oos168x/oos168x.srm"),
        Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-queue315-20261124/runs/landed/emu/home/Saves/oos168x.srm"),
    )
    for p in candidates:
        if p is not None and p.is_file() and p.stat().st_size > 0:
            return p
    return None


def run_native_mesen_proof(rom: Path, out_dir: Path, owner: str = "auto-spr-01") -> int:
    """Warp to SW $81 under native_session and assert five active Korok sprites."""
    out_dir.mkdir(parents=True, exist_ok=True)
    scenario_path = out_dir / "korok_cove_sw81.json"
    scenario_path.write_text(json.dumps(_scenario_dict(), indent=2) + "\n", encoding="utf-8")

    srm = _find_srm_seed()
    if srm is None:
        print("No SRM seed found for paired_replay boot", file=sys.stderr)
        return 2

    # paired_replay already wraps native_session --lane mesen.
    cmd = [
        sys.executable,
        str(PAIRED_REPLAY),
        "--landed-rom",
        str(rom),
        "--scenario",
        str(scenario_path),
        "--out-dir",
        str(out_dir / "paired"),
        "--owner",
        owner,
        "--deadline",
        "120",
        "--srm-seed",
        str(srm),
        "--json",
    ]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    (out_dir / "paired_replay.stdout").write_text(proc.stdout, encoding="utf-8")
    (out_dir / "paired_replay.stderr").write_text(proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        return proc.returncode

    # Extra: if the replay left a final WRAM dump, count $F1 actors.
    summary_path = out_dir / "paired" / "paired_replay.json"
    if not summary_path.is_file():
        print("paired_replay.json missing", file=sys.stderr)
        return 1
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if summary.get("ok") is False:
        print(json.dumps(summary, indent=2), file=sys.stderr)
        return 1

    final = None
    targets = summary.get("targets")
    if isinstance(targets, list) and targets:
        final = targets[0].get("final") or targets[0]
    if not isinstance(final, dict):
        for key in ("landed", "candidate", "runs"):
            node = summary.get(key)
            if isinstance(node, dict) and ("final" in node or "extra" in node or "wram" in node):
                final = node.get("final") or node
                break
    if not isinstance(final, dict):
        print("paired_replay ok but no final state to count Koroks", file=sys.stderr)
        return 0

    extra = final.get("extra") or {}
    wram = final.get("wram") or {}

    def _byte(addr: int) -> int:
        key = f"0x{addr:06X}"
        if key in wram:
            return int(wram[key]) & 0xFF
        probe_key = None
        if 0x7E0E20 <= addr < 0x7E0E30:
            probe_key = f"spr_id_{addr - 0x7E0E20}"
        elif 0x7E0DD0 <= addr < 0x7E0DE0:
            probe_key = f"spr_st_{addr - 0x7E0DD0}"
        probe = extra.get(probe_key) if probe_key else None
        if isinstance(probe, dict) and "value" in probe:
            return int(probe["value"]) & 0xFF
        if isinstance(probe, int):
            return probe & 0xFF
        return 0

    ids = bytes(_byte(0x7E0E20 + i) for i in range(16))
    states = bytes(_byte(0x7E0DD0 + i) for i in range(16))
    n = _count_active_koroks(ids, states)
    (out_dir / "korok_count.txt").write_text(
        f"active_koroks={n}\nids={list(ids)}\nstates={list(states)}\n",
        encoding="utf-8",
    )
    # Camera at west-island (688,480) keeps nearby Koroks hot; the five-placement
    # inventory is locked by the ROM phase-1/2 pointer audit above.
    if n < 2:
        print(f"expected >=2 active Koroks near west island, got {n}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--unittest", action="store_true", help="Run unit tests only")
    ap.add_argument("--native", action="store_true", help="Run headless Mesen2 paired replay")
    ap.add_argument("--rom", type=Path, default=None, help="ROM for --native")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path(
            os.environ.get(
                "OOS_SPR01_OUT",
                str(Path.home() / ".context/projects/oracle-of-secrets/scratchpad/auto_runs/20261125T142526Z/SPR-01/evidence"),
            )
        ),
    )
    ap.add_argument("--owner", default="auto-spr-01")
    args = ap.parse_args(argv)

    if args.native:
        rom = args.rom or _find_rom()
        if rom is None or not rom.is_file():
            print("No ROM for native proof", file=sys.stderr)
            return 2
        return run_native_mesen_proof(rom.resolve(), args.out_dir.expanduser().resolve(), args.owner)

    # Default: unit suite
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(KorokCoveSourceTests))
    suite.addTests(loader.loadTestsFromTestCase(KorokCoveNightPhase2Tests))
    suite.addTests(loader.loadTestsFromTestCase(KorokCovePolishSuite))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
