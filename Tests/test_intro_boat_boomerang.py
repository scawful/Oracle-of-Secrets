#!/usr/bin/env python3
"""Unit and compiled 65816 tests for Cave ($00FE/$00FD) + Harbor Boat ($00AB) Blue Boomerang (0x0C).

Covers:
1. Staging proposal script safety, idempotent object edits, and Chest #1 (0x0C) insertion
   preserving Boat Hold Chest #0 (0x41) and other rooms (including D1 $02A).
2. Compiled Asar + LakeSnes 65816 execution verifying pre-Sword (Sword == 0) and
   early Part 0 (GameState < 2) Blue Boomerang readiness:
   - Auto-equip onto empty Y HUD slot via SearchForEquippedItem_Override /
     Menu_SplitValidateSelection / Col21_GridItemOwned_Long.
   - Y-button and X-button dispatch & Ancilla $05 busy-latch hold/release via
     ItemBindings_Route and ItemBindings_UsePress.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import stage_intro_boat_boomerang as prop  # noqa: E402
from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

ASAR_BIN = os.environ.get("ASAR_BIN") or shutil.which("asar")
LAKESNES_DIR = _cache_find_lakesnes(root=ROOT)

VANILLA_HOOK_BYTES = {
    0x07B07B: bytes([0xA5, 0xF4, 0x29, 0x40]),
    0x0288F9: bytes([0xA5, 0xF6, 0x29, 0x40]),
    0x02A55A: bytes([0xA5, 0xF6, 0x29, 0x40]),
    0x08DCBE: bytes([0x24, 0xF4, 0x50, 0x0B]),
}


def _lorom_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def _extract_block(path: Path, label: str) -> str:
    txt = path.read_text(encoding="utf-8")
    m = re.search(rf"^{label}:\s*\n\{{.*?^\}}", txt, re.M | re.S)
    if not m:
        raise AssertionError(f"Routine {label} not found in {path}")
    return m.group(0)


def _extract_table(path: Path, start_label: str, end_label: str) -> str:
    txt = path.read_text(encoding="utf-8")
    i = txt.index(start_label + ":")
    j = txt.index(end_label, i)
    return txt[i:j]


class BoomerangFixture(Fixture):
    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        super().__init__(lib, rom, labels)
        self.stubs = {}
        self.ram7f = bytearray(0x10000)

    def read(self, adr: int) -> int:
        if (adr >> 16) == 0x7F:
            return self.ram7f[adr & 0xFFFF]
        if adr in self.stubs:
            return 0x6B  # RTL
        return super().read(adr)

    def write(self, adr: int, val: int) -> None:
        if (adr >> 16) == 0x7F:
            self.ram7f[adr & 0xFFFF] = val & 0xFF
            return
        super().write(adr, val)

    def call_jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0,
        m8: bool = True,
        x8: bool = True,
        max_steps: int = 50_000,
    ) -> int:
        cpu = self.cpu
        cpu.a = a & 0xFFFF
        cpu.x = x & (0xFF if x8 else 0xFFFF)
        cpu.y = y & (0xFF if x8 else 0xFFFF)
        cpu.db = db & 0xFF
        cpu.dp = 0
        cpu.mf = m8
        cpu.xf = x8
        cpu.c = cpu.z = cpu.v = cpu.n = cpu.d = False
        self.ram[0x1F00] = 0x00
        self.ram[0x1EFF] = 0xFF
        self.ram[0x1EFE] = 0xFE
        cpu.sp = 0x1EFD
        cpu.k = (addr >> 16) & 0xFF
        cpu.pc = addr & 0xFFFF
        for steps in range(1, max_steps + 1):
            if ((cpu.k << 16) | cpu.pc) == 0x00FFFF:
                return steps
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"JSL ${addr:06X} exceeded {max_steps} steps")


def _assemble_harness(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    col21_path = ROOT / "Items" / "col21_items.asm"
    select_path = ROOT / "Menu" / "menu_select_item.asm"

    col21_any = _extract_block(col21_path, "Col21_AnyItemOwned_Long")
    col21_grid = _extract_block(col21_path, "Col21_GridItemOwned_Long")
    one_ring = _extract_block(select_path, "OneRing_MigrateSlots")
    try_equip = _extract_block(select_path, "TryEquipNextItem_Override")
    split_validate = _extract_block(select_path, "Menu_SplitValidateSelection")
    search_equip = _extract_block(select_path, "SearchForEquippedItem_Override")

    menu_item_index = _extract_table(select_path, "Menu_ItemIndex", "Menu_ItemIndex_End:") + "Menu_ItemIndex_End:\n"
    menu_addr_index = _extract_table(select_path, "Menu_AddressIndex", "; =====")
    menu_addr_long = _extract_table(select_path, "Menu_AddressLong", "GotoNextItem_Local:")

    asm_src = f"""lorom
!DISABLE_ITEMS = 0
!DISABLE_MASKS = 0
!ENABLE_GOLDSTAR_CELL = 1
!ENABLE_HORSE_FORM = 1
!COL21_ITEMS_DEFINED = 1
!BOMBCHU_AMMO_MAX = 99
!CurrentMask = $02B2

BottleIndex = $7EF34F
RingSlot1 = $7EF3A2
RingSlot2 = $7EF3A3
RingSlot3 = $7EF3A4
PortalRodOwned = $7EF3A6
GoldstarOwned = $7EF3A9
ByrnaOwned = $7EF3AC
BombchuOwned = $7EF3AD
SwitchHookOwned = $7EF3AE
GaroMaskOwned = $7EF3AF
ClockworkBeetleOwned = $7EF45A
SwitchHookCol21Owned = $7EF45B
ThunderRodOwned = $7EF45B
LensOfTruthOwned = $7EF45C
TempestHarpOwned = $7EF45D
FaroresWindOwned = $7EF45D
Beetle_Active = $7F5FC4
Tempest_State = $7F5FD1
BombchuAmmo = $7EF3B0
CurrentSong = $030F
GoldstarOrHookshot = $7EF3A7
SlingshotBowFlags = $7EF3C3

ItemBindingSavedVersion = $7EF3B9
ItemBindingSavedY = $7EF3BA
ItemBindingSavedX = $7EF3BB
ItemBindingCursor = $7E02B3
ItemBindingLogical = $7E02B4
ItemBindingAction = $7E02B5
ItemBindingButton = $7E02B6
ItemBindingMenuY = $7E02B7

org $2D8000
{menu_item_index}
{menu_addr_index}
{menu_addr_long}
GotoNextItem_Local:
  RTS
DoWeHaveThisItem_Override:
  CLC
  RTL
HorseGame_ResetSession:
Col21Items_OnFileLoad:
UpdateFluteSong_Long:
GoldstarInventory_Migrate:
Menu_RefreshInventoryScreen_Long:
  RTL
{try_equip}
{one_ring}
{split_validate}
{search_equip}

org $2E8000
{col21_any}
{col21_grid}

org $548800
ItemBindings_SpanStart:
incsrc "{ROOT / 'Items' / 'item_bindings_adapter.asm'}"
incsrc "{ROOT / 'Items' / 'item_bindings_dispatch.asm'}"
incsrc "{ROOT / 'Items' / 'minish_item_size.asm'}"
assert pc()-ItemBindings_SpanStart <= $700
"""
    asm_file = folder / "intro_boom_harness.asm"
    asm_file.write_text(asm_src, encoding="utf-8")

    rom = bytearray(b"\xFF" * (0x60 * 0x8000))
    for addr, raw in VANILLA_HOOK_BYTES.items():
        pc = _lorom_pc(addr)
        rom[pc:pc + len(raw)] = raw
    img = folder / "intro_boom_harness.sfc"
    img.write_bytes(rom)

    res = subprocess.run(
        ["asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla", str(asm_file), str(img)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    labels = {
        m[3]: (int(m[1], 16) << 16) | int(m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            img.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return img.read_bytes(), labels


def _apply_synthetic_edits(
    cur: list[tuple[int, int, int, int, int]],
    edits: list[dict],
) -> list[tuple[int, int, int, int, int]]:
    out = list(cur)
    for edit in edits:
        op = edit["op"]
        if op == "replace":
            o = edit["object"]
            out[edit["index"]] = (o["id"], o["x"], o["y"], o["size"], o["list"])
        elif op == "remove":
            out.pop(edit["index"])
        elif op == "append":
            o = edit["object"]
            out.append((o["id"], o["x"], o["y"], o["size"], o["list"]))
        else:
            raise AssertionError(f"Unsupported op {op}")
    return out


class StageIntroBoatBoomerangTests(unittest.TestCase):
    def test_validate_safe_target_blocks_protected_paths(self) -> None:
        protected = [
            prop.LIVE_YAZE_DIR / "rom",
            ROOT / "Roms" / "oos168.sfc",
            ROOT / "Roms" / "oos168x.sfc",
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            ROOT / "scratch.sfc",
        ]
        for path in protected:
            with self.assertRaises(ValueError, msg=f"Should refuse {path}"):
                prop.validate_safe_target(path)
        prop.validate_safe_target(Path("/tmp/oos-intro-boat/scratch.sfc"))

    def test_chest_table_insertion_idempotent_and_preserves_other_rooms(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oos-chest-unit-") as td:
            rom = Path(td) / "scratch.sfc"
            buf = bytearray(b"\xFF" * 0x200000)
            seed_rows = [
                (0x002A, True, 0x4E),   # D1 Mushroom Grotto lane uses Slingshot ($4E)
                (0x00AB, False, 0x41),  # Boat Hold Chest #0 = 50 Rupees
                (0x0104, False, 0x08),
            ]
            for i, (r, big, it) in enumerate(seed_rows):
                struct.pack_into("<HB", buf, prop.CHEST_TABLE_PC + i * 3, r | (0x8000 if big else 0), it)
            cur_len = len(seed_rows) * 3
            struct.pack_into("<H", buf, prop.CHEST_TABLE_PC + cur_len, 0xFFFF)
            struct.pack_into("<H", buf, prop.CHEST_LEN_PC, cur_len)
            rom.write_bytes(buf)

            chk = prop.sync_0ab_chest_table(rom, apply=False)
            self.assertEqual(chk["status"], "pending_apply")
            self.assertEqual(rom.read_bytes(), bytes(buf))

            res = prop.sync_0ab_chest_table(rom, apply=True)
            self.assertEqual(res["status"], "applied")
            self.assertEqual(res["insert_idx"], 2)
            rows, new_len = prop.read_chest_rows(rom.read_bytes())
            self.assertEqual(new_len, cur_len + 3)
            self.assertEqual(
                rows,
                [
                    (0x002A, True, 0x4E),
                    (0x00AB, False, 0x41),
                    (0x00AB, False, 0x0C),
                    (0x0104, False, 0x08),
                ],
            )
            again = prop.sync_0ab_chest_table(rom, apply=True)
            self.assertEqual(again["status"], "already_applied")

    def test_room_object_builders_and_idempotency(self) -> None:
        base_0fe = [(0x001, i, 1, 0, 0) for i in range(88)]
        base_0fe[76] = (0x0DD, 13, 24, 0, 0)
        base_0fe[77] = (0x124, 16, 20, 0, 0)
        base_0fe[78] = (0x124, 36, 24, 0, 0)
        base_0fe[83] = (0x13E, 30, 44, 0, 0)
        base_0fe[84] = (0x03D, 26, 47, 0, 0)
        post_0fe = _apply_synthetic_edits(base_0fe, prop.build_0fe_edits(base_0fe))
        self.assertEqual(len(post_0fe), 85)
        self.assertIn((0x124, 21, 10, 0, 0), post_0fe)
        self.assertIn((0x03D, 26, 39, 0, 0), post_0fe)
        self.assertEqual(prop.build_0fe_edits(post_0fe), [])

        base_0fd = [(0x001, i, 1, 0, 0) for i in range(84)]
        base_0fd[77] = (0x0DD, 15, 43, 0, 0)
        base_0fd[78] = (0x0DD, 36, 43, 0, 0)
        base_0fd[79] = (0x13E, 38, 51, 0, 0)
        post_0fd = _apply_synthetic_edits(base_0fd, prop.build_0fd_edits(base_0fd))
        self.assertEqual(len(post_0fd), 81)
        self.assertEqual(prop.build_0fd_edits(post_0fd), [])

        base_0ab = [(0x001, i, 1, 0, 0) for i in range(73)]
        base_0ab[53] = (0xFDE, 6, 32, 11, 0)
        base_0ab[54] = (0xFDE, 8, 32, 11, 0)
        base_0ab[55] = (0xFDE, 6, 34, 11, 0)
        base_0ab[56] = (0x04C, 6, 37, 0, 0)
        base_0ab[57] = (0x13E, 21, 34, 0, 0)
        base_0ab[66] = (0xFAF, 7, 44, 15, 0)
        base_0ab[70] = (0xF99, 6, 10, 6, 0)
        base_0ab[72] = (0xFDE, 24, 12, 11, 0)
        post_0ab = _apply_synthetic_edits(base_0ab, prop.build_0ab_edits(base_0ab))
        self.assertEqual(len(post_0ab), 73)
        chest0_idx = post_0ab.index((0xF99, 6, 10, 6, 0))
        chest1_idx = post_0ab.index((0xF99, 6, 30, 6, 0))
        self.assertLess(chest0_idx, chest1_idx)
        self.assertIn((0xFAF, 6, 36, 15, 0), post_0ab)
        self.assertEqual(prop.build_0ab_edits(post_0ab), [])


@unittest.skipUnless(
    ASAR_BIN and LAKESNES_DIR and LAKESNES_DIR.is_dir(),
    "asar and LakeSnes checkout required for compiled 65816 tests",
)
class PreSwordBoomerangCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-intro-boom-")
        tmp = Path(cls._td.name)
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls._lib is not None
        cls._rom, cls._labels = _assemble_harness(tmp)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _new_fx(self) -> BoomerangFixture:
        return BoomerangFixture(self._lib, self._rom, self._labels)

    def test_auto_equip_boomerang_only_inventory_with_sword_zero(self) -> None:
        for game_state in (0, 1):
            fx = self._new_fx()
            fx.put(0x7EF3C5, game_state)  # Part 0 / pre-Sword
            fx.put(0x7EF359, 0x00)        # Sword == 0
            fx.put(0x7EF35A, 0x00)        # Shield == 0
            fx.put(0x7EF341, 0x01)        # Blue Boomerang (0x0C) owned
            fx.put(0x7E0202, 0x00)        # Empty Y cursor before refresh

            fx.call_jsl(self._labels["Col21_GridItemOwned_Long"], a=0x02, db=0x2E)
            self.assertTrue(fx.cpu.c, f"Boomerang must register owned in Grid at GameState={game_state}")

            fx.put(0x10, 0x07)  # Gameplay module (RefreshIcon path)
            fx.call_jsl(self._labels["SearchForEquippedItem_Override"], db=0x2D)
            self.assertEqual(fx.get(0x7E0202), 0x02, f"Expected auto-equipped Boomerang at GameState={game_state}")

    def test_y_and_x_route_boomerang_and_hold_latch_while_sword_zero(self) -> None:
        for game_state in (0, 1):
            fx = self._new_fx()
            fx.put(0x7EF3C5, game_state)
            fx.put(0x7EF359, 0x00)  # Sword == 0
            fx.put(0x7EF341, 0x01)  # Blue Boomerang owned
            fx.put(0x7E0202, 0x02)  # Boomerang selected on Y
            fx.put(0x7E02B2, 0x00)  # Base Link form

            # 1. Y press throws Boomerang (action $02), even when GameState < 2 and Sword == 0.
            fx.put(0xF4, 0x40)
            fx.call_jsl(self._labels["ItemBindings_Route"], db=0x07)
            self.assertTrue(fx.cpu.c, f"Y route failed at GameState={game_state}")
            self.assertEqual(fx.cpu.a & 0xFF, 0x02)
            self.assertEqual(fx.get(0x7E02B6), 0x01)  # latched to Y
            self.assertEqual(fx.get(0x7E02B5), 0x02)  # action = Boomerang

            # 2. Live Boomerang ancilla ($05 in $0C4A) holds latch while $F4 clears.
            fx.put(0xF4, 0x00)
            fx.put(0x7E0C4A, 0x05)
            fx.call_jsl(self._labels["ItemBindings_Route"], db=0x07)
            self.assertTrue(fx.cpu.c)
            self.assertEqual(fx.cpu.a & 0xFF, 0x02)

            # 3. Ancilla returns -> latch ends cleanly.
            fx.put(0x7E0C4A, 0x00)
            fx.call_jsl(self._labels["ItemBindings_Route"], db=0x07)
            self.assertFalse(fx.cpu.c)
            self.assertEqual(fx.get(0x7E02B6), 0x00)

            # 4. Bind Boomerang ($02) to X -> pressing X routes action $02 and bridges UsePress.
            fx.put(0x7EF3B9, 0x01)
            fx.put(0x7EF3BB, 0x02)
            fx.put(0xF6, 0x40)
            fx.call_jsl(self._labels["ItemBindings_Route"], db=0x07)
            self.assertTrue(fx.cpu.c, f"X route failed at GameState={game_state}")
            self.assertEqual(fx.cpu.a & 0xFF, 0x02)
            fx.put(0x7E0303, fx.cpu.a & 0xFF)  # MaskBinding_Tick stores $0303 from Route
            self.assertEqual(fx.get(0x7E02B6), 0x02)  # latched to X
            fx.put(0xF4, 0x00)
            fx.put(0xF6, 0x40)
            fx.call_jsl(self._labels["ItemBindings_UsePress"], db=0x07)
            self.assertEqual(fx.cpu.a & 0xFF, 0x40, "X press must bridge through ItemBindings_UsePress")


if __name__ == "__main__":
    unittest.main()
