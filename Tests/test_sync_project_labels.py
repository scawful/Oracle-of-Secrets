#!/usr/bin/env python3
"""Unit tests for Scripts/Generate/sync_project_labels.py."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATE_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GENERATE_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATE_DIR))

import sync_project_labels as spl  # noqa: E402


SAMPLE_YAZE = """# YAZE Project File
# Preserved header comment

[project]
name=Oracle of Secrets
author=scawful

[files]
rom_file=rom
hack_manifest_file=source-native/Roms/hack_manifest.json

[workspace]
prefer_hmagic_names=true
read_only=false

[graphics_sheets]
# Default dungeon sheets
0=0

[labels_overworld_map]
0=Ranch Area
48=Dragon Ship Dock
86=Lava Lands
87=Final Boss Chamber
128=Forest Glade (Kydrog encounter)
134=Loomi Sky Village
135=The Aether Spire

[labels_entrance]
0=Link's House
41=Kalyxo Castle (Mothula[Boss])
113=Hyrule Castle (Map Chest)

[labels_sprite]
17=Vampire Bat
192=Fishing Rod Catfish

[labels_music]
1=Triforce Opening
16=Hyrule Castle

[labels_item]
0=Fighter Sword / Shield
21=Roc's Feather

[labels_item_receipt]
77=Switch Hook
76=Bombchu

[labels_room]
31=Room $01F
34=Room $022
144=Sky Tower — Reserved Room $090
247=Room $0F7
260=Link's House
279=Spike Cave — Room $117
296=Mazeblock Cave
297=Smith Peg Cave

[labels_room_override]
260=Custom User Room Rename

[build]
build_script=./Scripts/Build/build_rom.sh 168

[music]
custom_banks=true
"""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_sample(tmp_path: Path, text: str = SAMPLE_YAZE) -> Path:
    proj = tmp_path / "project.yaze"
    proj.write_text(text, encoding="utf-8", newline="\n")
    return proj


def _parse_section_map(text: str, section: str) -> dict[int, str]:
    parsed = spl.parse_yaze_project(text)
    for sec in parsed:
        if sec.name == section:
            return dict(sec.entries)
    raise AssertionError(f"Missing section [{section}]")


def test_idempotency_running_twice_produces_zero_diff(tmp_path: Path) -> None:
    proj = _write_sample(tmp_path)
    out1 = tmp_path / "proposed1.yaze"
    out2 = tmp_path / "proposed2.yaze"

    rc1 = spl.main(
        ["--project", str(proj), "--repo-root", str(REPO_ROOT), "--out-proposed", str(out1)]
    )
    assert rc1 == 0

    rc2 = spl.main(
        ["--project", str(out1), "--repo-root", str(REPO_ROOT), "--out-proposed", str(out2)]
    )
    assert rc2 == 0

    assert out1.read_bytes() == out2.read_bytes()

    second_result = spl.sync_project_data(
        out1.read_text(encoding="utf-8"),
        project_path=out1,
        repo_root=REPO_ROOT,
    )
    assert second_result.changed_text is False
    assert all(
        c.kind == "conflict"
        for c in second_result.changes
    )


def test_dry_run_never_modifies_target_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    proj = _write_sample(tmp_path)
    before_bytes = proj.read_bytes()
    before_hash = _sha256_bytes(before_bytes)

    rc = spl.main(
        ["--project", str(proj), "--repo-root", str(REPO_ROOT), "--dry-run", "--diff"]
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert "# Oracle of Secrets `project.yaze` Label Sync Diff & Audit" in captured.out

    assert proj.read_bytes() == before_bytes
    assert _sha256_bytes(proj.read_bytes()) == before_hash
    assert not proj.with_name("project.yaze.bak").exists()

    with pytest.raises(SystemExit) as excinfo:
        spl.main(["--project", str(proj), "--dry-run", "--apply"])
    assert excinfo.value.code != 0
    assert proj.read_bytes() == before_bytes


def test_apply_atomic_write_creates_backup_and_is_noop_second_time(tmp_path: Path) -> None:
    proj = _write_sample(tmp_path)
    original_text = proj.read_text(encoding="utf-8")

    rc1 = spl.main(["--project", str(proj), "--repo-root", str(REPO_ROOT), "--apply"])
    assert rc1 == 0
    backup = tmp_path / "project.yaze.bak"
    assert backup.is_file()
    assert backup.read_text(encoding="utf-8") == original_text

    synced_text = proj.read_text(encoding="utf-8")
    assert synced_text != original_text

    rc2 = spl.main(["--project", str(proj), "--repo-root", str(REPO_ROOT), "--apply", "--json"])
    assert rc2 == 0
    assert proj.read_text(encoding="utf-8") == synced_text


def test_overworld_sky_v3_and_stale_86_87_fixes(tmp_path: Path) -> None:
    # Include both decimal 86/87 (Eon Abyss $56/$57), draft $84/$85/$86/$87,
    # and legacy hex keys 0x86 / $87 to verify canonical decimal normalization.
    custom_yaze = SAMPLE_YAZE.replace(
        "135=The Aether Spire",
        "135=The Aether Spire\n0x86=Lava Lands\n$87=Final Boss Chamber",
    )
    proj = _write_sample(tmp_path, custom_yaze)
    out = tmp_path / "proposed.yaze"
    diff_file = tmp_path / "diff.md"

    rc = spl.main(
        [
            "--project",
            str(proj),
            "--repo-root",
            str(REPO_ROOT),
            "--out-proposed",
            str(out),
            "--diff-out",
            str(diff_file),
        ]
    )
    assert rc == 0

    synced_text = out.read_text(encoding="utf-8")
    ow = _parse_section_map(synced_text, "labels_overworld_map")

    # Complete $00..$BF (192 maps)
    assert len(ow) == 192
    assert set(ow.keys()) == set(range(192))

    # Decimal 86 ($56) is valid Eon Abyss Lava Lands; decimal 87 ($57) stale Final Boss Chamber fixed
    assert ow[86] == "Lava Lands"
    assert ow[87] == "Lava Lands (Volcano Hole)"

    # Sky v3 Combined 4-map separation at decimal 132..135 ($84..$87)
    assert ow[132] == "Expanded Grey Temple"
    assert ow[133] == "Wind Tribe Tower"
    assert ow[134] == "Loomi Village"
    assert ow[135] == "Sky Tower"

    # Legacy hex keys must not survive as non-decimal lines
    assert "0x86=" not in synced_text
    assert "$87=" not in synced_text

    # Preserved valid scawful Kalyxo names + conflict reporting
    assert ow[0] == "Ranch Area"
    assert ow[48] == "Dragon Ship Dock"
    diff_md = diff_file.read_text(encoding="utf-8")
    assert "`87` (`0x57`): `Final Boss Chamber` -> **`Lava Lands (Volcano Hole)`**" in diff_md
    assert "kept **`Dragon Ship Dock`** vs candidate **`Kalyxo Docks`**" in diff_md


def test_sprite_and_item_receipt_population(tmp_path: Path) -> None:
    proj = _write_sample(tmp_path)
    out = tmp_path / "proposed.yaze"
    diff_file = tmp_path / "diff.md"

    rc = spl.main(
        [
            "--project",
            str(proj),
            "--repo-root",
            str(REPO_ROOT),
            "--out-proposed",
            str(out),
            "--diff-out",
            str(diff_file),
        ]
    )
    assert rc == 0
    synced = out.read_text(encoding="utf-8")

    sprites = _parse_section_map(synced, "labels_sprite")
    assert len(sprites) == 256
    assert set(sprites.keys()) == set(range(256))
    # Preserved existing valid custom names + reported conflict for sprite 17
    assert sprites[17] == "Vampire Bat"
    assert sprites[192] == "Fishing Rod Catfish"
    # Newly populated custom sprites from Sprites/registry.csv + vanilla sprites
    assert "Glacia Witches" in sprites[46]
    assert "Loomi Villager" in sprites[47]
    assert "Wind Tribe Elder Gregal" in sprites[62]
    assert sprites[195] == "D8 Sky Boss (Room $0096)"
    assert sprites[0] == "Raven"

    receipts = _parse_section_map(synced, "labels_item_receipt")
    assert len(receipts) == 94
    assert set(receipts.keys()) == set(range(94))
    assert receipts[20] == "Ocarina"
    assert receipts[29] == "Book of Secrets"
    assert receipts[33] == "Roc's Feather"
    assert receipts[76] == "Bombchu"
    assert receipts[77] == "Gust Jar"
    assert receipts[78] == "Slingshot"
    assert receipts[79] == "Clockwork Beetle"
    assert receipts[80] == "Switch Hook"
    assert receipts[81] == "Lens of Truth"
    assert receipts[82] == "Tempest Harp"
    assert receipts[92] == "Portal Rod"
    assert receipts[93] == "Roc's Cape"

    diff_md = diff_file.read_text(encoding="utf-8")
    assert "`77` (`0x4D`): `Switch Hook` -> **`Gust Jar`**" in diff_md
    assert "kept **`Vampire Bat`**" in diff_md


def test_room_entrance_item_music_sync_and_conflict_preservation(tmp_path: Path) -> None:
    proj = _write_sample(tmp_path)
    out = tmp_path / "proposed.yaze"
    diff_file = tmp_path / "diff.md"

    rc = spl.main(
        [
            "--project",
            str(proj),
            "--repo-root",
            str(REPO_ROOT),
            "--out-proposed",
            str(out),
            "--diff-out",
            str(diff_file),
        ]
    )
    assert rc == 0
    synced = out.read_text(encoding="utf-8")

    rooms = _parse_section_map(synced, "labels_room")
    # Placeholders replaced
    assert rooms[31] == "Maple's Home"
    assert rooms[34] == "Hall of Secrets Root Nexus — Antechamber"
    assert rooms[144] == "D8 Fractured Spire — Entry Hall (1F)"
    assert rooms[247] == "Wind Tribe Temple — 1F Main Sanctuary"
    # OOSR v2 rooms populated
    assert rooms[0x130] == "Inside Lord Jabu-Jabu — 1F Aquatic Entrance"
    assert rooms[0x13A] == "Hall of Secrets Root Nexus — Root Sentinel Climax"
    assert rooms[0x144] == "Inside Lord Jabu-Jabu — B1 Pearl Sanctuary"
    # Valid scawful names preserved without clobbering
    assert rooms[260] == "Link's House"
    assert rooms[279] == "Spike Cave — Room $117"
    assert rooms[296] == "Mazeblock Cave"
    assert rooms[297] == "Smith Peg Cave"

    entrances = _parse_section_map(synced, "labels_entrance")
    assert entrances[41] == "Kalyxo Castle (Mothula[Boss])"
    assert entrances[113] == "Hyrule Castle (Map Chest)"
    assert entrances[133] == "Wayward Village House (Ent $85)"
    assert entrances[134] == "Wayward NE House"
    assert entrances[158] == "Inside Lord Jabu-Jabu (Maw Entrance)"

    items = _parse_section_map(synced, "labels_item")
    assert items[21] == "Roc's Feather"
    assert items[76] == "Bombchu"
    assert items[82] == "Tempest Harp"
    assert items[92] == "Portal Rod"

    music = _parse_section_map(synced, "labels_music")
    assert music[1] == "Triforce Opening"
    assert music[16] == "Hyrule Castle"
    assert music[241] == "Fade Out"

    diff_md = diff_file.read_text(encoding="utf-8")
    assert "D8 Fractured Spire (Sky Tower Entrance)" in diff_md
    assert "Wind Tribe Temple (Entrance)" in diff_md
    assert "Submerged Sacred Pearl Grotto ($117)" in diff_md
    assert "Wayward NE House ($128)" in diff_md


def test_preserves_unrelated_ini_sections_comments_and_rejects_lone_cr(tmp_path: Path) -> None:
    proj = _write_sample(tmp_path)
    out = tmp_path / "proposed.yaze"

    assert spl.main(["--project", str(proj), "--repo-root", str(REPO_ROOT), "--out-proposed", str(out)]) == 0
    synced = out.read_text(encoding="utf-8")

    # Header comments, unmanaged sections, [graphics_sheets] comment, and section order preserved
    assert synced.startswith("# YAZE Project File\n# Preserved header comment\n")
    for expected_snippet in (
        "[project]\nname=Oracle of Secrets\nauthor=scawful",
        "[files]\nrom_file=rom\nhack_manifest_file=source-native/Roms/hack_manifest.json",
        "[workspace]\nprefer_hmagic_names=true\nread_only=false",
        "[graphics_sheets]\n# Default dungeon sheets\n0=0",
        "[labels_room_override]\n260=Custom User Room Rename",
        "[build]\nbuild_script=./Scripts/Build/build_rom.sh 168",
        "[music]\ncustom_banks=true\n",
    ):
        assert expected_snippet in synced

    # Lone CR rejected
    with pytest.raises(ValueError, match="lone carriage returns"):
        spl.parse_yaze_project("[project]\rname=bad\n")


def test_live_project_read_only_smoke_if_present() -> None:
    live = spl.DEFAULT_LIVE_PROJECT
    if not live.is_file():
        pytest.skip("Live .yazeproj/project.yaze not present in this environment")

    live_bytes = live.read_bytes()
    before_hash = _sha256_bytes(live_bytes)

    manifest = spl.resolve_manifest_path(None, live, REPO_ROOT)
    plan = spl.resolve_plan_path(None)
    res1 = spl.sync_project_data(
        live_bytes.decode("utf-8"),
        project_path=live,
        repo_root=REPO_ROOT,
        manifest_path=manifest,
        plan_path=plan,
    )
    assert res1.after_counts["labels_overworld_map"] == 192
    assert res1.after_counts["labels_sprite"] == 256
    assert res1.after_counts["labels_item_receipt"] == 94
    assert res1.after_counts["labels_room"] == 336
    assert res1.after_counts["labels_entrance"] >= 136
    assert res1.after_counts["labels_item"] >= 91
    assert res1.after_counts["labels_music"] >= 32

    res2 = spl.sync_project_data(
        res1.proposed_text,
        project_path=live,
        repo_root=REPO_ROOT,
        manifest_path=manifest,
        plan_path=plan,
    )
    assert res2.changed_text is False
    assert _sha256_bytes(live.read_bytes()) == before_hash
