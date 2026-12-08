"""Comprehensive tests for Oracle of Secrets Sprite & Subtype Registry tooling.

Covers:
  - Repository Sprites/registry.csv strict validation & zero-drift generated outputs
  - Collision detection on duplicate (id, subtype) with world_scope/room_scope rules
  - Schema validation: hex IDs, subtypes, world_scope, display_label, !Sub_* constants
  - Deterministic generation of sprite_registry_ids.asm, Data/sprite_catalog.json,
    and Docs/Technical/Sprite_Subtype_Catalog.md
  - Read-only Yaze label preview & project.yaze diff helper (no mutation of project.yaze)
  - Backward compatibility with Yaze naive comma-split CSV import and repo consumers
  - Isolated Asar compilation of generated Sprites/sprite_registry_ids.asm in /tmp
"""
from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_CSV = ROOT / "Sprites" / "registry.csv"
IDS_ASM = ROOT / "Sprites" / "sprite_registry_ids.asm"
CATALOG_JSON = ROOT / "Data" / "sprite_catalog.json"
SUBTYPE_DOC = ROOT / "Docs" / "Technical" / "Sprite_Subtype_Catalog.md"
GENERATOR = ROOT / "Scripts" / "Generate" / "generate_sprite_registry.py"
VALIDATOR = ROOT / "Scripts" / "Validate" / "validate_sprite_registry.py"
EXTRACT_LABELS = ROOT / "Scripts" / "Generate" / "extract_resource_labels.py"
SHEET_COMPAT = ROOT / "Scripts" / "Build" / "check_sprite_sheet_compat.py"

ASAR_CANDIDATES = [
    shutil.which("asar"),
    "/Users/scawful/src/third_party/asar-repo/build/asar/bin/asar",
]


def _find_asar() -> str | None:
    for cand in ASAR_CANDIDATES:
        if cand and Path(cand).is_file():
            return cand
    return None


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str] | None = None) -> None:
    gen = _load_module(GENERATOR, "gen_helper")
    fields = fieldnames or gen.ALL_FIELDS
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def _run_validator(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *args],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def _run_generator(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GENERATOR), *args],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


class SpriteRegistryRepoContractTest(unittest.TestCase):
    def test_repo_strict_and_check_pass_from_repo_and_unrelated_cwd(self) -> None:
        res_repo = _run_validator("--strict", "--check")
        self.assertEqual(res_repo.returncode, 0, res_repo.stdout + res_repo.stderr)
        self.assertIn("sprite registry OK", res_repo.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            res_tmp = _run_validator(
                "--strict",
                "--registry",
                str(REGISTRY_CSV),
                "--ids",
                str(IDS_ASM),
                cwd=Path(tmp),
            )
            self.assertEqual(res_tmp.returncode, 0, res_tmp.stdout + res_tmp.stderr)
            self.assertIn("sprite registry OK", res_tmp.stdout)

    def test_required_recent_sprites_and_subtypes_are_cataloged(self) -> None:
        catalog = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
        self.assertEqual(catalog["format"], "oracle_sprite_catalog_v1")
        sprites = catalog["sprites"]
        sub_consts = catalog["subtype_constants"]

        # $86 Deku Baba + Deku Stick Drop
        self.assertIn("$86", sprites)
        self.assertEqual(
            {(v["subtype_hex"], v["subtype_const"]) for v in sprites["$86"]["variants"]},
            {("$00", "!Sub_DekuBaba_Enemy"), ("$01", "!Sub_DekuBaba_StickDrop")},
        )

        # $C8 Green Great Fairy (0=Vanilla Fountain, 1=Blessing, 2=Custom Event)
        self.assertIn("$C8", sprites)
        self.assertEqual(
            {(v["subtype_hex"], v["subtype_const"]) for v in sprites["$C8"]["variants"]},
            {
                ("$00", "!Sub_GreatFairy_VanillaFountain"),
                ("$01", "!Sub_GreatFairy_Blessing"),
                ("$02", "!Sub_GreatFairy_CustomEvent"),
            },
        )

        # $22 Tingle (LW vs Eon GBC)
        self.assertIn("$22", sprites)
        self.assertEqual(
            {v["world_scope"] for v in sprites["$22"]["variants"]},
            {"LW", "Eon"},
        )

        # $F2 Goron (LW Foreman, Eon Abyss, D6/D7 Stationary, Sub 2 MC Punching, Sub 3..7 Bank $64 Cast)
        self.assertIn("$F2", sprites)
        self.assertEqual(sub_consts["!Sub_Goron_Punching"]["value_dec"], 2)
        self.assertEqual(sub_consts["!Sub_Goron_Punching"]["sprite_id"], "$F2")
        self.assertEqual(sub_consts["!Sub_Goron_Elder"]["value_dec"], 3)
        self.assertEqual(sub_consts["!Sub_Goron_MmKalyxo"]["value_dec"], 4)
        self.assertEqual(sub_consts["!Sub_Goron_Darmani"]["value_dec"], 5)
        self.assertEqual(sub_consts["!Sub_Goron_Son"]["value_dec"], 6)
        self.assertEqual(sub_consts["!Sub_Goron_Boulder"]["value_dec"], 7)
        self.assertEqual(
            {(v["subtype_hex"], v["world_scope"], v["room_scope"]) for v in sprites["$F2"]["variants"]},
            {
                ("$00", "LW", "Default"),
                ("$00", "Eon", "Default"),
                ("$00", "UW", "Rooms $0D7/$0D9"),
                ("$02", "Any", "Any"),
                ("$03", "Any", "Any"),
                ("$04", "Any", "Any"),
                ("$05", "Any", "Any"),
                ("$06", "Any", "Any"),
                ("$07", "Any", "Any"),
            },
        )

        # $B8 Zora multi-dispatcher (Princess, Sea, Eon, Elder, D4 Protector/Princess, Refuge)
        self.assertIn("$B8", sprites)
        self.assertGreaterEqual(len(sprites["$B8"]["variants"]), 9)
        self.assertEqual(sub_consts["!Sub_Zora_EonElder"]["value_dec"], 1)
        self.assertEqual(sub_consts["!Sub_Zora_D4Protector"]["value_dec"], 2)
        self.assertEqual(sub_consts["!Sub_Zora_D4LivingPrincess"]["value_dec"], 3)

        # $77 Deku Flower & Beach Whirlpool, $03 Portal Auto/Orange/Blue
        self.assertIn("$77", sprites)
        self.assertEqual(len(sprites["$77"]["variants"]), 2)
        self.assertIn("$03", sprites)
        self.assertEqual(sub_consts["!Sub_Portal_Orange"]["value_dec"], 1)
        self.assertEqual(sub_consts["!Sub_Portal_Blue"]["value_dec"], 2)

        # $A3/$AF/$B0 parameterized encounter indices
        for pid in ("$A3", "$AF", "$B0"):
            self.assertTrue(sprites[pid]["parameterized"], pid)
            self.assertEqual(sprites[pid]["variants"][0]["subtype_hex"], "*")

    def test_backward_compatibility_with_yaze_naive_csv_and_repo_consumers(self) -> None:
        # 1. Yaze ResourceLabelProvider::ImportOracleSpriteRegistry splits each line on ','
        #    and parses fields[0] as ASM name and fields[1] as $XX hex ID.
        lines = REGISTRY_CSV.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[0].startswith("name,id,paths,group,notes,allow_dupe"))
        for lineno, line in enumerate(lines[1:], 2):
            parts = line.split(",")
            self.assertGreaterEqual(len(parts), 12, f"line {lineno}: {line}")
            self.assertTrue(parts[0].startswith("Sprite_"), f"line {lineno}: {parts[0]}")
            self.assertRegex(parts[1], r"^\$[0-9A-F]{2}$", f"line {lineno}: {parts[1]}")

        # 2. check_sprite_sheet_compat.load_custom_sprite_names still loads cleanly
        compat = _load_module(SHEET_COMPAT, "compat_test")
        names = compat.load_custom_sprite_names(ROOT)
        self.assertEqual(names[0x86], "Sprite_DekuBaba")
        self.assertEqual(names[0xC8], "Sprite_GreatFairy")
        self.assertEqual(names[0xF2], "Sprite_Goron")

        # 3. extract_resource_labels.extract_sprite_labels picks up rich catalog labels
        ext = _load_module(EXTRACT_LABELS, "extract_labels_test")
        spr_labels = ext.extract_sprite_labels(ROOT)
        self.assertIn("0x86", spr_labels)
        self.assertIn("Deku Baba", spr_labels["0x86"])
        self.assertIn("0xC8", spr_labels)
        self.assertIn("Green Great Fairy", spr_labels["0xC8"])
        self.assertIn("0xF2", spr_labels)
        self.assertIn("9 variants: Kalyxo Foreman", spr_labels["0xF2"])

    def test_subtype_doc_contains_key_sections(self) -> None:
        doc = SUBTYPE_DOC.read_text(encoding="utf-8")
        self.assertIn("## Multi-Variant & Subtype Families", doc)
        self.assertIn("## Complete Custom Sprite & Subtype Registry", doc)
        self.assertIn("## ASM Subtype Constant Index", doc)
        self.assertIn("!Sub_Goron_Punching", doc)
        self.assertIn("!Sub_GreatFairy_Blessing", doc)
        self.assertIn("!Sub_DekuBaba_StickDrop", doc)


class SpriteRegistryValidatorEdgeCaseTest(unittest.TestCase):
    def _validate_rows(self, rows: list[dict[str, str]], extra_args: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = tmp_path / "registry.csv"
            _write_csv(csv_path, rows)
            return _run_validator(
                "--strict",
                "--no-ids",
                "--no-catalog",
                "--no-doc",
                "--registry",
                str(csv_path),
                *extra_args,
                cwd=tmp_path,
            )

    def test_rejects_duplicate_id_subtype_same_scope(self) -> None:
        rows = [
            {
                "name": "Sprite_Foo", "id": "$86", "paths": "", "group": "foo",
                "notes": "", "allow_dupe": "1", "subtype": "$01",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "Foo A", "subtype_const": "!Sub_Foo_A", "placement_notes": "",
            },
            {
                "name": "Sprite_Foo", "id": "$86", "paths": "", "group": "foo",
                "notes": "", "allow_dupe": "1", "subtype": "$01",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "Foo B", "subtype_const": "!Sub_Foo_B", "placement_notes": "",
            },
        ]
        res = self._validate_rows(rows)
        self.assertEqual(res.returncode, 1)
        self.assertIn("duplicate (id=$86, subtype=$01)", res.stdout)

    def test_rejects_overlapping_world_scope_any_vs_lw(self) -> None:
        rows = [
            {
                "name": "Sprite_Tingle", "id": "$22", "paths": "", "group": "tingle",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "Tingle Any", "subtype_const": "", "placement_notes": "",
            },
            {
                "name": "Sprite_Tingle", "id": "$22", "paths": "", "group": "tingle",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "LW", "room_scope": "Any",
                "display_label": "Tingle LW", "subtype_const": "", "placement_notes": "",
            },
        ]
        res = self._validate_rows(rows)
        self.assertEqual(res.returncode, 1)
        self.assertIn("overlapping scope", res.stdout)

    def test_accepts_disjoint_lw_vs_eon_world_scope(self) -> None:
        rows = [
            {
                "name": "Sprite_Tingle", "id": "$22", "paths": "", "group": "tingle",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "LW", "room_scope": "Any",
                "display_label": "Tingle (LW)", "subtype_const": "", "placement_notes": "",
            },
            {
                "name": "Sprite_Tingle", "id": "$22", "paths": "", "group": "tingle",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "Eon", "room_scope": "Any",
                "display_label": "Tingle (Eon)", "subtype_const": "", "placement_notes": "",
            },
        ]
        res = self._validate_rows(rows)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_accepts_distinct_non_any_room_scope(self) -> None:
        rows = [
            {
                "name": "Sprite_DekuLeaf", "id": "$77", "paths": "", "group": "deku_leaf",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "Any", "room_scope": "Default",
                "display_label": "Deku Flower", "subtype_const": "", "placement_notes": "",
            },
            {
                "name": "Sprite_DekuLeaf", "id": "$77", "paths": "", "group": "deku_leaf",
                "notes": "", "allow_dupe": "1", "subtype": "$00",
                "world_scope": "LW", "room_scope": "OW $3D",
                "display_label": "Beach Whirlpool", "subtype_const": "", "placement_notes": "",
            },
        ]
        res = self._validate_rows(rows)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_rejects_missing_label_invalid_id_missing_nonzero_const_and_const_conflict(self) -> None:
        rows = [
            {
                "name": "Sprite_BadId", "id": "$F9", "paths": "", "group": "bad",
                "notes": "", "allow_dupe": "", "subtype": "$00",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "", "subtype_const": "", "placement_notes": "",
            },
            {
                "name": "Sprite_NoConst", "id": "$80", "paths": "", "group": "nc",
                "notes": "", "allow_dupe": "", "subtype": "$02",
                "world_scope": "Mars", "room_scope": "Any",
                "display_label": "Missing Const", "subtype_const": "", "placement_notes": "",
            },
            {
                "name": "Sprite_ConflictA", "id": "$81", "paths": "", "group": "ca",
                "notes": "", "allow_dupe": "", "subtype": "$01",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "A", "subtype_const": "!Sub_Shared", "placement_notes": "",
            },
            {
                "name": "Sprite_ConflictB", "id": "$82", "paths": "", "group": "cb",
                "notes": "", "allow_dupe": "", "subtype": "$01",
                "world_scope": "Any", "room_scope": "Any",
                "display_label": "B", "subtype_const": "!Sub_Shared", "placement_notes": "",
            },
        ]
        res = self._validate_rows(rows)
        self.assertEqual(res.returncode, 1)
        self.assertIn("out of range ($00-$F2)", res.stdout)
        self.assertIn("missing display_label", res.stdout)
        self.assertIn("invalid world_scope 'Mars'", res.stdout)
        self.assertIn("non-zero subtype requires a named subtype_const", res.stdout)
        self.assertIn("subtype_const '!Sub_Shared' conflicts", res.stdout)

    def test_rejects_drift_in_catalog_and_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ids = tmp_path / "ids.asm"
            cat = tmp_path / "catalog.json"
            doc = tmp_path / "doc.md"
            gen_res = _run_generator(
                "--emit-all",
                "--csv", str(REGISTRY_CSV),
                "--out", str(ids),
                "--catalog-out", str(cat),
                "--doc-out", str(doc),
            )
            self.assertEqual(gen_res.returncode, 0, gen_res.stdout + gen_res.stderr)

            # Corrupt catalog -> must fail
            cat.write_text("{}\n", encoding="utf-8")
            bad_cat = _run_validator(
                "--strict",
                "--registry", str(REGISTRY_CSV),
                "--ids", str(ids),
                "--catalog", str(cat),
                "--doc", str(doc),
            )
            self.assertEqual(bad_cat.returncode, 1)
            self.assertIn("Data/sprite_catalog.json", bad_cat.stdout)
            self.assertIn("out of date", bad_cat.stdout)

            # Fix catalog, corrupt doc -> must fail
            _run_generator("--emit-catalog", "--csv", str(REGISTRY_CSV), "--catalog-out", str(cat))
            doc.write_text("# stale\n", encoding="utf-8")
            bad_doc = _run_validator(
                "--strict",
                "--registry", str(REGISTRY_CSV),
                "--ids", str(ids),
                "--catalog", str(cat),
                "--doc", str(doc),
            )
            self.assertEqual(bad_doc.returncode, 1)
            self.assertIn("Docs/Technical/Sprite_Subtype_Catalog.md", bad_doc.stdout)
            self.assertIn("out of date", bad_doc.stdout)

    def test_emit_yaze_labels_is_strictly_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "project.yaze"
            original = "[project]\nname=Test\n\n[labels_sprite]\n2=Vanilla Custom\n242=Old Goron\n"
            proj.write_text(original, encoding="utf-8")

            res = _run_generator(
                "--emit-yaze-labels",
                "--csv", str(REGISTRY_CSV),
                "--yaze-project", str(proj),
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("READ-ONLY PREVIEW", res.stdout)
            self.assertIn("+ 134=Deku Baba (Kalyxo Bush) / Deku Stick Drop", res.stdout)
            self.assertIn("+ 200=Green Great Fairy (Vanilla Fountain / Blessing / Custom Event)", res.stdout)
            self.assertIn("~ 242: 'Old Goron' -> 'Goron (9 variants: Kalyxo Foreman / Eon Abyss / D6/D7 Stationary / ...)'", res.stdout)
            self.assertIn("2=Vanilla Custom", res.stdout)
            # File must remain byte-for-byte untouched!
            self.assertEqual(proj.read_text(encoding="utf-8"), original)

            ini_res = _run_generator("--emit-yaze-labels", "--csv", str(REGISTRY_CSV))
            self.assertEqual(ini_res.returncode, 0, ini_res.stdout + ini_res.stderr)
            self.assertIn("[labels_sprite]\n", ini_res.stdout)
            self.assertIn("134=Deku Baba (Kalyxo Bush) / Deku Stick Drop\n", ini_res.stdout)


class SpriteRegistryAsarCompileTest(unittest.TestCase):
    def test_generated_ids_and_subtype_constants_assemble_cleanly_with_asar(self) -> None:
        asar = _find_asar()
        if asar is None:
            self.skipTest("asar binary not found in PATH or standard build location")

        catalog = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
        base_checks: list[tuple[str, int]] = []
        seen: set[str] = set()
        for info in catalog["sprites"].values():
            for asm_name in info["asm_names"]:
                if asm_name not in seen:
                    seen.add(asm_name)
                    base_checks.append((asm_name, info["id_dec"]))

        sub_checks: list[tuple[str, int]] = [
            (const_name, meta["value_dec"])
            for const_name, meta in catalog["subtype_constants"].items()
        ]

        with tempfile.TemporaryDirectory(prefix="oos_sprite_reg_asar_") as tmp:
            tmp_path = Path(tmp)
            rom_path = tmp_path / "scratch.sfc"
            rom_path.write_bytes(bytes(0x10000))
            asm_path = tmp_path / "check_ids.asm"

            lines = [
                "lorom",
                f'incsrc "{IDS_ASM}"',
                "org $008000",
                "BaseIds:",
            ]
            for name, _ in base_checks:
                lines.append(f"  db {name}")
            lines.append("SubtypeConsts:")
            for const_name, _ in sub_checks:
                lines.append(f"  db {const_name}")
            asm_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            proc = subprocess.run(
                [asar, "--no-title-check", str(asm_path), str(rom_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            rom_bytes = rom_path.read_bytes()
            expected_base = bytes(val for _, val in base_checks)
            expected_sub = bytes(val for _, val in sub_checks)
            n_base = len(expected_base)
            n_sub = len(expected_sub)
            self.assertEqual(rom_bytes[:n_base], expected_base)
            self.assertEqual(rom_bytes[n_base : n_base + n_sub], expected_sub)


if __name__ == "__main__":
    unittest.main()
