#!/usr/bin/env python3
"""Compiled data-hook bytes copied into the editable ROM are caught at preflight.

Run: python3 -B -m unittest Scripts/Agents/tests/test_editable_leak_guard.py

The synthetic cases always run. The live-project cases replay the Dec 9-10
Sky leak (failing example) and the restored editable cb8424ad (control); they
skip when those private files are absent or the live editable has moved on.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import editable_leak_guard as guard  # noqa: E402
import promote_live_rom  # noqa: E402

LIVE = Path(os.environ.get(
    "OOS_PROJECT_BUNDLE",
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj",
)).expanduser()
LEAKED_BACKUP = LIVE / "backups/rom_pre_loom_beach_north_two_mushroom_placem_20261210_191137.sfc"
PRE_LEAK_BACKUP = LIVE / "backups/rom.pre-d7-galleon-dd6f653a.sfc"
CONTROL_EDITABLE_SHA256 = "cb8424ad77be7a304ea7422b6cccaf016425c6e6dc04359a356fac538d1af511"

ASM = """\
pushpc
assert read4($008010) == $44332211, "Demo destination changed"
org $008010 ; @hook module=Demo kind=data protected_size=4 name=DemoGroup
  db $AA, $BB, $CC, $DD

org $008020 ; @hook module=Demo kind=data protected_size=4 name=DemoPalette
  db $01, $02, $03, $04

if read2($008030) == $0000
  assert read2($008030) == $0000, "Seed area not empty"
  org $008030 ; @hook module=Demo kind=data protected_size=2 name=DemoOneTimeSeed
    db $55, $66
endif
pullpc
"""


def _rom(**spans: bytes) -> bytes:
    buf = bytearray(0x100)
    for key, data in spans.items():
        pc = int(key[1:], 16)
        buf[pc:pc + len(data)] = data
    return bytes(buf)


BASE = {"_10": bytes.fromhex("11223344"), "_20": bytes.fromhex("09080706")}
COMPILED = {"_10": bytes.fromhex("aabbccdd"), "_20": bytes.fromhex("01020304"),
            "_30": bytes.fromhex("5566")}


class SyntheticLeakTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)
        self.src = self.root / "src"
        self.src.mkdir()
        (self.src / "demo.asm").write_text(ASM, encoding="utf-8")
        self.playable = _rom(**COMPILED)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _check(self, editable: bytes, reference: bytes | None = None) -> list[guard.Finding]:
        hooks, asserts = guard.collect(self.src)
        return guard.find_leaks(editable, self.playable, hooks, asserts, reference)

    def test_collect_reads_hooks_and_skips_rom_conditional_asserts(self) -> None:
        hooks, asserts = guard.collect(self.src)
        self.assertEqual([h.name for h in hooks], ["DemoGroup", "DemoPalette", "DemoOneTimeSeed"])
        self.assertEqual([(h.pc, h.size) for h in hooks], [(0x10, 4), (0x20, 4), (0x30, 2)])
        self.assertEqual([(a.pc, a.value) for a in asserts], [(0x10, 0x44332211)])

    def test_clean_editable_passes(self) -> None:
        # One-time seed bytes left behind by the editor are not a leak.
        self.assertEqual(self._check(_rom(**BASE, _30=COMPILED["_30"])), [])

    def test_compiled_bytes_in_asserted_hook_fail_with_restore(self) -> None:
        leaked = _rom(_10=COMPILED["_10"], _20=BASE["_20"])
        findings = self._check(leaked)
        self.assertEqual(len(findings), 1)
        f = findings[0].as_dict()
        self.assertEqual((f["hook"], f["file"], f["pc"], f["bytes_differ"]),
                         ("DemoGroup", "demo.asm", "0x000010", 4))
        self.assertEqual(f["restore"],
                         'z3ed rom-write --address=0x000010 --data="11 22 33 44" '
                         "--allow-project-rom --write")
        restored = bytearray(leaked)
        restored[0x10:0x14] = BASE["_10"]
        self.assertEqual(guard.repaired_sha1(leaked, findings),
                         hashlib.sha1(bytes(restored)).hexdigest())

    def test_unasserted_hook_needs_reference(self) -> None:
        leaked = _rom(_10=BASE["_10"], _20=COMPILED["_20"])
        self.assertEqual(self._check(leaked), [])
        findings = self._check(leaked, reference=_rom(**BASE))
        self.assertEqual([f.hook.name for f in findings], ["DemoPalette"])
        self.assertEqual(findings[0].base, BASE["_20"])

    def test_preflight_fails_closed_and_override_downgrades(self) -> None:
        proj = self.root / "Demo.yazeproj"
        (proj / "out").mkdir(parents=True)
        (proj / "compiler-source").mkdir()
        (proj / "compiler-source" / "demo.asm").write_text(ASM, encoding="utf-8")
        (proj / "rom").write_bytes(_rom(_10=COMPILED["_10"], _20=BASE["_20"]))
        (proj / "out" / "oos168x.sfc").write_bytes(self.playable)
        project = proj / "project.yaze"
        project.write_text(
            "[files]\nrom_filename = rom\ncode_folder = compiler-source\n"
            "[build]\nbuild_target = out/oos168x.sfc\n", encoding="utf-8")
        kwargs = dict(project_file=project, owner="leak-test", reason="leak test",
                      leases_file=self.root / "leases.json", skip_lock_check=True)
        rc, payload = promote_live_rom.execute_preflight(**kwargs)
        self.assertEqual(rc, promote_live_rom.EXIT_EDITABLE_LEAK)
        self.assertIn("DemoGroup (demo.asm:3)", payload["error"])
        self.assertIn("z3ed rom-write --address=0x000010", payload["report"])
        self.assertIn("expected_hash", payload["report"])
        rc_ok, payload_ok = promote_live_rom.execute_preflight(
            **kwargs, allow_editable_leak="restoring it now")
        self.assertEqual(rc_ok, 0)
        self.assertTrue(any("editable leak override" in w for w in payload_ok["warnings"]))
        rc_rec, _ = promote_live_rom.execute_reconcile(**kwargs)
        self.assertEqual(rc_rec, promote_live_rom.EXIT_EDITABLE_LEAK)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless((LIVE / "project.yaze").is_file(), "live Oracle project not present")
class LiveProjectLeakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.paths = promote_live_rom.resolve_project_paths(LIVE / "project.yaze")
        cls.source = cls.paths["code_folder"]

    def test_dec10_backup_is_caught(self) -> None:
        if not LEAKED_BACKUP.is_file():
            self.skipTest(f"missing {LEAKED_BACKUP}")
        report = guard.check_roms(editable=LEAKED_BACKUP, playable=self.paths["playable"],
                                  source=self.source)
        self.assertFalse(report["ok"], report)
        hooks = {f["hook"]: f for f in report["findings"]}
        self.assertTrue({"SkySecondaryGroup0A", "SkyMainGroup08", "SkyPaletteSet08"} <= set(hooks), hooks)
        for f in hooks.values():
            self.assertTrue(f["file"].startswith("Dungeons/sky_"), f)
        self.assertEqual(hooks["SkyPaletteSet08"]["base"], "02 00 0f 14")
        self.assertIn("--address=0x075480", hooks["SkyPaletteSet08"]["restore"])

    def test_dec10_backup_with_pre_leak_reference_finds_all_162_bytes(self) -> None:
        if not (LEAKED_BACKUP.is_file() and PRE_LEAK_BACKUP.is_file()):
            self.skipTest("Dec 9/10 backups missing")
        report = guard.check_roms(editable=LEAKED_BACKUP, playable=self.paths["playable"],
                                  source=self.source, reference=PRE_LEAK_BACKUP)
        hooks = {f["hook"] for f in report["findings"]}
        self.assertIn("SkyGlobalPalette14", hooks)
        self.assertEqual(sum(f["bytes_differ"] for f in report["findings"]), 162)

    def test_current_editable_control_is_clean(self) -> None:
        editable = self.paths["editable"]
        if _sha256(editable) != CONTROL_EDITABLE_SHA256:
            self.skipTest("live editable is no longer cb8424ad")
        report = guard.check_roms(editable=editable, playable=self.paths["playable"],
                                  source=self.source, reference=PRE_LEAK_BACKUP
                                  if PRE_LEAK_BACKUP.is_file() else None)
        self.assertTrue(report["checked"], report)
        self.assertTrue(report["ok"], report.get("error"))
        self.assertGreater(report["data_hooks"], 400)


if __name__ == "__main__":
    unittest.main()
