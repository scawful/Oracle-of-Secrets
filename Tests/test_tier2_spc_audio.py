"""Static regression checks for Tier 1+2 SPC700 ambient audio & engine patch."""

from __future__ import annotations

import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent

_TRANSFER_RE = re.compile(r"\bJSL(?:\.l)?\s+\$00891D\b", re.IGNORECASE)
_REARM_RE = re.compile(r"\bJSL(?:\.l)?\s+ApuRearmLoader_Long\b")
_ROUTINE_RE = re.compile(r"^[A-Za-z_]\w*:")
_EXEMPT_MARK = "apu-rearm: exempt"


def unguarded_apu_transfers(text: str) -> list[int]:
    """Line numbers of warm LoadSongBank calls (JSL $00891D) without a re-arm.

    Each JSL $00891D must have a JSL ApuRearmLoader_Long after the previous
    transfer (or the start of its routine). A single $FF on $2140 is ignored
    when the SPC's last command is already $FF, and LoadSongBank then spins at
    $008891 forever. A line carrying "apu-rearm: exempt" is skipped.
    """
    unguarded: list[int] = []
    rearmed = False
    for number, raw in enumerate(text.splitlines(), start=1):
        code = raw.split(";", 1)[0]
        if _ROUTINE_RE.match(code):
            rearmed = False
        if _REARM_RE.search(code):
            rearmed = True
        if _TRANSFER_RE.search(code):
            if not rearmed and _EXEMPT_MARK not in raw:
                unguarded.append(number)
            rearmed = False
    return unguarded


class TestApuLoaderRearm(unittest.TestCase):
    def test_bare_transfer_is_reported(self) -> None:
        # The pre-fix LoadOverworldSongsExpanded shape: first transfer bare,
        # second transfer guarded.
        failing = (
            "LoadOverworldSongsExpanded:\n"
            "  LDA.b #OWSongChain>>16\n"
            "  JSL $00891D\n"
            "  JSL ApuRearmLoader_Long\n"
            "  LDA.b #OWExtSongChain>>16\n"
            "  JSL $00891D\n"
        )
        self.assertEqual(unguarded_apu_transfers(failing), [3])
        # One re-arm does not cover two transfers.
        twice = "Loader:\n  JSL ApuRearmLoader_Long\n  JSL $00891D\n  JSL $00891D\n"
        self.assertEqual(unguarded_apu_transfers(twice), [4])
        # A re-arm in a previous routine does not carry into the next one.
        carried = "A:\n  JSL ApuRearmLoader_Long\n  RTL\nB:\n  JSL $00891D\n"
        self.assertEqual(unguarded_apu_transfers(carried), [5])
        # A commented-out re-arm does not count.
        commented = "A:\n  ; JSL ApuRearmLoader_Long\n  JSL $00891D\n"
        self.assertEqual(unguarded_apu_transfers(commented), [3])

    def test_guarded_and_exempt_transfers_pass(self) -> None:
        control = (
            "LoadUnderworldSongsExpanded:\n"
            "  JSL ApuRearmLoader_Long\n"
            "  LDA.b #$1B8000>>16\n"
            "  JSL $00891D ; vanilla UW chain\n"
            "  JSL ApuRearmLoader_Long\n"
            "  LDA.b #UWExtSongChain>>16\n"
            "  JSL $00891D\n"
            "Cold:\n"
            "  JSL $00891D ; apu-rearm: exempt (cold boot)\n"
        )
        self.assertEqual(unguarded_apu_transfers(control), [])

    def test_every_music_transfer_is_rearmed(self) -> None:
        transfers = 0
        exempt = []
        for path in sorted((REPO_ROOT / "Music").rglob("*.asm")):
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(REPO_ROOT)
            self.assertEqual(unguarded_apu_transfers(text), [], f"{rel}: JSL $00891D without JSL ApuRearmLoader_Long")
            for line in text.splitlines():
                if _TRANSFER_RE.search(line.split(";", 1)[0]):
                    transfers += 1
                    if _EXEMPT_MARK in line:
                        exempt.append(str(rel))
        # Cold intro, OW x2, UW x2, Tier 2 patch.
        self.assertGreaterEqual(transfers, 6)
        # Only the cold-boot IPL transfer may skip the re-arm.
        self.assertEqual(exempt, ["Music/song_banks.asm"])

    def test_rearm_routine_presents_zero_then_ff_and_waits_for_bbaa(self) -> None:
        banks = (REPO_ROOT / "Music" / "song_banks.asm").read_text(encoding="utf-8")
        start = banks.index("ApuRearmLoader_Long:")
        body = banks[start : banks.index("\n}", start)]
        order = [
            "PHP",
            "SEP #$20",
            "REP #$10",
            ".restart",
            "LDA.b #$00 : STA.l $002140",
            ".hold_zero",
            "LDA.b #$FF : STA.l $002140",
            "LDA.l $002140 : CMP.b #$AA",
            "LDA.l $002141 : CMP.b #$BB",
            "BRA .restart",
            "PLP",
            "RTL",
        ]
        positions = [body.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        # Both expanded loaders (2 each) and the credits entry use the shared routine.
        self.assertEqual(banks.count("JSL ApuRearmLoader_Long"), 5)
        spc = (REPO_ROOT / "Music" / "spc_tier2_patch.asm").read_text(encoding="utf-8")
        self.assertIn("JSL ApuRearmLoader_Long", spc)


def credits_entry_guard_errors(banks: str) -> list[str]:
    """Problems with the Module19_02 credits-entry re-arm patch at $02A03D.

    Vanilla writes one $FF to $2140 there (LDA.b #$FF : STA.w $2140) and calls
    LoadCreditsSongs ($008931), which falls into $00891D. That bare write hangs at
    $008891 when the SPC's last command is already $FF (Astra review, QUEUE 516).
    """
    errors = []
    org = re.search(r"^org \$02A03D\b(.*?)^assert pc\(\) == \$02A042", banks, re.M | re.S)
    if not org:
        return ["no org $02A03D ... assert pc() == $02A042 block"]
    body = "\n".join(line.split(";", 1)[0].strip() for line in org.group(1).splitlines())
    body = "\n".join(line for line in body.splitlines() if line)
    if body != "JSL ApuRearmLoader_Long\nNOP":
        errors.append(f"credits entry body is {body!r}, want JSL ApuRearmLoader_Long + NOP")
    for guard in ("read4($02A03D) == $408DFFA9", "read4($02A042) == $00893122"):
        if guard not in banks:
            errors.append(f"missing vanilla-bytes assert {guard}")
    return errors


def compiled_credits_entry_errors(rom: bytes, rearm_addr: int) -> list[str]:
    """Check PC $1203D ($02A03D) in a built cart: JSL rearm, NOP, JSL $008931."""
    want = bytes([0x22, rearm_addr & 0xFF, (rearm_addr >> 8) & 0xFF, rearm_addr >> 16, 0xEA])
    got = rom[0x1203D:0x12042]
    errors = []
    if got != want:
        errors.append(f"$02A03D bytes {got.hex()} != {want.hex()}")
    if rom[0x12042:0x12046] != bytes.fromhex("22318900"):
        errors.append(f"$02A042 bytes {rom[0x12042:0x12046].hex()} != JSL $008931")
    return errors


class TestCreditsEntryRearm(unittest.TestCase):
    VANILLA_BYTES = bytes.fromhex("a9ff8d402122318900")  # LDA #$FF : STA $2140 : JSL $008931

    def test_source_patch_shape(self) -> None:
        banks = (REPO_ROOT / "Music" / "song_banks.asm").read_text(encoding="utf-8")
        self.assertEqual(credits_entry_guard_errors(banks), [])

    def test_source_checker_rejects_bare_or_altered_patch(self) -> None:
        self.assertTrue(credits_entry_guard_errors("org $02A03D\n  LDA.b #$FF : STA.w $2140\nassert pc() == $02A042\n"))
        self.assertTrue(credits_entry_guard_errors("; nothing here\n"))
        good = (
            "assert read4($02A03D) == $408DFFA9 && read1($02A041) == $21\n"
            "assert read4($02A042) == $00893122\n"
            "org $02A03D\n  JSL ApuRearmLoader_Long ; x\n  NOP\nassert pc() == $02A042\n"
        )
        self.assertEqual(credits_entry_guard_errors(good), [])

    def test_compiled_checker_example_and_control(self) -> None:
        rom = bytearray(0x13000)
        rom[0x1203D:0x12046] = self.VANILLA_BYTES  # pre-fix cart (e.g. integrated 91c67bba)
        self.assertTrue(compiled_credits_entry_errors(bytes(rom), 0x6C8C55))
        rom[0x1203D:0x12046] = bytes.fromhex("22558c6cea22318900")
        self.assertEqual(compiled_credits_entry_errors(bytes(rom), 0x6C8C55), [])

    def test_compiled_cart_if_selected(self) -> None:
        import os
        rom_path = os.environ.get("OOS_TEST_ROM")
        sym_path = os.environ.get("OOS_TEST_SYM")
        if not rom_path or not sym_path:
            self.skipTest("set OOS_TEST_ROM and OOS_TEST_SYM to check a built cart")
        sym = Path(sym_path).read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (?:Oracle_)?ApuRearmLoader_Long$", sym, re.M)
        self.assertIsNotNone(m, "ApuRearmLoader_Long not in symbols")
        addr = int(m.group(1), 16) << 16 | int(m.group(2), 16)
        self.assertEqual(compiled_credits_entry_errors(Path(rom_path).read_bytes(), addr), [])


class TestTier2SpcAudio(unittest.TestCase):
    def test_spc_tier2_patch_hooks_and_blocks(self) -> None:
        src = (REPO_ROOT / "Music" / "spc_tier2_patch.asm").read_text(encoding="utf-8")
        # Must assert original Block 0 bytes before patching
        self.assertIn("assert read1($19FE41) == $68 && read1($19FE42) == $F0", src)
        self.assertIn("assert read1($1A81DF) == $F5 && read2($1A81E0) == $118D", src)
        self.assertIn("assert read1($1A8661) == $60 && read2($1A8662) == $1ACD", src)
        self.assertIn("assert read1($1A89CA) == $3F && read2($1A89CB) == $12C3", src)
        self.assertIn("assert read1($1A897E) == $3F && read2($1A897F) == $0C66", src)
        self.assertIn("assert read1($1A8A1B) == $3F && read2($1A8A1C) == $09F7", src)
        self.assertIn("assert read1($1A8B18) == $CD && read1($1A8B19) == $00", src)
        self.assertIn("assert read1($1A86F1) == $C5 && read2($1A86F2) == $03CF", src)
        # Must patch all Block 0 hooks cleanly
        self.assertIn("org $19FE41\n  db $5F : dw Tier3_SongCommandExt", src)
        self.assertIn("org $1A81E0\n  dw Tier3_EchoFilterPresets", src)
        self.assertIn("org $1A8661\n  db $5F : dw Tier2_AllocUpperVoice", src)
        self.assertIn("org $1A89CA\n  db $3F : dw Tier2_SfxEchoGuard", src)
        self.assertIn("org $1A897E\n  db $3F : dw Tier2_ResumeCleanup", src)
        self.assertIn("org $1A8A1B\n  db $3F : dw Tier3_WriteSfx1Vol", src)
        self.assertIn("org $1A8B18\n  db $5F : dw Tier2_ChangeSfxInstrument", src)
        # F5: the 1-voice InitSFX1 path must release SFX2/SFX3 from Voice 7
        self.assertIn("org $1A86F1\n  db $3F : dw Tier2_Sfx1ClaimV7", src)
        claim = src.split("Tier2_Sfx1ClaimV7:", 1)[1].split("ret", 1)[0]
        for line in ("mov.w $03CF, A", "tclr.w $03CB, A", "tclr.w $03CD, A"):
            self.assertIn(line, claim)
        # Must upload into verified free ARAM regions and terminate cleanly
        self.assertIn("dw Tier2SpcCodeEnd-Tier2SpcCodeStart, $040F", src)
        self.assertIn("dw Tier2SfxInstEnd-Tier2SfxInstStart, $3EE1", src)
        self.assertIn("dw Tier2BgmInstEnd-Tier2BgmInstStart, $3DAE", src)
        self.assertIn("dw $0000, $0800", src)
        # Must guard Bank $6C boundary before Weather_UpdateBiomeAmbiance_Long ($6C8700)
        self.assertIn("assert pc() <= $6C8700", src)
        # Must restore arch 65816 and base off
        self.assertIn("arch spc700", src)
        self.assertIn("base off", src)
        self.assertIn("arch 65816", src)

    def test_cold_boot_uploader_invokes_tier2_patch(self) -> None:
        banks = (REPO_ROOT / "Music" / "song_banks.asm").read_text(encoding="utf-8")
        self.assertIn("JSL LoadTier2SpcPatch_Long", banks)
        all_music = (REPO_ROOT / "Music" / "all_music.asm").read_text(encoding="utf-8")
        self.assertIn('incsrc "Music/spc_tier2_patch.asm"', all_music)
        self.assertIn('incsrc "Music/ambient_sfx1.asm"', all_music)

    def test_ambient_sfx1_uses_tier2_instruments_and_preserves_ocarina(self) -> None:
        amb = (REPO_ROOT / "Music" / "ambient_sfx1.asm").read_text(encoding="utf-8")
        # Uses Tier 2 noise/echo SFX instruments $19, $1A, $1D, $1E, $1F
        for inst in ("$19", "$1A", "$1D", "$1E", "$1F"):
            self.assertIn(f"db $E0, {inst}", amb, f"Expected Tier 2 SFX inst {inst}")
        # Never touches Ocarina SFX1.$19 ($1A8BA0/$1A8BC8) or SFX1.$1B ($1A8BA4/$1A8BCA)
        for forbidden in ("$1A8BA0", "$1A8BA4", "$1A8BC8", "$1A8BCA"):
            self.assertNotIn(f"org {forbidden}", amb)
        # All 5 ambient loops are 1-voice (SFX1_Accomp = $00)
        for acc in ("$1A8BC9", "$1A8BCB", "$1A8BCC", "$1A8BCD", "$1A8BCE"):
            self.assertRegex(amb, rf"org {re.escape(acc)}\s*:\s*db \$00")

    def test_dungeon_drips_wired_in_underworld_weather(self) -> None:
        wd = (REPO_ROOT / "Overworld" / "weather_dynamic.asm").read_text(encoding="utf-8")
        ws = (REPO_ROOT / "Overworld" / "weather_system.asm").read_text(encoding="utf-8")
        self.assertIn("Weather_UnderworldAmbientSFX_Long:", wd)
        self.assertIn("JSL Weather_UnderworldAmbientSFX_Long", ws)
        self.assertIn("LDA.b #$1E : STA.l $7E012D", wd)
        # FloorIndicator banner must not kill active Dungeon Drips ($1E)
        self.assertIn("LDA.l $7E0131 : CMP.b #$1E : BEQ .keep_drips", ws)

    def test_boss_music_and_zora_reverb_assignments(self) -> None:
        dark_link = (REPO_ROOT / "Sprites" / "Bosses" / "dark_link.asm").read_text(encoding="utf-8")
        twinrova = (REPO_ROOT / "Sprites" / "Bosses" / "twinrova.asm").read_text(encoding="utf-8")
        ganondorf = (REPO_ROOT / "Sprites" / "Bosses" / "ganondorf.asm").read_text(encoding="utf-8")
        kydreeok = (REPO_ROOT / "Sprites" / "Bosses" / "kydreeok.asm").read_text(encoding="utf-8")
        manhandla = (REPO_ROOT / "Sprites" / "Bosses" / "manhandla_grotto.asm").read_text(encoding="utf-8")
        zora = (REPO_ROOT / "Masks" / "zora_mask.asm").read_text(encoding="utf-8")
        spc = (REPO_ROOT / "Music" / "spc_tier2_patch.asm").read_text(encoding="utf-8")
        self.assertRegex(dark_link, r"LDA\.b #\$07\s*:\s*STA(?:\.w)? \$012C")
        self.assertRegex(twinrova, r"LDA\.b #\$07\s*:\s*STA(?:\.w)? \$012C")
        self.assertIn("LDA.b #$0C : BRA .play_song", ganondorf)
        self.assertIn("LDA.b #$08 : STA.w $012C", ganondorf)
        self.assertIn("LDA #$08 : STA $012C", kydreeok)
        self.assertIn("LDA.b #$09 : STA.w $012C", manhandla)
        self.assertIn("JSL Tier3_SyncZoraDiveReverb_Long", zora)
        self.assertIn("LDA.b #$F9 : STA.l $7E012C", spc)
        self.assertIn("LDA.b #$F6 : STA.l $7E012C", spc)

    def test_oracle_classic_songs_and_ow_extension_chain(self) -> None:
        banks = (REPO_ROOT / "Music" / "song_banks.asm").read_text(encoding="utf-8")
        all_music = (REPO_ROOT / "Music" / "all_music.asm").read_text(encoding="utf-8")
        spc = (REPO_ROOT / "Music" / "spc_tier2_patch.asm").read_text(encoding="utf-8")
        self.assertIn("JML LoadOverworldSongsExpanded", banks)
        self.assertIn("OWExtSongChain:", all_music)
        self.assertIn('incsrc "Music/tarm_ruins.asm"', all_music)
        self.assertIn('incsrc "Music/lynna_village.asm"', all_music)
        self.assertIn('incsrc "Music/mermaids_cave.asm"', spc)
        self.assertIn('incsrc "Music/subrosia.asm"', spc)
        self.assertIn("dw owextmain_aram(TarmRuins)", all_music)
        self.assertIn("dw owextaux_aram(LynnaVillage)", all_music)
        self.assertIn("dw uwperm_aram(SubrosiaTheme)", all_music)
        self.assertIn("dw uwperm_aram(MermaidsCave)", all_music)
        gsm = (REPO_ROOT / "Overworld" / "great_sea_music.asm").read_text(encoding="utf-8")
        mc = (REPO_ROOT / "Overworld" / "mermaids_cave_music.asm").read_text(encoding="utf-8")
        for sym in ("!TarmRuinsSongId", "!VillageSongId", "!SubrosiaSongId"):
            self.assertIn(sym, gsm)
        self.assertIn("!MermaidsCaveSongId", mc)
        # Tarm, Village, DW cave, underwater and Jabu remaps all check the loaded bank ($0136)
        self.assertGreaterEqual(gsm.count("$0136"), 3)
        self.assertGreaterEqual(mc.count("$0136"), 2)

    def test_mermaids_cave_underwater_and_jabu_not_d4(self) -> None:
        all_music = (REPO_ROOT / "Music" / "all_music.asm").read_text(encoding="utf-8")
        gsm = (REPO_ROOT / "Overworld" / "great_sea_music.asm").read_text(encoding="utf-8")
        mc = (REPO_ROOT / "Overworld" / "mermaids_cave_music.asm").read_text(encoding="utf-8")
        tail = (REPO_ROOT / "Overworld" / "special_overworld_quality.asm").read_text(encoding="utf-8")
        ow = (REPO_ROOT / "Overworld" / "overworld.asm").read_text(encoding="utf-8")
        # OW $15 points at the permanent-ARAM Mermaid's Cave shared with UW $06.
        self.assertIn("org $20B02C : assert pc() == owrom($1A9EF9+$28)", all_music)
        self.assertEqual(all_music.count("dw uwperm_aram(MermaidsCave)"), 2)
        # D4 Zora Temple ($040C == $16) no longer remaps to Mermaid's Cave (scawful 2026-12-08).
        self.assertNotIn("zora_dungeon", gsm)
        self.assertNotIn("$040C", gsm + mc)
        # Underwater Abyss slot $0E -> OW $15; Jabu $F2 in Jabu rooms -> bank-matched id.
        self.assertIn("JML UnderwaterMusic_Remap", gsm)
        self.assertIn("!UnderwaterSongAlias  = $0E", mc)
        self.assertIn("!MermaidsCaveOWSongId = $15", mc)
        self.assertIn("JSL JabuWater_IsJabuRoom", mc)
        self.assertIn("JSL UnderwaterMusic_ApplyCacheSlot", tail)
        # Bank $34 slice: included before Overworld_Bank34CodeEnd's Wayward assert.
        self.assertLess(ow.index('incsrc "Overworld/mermaids_cave_music.asm"'), ow.index("Overworld_Bank34CodeEnd:"))


if __name__ == "__main__":
    unittest.main()
