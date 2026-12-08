"""Data/debug shared definitions stay consistent with the ASM (Scripts/Validate/check_debug_data.py)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Validate"))

import check_debug_data as cdd  # noqa: E402


def test_repo_debug_data_has_no_errors():
    errors, _warnings = cdd.validate(ROOT)
    assert errors == []


def test_symbol_resolver_handles_base_plus_offset():
    symbols = cdd.asm_symbols(ROOT)
    assert symbols["SongBits"] == 0x7EF3B1
    assert symbols["MAGICRINGS"] == 0x7EF3A2  # RingSaveBlock+1
    assert symbols["Crystals"] == 0x7EF37A


def test_shared_rules_in_save_fields():
    fields = {f["key"]: f for f in json.loads((ROOT / "Data/debug/save_fields.json").read_text())["fields"]}
    crystal = {f["label"]: f["mask"] for f in fields.values() if f.get("symbol") == "Crystals" and f["kind"] == "flag"}
    assert crystal["Crystal: D1 Mushroom Grotto"] == "0x02"
    assert crystal["Crystal: D6 Goron Mines"] == "0x01"
    assert fields["max_health"]["step"] == 8 and fields["max_health"]["max"] == 0xA0
    soaring_also = {(a["when"], a["addr"], a["op"]) for a in fields["song_bits_soaring"]["also"]}
    assert ("set", "0x7EF3B1", "set_bits") in soaring_also          # Active bit
    assert ("set", "0x7EF3B2", "value") in soaring_also             # sky token
    assert fields["sword"]["names"] == ["None", "Fighter", "Meadow", "Tempered", "Master"]


def _copy_debug(tmp_path: Path) -> Path:
    for rel in cdd.SYMBOL_SOURCES + ("Menu/menu_debug.asm",):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    shutil.copytree(ROOT / "Data/debug", tmp_path / "Data/debug")
    return tmp_path


def _edit(root: Path, name: str, change) -> None:
    path = root / "Data/debug" / name
    doc = json.loads(path.read_text())
    change(doc)
    path.write_text(json.dumps(doc))


def test_symbol_drift_is_an_error(tmp_path):
    root = _copy_debug(tmp_path)
    def move_bow(doc):
        next(f for f in doc["fields"] if f["key"] == "bow")["addr"] = "0x7EF341"  # boomerang's address

    _edit(root, "save_fields.json", move_bow)
    errors, _ = cdd.validate(root)
    assert any(" bow: symbol Bow is $7EF340" in e for e in errors)


def test_two_ops_in_one_write_is_an_error(tmp_path):
    root = _copy_debug(tmp_path)

    def two_ops(doc):
        doc["checkpoints"][0]["writes"][0]["set_bits"] = "0x01"
        doc["checkpoints"][0]["writes"][0]["value"] = "0x00"

    _edit(root, "checkpoints.json", two_ops)
    errors, _ = cdd.validate(root)
    assert any("exactly one of value/set_bits/clear_bits" in e for e in errors)


def test_unknown_location_is_an_error_but_known_gap_is_a_warning(tmp_path):
    root = _copy_debug(tmp_path)
    _edit(root, "presets.json", lambda d: d["presets"][1].update(location={"area": "0x7F"}))
    errors, warnings = cdd.validate(root)
    assert any("area 0x7F not in warps.json" in e for e in errors)
    assert any("abyss-owl" in w for w in warnings)


def test_wrong_schema_is_an_error(tmp_path):
    root = _copy_debug(tmp_path)
    _edit(root, "presets.json", lambda d: d.update(schema="oracle-debug-presets/2"))
    errors, _ = cdd.validate(root)
    assert any("presets.json: schema" in e for e in errors)
