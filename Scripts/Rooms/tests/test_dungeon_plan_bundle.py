"""Unit tests for Scripts/Rooms/dungeon_plan_bundle.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_plan_bundle as dpb

FAKE_Z3ED = '''#!{python}
import hashlib, json, sys
from pathlib import Path

args = sys.argv[1:]
cmd = args[0]
opts = dict(a.split("=", 1) for a in args[1:] if "=" in a)
flags = set(a for a in args[1:] if "=" not in a)

with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"cmd": cmd, "opts": opts, "flags": sorted(flags)}}) + "\\n")

rom_path = Path(opts["--rom"])
data = bytearray(rom_path.read_bytes())

if cmd == "dungeon-apply-object-plan":
    plan = json.loads(Path(opts["--object-plan"]).read_text(encoding="utf-8"))
    actual_sha = hashlib.sha256(bytes(data)).hexdigest()
    if plan["rom_sha256"] != actual_sha:
        print("SHA mismatch", file=sys.stderr)
        sys.exit(1)
    write = "--write" in flags
    if write:
        data[16:20] = b"OBJ!"
        rom_path.write_bytes(bytes(data))
        print(json.dumps({{
            "room_id": opts["--room"],
            "mode": "write",
            "write_status": "success",
            "verified_reload": True,
            "rom_file_written": True,
            "objects_before": 10,
            "objects_after": 12,
            "changed_bytes": 4,
            "write_ranges": [{{"begin": "0x000010", "end": "0x000014"}}],
        }}))
    else:
        print(json.dumps({{
            "room_id": opts["--room"],
            "mode": "dry-run",
            "preflight_status": "passed",
            "rom_file_written": False,
            "objects_before": 10,
            "objects_after": 12,
            "changed_bytes": 4,
            "write_ranges": [{{"begin": "0x000010", "end": "0x000014"}}],
        }}))
elif cmd == "dungeon-object-extents":
    print(json.dumps({{"Dungeon Object Extents": {{"status": "success", "total_objects": 12, "objects": []}}}}))
elif cmd == "dungeon-import-custom-collision-json":
    dry = "--dry-run" in flags
    if not dry:
        data[32:36] = b"COL!"
        rom_path.write_bytes(bytes(data))
    print(json.dumps({{"Custom Collision Import": {{
        "status": "success",
        "mode": "dry-run" if dry else "write",
        "imported_room_entries": 1,
        "populated_rooms": 1,
        "changed_rooms": 1,
    }}}}))
elif cmd == "dungeon-export-custom-collision-json":
    Path(opts["--out"]).write_text(json.dumps({{"rooms": [{{"room_id": "0xDA", "tiles": [[10, 32]]}}]}}), encoding="utf-8")
    print(json.dumps({{"Custom Collision Export": {{"status": "success", "exported_rooms": 1}}}}))
elif cmd in ("dungeon-place-sprite", "dungeon-move-sprite", "dungeon-remove-sprite"):
    write = "--write" in flags
    if write:
        data[48:52] = b"SPR!"
        rom_path.write_bytes(bytes(data))
    key = {{"dungeon-place-sprite": "Place Sprite", "dungeon-move-sprite": "Move Sprite", "dungeon-remove-sprite": "Remove Sprite"}}[cmd]
    print(json.dumps({{key: {{
        "preflight_status": "passed",
        "sprites_before": 1,
        "sprites_after": 2 if cmd == "dungeon-place-sprite" else 1,
    }}}}))
elif cmd == "dungeon-list-sprites":
    print(json.dumps({{"Dungeon Room Sprites": {{"status": "success", "total_sprites": 1, "sprites": []}}}}))
elif cmd == "dungeon-set-room-property":
    dry = "--dry-run" in flags
    if not dry:
        data[64:65] = b"H"
        rom_path.write_bytes(bytes(data))
    print(json.dumps({{"Dungeon Room Property Set": {{
        "status": "success",
        "preflight_status": "passed",
        "changed_bytes": 1,
    }}}}))
elif cmd == "dungeon-room-header":
    room = int(opts["--room"], 0)
    print(json.dumps({{"Room Header Debug": {{"room_id": room, "room_id_hex": f"0x{{room:02X}}", "raw_bytes": ["0x00"]}}}}))
else:
    print(f"Unhandled command: {{cmd}}", file=sys.stderr)
    sys.exit(2)
'''


class DungeonPlanBundleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.log = self.dir / "z3ed.log"
        self.z3ed = self.dir / "z3ed"
        self.z3ed.write_text(
            FAKE_Z3ED.format(python=sys.executable, log=str(self.log)),
            encoding="utf-8",
        )
        self.z3ed.chmod(0o755)
        self.rom = self.dir / "base.sfc"
        self.base_bytes = bytes(range(128))
        self.rom.write_bytes(self.base_bytes)
        self.base_sha = hashlib.sha256(self.base_bytes).hexdigest()

    def _build_full_manifest(self) -> Path:
        plan_path = self.dir / "room_da_plan.json"
        plan_path.write_text(
            json.dumps({"version": 1, "room": 0xDA, "rom_sha256": self.base_sha, "edits": []}),
            encoding="utf-8",
        )
        cc_path = self.dir / "da_collision.json"
        cc_path.write_text(
            json.dumps({"rooms": [{"room_id": "0xDA", "tiles": [[10, 32]]}]}),
            encoding="utf-8",
        )
        manifest = {
            "schema_version": 1,
            "base_rom_sha256": self.base_sha,
            "steps": [
                {"type": "room_header_edits", "room": "0xDA", "edits": [{"property": "palette", "value": "0x0A"}]},
                {"type": "object_plan", "path": "room_da_plan.json"},
                {"type": "custom_collision_json", "path": "da_collision.json"},
                {"type": "sprite_edits", "room": "0xDA", "edits": [{"op": "place", "id": "0xA3", "x": 10, "y": 10}]},
            ],
        }
        manifest_path = self.dir / "bundle.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return manifest_path

    def test_hash_mismatch_rejected_before_running_z3ed(self):
        manifest_path = self._build_full_manifest()
        bad_rom = self.dir / "wrong.sfc"
        bad_rom.write_bytes(b"different" * 16)
        rc = dpb.main(
            [
                "--manifest",
                str(manifest_path),
                "--rom",
                str(bad_rom),
                "--out",
                str(self.dir / "out.sfc"),
                "--write",
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc, 2)
        self.assertFalse(self.log.exists())
        self.assertFalse((self.dir / "out.sfc").exists())

    def test_protected_paths_and_implicit_inplace_refused(self):
        manifest_path = self._build_full_manifest()
        for bad_out in (
            self.dir / "Oracle-of-Secrets.yazeproj" / "rom",
            self.dir / "Roms" / "oos168x.sfc",
            self.dir / "DevBuilds" / "test.sfc",
        ):
            rc = dpb.main(
                [
                    "--manifest",
                    str(manifest_path),
                    "--rom",
                    str(self.rom),
                    "--out",
                    str(bad_out),
                    "--write",
                    "--z3ed",
                    str(self.z3ed),
                ]
            )
            self.assertEqual(rc, 2, msg=str(bad_out))

        # In-place overwrite without --in-place must fail.
        rc_inplace = dpb.main(
            [
                "--manifest",
                str(manifest_path),
                "--rom",
                str(self.rom),
                "--out",
                str(self.rom),
                "--write",
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc_inplace, 2)
        self.assertEqual(self.rom.read_bytes(), self.base_bytes)

    def test_dry_run_does_not_mutate_rom_or_create_out(self):
        manifest_path = self._build_full_manifest()
        out_rom = self.dir / "dry_out.sfc"
        receipt_path = self.dir / "dry_receipt.json"
        rc = dpb.main(
            [
                "--manifest",
                str(manifest_path),
                "--rom",
                str(self.rom),
                "--out",
                str(out_rom),
                "--dry-run",
                "--receipt",
                str(receipt_path),
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(self.rom.read_bytes(), self.base_bytes)
        self.assertFalse(out_rom.exists())
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["mode"], "dry-run")
        self.assertFalse(receipt["rom_written"])
        self.assertIsNone(receipt["out_path"])
        self.assertEqual(receipt["step_count"], 4)
        self.assertGreater(receipt["byte_diff"]["changed_bytes_total"], 0)

    def test_step_ordering_rebind_and_deterministic_receipt(self):
        manifest_path = self._build_full_manifest()
        out_a = self.dir / "out_a.sfc"
        out_b = self.dir / "out_b.sfc"
        rec_a = self.dir / "rec_a.json"
        rec_b = self.dir / "rec_b.json"

        rc_a = dpb.main(
            [
                "--manifest",
                str(manifest_path),
                "--rom",
                str(self.rom),
                "--out",
                str(out_a),
                "--write",
                "--receipt",
                str(rec_a),
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc_a, 0)
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        cmds = [c["cmd"] for c in calls]
        self.assertEqual(
            cmds,
            [
                "dungeon-set-room-property",  # dry-run
                "dungeon-set-room-property",  # write
                "dungeon-room-header",        # readback
                "dungeon-apply-object-plan",  # dry-run
                "dungeon-apply-object-plan",  # write
                "dungeon-object-extents",     # readback
                "dungeon-import-custom-collision-json",  # dry-run
                "dungeon-import-custom-collision-json",  # write
                "dungeon-export-custom-collision-json",  # readback
                "dungeon-place-sprite",       # dry-run
                "dungeon-place-sprite",       # write
                "dungeon-list-sprites",       # readback
            ],
        )
        # Step 0 mutates header byte 64 before Step 1 object_plan runs, so applied_rom_sha256 != base.
        receipt_a = json.loads(rec_a.read_text(encoding="utf-8"))
        self.assertEqual(receipt_a["steps"][1]["declared_rom_sha256"], self.base_sha)
        self.assertNotEqual(receipt_a["steps"][1]["applied_rom_sha256"], self.base_sha)
        self.assertEqual(
            receipt_a["byte_diff"]["spans"],
            [
                {"begin": "0x000010", "end": "0x000014", "length": 4},
                {"begin": "0x000020", "end": "0x000024", "length": 4},
                {"begin": "0x000030", "end": "0x000034", "length": 4},
                {"begin": "0x000040", "end": "0x000041", "length": 1},
            ],
        )
        self.assertEqual(receipt_a["byte_diff"]["changed_bytes_total"], 13)

        # Second identical run produces identical output ROM and deterministic receipt (modulo out_path).
        rc_b = dpb.main(
            [
                "--manifest",
                str(manifest_path),
                "--rom",
                str(manifest_path.parent / "base.sfc"),
                "--out",
                str(out_b),
                "--write",
                "--receipt",
                str(rec_b),
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc_b, 0)
        self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
        receipt_b = json.loads(rec_b.read_text(encoding="utf-8"))
        receipt_a["out_path"] = receipt_b["out_path"] = None
        self.assertEqual(receipt_a, receipt_b)

    def test_inplace_scratch_and_strict_hash_rejection(self):
        scratch_rom = self.dir / "scratch.sfc"
        scratch_rom.write_bytes(self.base_bytes)
        plan_path = self.dir / "plan.json"
        plan_path.write_text(
            json.dumps({"version": 1, "room": 0xDA, "rom_sha256": self.base_sha, "edits": []}),
            encoding="utf-8",
        )
        # Strict mode rejects plan whose declared sha differs after step 0 header edit.
        strict_manifest = self.dir / "strict_bundle.json"
        strict_manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "base_rom_sha256": self.base_sha,
                    "steps": [
                        {"type": "room_header_edits", "room": "0xDA", "edits": [{"property": "palette", "value": "0x0A"}]},
                        {"type": "object_plan", "path": "plan.json", "strict_rom_sha256": True},
                    ],
                }
            ),
            encoding="utf-8",
        )
        rc_strict = dpb.main(
            [
                "--manifest",
                str(strict_manifest),
                "--rom",
                str(scratch_rom),
                "--in-place",
                "--write",
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc_strict, 2)
        self.assertEqual(scratch_rom.read_bytes(), self.base_bytes)

        # In-place on a non-protected scratch path succeeds when plan hash matches.
        ok_manifest = self.dir / "ok_bundle.json"
        ok_manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "base_rom_sha256": self.base_sha,
                    "steps": [{"type": "object_plan", "path": "plan.json"}],
                }
            ),
            encoding="utf-8",
        )
        rc_ok = dpb.main(
            [
                "--manifest",
                str(ok_manifest),
                "--rom",
                str(scratch_rom),
                "--in-place",
                "--write",
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc_ok, 0)
        self.assertNotEqual(scratch_rom.read_bytes(), self.base_bytes)

    def test_post_checks_drop_audit_invocation_failure_blocks_write(self):
        # Empty manifest check: drop audit referencing missing contract fails closed before --write.
        contract = self.dir / "drop_contract.json"
        contract.write_text(json.dumps({"schema_version": 1, "source_room": "0x88", "destination_room": "0xB8"}), encoding="utf-8")
        plan_path = self.dir / "plan.json"
        plan_path.write_text(
            json.dumps({"version": 1, "room": 0xDA, "rom_sha256": self.base_sha, "edits": []}),
            encoding="utf-8",
        )
        manifest = self.dir / "check_bundle.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "base_rom_sha256": self.base_sha,
                    "steps": [{"type": "object_plan", "path": "plan.json"}],
                    "checks": {"validate_minecart_starts": True},
                }
            ),
            encoding="utf-8",
        )
        out_rom = self.dir / "blocked.sfc"
        rc = dpb.main(
            [
                "--manifest",
                str(manifest),
                "--rom",
                str(self.rom),
                "--out",
                str(out_rom),
                "--write",
                "--z3ed",
                str(self.z3ed),
            ]
        )
        self.assertEqual(rc, 2)
        self.assertFalse(out_rom.exists())


if __name__ == "__main__":
    unittest.main()
