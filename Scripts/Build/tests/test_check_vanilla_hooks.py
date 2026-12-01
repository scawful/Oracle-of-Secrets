#!/usr/bin/env python3
"""Unit tests for Scripts/Build/check_vanilla_hooks.py (Phase 0 hook guard)."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BUILD_DIR.parent.parent
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import check_vanilla_hooks as cvh  # noqa: E402


def _write_fixture(
    tmp: Path,
    *,
    usdasm_banks: dict[str, str],
    asm_files: dict[str, str],
    wla_labels: list[str],
    wla_mappings: list[str],
    hooks_json: dict | None = None,
    rom_patches: dict[int, bytes] | None = None,
    allowlist: dict | None = None,
) -> dict[str, Path]:
    usdasm_dir = tmp / "usdasm"
    usdasm_dir.mkdir(parents=True, exist_ok=True)
    for name, content in usdasm_banks.items():
        (usdasm_dir / name).write_text(content, encoding="utf-8")

    root = tmp / "repo"
    root.mkdir(parents=True, exist_ok=True)
    source_file_lines: list[str] = []
    file_ids: dict[str, str] = {}
    for idx, (rel, content) in enumerate(sorted(asm_files.items()), start=1):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        fid = f"{idx:04x}"
        file_ids[rel] = fid
        source_file_lines.append(f"{fid} 00000000 {rel}")

    sym_lines = [
        "; synthetic wla sym",
        "[labels]",
        *wla_labels,
        "",
        "[source files]",
        *source_file_lines,
        "",
        "[addr-to-line mapping]",
        *wla_mappings,
        "",
    ]
    sym_path = tmp / "test.sym"
    sym_path.write_text("\n".join(sym_lines), encoding="utf-8")

    out: dict[str, Path] = {
        "root": root,
        "usdasm": usdasm_dir,
        "sym": sym_path,
    }

    if hooks_json is not None:
        hp = tmp / "hooks.json"
        hp.write_text(json.dumps(hooks_json), encoding="utf-8")
        out["hooks_json"] = hp

    if rom_patches is not None:
        buf = bytearray(0x400000)
        for pc, data in rom_patches.items():
            buf[pc : pc + len(data)] = data
        rp = tmp / "test.sfc"
        rp.write_bytes(bytes(buf))
        out["rom"] = rp

    if allowlist is not None:
        ap = tmp / "allowlist.json"
        ap.write_text(json.dumps(allowlist), encoding="utf-8")
        out["allowlist"] = ap

    return out


class TestVanillaHookGuard(unittest.TestCase):
    def test_h1_skyelev_orphaned_local_exit_flagged_and_fixed(self) -> None:
        """Reproduces D6 reset ground-truth: #Label preserves local scope for .exit."""
        bank02 = """
Underworld_HandleScrolling:
#_02BB61: CMP.w #$FFFF
#_02BB64: BEQ .exit
#_02BB77: CPX.b #$02
#_02BB79: BNE .exit

#UnderworldSyncBG1and2Scroll:
#_02BB7B: REP #$20
#_02BB7D: LDA.b $E2
#_02BB7F: STA.b $E0
#_02BB81: LDA.b $E8
#_02BB83: STA.b $E6
.exit
#_02BB85: SEP #$20
#_02BB87: RTS

OverworldTransitionDirections:
#_02BB88: dw $0008
"""
        # Bad hook: 13 bytes ($02BB7B..$02BB88) covers .exit at $02BB85
        bad_asm = """
org $02BB7B ; @hook name=SkyElev_Sync kind=jsl protected_size=13
  JSL SkyElev_Sync
  SEP #$20
  RTS
  NOP #6
"""
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_02.asm": bank02},
                asm_files={"Dungeons/sky.asm": bad_asm},
                wla_labels=["65:ECDF SkyElev_Sync"],
                wla_mappings=[
                    "02:BB7B 0001:00000003",
                    "02:BB7F 0001:00000004",
                    "02:BB81 0001:00000005",
                    "02:BB82 0001:00000006",
                ],
            )
            _, hits = cvh.analyze_vanilla_hooks(fx["sym"], fx["root"], fx["usdasm"])
            h1 = [h for h in hits if h.rule == "H1"]
            self.assertEqual(len(h1), 1)
            self.assertEqual(h1[0].target_hex, "$02BB85")
            self.assertEqual(h1[0].target_label, ".exit")
            self.assertEqual(len(h1[0].incoming_sources), 2)

        # Good hook: 10 bytes ($02BB7B..$02BB85) stops before .exit
        good_asm = """
org $02BB7B ; @hook name=SkyElev_Sync kind=jsl protected_size=10
  JSL SkyElev_Sync
  SEP #$20
  RTS
  NOP #3
"""
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_02.asm": bank02},
                asm_files={"Dungeons/sky.asm": good_asm},
                wla_labels=["65:ECDF SkyElev_Sync"],
                wla_mappings=[
                    "02:BB7B 0001:00000003",
                    "02:BB7F 0001:00000004",
                    "02:BB81 0001:00000005",
                    "02:BB82 0001:00000006",
                ],
            )
            _, hits = cvh.analyze_vanilla_hooks(fx["sym"], fx["root"], fx["usdasm"])
            self.assertEqual(hits, [])

    def test_h1_ignored_when_every_incoming_source_is_patched(self) -> None:
        bank01 = """
Caller:
#_018000: JSR TargetMid
#_018003: RTS
Target:
#_018010: NOP
TargetMid:
#_018012: RTS
"""
        asm = """
org $018000
  NOP #3
org $018010
  JSL MyNewTarget
"""
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_01.asm": bank01},
                asm_files={"Core/patch.asm": asm},
                wla_labels=["20:8000 MyNewTarget"],
                wla_mappings=[
                    "01:8000 0001:00000003",
                    "01:8010 0001:00000005",
                ],
            )
            _, hits = cvh.analyze_vanilla_hooks(fx["sym"], fx["root"], fx["usdasm"])
            self.assertEqual([h for h in hits if h.rule == "H1"], [])

    def test_h1_jump_table_dw_targeting_code(self) -> None:
        bank01 = """
JumpTable:
#_01C2C3: dw RoomTag_Holes1
RoomTag_Holes0:
#_01CC00: LDA #$00
#_01CC02: BRA RoomTag_Holes1
RoomTag_Holes1:
#_01CC04: RTS
"""
        asm = """
org $01CC00
  JML NewHoles : NOP
"""
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_01.asm": bank01},
                asm_files={"Dungeons/holes.asm": asm},
                wla_labels=["30:8000 NewHoles"],
                wla_mappings=[
                    "01:CC00 0001:00000003",
                    "01:CC04 0001:00000003",
                ],
            )
            _, hits = cvh.analyze_vanilla_hooks(fx["sym"], fx["root"], fx["usdasm"])
            h1 = [h for h in hits if h.rule == "H1"]
            self.assertEqual(len(h1), 1)
            self.assertEqual(h1[0].target_hex, "$01CC04")
            self.assertTrue(any("dw RoomTag_Holes1" in s for s in h1[0].incoming_sources))

    def test_h2_self_tail_jump_caught_and_named_trampoline_allowed(self) -> None:
        """Reproduces big-chest COLMAPA JML $0199E9/$0199EF vs named trampoline."""
        bank01 = """
RoomDraw_TableRock4x3:
#_0199E6: LDA.w #$0004
#_0199E9: JMP.w RoomDraw_1x3N_rightwards
RoomDraw_1x3N_rightwards:
#_018D80: RTS
RoomDraw_SpiralStairsUpper:
#_01A563: LDA.w #$0004
#_01A566: JSR $8D80
"""
        asm = """
org $0199E6 ; @hook name=SealedDecorNS kind=jml target=SealedDecorNS protected_size=6
  JML SealedDecorNS : NOP #2
org $01A563 ; @hook name=SpiralStair kind=jml target=SpiralStair protected_size=11
  JML SpiralStair
SpiralStairVanilla:
  LDA.w #$0004 : JSR $8D80 : RTL
org $738000
SealedDecorNS:
  JML $0199E9
SpiralStair:
  JSL SpiralStairVanilla
  RTL
"""
        pc_jml_bad = cvh.snes_to_lorom_pc(0x73, 0x8000)
        pc_jsl_ok = cvh.snes_to_lorom_pc(0x73, 0x8004)
        pc_tramp = cvh.snes_to_lorom_pc(0x01, 0xA567)
        rom_patches = {
            pc_jml_bad: bytes([0x5C, 0xE9, 0x99, 0x01]),  # JML $0199E9
            pc_jsl_ok: bytes([0x22, 0x67, 0xA5, 0x01]),   # JSL $01A567
            pc_tramp: bytes([0xA9, 0x04, 0x00]),          # LDA #$0004 (not NOP)
        }
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_01.asm": bank01},
                asm_files={"Dungeons/decor.asm": asm},
                wla_labels=[
                    "73:8000 SealedDecorNS",
                    "73:8004 SpiralStair",
                    "01:A567 SpiralStairVanilla",
                ],
                wla_mappings=[
                    "01:99E6 0001:00000003",
                    "01:99EA 0001:00000003",
                    "01:A563 0001:00000005",
                    "01:A567 0001:00000007",
                    "73:8000 0001:0000000A",
                    "73:8004 0001:0000000C",
                ],
                rom_patches=rom_patches,
            )
            _, hits = cvh.analyze_vanilla_hooks(
                fx["sym"], fx["root"], fx["usdasm"], rom_path=fx["rom"]
            )
            h2 = [h for h in hits if h.rule == "H2"]
            self.assertEqual(len(h2), 1)
            self.assertEqual(h2[0].address_hex, "$0199E6")
            self.assertEqual(h2[0].target_hex, "$0199E9")

    def test_h3_runs_into_data_label_and_ignores_null_padding(self) -> None:
        bank02 = """
UnderworldSyncBG1and2Scroll:
#_02BB7B: REP #$20
#_02BB87: RTS
OverworldTransitionDirections:
#_02BB88: dw $0008
#_02BB8A: dw $0004
NULL_02FF00:
#_02FF00: db $FF
"""
        asm = """
org $02BB7B ; @hook protected_size=16
  JSL CustomSync : NOP #12
org $02FEFC
  JSL PadTramp : NOP #4
"""
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_02.asm": bank02},
                asm_files={"Dungeons/overrun.asm": asm},
                wla_labels=["65:8000 CustomSync", "65:8010 PadTramp"],
                wla_mappings=[
                    "02:BB7B 0001:00000003",
                    "02:BB7F 0001:00000003",
                    "02:FEFC 0001:00000005",
                    "02:FF00 0001:00000005",
                ],
            )
            _, hits = cvh.analyze_vanilla_hooks(fx["sym"], fx["root"], fx["usdasm"])
            h3 = [h for h in hits if h.rule == "H3"]
            self.assertEqual(len(h3), 1)
            self.assertEqual(h3[0].target_label, "OverworldTransitionDirections")
            self.assertEqual(h3[0].target_hex, "$02BB88")

    def test_allowlist_matching_and_stale_sha256_rereport(self) -> None:
        bank02 = """
Caller:
#_02BB79: BNE .exit
#Target:
#_02BB7B: REP #$20
.exit
#_02BB85: SEP #$20
#_02BB87: RTS
"""
        asm = """
org $02BB7B ; @hook protected_size=13
  JSL CustomSync : NOP #9
"""
        pc = cvh.snes_to_lorom_pc(0x02, 0xBB7B)
        emitted = bytes([0x22, 0x00, 0x80, 0x65] + [0xEA] * 9)
        good_sha = hashlib.sha256(emitted).hexdigest()

        with tempfile.TemporaryDirectory() as td:
            # Matching SHA -> allowlisted
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_02.asm": bank02},
                asm_files={"Dungeons/al.asm": asm},
                wla_labels=["65:8000 CustomSync"],
                wla_mappings=["02:BB7B 0001:00000003", "02:BB7F 0001:00000003"],
                rom_patches={pc: emitted},
                allowlist={
                    "version": 1,
                    "entries": [
                        {
                            "address": "$02BB7B",
                            "span_len": 13,
                            "sha256": good_sha,
                            "rule": "H1",
                            "reason": "reviewed",
                            "reviewed_by": "claude",
                            "commit": "abc1234",
                        }
                    ],
                },
            )
            _, hits = cvh.analyze_vanilla_hooks(
                fx["sym"],
                fx["root"],
                fx["usdasm"],
                rom_path=fx["rom"],
                allowlist_path=fx["allowlist"],
            )
            self.assertEqual(len(hits), 1)
            self.assertTrue(hits[0].allowlisted)
            self.assertFalse(hits[0].stale_allowlist)

            # Changed SHA -> stale allowlist, reported again
            fx["allowlist"].write_text(
                json.dumps(
                    {
                        "version": 1,
                        "entries": [
                            {
                                "address": "$02BB7B",
                                "span_len": 13,
                                "sha256": "0" * 64,
                                "rule": "H1",
                                "reason": "old bytes",
                                "reviewed_by": "claude",
                                "commit": "abc1234",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _, hits2 = cvh.analyze_vanilla_hooks(
                fx["sym"],
                fx["root"],
                fx["usdasm"],
                rom_path=fx["rom"],
                allowlist_path=fx["allowlist"],
            )
            self.assertEqual(len(hits2), 1)
            self.assertFalse(hits2[0].allowlisted)
            self.assertTrue(hits2[0].stale_allowlist)

    def test_cli_phase0_always_exits_zero_and_repo_allowlist_is_empty(self) -> None:
        repo_al = REPO_ROOT / "Data" / "hook_guard_allowlist.json"
        data = json.loads(repo_al.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["entries"], [])

        bank02 = """
Caller:
#_02BB79: BNE .exit
#Target:
#_02BB7B: REP #$20
.exit
#_02BB85: SEP #$20
"""
        asm = "org $02BB7B ; @hook protected_size=12\n  JSL X : NOP #8\n"
        with tempfile.TemporaryDirectory() as td:
            fx = _write_fixture(
                Path(td),
                usdasm_banks={"bank_02.asm": bank02},
                asm_files={"Dungeons/cli.asm": asm},
                wla_labels=["65:8000 X"],
                wla_mappings=["02:BB7B 0001:00000002", "02:BB7F 0001:00000002"],
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_DIR / "check_vanilla_hooks.py"),
                    "--symbols",
                    str(fx["sym"]),
                    "--root",
                    str(fx["root"]),
                    "--usdasm",
                    str(fx["usdasm"]),
                    "--allowlist",
                    str(repo_al),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("H1=1", proc.stdout)


if __name__ == "__main__":
    unittest.main()
