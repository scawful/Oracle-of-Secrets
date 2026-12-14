#!/usr/bin/env python3
"""Compiled 65816 (Asar + LakeSnes) and static tests for Act I segment E.

Covers:
  1. Core/sram.asm: DreamMemoryFlags = $7EF486 inside FreeBlock_Dreams and the
     checksum page; no other .asm file uses $7EF486 / $F486.
  2. Sprites/NPCs/maple_event.asm MapleEvent_TryAmbushTrigger (compiled from the
     real source block): box X 2752..2783, Y 2712..2743 on OW $2D; gates Flute,
     Song of Healing (song 1), !DekuVillage_Cursed clear, !DreamMemory_AmbushSeen
     clear (once only); 16-bit $20/$22 compare; X preserved.
  3. Items/ocarina_songs_engine.asm Maple_CanDreamMemory_Long (compiled from the
     real source block): Dream 0 eligibility (Flute, Pendants == 0, AmbushSeen set,
     Done clear, Song of Time not learned); X/Y preserved.
  4. Sprites/NPCs/maple.asm wiring: Link_WarpToRoom index 3 = room $51 (Dream 0),
     indexes 0..2 unchanged; DreamReturn .bit table has no Dream 0 bit; wake
     table index 3 = memory wake.

Not covered by compiled tests: Zelda scene timing and in-room actor placement,
the Memory_Grant body in hyrule_dream.asm, message box text output, and a full
native dream round trip.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_early_game_intro_fixes import TraceFixture, _extract_block  # noqa: E402
from test_glade_ambush_intro import _run_asar  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]

DEBUG_TRIGGER = 0x7F5A7C   # MapleEvent_DebugTrigger (Core/symbols.asm)
SONG_LEARNED = 0x7E1A00    # test-only flag read by the Ocarina_SongLearned_Bank6A stub (clear of call_jsl's $1EFD..$1F00 stack sentinel)


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _assemble_segment_e(tmp: Path) -> tuple[bytes, dict[str, int]]:
    tmp.mkdir(parents=True, exist_ok=True)
    rom_path = tmp / "act1_segment_e.sfc"
    asm_path = tmp / "act1_segment_e.asm"

    trigger_src = _extract_block(_read("Sprites/NPCs/maple_event.asm"), "MapleEvent_TryAmbushTrigger:")
    dream_src = _extract_block(_read("Items/ocarina_songs_engine.asm"), "Maple_CanDreamMemory_Long:")

    asm_path.write_text(
        f"""lorom
incsrc "Util/macros.asm"
incsrc "Config/feature_flags.asm"
incsrc "Core/ram.asm"
namespace Oracle
{{
incsrc "Core/structs.asm"
incsrc "Core/sram.asm"
incsrc "Core/symbols.asm"

Ocarina_SongLearned_Bank6A = $30F000

; Stub: carry = test flag. Caller is M=8.
org $30F000
Stub_SongLearned:
{{
  LDA.l ${SONG_LEARNED:X} : BEQ .no
  SEC : RTL
.no
  CLC : RTL
}}

org $30F100
{trigger_src}

org $30F200
{dream_src}

org $30F300
Test_TryAmbush:
  JSR MapleEvent_TryAmbushTrigger
  RTL
}}
namespace off
""",
        encoding="utf-8",
    )
    return _run_asar(asm_path, rom_path)


def _set_gates(fx: TraceFixture, *, screen: int = 0x2D, flute: int = 1, song: int = 1,
               cursed: int = 0, seen: int = 0) -> None:
    fx.write(0x8A, screen)
    fx.write(0x7EF34C, flute)                      # Flute (ocarina owned)
    fx.write(SONG_LEARNED, song)                   # Song of Healing learned (stub)
    fx.write(0x7EF456, cursed)                     # DekuVillageQuestFlags, !DekuVillage_Cursed = $20
    fx.write(0x7EF486, seen)                       # DreamMemoryFlags, !DreamMemory_AmbushSeen = $02
    fx.write(DEBUG_TRIGGER, 0)


class Act1SegmentETests(unittest.TestCase):
    _td: tempfile.TemporaryDirectory
    _lib: object
    _rom: bytes
    _labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-act1-segment-e-")
        cls._lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls._lib is not None
        cls._rom, cls._labels = _assemble_segment_e(Path(cls._td.name) / "segment_e")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _fx(self) -> TraceFixture:
        return TraceFixture(self._lib, self._rom, self._labels)

    def _trigger(self, fx: TraceFixture, x: int, y: int, xreg: int = 0x06) -> None:
        fx.write_w(0x22, x)   # LinkX (16-bit)
        fx.write_w(0x20, y)   # LinkY (16-bit)
        fx.call_jsl(self._labels["Test_TryAmbush"], x=xreg, db=0, m16=False, x16=False)

    # ---------------------------------------------------------------- 1. SRAM
    def test_01_sram_address_is_free_and_in_dream_block(self) -> None:
        sram = _read("Core/sram.asm")
        self.assertRegex(sram, r"DreamMemoryFlags\s*=\s*\$7EF486")
        for name, value in (("Done", 0x01), ("AmbushSeen", 0x02), ("AmbushActive", 0x04)):
            self.assertRegex(sram, rf"!DreamMemory_{name}\s*=\s*\${value:02X}\b")
        self.assertTrue(0x7EF43E <= 0x7EF486 < 0x7EF49F, "outside FreeBlock_Dreams")
        self.assertTrue(0x7EF000 <= 0x7EF486 <= 0x7EF4FF, "outside checksum page")

    def test_02_sram_address_unused_elsewhere(self) -> None:
        hits = []
        for path in ROOT.rglob("*.asm"):
            rel = path.relative_to(ROOT).as_posix()
            if rel.startswith(".claude") or rel == "Core/sram.asm":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r"\$(?:7EF|7E|7F)?F486\b", text, flags=re.IGNORECASE):
                hits.append(f"{rel}:{text.count(chr(10), 0, m.start()) + 1}")
        self.assertEqual(hits, [], f"$7EF486 reused outside Core/sram.asm: {hits}")

    # ------------------------------------------------------------ 2. Trigger
    def test_03_trigger_fires_inside_box_with_all_gates(self) -> None:
        fx = self._fx()
        try:
            _set_gates(fx)
            self._trigger(fx, 2752, 2712)
            self.assertEqual(fx.read(DEBUG_TRIGGER), 0x02)
        finally:
            fx.close()

    def test_04_trigger_box_edges(self) -> None:
        cases = {
            (2783, 2743): 2, (2752, 2743): 2, (2783, 2712): 2,   # inclusive max corner
            (2751, 2720): 0, (2784, 2720): 0,                    # X just outside
            (2760, 2711): 0, (2760, 2744): 0,                    # Y just outside
        }
        for (x, y), expect in cases.items():
            with self.subTest(x=x, y=y):
                fx = self._fx()
                try:
                    _set_gates(fx)
                    self._trigger(fx, x, y)
                    self.assertEqual(fx.read(DEBUG_TRIGGER), expect)
                finally:
                    fx.close()

    def test_05_trigger_gates_each_block_it(self) -> None:
        cases = {
            "other screen $2C": dict(screen=0x2C),
            "no ocarina (Flute 0)": dict(flute=0),
            "Song of Healing not learned": dict(song=0),
            "Tail Pond still cursed": dict(cursed=0x20),
            "ambush already seen once": dict(seen=0x02),
        }
        for label, gates in cases.items():
            with self.subTest(label):
                fx = self._fx()
                try:
                    _set_gates(fx, **gates)
                    self._trigger(fx, 2760, 2720)
                    self.assertEqual(fx.read(DEBUG_TRIGGER), 0x00)
                finally:
                    fx.close()

    def test_06_trigger_once_only_after_seen_bit_set(self) -> None:
        fx = self._fx()
        try:
            _set_gates(fx)
            self._trigger(fx, 2760, 2720)
            self.assertEqual(fx.read(DEBUG_TRIGGER), 0x02)
            # Spawn sets AmbushSeen (maple_event.asm consume block); a second
            # visit to the box must not re-arm the trigger.
            fx.write(0x7EF486, 0x02)
            fx.write(DEBUG_TRIGGER, 0)
            self._trigger(fx, 2760, 2720)
            self.assertEqual(fx.read(DEBUG_TRIGGER), 0x00)
        finally:
            fx.close()

    def test_07_trigger_preserves_x_register(self) -> None:
        fx = self._fx()
        try:
            _set_gates(fx)
            self._trigger(fx, 2760, 2720, xreg=0x5A)
            self.assertEqual(fx.cpu.x & 0xFF, 0x5A)
        finally:
            fx.close()

    # -------------------------------------------------------- 3. Dream 0 gate
    def _dream_gate(self, *, flute=1, pendants=0, seen=0x02, done=0, song=0):
        fx = self._fx()
        fx.write(0x7EF34C, flute)        # Flute
        fx.write(0x7EF374, pendants)     # Pendants
        fx.write(0x7EF486, seen | done)  # DreamMemoryFlags
        fx.write(SONG_LEARNED, song)     # Song of Time learned (stub)
        fx.call_jsl(self._labels["Maple_CanDreamMemory_Long"], x=0x07, y=0x09, db=0, m16=False, x16=False)
        return bool(fx.cpu.c), fx

    def test_08_dream0_eligible_when_all_conditions_hold(self) -> None:
        eligible, fx = self._dream_gate()
        try:
            self.assertTrue(eligible)
            self.assertEqual(fx.cpu.x & 0xFF, 0x07, "X not preserved")
            self.assertEqual(fx.cpu.y & 0xFF, 0x09, "Y not preserved")
        finally:
            fx.close()

    def test_09_dream0_blocked_by_each_condition(self) -> None:
        cases = {
            "no ocarina": dict(flute=0),
            "pendant owned (Pendant path instead)": dict(pendants=0x01),
            "ambush not seen yet": dict(seen=0x00),
            "Dream 0 already done (once only)": dict(done=0x01),
            "Song of Time already learned": dict(song=1),
        }
        for label, kwargs in cases.items():
            with self.subTest(label):
                eligible, fx = self._dream_gate(**kwargs)
                fx.close()
                self.assertFalse(eligible)

    # ---------------------------------------------- 4. Wiring and dreams 1-3
    def test_10_warp_tables_dream0_entry_and_dreams_1_to_3_unchanged(self) -> None:
        block = _extract_block(_read("Sprites/NPCs/maple.asm"), "Link_WarpToRoom:")

        def row(name: str) -> list[int]:
            m = re.search(rf"^\s*\.{name}\b[^\n]*\n\s*db\s+([^\n]+)", block, flags=re.MULTILINE)
            self.assertIsNotNone(m, name)
            body = m.group(1).split(";")[0]
            return [int(v.strip().lstrip("$"), 16) for v in body.split(",")]

        # Indexes 0..2 are the pre-existing Wisdom/Power/Courage landings.
        self.assertEqual(row("room")[:3], [0x51, 0x00, 0x31])
        self.assertEqual(row("x")[:3], [0x38, 0x48, 0x78])
        self.assertEqual(row("y")[:3], [0x70, 0x44, 0x70])
        self.assertEqual(row("layer")[:3], [0x00, 0x00, 0x00])
        # Index 3 is Dream 0: castle throne room $51.
        self.assertEqual(row("room")[3], 0x51)
        self.assertEqual(row("x")[3], 0x38)
        self.assertEqual(row("y")[3], 0x70)
        self.assertEqual(row("layer")[3], 0x00)

    def test_11_dream_return_bit_table_has_no_dream0_bit(self) -> None:
        src = _read("Sprites/NPCs/maple.asm")
        self.assertIn("db !Dream_Wisdom, !Dream_Power, !Dream_Courage, $00", src)
        self.assertIn("dw Dream_Memory", src)

    def test_12_wake_line_table_index3_is_memory_line(self) -> None:
        src = _read("Sprites/NPCs/maple.asm")
        self.assertRegex(src, r"\.lo[\s\S]*?!DreamMsg_MemoryWake&\$FF")
        self.assertRegex(src, r"\.hi[\s\S]*?!DreamMsg_MemoryWake>>8")


if __name__ == "__main__":
    unittest.main()
