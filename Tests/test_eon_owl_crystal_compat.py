"""Source contract for the Kaepora Gaebora church-crypt ($0E) Soaring gate.

Executes the area $0E branch of Sprite_EonOwl_Long in Sprites/NPCs/eon_owl.asm
on an 8-bit model of the instructions it uses. Per scawful's 2026-11-28 ruling
(decisions.org:2292-2300, landed in a0e246038), the old six-essence crystal
gate ($7EF37A) was removed: Kaepora teaches the Song of Soaring once Link owns
the Ocarina (Flute != 0), regardless of Crystals, and despawns once
EonOwl_KaeporaTalked ($7EF3A7 bit 2) is set or Ocarina_SongLearned_Long reports
Song 3 (Soaring) is already learned. No build, no emulator.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
EON_OWL = ROOT / "Sprites" / "NPCs" / "eon_owl.asm"
SRAM = ROOT / "Core" / "sram.asm"
AREA = 0x8A
FLUTE = 0x7EF34C
CRYSTALS = 0x7EF37A
EON_OWL_FLAGS = 0x7EF3A7
SONG_BITS = 0x7EF3B1
KAEPORA_TALKED = 0x04
SONG_BIT_SOARING = 0x04
SONG_BIT_ACTIVE = 0x80
FLAG_Z, FLAG_C = 0x02, 0x01

ADDR_SYMBOLS = {
    "Flute": FLUTE,
    "Crystals": CRYSTALS,
    "EonOwlFlags": EON_OWL_FLAGS,
    "SongBits": SONG_BITS,
}

CONST_SYMBOLS = {
    "!EonOwl_KaeporaTalked": KAEPORA_TALKED,
    "!SongBit_Soaring": SONG_BIT_SOARING,
    "!SongBit_Active": SONG_BIT_ACTIVE,
}


def gaebora_branch(text):
    match = re.search(r"^Sprite_EonOwl_Long:\s*\n\{\n(.*?)^\}", text, re.M | re.S)
    if not match:
        raise AssertionError("Sprite_EonOwl_Long not found")
    instructions = []
    for raw in match.group(1).splitlines():
        code = raw.split(";", 1)[0].strip()
        instructions.extend(part.strip() for part in code.split(" : ") if part.strip())
    start = instructions.index("LDA.b $8A")
    end = instructions.index(".NotGaebora")
    return instructions[start:end]


def sram_define(text, pattern):
    match = re.search(pattern, text, re.M)
    if not match:
        raise AssertionError(f"{pattern} not found in sram.asm")
    return int(match.group(1), 16)


def parse_immediate(arg):
    if arg.startswith("#$"):
        match = re.fullmatch(r"#\$([0-9A-Fa-f]{2})", arg)
        if not match:
            raise AssertionError(f"invalid immediate {arg}")
        return int(match.group(1), 16)
    if arg.startswith("#") and arg[1:] in CONST_SYMBOLS:
        return CONST_SYMBOLS[arg[1:]]
    raise AssertionError(f"unmodeled immediate {arg}")


def parse_address(arg):
    if arg.startswith("$"):
        return int(arg[1:], 16)
    if arg in ADDR_SYMBOLS:
        return ADDR_SYMBOLS[arg]
    raise AssertionError(f"unmodeled address {arg}")


def set_z(p, value):
    return (p & ~FLAG_Z) | (FLAG_Z if (value & 0xFF) == 0 else 0)


def song_learned(song, flute, song_bits):
    """Model Ocarina_SongLearned_Bank6A for songs 1..5 (Soaring is song 3)."""
    if song < 1 or song >= 6:
        raise AssertionError(f"song {song} outside modeled 1..5 range")
    if song_bits & SONG_BIT_ACTIVE:
        return bool(song_bits & (1 << (song - 1)))
    return song < flute


def run_branch(lines, area, flute, eon_owl_flags=0, song_bits=0, crystals=0):
    memory = {
        AREA: area,
        FLUTE: flute,
        CRYSTALS: crystals,
        EON_OWL_FLAGS: eon_owl_flags,
        SONG_BITS: song_bits,
    }
    a, p, pc = 0, 0, 0
    while pc < len(lines):
        op, arg = lines[pc].split(None, 1)
        pc += 1
        if op == "BNE":
            if not (p & FLAG_Z):
                return arg
        elif op == "BEQ":
            if p & FLAG_Z:
                return arg
        elif op == "BCS":
            if p & FLAG_C:
                return arg
        elif op == "BCC":
            if not (p & FLAG_C):
                return arg
        elif op == "JMP":
            return arg
        elif op in ("LDA.b", "LDA.l") and arg.startswith("#"):
            a = parse_immediate(arg)
            p = set_z(p, a)
        elif op in ("LDA.b", "LDA.l"):
            a = memory[parse_address(arg)]
            p = set_z(p, a)
        elif op == "AND.b":
            a &= parse_immediate(arg)
            p = set_z(p, a)
        elif op == "CMP.b":
            operand = parse_immediate(arg)
            p = (FLAG_C if a >= operand else 0) | (FLAG_Z if a == operand else 0)
        elif op == "JSL" and arg == "Ocarina_SongLearned_Long":
            learned = song_learned(a, memory[FLUTE], memory[SONG_BITS])
            p = (p & ~FLAG_C) | (FLAG_C if learned else 0)
        elif op in ("STA.w", "JSR"):
            continue
        else:
            raise AssertionError(f"opcode {op} {arg} not modeled")
    raise AssertionError("branch fell through without an outcome")


def kaepora_retains(flute, eon_owl_flags, song_bits):
    if flute == 0:
        return False
    if eon_owl_flags & KAEPORA_TALKED:
        return False
    return not song_learned(3, flute, song_bits)


class EonOwlCrystalCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owl_src = EON_OWL.read_text(encoding="utf-8")
        cls.lines = gaebora_branch(cls.owl_src)
        cls.sram = SRAM.read_text(encoding="utf-8")

    def test_source_flow_and_no_crystal_gate(self):
        crystals = sram_define(self.sram, r"^Crystals\s*=\s*\$([0-9A-F]{6})")
        flute = sram_define(self.sram, r"^Flute\s*=\s*\$([0-9A-F]{6})")
        owl_flags = sram_define(self.sram, r"^EonOwlFlags\s*=\s*\$([0-9A-F]{6})")
        talked = sram_define(self.sram, r"^!EonOwl_KaeporaTalked\s*=\s*\$([0-9A-F]{2})")
        song_bits = sram_define(self.sram, r"^SongBits\s*=\s*\$([0-9A-F]{6})")
        soaring = sram_define(self.sram, r"^!SongBit_Soaring\s*=\s*\$([0-9A-F]{2})")
        active = sram_define(self.sram, r"^!SongBit_Active\s*=\s*\$([0-9A-F]{2})")
        self.assertEqual(
            (crystals, flute, owl_flags, talked, song_bits, soaring, active),
            (CRYSTALS, FLUTE, EON_OWL_FLAGS, KAEPORA_TALKED, SONG_BITS, SONG_BIT_SOARING, SONG_BIT_ACTIVE),
        )
        self.assertEqual(self.lines, [
            "LDA.b $8A", "CMP.b #$0E", "BNE .NotGaebora",
            "LDA.l Flute", "BEQ .Despawn",
            "LDA.l EonOwlFlags", "AND.b #!EonOwl_KaeporaTalked", "BNE .Despawn",
            "LDA.b #$03", "JSL Ocarina_SongLearned_Long", "BCS .Despawn",
            "LDA.b #$01", "STA.w SprSubtype, X",
            "JSR Sprite_KaeporaGaebora_Draw",
            "JMP .HandleSprite",
        ])
        for line in self.lines:
            self.assertNotIn("7EF37A", line.upper())
            self.assertNotIn("Crystals", line)
        for area in range(256):
            if area != 0x0E:
                self.assertEqual(run_branch(self.lines, area, flute=1), ".NotGaebora")

    def test_crystals_do_not_gate_church_crypt_kaepora(self):
        for crystals in range(256):
            # Without Ocarina, Kaepora despawns regardless of crystals.
            self.assertEqual(
                run_branch(self.lines, 0x0E, flute=0, crystals=crystals),
                ".Despawn",
                f"crystals=${crystals:02X} flute=0",
            )
            # With Ocarina and before Soaring/talk, Kaepora stays for every crystal mask
            # (0 crystals, post-D2, 6 essences $77, D7 $7F, D8 $F7, all 8 $FF).
            for flute in (1, 2, 3):
                self.assertEqual(
                    run_branch(self.lines, 0x0E, flute=flute, crystals=crystals),
                    ".HandleSprite",
                    f"crystals=${crystals:02X} flute=${flute:02X}",
                )

    def test_talk_flag_and_other_eon_owl_bits(self):
        for flags in range(256):
            expected = ".Despawn" if (flags & KAEPORA_TALKED) else ".HandleSprite"
            self.assertEqual(
                run_branch(self.lines, 0x0E, flute=1, eon_owl_flags=flags),
                expected,
                f"flags=${flags:02X}",
            )
            # Missing Ocarina still despawns even when EonOwl_KaeporaTalked is clear.
            self.assertEqual(
                run_branch(self.lines, 0x0E, flute=0, eon_owl_flags=flags),
                ".Despawn",
                f"flags=${flags:02X} flute=0",
            )

    def test_all_flute_and_song_bits_match_soaring_gate(self):
        cases = 0
        for flute in range(256):
            for song_bits in range(256):
                outcome = run_branch(self.lines, 0x0E, flute=flute, eon_owl_flags=0, song_bits=song_bits)
                expected = ".HandleSprite" if kaepora_retains(flute, 0, song_bits) else ".Despawn"
                self.assertEqual(outcome, expected, f"flute=${flute:02X} song_bits=${song_bits:02X}")
                cases += 1
        self.assertEqual(cases, 65536)
        # Authoritative SongBits with non-Soaring songs (e.g. Time+Secrets) keeps Kaepora
        # even if Flute >= 4, while SongBit_Soaring despawns even at Flute == 1.
        self.assertEqual(
            run_branch(self.lines, 0x0E, flute=4, song_bits=SONG_BIT_ACTIVE | 0x18),
            ".HandleSprite",
        )
        self.assertEqual(
            run_branch(self.lines, 0x0E, flute=1, song_bits=SONG_BIT_ACTIVE | SONG_BIT_SOARING),
            ".Despawn",
        )
        # Pre-flag legacy saves (SongBits bit 7 clear): Flute >= 4 skips Kaepora.
        self.assertEqual(run_branch(self.lines, 0x0E, flute=3, song_bits=0x00), ".HandleSprite")
        self.assertEqual(run_branch(self.lines, 0x0E, flute=4, song_bits=0x00), ".Despawn")

    def test_kaepora_respond_sets_talked_flag_and_grants_soaring(self):
        match = re.search(
            r"^\s*KaeporaGaebora_Respond:\s*\n\s*\{\n(.*?)^\s*\}",
            self.owl_src,
            re.M | re.S,
        )
        self.assertIsNotNone(match, "KaeporaGaebora_Respond not found")
        body = match.group(1)
        self.assertIn("LDA.l EonOwlFlags : ORA.b #!EonOwl_KaeporaTalked : STA.l EonOwlFlags", body)
        self.assertIn("LDA.b #$03 : JSL Ocarina_GrantSong_Long", body)
        self.assertIn("LDA.b #$04 : STA.l $7EF34C", body)


if __name__ == "__main__":
    unittest.main()
