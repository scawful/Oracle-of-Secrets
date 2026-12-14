#!/usr/bin/env python3
"""Tests for Scripts/Proposals/recipe_status.py (the recipe status check).

Two layers:
  1. Fake recipes written into a TemporaryDirectory prove every status and
     every "unknown" reason without a ROM. These run anywhere.
  2. Three real recipes run on one private copy of the base ROM: one applied
     to the copy, one left pending, one forced into conflict. Skipped when the
     base ROM is not available.

The base ROM is only read. Every write goes to a TemporaryDirectory.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import recipe_status as rs  # noqa: E402

BEFORE = b"\x11\x22\x33\x44"
AFTER = b"\xaa\xbb\xcc\xdd"
OTHER = b"\x5a\x5a\x5a\x5a"
PATCH_AT = 0x10

FAKE_RECIPE = textwrap.dedent(
    """\
    import argparse, pathlib, sys
    BEFORE, AFTER, AT = bytes.fromhex("11223344"), bytes.fromhex("aabbccdd"), 0x10
    p = argparse.ArgumentParser()
    p.add_argument("--rom", required=True)
    p.add_argument("--stage-dir", required=True)
    p.add_argument("--mode", default="patch")
    a = p.parse_args()
    data = bytearray(pathlib.Path(a.rom).read_bytes())
    have = bytes(data[AT:AT + 4])
    out = pathlib.Path(a.stage_dir) / "out.sfc"
    if a.mode == "patch":      # knows before and after
        if have == BEFORE:
            data[AT:AT + 4] = AFTER
        elif have != AFTER:
            sys.exit(f"error: preimage mismatch at 0x{AT:06X}: got {have.hex()}")
    elif a.mode == "blind":    # knows before only
        if have != BEFORE:
            sys.exit(f"error: expected {BEFORE.hex()}, got {have.hex()}")
        data[AT:AT + 4] = AFTER
    elif a.mode == "drift":    # rewrites its own output
        data[0] = (data[0] + 1) & 0xFF
    elif a.mode == "crash":
        raise KeyError("room_table")
    elif a.mode == "raise-precondition":
        raise RuntimeError("Bank $62 not empty\\n  detail line\\n  second detail line")
    elif a.mode == "tool":
        print("z3ed dungeon-set-door-type failed", file=sys.stderr)
        sys.exit(1)
    elif a.mode == "protected":
        print("refusing protected path", file=sys.stderr)
        sys.exit(3)
    elif a.mode == "silent":
        sys.exit(0)
    out.write_bytes(data)
    """
)


def rom_with(patch: bytes) -> bytes:
    data = bytearray(range(256)) * 2
    data[PATCH_AT : PATCH_AT + 4] = patch
    return bytes(data)


def fake_probe(mode: str = "patch", **kwargs) -> rs.Probe:
    return rs.Probe(("--rom", "{rom}", "--stage-dir", "{stage}", "--mode", mode), **kwargs)


class FakeRecipeStatusTest(unittest.TestCase):
    """Every status and every unknown reason, on fake recipes."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.recipes = self.tmp / "recipes"
        self.recipes.mkdir()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.ctx = rs.Context(work_root=self.work, timeout=30, missing={})

    def recipe(self, name: str = "stage_fake") -> Path:
        path = self.recipes / f"{name}.py"
        path.write_text(FAKE_RECIPE)
        return path

    def check(self, mode: str, rom: bytes, **kwargs) -> dict:
        return rs.check_recipe(self.recipe(), fake_probe(mode, **kwargs), rom, self.ctx)

    def test_applied_when_recipe_changes_nothing(self) -> None:
        row = self.check("patch", rom_with(AFTER))
        self.assertEqual(row["status"], "applied")
        self.assertEqual(row["changed_bytes"], 0)
        self.assertEqual(row["output_sha256"], rs.sha256(rom_with(AFTER)))

    def test_pending_when_recipe_changes_bytes_and_settles(self) -> None:
        row = self.check("patch", rom_with(BEFORE))
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["changed_bytes"], 4)
        self.assertEqual(row["first_changed_pc"], f"0x{PATCH_AT:06X}")
        self.assertEqual(row["output_sha256"], rs.sha256(rom_with(AFTER)))
        self.assertEqual(row["detail"], "")

    def test_conflict_when_bytes_match_neither_before_nor_after(self) -> None:
        row = self.check("patch", rom_with(OTHER))
        self.assertEqual(row["status"], "conflict")
        self.assertIn("preimage mismatch", row["detail"])
        self.assertIsNone(row["changed_bytes"])

    def test_refusal_without_applied_check_is_unknown_not_conflict(self) -> None:
        # A recipe that only knows its "before" bytes refuses an applied ROM and a
        # conflicting ROM the same way, so neither may be reported as conflict.
        for rom in (rom_with(AFTER), rom_with(OTHER)):
            row = self.check("blind", rom, applied_check=False)
            self.assertEqual(row["status"], "unknown")
            self.assertIn("either applied or conflict", row["detail"])

    def test_pending_notes_a_recipe_that_refuses_its_own_output(self) -> None:
        row = self.check("blind", rom_with(BEFORE), applied_check=False)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["changed_bytes"], 4)
        self.assertIn("refuses its own output", row["detail"])

    def test_non_idempotent_recipe_is_unknown(self) -> None:
        row = self.check("drift", rom_with(BEFORE))
        self.assertEqual(row["status"], "unknown")
        self.assertIn("not idempotent", row["detail"])

    def test_crash_is_unknown(self) -> None:
        row = self.check("crash", rom_with(BEFORE))
        self.assertEqual(row["status"], "unknown")
        self.assertIn("recipe crashed: KeyError", row["detail"])

    def test_listed_exception_type_counts_as_a_refusal(self) -> None:
        crashed = self.check("raise-precondition", rom_with(BEFORE))
        self.assertEqual(crashed["status"], "unknown")
        self.assertIn("recipe crashed: RuntimeError: Bank $62 not empty", crashed["detail"])
        refused = self.check("raise-precondition", rom_with(BEFORE), refusal_exceptions=("RuntimeError",))
        self.assertEqual(refused["status"], "conflict")
        self.assertEqual(refused["detail"], "RuntimeError: Bank $62 not empty")

    def test_tool_failure_is_unknown_even_when_refusals_are_conflicts(self) -> None:
        row = self.check("tool", rom_with(BEFORE))
        self.assertEqual(row["status"], "unknown")
        self.assertIn("tool or file error", row["detail"])

    def test_protected_path_refusal_is_unknown(self) -> None:
        row = self.check("protected", rom_with(BEFORE))
        self.assertEqual(row["status"], "unknown")
        self.assertIn("refused the scratch path", row["detail"])

    def test_exit_zero_without_output_is_unknown_unless_declared(self) -> None:
        row = self.check("silent", rom_with(BEFORE))
        self.assertEqual(row["status"], "unknown")
        self.assertIn("wrote no ROM", row["detail"])
        row = self.check("silent", rom_with(BEFORE), silent_when_clean=True)
        self.assertEqual(row["status"], "applied")

    def test_missing_need_is_unknown(self) -> None:
        self.ctx.missing = {"z3ed": "z3ed not found (pass --z3ed)"}
        row = self.check("patch", rom_with(BEFORE), needs=("z3ed",))
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["detail"], "z3ed not found (pass --z3ed)")

    def test_explicit_unknown_reason_skips_execution(self) -> None:
        unrunnable = self.recipes / "stage_do_not_run.py"
        unrunnable.write_text('raise RuntimeError("must not be invoked")\n')
        probe = rs.Probe(unknown_reason="requires manual option choice", needs=("z3ed",))
        self.ctx.missing = {"z3ed": "z3ed not found (pass --z3ed)"}
        row = rs.check_recipe(unrunnable, probe, rom_with(BEFORE), self.ctx)
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["detail"], "requires manual option choice")
        self.assertIsNone(row["changed_bytes"])
        self.assertEqual(list(self.work.iterdir()), [])
        direct = rs.run_once(unrunnable, probe, rom_with(BEFORE), self.work / "direct", self.ctx)
        self.assertEqual(direct.kind, "broken")
        self.assertEqual(direct.reason, "requires manual option choice")
        self.assertEqual(list(self.work.iterdir()), [])

    def test_timeout_is_unknown(self) -> None:
        slow = self.recipes / "stage_slow.py"
        slow.write_text("import time\ntime.sleep(30)\n")
        self.ctx.timeout = 0.5
        row = rs.check_recipe(slow, fake_probe(), rom_with(BEFORE), self.ctx)
        self.assertEqual(row["status"], "unknown")
        self.assertIn("did not finish", row["detail"])

    def test_classify_failure_reads_z3ed_usage_errors_as_tool_errors(self) -> None:
        run = rs.classify_failure(
            1, "", "x.py: dungeon-place-object: Error: unknown key 'global_region'\nUse --help for usage information. {}\n"
        )
        self.assertEqual(run.kind, "broken")
        self.assertIn("unknown key 'global_region'", run.reason)
        usage = rs.classify_failure(2, "", "usage: x.py [-h]\nx.py: error: unrecognized arguments: --foo\n")
        self.assertEqual(usage.kind, "broken")
        self.assertIn("rejected the arguments", usage.reason)

    def test_run_check_reports_all_recipes_and_leaves_the_rom_alone(self) -> None:
        scripts = [self.recipe(name) for name in ("apply_done", "stage_todo", "stage_clash", "stage_unlisted")]
        probes = {"apply_done": fake_probe(), "stage_todo": fake_probe(), "stage_clash": fake_probe()}
        roms = {"apply_done": AFTER, "stage_todo": BEFORE, "stage_clash": OTHER}
        # One ROM per recipe state: check each on the ROM that puts it in that state.
        statuses = {}
        for name, patch in roms.items():
            rom = self.tmp / f"{name}.sfc"
            rom.write_bytes(rom_with(patch))
            os.chmod(rom, 0o444)
            before = rs.sha256(rom.read_bytes())
            report = rs.run_check(rom, work_root=self.work, recipes=scripts, probes=probes, only=[name])
            self.assertEqual(rs.sha256(rom.read_bytes()), before)
            self.assertEqual(report["rom_sha256"], before)
            self.assertEqual(report["rom_bytes"], 512)
            statuses[name] = report["recipes"][0]["status"]
        self.assertEqual(statuses, {"apply_done": "applied", "stage_todo": "pending", "stage_clash": "conflict"})

        rom = self.tmp / "stage_todo.sfc"
        report = rs.run_check(rom, work_root=self.work, recipes=scripts, probes=probes)
        by_name = {row["recipe"]: row for row in report["recipes"]}
        self.assertEqual(sorted(by_name), ["apply_done", "stage_clash", "stage_todo", "stage_unlisted"])
        self.assertEqual(by_name["stage_unlisted"]["status"], "unknown")
        self.assertIn("no entry in PROBES", by_name["stage_unlisted"]["detail"])
        self.assertEqual(report["summary"], {"applied": 0, "pending": 3, "conflict": 0, "unknown": 1})
        self.assertEqual(list(self.work.iterdir()), [], "scratch folders must be deleted")
        table = rs.format_table(report)
        self.assertIn(report["rom_sha256"], table)
        self.assertIn("applied=0  pending=3  conflict=0  unknown=1", table)
        with self.assertRaises(ValueError):
            rs.run_check(rom, work_root=self.work, recipes=scripts, probes=probes, only=["stage_missing"])


class ProbeTableTest(unittest.TestCase):
    def test_every_recipe_file_has_a_probe(self) -> None:
        recipes = {path.stem for path in rs.discover_recipes()}
        self.assertTrue(recipes, "no recipes found under Scripts/Proposals")
        self.assertEqual(
            sorted(recipes - set(rs.PROBES)), [],
            "add a PROBES entry in Scripts/Proposals/recipe_status.py for each new recipe",
        )
        self.assertEqual(sorted(set(rs.PROBES) - recipes), [], "PROBES names a recipe that no longer exists")

    def test_probe_placeholders_are_declared(self) -> None:
        always = {"rom": "", "stage": "", "out": ""}
        for name, probe in rs.PROBES.items():
            values = dict(always, **{need: "" for need in probe.needs})
            for text in probe.args + (probe.output,):
                try:
                    text.format(**values)
                except KeyError as exc:
                    self.fail(f"{name}: placeholder {exc} is used but not listed in needs")

    EXPECTED_NEW_FROZEN_PROBES = (
        "stage_courage_jungle_island_20261122",
        "stage_d1_grotto_hero_rooms_20261127",
        "stage_d2_door_surrounds_20261130",
        "stage_d2_rescue_princess_20261130",
        "stage_d3_prison_rooms",
        "stage_d5_fire_rod_proto",
        "stage_d7_dragon_ship_polish_20261124",
        "stage_d8_fractured_spire_polish",
        "stage_dng01_p0_softlocks",
        "stage_dungeon_overhaul_20261123",
        "stage_eon_jabu_quest",
        "stage_glacia_audit_fixes_20261123",
        "stage_glacia_citadel_exterior",
        "stage_glacia_wave5_proposals",
        "stage_intro_boat_boomerang",
        "stage_jabu_ooa_and_pearl_cave",
        "stage_lost_woods_squirrel_20261124",
        "stage_lw_twinrova_encounters",
        "stage_lyra_sea_currents_and_islands",
        "stage_manhandla_arena",
        "stage_ow01_fixes",
        "stage_sky_cloud_purge",
        "stage_sky_islands_synthesis_20261124",
        "stage_upcoming_dungeons_20261123",
        "stage_w2_oosg_consolidation",
    )

    def test_every_probe_has_args_or_unknown_reason(self) -> None:
        for name, probe in rs.PROBES.items():
            has_args = bool(probe.args)
            has_reason = bool(probe.unknown_reason.strip())
            self.assertNotEqual(
                has_args, has_reason,
                f"{name}: Probe must set exactly one of args or unknown_reason",
            )

    def test_new_frozen_stager_probes_are_explicit_unknown(self) -> None:
        self.assertEqual(len(self.EXPECTED_NEW_FROZEN_PROBES), 25)
        self.assertEqual(rs.FROZEN_STAGER_PROBES, self.EXPECTED_NEW_FROZEN_PROBES)
        for name in self.EXPECTED_NEW_FROZEN_PROBES:
            with self.subTest(recipe=name):
                probe = rs.PROBES[name]
                self.assertEqual(probe.args, ())
                self.assertEqual(probe.needs, ())
                self.assertEqual(probe.unknown_reason, "probe would execute a frozen stager")
        glacia = rs.PROBES["stage_glacia_oldman_volcanic"]
        self.assertEqual(glacia.args, ())
        self.assertEqual(glacia.needs, ())
        self.assertIn("--portal-option", glacia.unknown_reason)
        unknown_only = set(self.EXPECTED_NEW_FROZEN_PROBES) | {"stage_glacia_oldman_volcanic"}
        executable = set(rs.PROBES) - unknown_only
        self.assertTrue({APPLIED, PENDING, CONFLICT}.issubset(executable))
        for name in sorted(executable):
            with self.subTest(existing_recipe=name):
                self.assertTrue(rs.PROBES[name].args)
                self.assertEqual(rs.PROBES[name].unknown_reason, "")

    def test_new_unknown_probes_never_spawn_or_allocate_scratch(self) -> None:
        targets = list(self.EXPECTED_NEW_FROZEN_PROBES) + ["stage_glacia_oldman_volcanic"]
        rom = mock.Mock(spec=Path)
        rom.read_bytes.return_value = BEFORE
        with mock.patch.object(rs.subprocess, "run") as run, \
                mock.patch.object(rs.tempfile, "mkdtemp") as scratch:
            report = rs.run_check(rom, only=targets, keep_work=True)
        run.assert_not_called()
        scratch.assert_not_called()
        self.assertIsNone(report["work_dir"])
        self.assertEqual(report["stale_probes"], [])
        self.assertEqual(report["rom_sha256"], rs.sha256(BEFORE))
        self.assertEqual(
            report["summary"],
            {"applied": 0, "pending": 0, "conflict": 0, "unknown": len(targets)},
        )
        by_name = {row["recipe"]: row for row in report["recipes"]}
        self.assertEqual(set(by_name), set(targets))
        for name in self.EXPECTED_NEW_FROZEN_PROBES:
            row = by_name[name]
            self.assertEqual(row["status"], "unknown")
            self.assertEqual(row["detail"], "probe would execute a frozen stager")
            self.assertIsNone(row["changed_bytes"])
            self.assertIsNone(row["output_sha256"])
        glacia = by_name["stage_glacia_oldman_volcanic"]
        self.assertEqual(glacia["status"], "unknown")
        self.assertIn("--portal-option", glacia["detail"])
        self.assertIsNone(glacia["changed_bytes"])
        self.assertIsNone(glacia["output_sha256"])


def find_base_rom_readonly() -> Path | None:
    env = os.environ.get("OOS_BASE_ROM")
    candidates = [Path(env)] if env else []
    candidates += [
        ROOT / "Roms" / "oos168.sfc",
        Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
    ]
    return next((path for path in candidates if path.is_file()), None)


APPLIED = "apply_slingshot_bow_chests"
PENDING = "stage_post_b1_night_vram_and_pits"
CONFLICT = "stage_intro_docks_fixes"
# Map $2F Phase 0 spr_pal (stage_post_b1_night_vram_and_pits): 0x01 before, 0x13 after.
NIGHT_VRAM_PAL_PC = 0x007B70
# First byte stage_intro_docks_fixes rewrites (sprite set $3C): 0x56 before, 0x4B after.
INTRO_DOCKS_PC = 0x005C47


class RealRecipeStatusTest(unittest.TestCase):
    """Applied, pending and conflict from real recipes on one private ROM copy."""

    @classmethod
    def setUpClass(cls) -> None:
        base = find_base_rom_readonly()
        if base is None:
            raise unittest.SkipTest("base ROM not available (set OOS_BASE_ROM)")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        tmp = Path(cls._tmp.name)
        cls.base = base
        cls.base_sha = hashlib.sha256(base.read_bytes()).hexdigest()

        # 1. Apply one recipe to a private copy with the recipe's own CLI.
        private = tmp / "input.sfc"
        private.write_bytes(base.read_bytes())
        stage = tmp / "stage"
        stage.mkdir()
        proc = subprocess.run(
            [
                sys.executable, str(rs.RECIPE_DIR / f"{APPLIED}.py"),
                "--rom", str(private), "--stage-dir", str(stage), "--output-name", "out.sfc",
            ],
            cwd=ROOT, capture_output=True, text=True,
        )  # fmt: skip
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip().splitlines()
            reason = detail[-1] if detail else f"exit {proc.returncode}"
            raise unittest.SkipTest(
                f"{APPLIED} preconditions not met on base ROM {cls.base_sha[:8]}: {reason}"
            )
        data = bytearray((stage / "out.sfc").read_bytes())
        # 2. Ensure the second recipe has at least one pending byte (Map $2F p0 spr_pal).
        if data[NIGHT_VRAM_PAL_PC] == 0x13:
            data[NIGHT_VRAM_PAL_PC] = 0x01
        # 3. Force the third into conflict: a value that is neither its before nor its after.
        if data[INTRO_DOCKS_PC] not in (0x56, 0x4B):
            raise unittest.SkipTest(
                f"base ROM {cls.base_sha[:8]} byte at 0x{INTRO_DOCKS_PC:06X} is "
                f"0x{data[INTRO_DOCKS_PC]:02X}, expected 0x56 or 0x4B"
            )
        data[INTRO_DOCKS_PC] = 0x5A
        cls.rom = tmp / "three-states.sfc"
        cls.rom.write_bytes(data)
        os.chmod(cls.rom, 0o444)
        cls.rom_sha = hashlib.sha256(data).hexdigest()
        cls.work = tmp / "work"
        cls.work.mkdir()

    def test_three_statuses_from_the_command_line(self) -> None:
        proc = subprocess.run(
            [
                sys.executable, str(rs.RECIPE_DIR / "recipe_status.py"), "--rom", str(self.rom),
                "--only", APPLIED, PENDING, CONFLICT, "--work-root", str(self.work), "--json",
            ],
            cwd=ROOT, capture_output=True, text=True,
        )  # fmt: skip
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        rows = {row["recipe"]: row for row in report["recipes"]}
        self.assertEqual(report["rom_sha256"], self.rom_sha)
        self.assertEqual(report["summary"], {"applied": 1, "pending": 1, "conflict": 1, "unknown": 0})

        self.assertEqual(rows[APPLIED]["status"], "applied", rows[APPLIED])
        self.assertEqual(rows[APPLIED]["changed_bytes"], 0)

        self.assertEqual(rows[PENDING]["status"], "pending", rows[PENDING])
        self.assertGreater(rows[PENDING]["changed_bytes"], 0)
        self.assertEqual(rows[PENDING]["first_changed_pc"], "0x007B70")
        self.assertEqual(rows[PENDING]["detail"], "")

        self.assertEqual(rows[CONFLICT]["status"], "conflict", rows[CONFLICT])
        self.assertIn(f"preimage mismatch at 0x{INTRO_DOCKS_PC:06X}", rows[CONFLICT]["detail"])

        self.assertEqual(hashlib.sha256(self.rom.read_bytes()).hexdigest(), self.rom_sha)
        self.assertEqual(hashlib.sha256(self.base.read_bytes()).hexdigest(), self.base_sha)
        self.assertEqual(list(self.work.iterdir()), [], "scratch folders must be deleted")

    def test_plain_table(self) -> None:
        proc = subprocess.run(
            [
                sys.executable, str(rs.RECIPE_DIR / "recipe_status.py"), "--rom", str(self.rom),
                "--only", APPLIED, CONFLICT, "--work-root", str(self.work),
            ],
            cwd=ROOT, capture_output=True, text=True,
        )  # fmt: skip
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"sha256  {self.rom_sha}", proc.stdout)
        self.assertRegex(proc.stdout, rf"{APPLIED}\s+applied\s+0\b")
        self.assertRegex(proc.stdout, rf"{CONFLICT}\s+conflict\s+ValueError: sprSet \$3C preimage mismatch")
        self.assertIn("applied=1  pending=0  conflict=1  unknown=0", proc.stdout)


if __name__ == "__main__":
    unittest.main()
