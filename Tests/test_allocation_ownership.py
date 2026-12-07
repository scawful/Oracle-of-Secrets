#!/usr/bin/env python3
"""Unit & regression tests for Scripts/Build/check_allocation_ownership.py
and Config/allocation_ownership.json WRAM $7F5xxx dynamic NMI uploader slices.

All tests are strictly read-only on the repository; negative tests mutate only
disposable copies inside TemporaryDirectory.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Build", "Scripts/Generate"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_allocation_ownership as audit  # noqa: E402

SCRIPT_PATH = REPO_ROOT / "Scripts" / "Build" / "check_allocation_ownership.py"
LEDGER_PATH = REPO_ROOT / "Config" / "allocation_ownership.json"


def _minimal_temp_repo(
    ledger_mutator=None,
    symbols_mutator=None,
    extra_asm: dict[str, str] | None = None,
) -> tempfile.TemporaryDirectory[str]:
    """Create a disposable repo copy containing Config/allocation_ownership.json,
    feature flags/macros, and all shared provenance files needed for auditing."""
    tmp = tempfile.TemporaryDirectory()
    tmp_root = Path(tmp.name)

    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    if ledger_mutator is not None:
        ledger_mutator(ledger)

    dst_ledger = tmp_root / "Config" / "allocation_ownership.json"
    dst_ledger.parent.mkdir(parents=True, exist_ok=True)
    dst_ledger.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")

    # Copy Util/macros.asm and Config/*_flags.asm for _load_global_defines
    for rel in (
        "Util/macros.asm",
        "Config/feature_flags.asm",
        "Config/module_flags.asm",
        "Core/ram.asm",
        "Core/symbols.asm",
    ):
        src = REPO_ROOT / rel
        if src.is_file():
            dst = tmp_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    # Copy all shared provenance files referenced by WRAM $7F5xxx claims
    sources = ledger.get("sources", {})
    for claim in ledger.get("claims", []):
        if (
            claim.get("status") == "shared"
            and claim.get("space") == "wram"
            and claim.get("base") is not None
            and audit.WRAM_7F5_START <= claim["base"] < audit.WRAM_7F5_END
        ):
            for key in claim.get("provenance", []):
                info = sources.get(key)
                if info and info.get("source_set") == "shared":
                    src = REPO_ROOT / info["path"]
                    if src.is_file():
                        dst = tmp_root / info["path"]
                        if not dst.exists():
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(src, dst)

    if symbols_mutator is not None:
        sym_path = tmp_root / "Core" / "symbols.asm"
        sym_path.write_text(
            symbols_mutator(sym_path.read_text(encoding="utf-8")),
            encoding="utf-8",
        )

    if extra_asm:
        for rel, content in extra_asm.items():
            dst = tmp_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")

    return tmp


class TestAllocationOwnershipAudit(unittest.TestCase):
    def test_live_repo_allocation_ownership_passes(self) -> None:
        res = audit.audit_allocation_ownership(REPO_ROOT)
        self.assertTrue(res.passed, f"Unexpected violations: {res.violations}")
        self.assertEqual(res.violations, [])
        self.assertGreaterEqual(res.wram_7f5_claims_checked, 48)
        self.assertGreaterEqual(res.nmi_state_symbols_checked, 30)
        self.assertGreaterEqual(res.asm_files_scanned, 400)

        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--root", str(REPO_ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["passed"])
        self.assertEqual(payload["violation_count"], 0)

    def test_expected_nmi_uploader_slices_registered(self) -> None:
        ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in ledger["claims"]}
        expected = {
            "minecart_nmi_wram_7f5ae0": (0x7F5AE0, 6),
            "cat_nmi_wram_7f5ae6": (0x7F5AE6, 6),
            "cucco_nmi_wram_7f5aec": (0x7F5AEC, 4),
            "running_man_nmi_wram_7f5adb": (0x7F5ADB, 3),
            "wayward_npc_nmi_wram_7f57ea": (0x7F57EA, 8),
            "hylian_guard_nmi_wram_7f57d8": (0x7F57D8, 8),
            "wolfos_nmi_wram_7f5f22": (0x7F5F22, 3),
            "king_dodongo_nmi_wram_7f5af0": (0x7F5AF0, 5),
            "kydrog_4bpp_nmi_wram_7f5af5": (0x7F5AF5, 6),
            "nmi_arbiter_slot1_wram_7f5f02": (0x7F5F02, 32),
        }
        for cid, (base, size) in expected.items():
            self.assertIn(cid, by_id, f"Missing expected claim {cid}")
            self.assertEqual(by_id[cid]["space"], "wram")
            self.assertEqual(by_id[cid]["base"], base)
            self.assertEqual(by_id[cid]["size"], size)

    def test_negative_wram_7f5_ledger_overlap_fails(self) -> None:
        def mutate(ledger: dict) -> None:
            ledger["claims"].append({
                "id": "rogue_minecart_overlap",
                "owner": "Synthetic overlapping NMI uploader ($7F5AE2-$7F5AE4)",
                "space": "wram",
                "base": 0x7F5AE2,
                "size": 3,
                "status": "shared",
                "condition": {},
                "lifetime": "Synthetic negative test",
                "reset": "Synthetic negative test",
                "save": "Volatile WRAM",
                "provenance": ["shared:Core/symbols.asm"],
                "anchors": [],
            })

        with _minimal_temp_repo(ledger_mutator=mutate) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            overlaps = [v for v in res.violations if v["kind"] == "ledger_overlap"]
            self.assertTrue(
                any(
                    "rogue_minecart_overlap" in v["owners"]
                    and "minecart_nmi_wram_7f5ae0" in v["owners"]
                    and v["start"] == "$7F5AE2"
                    for v in overlaps
                ),
                f"Expected WRAM overlap with minecart_nmi_wram_7f5ae0, got: {res.violations}",
            )

    def test_negative_save_buffer_overlap_fails(self) -> None:
        def mutate(ledger: dict) -> None:
            # Find any existing shared save_buffer claim with base+size
            target = next(
                c
                for c in ledger["claims"]
                if c["status"] == "shared"
                and c["space"] == "save_buffer"
                and c.get("base") is not None
                and c.get("size") is not None
                and not c.get("container")
                and not c.get("condition")
            )
            ledger["claims"].append({
                "id": "rogue_sram_overlap",
                "owner": "Synthetic overlapping SRAM flag",
                "space": "save_buffer",
                "base": target["base"],
                "size": 1,
                "status": "shared",
                "condition": {},
                "lifetime": "Synthetic negative test",
                "reset": "Synthetic negative test",
                "save": "SRAM",
                "provenance": ["shared:Core/sram.asm"],
                "anchors": [],
            })

        with _minimal_temp_repo(ledger_mutator=mutate) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            overlaps = [v for v in res.violations if v["kind"] == "ledger_overlap"]
            self.assertTrue(
                any("rogue_sram_overlap" in v["owners"] for v in overlaps),
                f"Expected save_buffer overlap, got: {res.violations}",
            )

    def test_negative_new_snes_rom_overlap_fails(self) -> None:
        def mutate(ledger: dict) -> None:
            for cid, base in (("rogue_rom_a", 0x3D8000), ("rogue_rom_b", 0x3D8010)):
                ledger["claims"].append({
                    "id": cid,
                    "owner": f"Synthetic ROM slice {cid}",
                    "space": "snes_rom",
                    "base": base,
                    "size": 0x40,
                    "status": "shared",
                    "condition": {},
                    "lifetime": "Static ROM",
                    "reset": "ROM",
                    "save": "ROM",
                    "provenance": ["shared:Core/symbols.asm"],
                    "anchors": [],
                })

        with _minimal_temp_repo(ledger_mutator=mutate) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            overlaps = [v for v in res.violations if v["kind"] == "ledger_overlap"]
            self.assertTrue(
                any(
                    set(v["owners"]) == {"rogue_rom_a", "rogue_rom_b"}
                    for v in overlaps
                ),
                f"Expected new snes_rom overlap, got: {res.violations}",
            )

    def test_negative_binding_address_drift_fails(self) -> None:
        def drift_symbols(txt: str) -> str:
            self.assertIn("RunningMan_VramState = $7F5ADB", txt)
            return txt.replace(
                "RunningMan_VramState = $7F5ADB",
                "RunningMan_VramState = $7F5AD9",
                1,
            )

        with _minimal_temp_repo(symbols_mutator=drift_symbols) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            kinds = {v["kind"] for v in res.violations}
            self.assertIn("binding_address_drift", kinds)
            self.assertIn("asm_wram_collision", kinds)

    def test_negative_unregistered_nmi_vramstate_fails(self) -> None:
        def add_unregistered(txt: str) -> str:
            return txt + "\nRogueNpc_VramState = $7F57D5 ; unregistered test uploader\n"

        with _minimal_temp_repo(symbols_mutator=add_unregistered) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            unreg = [v for v in res.violations if v["kind"] == "unregistered_nmi_wram"]
            self.assertTrue(
                any(v["symbol"] == "RogueNpc_VramState" for v in unreg),
                f"Expected unregistered_nmi_wram for RogueNpc_VramState, got: {res.violations}",
            )

    def test_negative_duplicate_asm_7f5_symbol_collision_fails(self) -> None:
        extra = {
            "Sprites/NPCs/rogue_collider.asm": (
                "; Synthetic collision with Cat_VramState ($7F5AE6)\n"
                "RogueCollider_State = $7F5AE6\n"
            )
        }
        with _minimal_temp_repo(extra_asm=extra) as tmp_dir:
            res = audit.audit_allocation_ownership(Path(tmp_dir))
            self.assertFalse(res.passed)
            collisions = [v for v in res.violations if v["kind"] == "asm_wram_collision"]
            self.assertTrue(
                any(
                    v["address"] == "$7F5AE6"
                    and "RogueCollider_State" in v["symbols"]
                    and "Cat_VramState" in v["symbols"]
                    for v in collisions
                ),
                f"Expected asm_wram_collision at $7F5AE6, got: {res.violations}",
            )

    def test_cli_missing_ledger_returns_exit_2(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "--root",
                str(REPO_ROOT),
                "--ledger",
                "/tmp/does_not_exist_allocation_ledger_12345.json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
