"""Static regression checks for Tier 1+2 SPC700 ambient audio & engine patch."""

from __future__ import annotations

import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent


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
