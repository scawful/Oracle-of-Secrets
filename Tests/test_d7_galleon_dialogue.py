#!/usr/bin/env python3
"""Isolated asar/source test for the D7 ferryman foreshadow ($02F0) and its caller."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASAR = os.environ.get("ASAR_BIN") or shutil.which("asar")
CHARS = {**{chr(65 + i): i for i in range(26)}, **{chr(97 + i): 0x1A + i for i in range(26)},
         "?": 0x3F, ".": 0x41, " ": 0x59}
APPROVED = [b"That ship out there?", b"No ferry goes near it.", b"Soar aboard instead."]
HEADER = bytes([0x7A, 0x02, 0x6D, 0x01, 0x6B, 0x02])  # [S:02][P:01][W:02], must NOT lead the message


def encode(text: bytes) -> bytes:
    return bytes(CHARS[chr(c)] for c in text)


def assemble() -> tuple[bytes, int]:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp, "t.asm")
        src.write_text(
            "lorom\norg $318000\n"
            f'incsrc "{ROOT / "Core/d7_galleon_dialogue.asm"}"\n'
            "Probe: dw D7GalleonMsg_FerryRefuse_2F0\n"
        )
        out = Path(tmp, "t.sfc")
        out.write_bytes(b"\xFF" * 0x200000)
        r = subprocess.run([ASAR, "--no-title-check", str(src), str(out)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        data = out.read_bytes()
        probe = data[0x188000 + 0:]
        return data, 0x188000


@unittest.skipUnless(ASAR, "asar not found")
class FerryRefuseMessage(unittest.TestCase):
    def test_bytes_are_the_approved_words_with_lines_2_and_3(self):
        data, base = assemble()
        # The message ends with $7F and Probe (dw label) follows it; read the label from Probe.
        end = data.index(b"\x7F", data.index(encode(APPROVED[0]), base))
        label = int.from_bytes(data[end + 1:end + 3], "little")
        body = data[base + (label - 0x8000):end]
        want = encode(APPROVED[0]) + b"\x75" + encode(APPROVED[1]) + b"\x76" + encode(APPROVED[2])
        # Exactly the words: no [W:02] borderless-window header (the ferryman's other lines
        # use the default framed box) and no $74 ([1]), which redraws line 1.
        self.assertEqual(body, want)
        self.assertFalse(body.startswith(HEADER))
        self.assertNotIn(0x74, body, "$74 ([1]) redraws line 1")

    def test_install_targets_only_the_new_id(self):
        text = (ROOT / "Core/d7_galleon_dialogue.asm").read_text()
        self.assertIn("!D7Msg_FerryRefuse     = $02F0", text)
        self.assertNotIn("Intervention", text)
        self.assertEqual(len(re.findall(r"STA\.w \$71C[02]\+", text)), 2)


class FerrymanSource(unittest.TestCase):
    def test_flag_is_set_only_after_the_box_opened(self):
        text = (ROOT / "Sprites/NPCs/ferryman.asm").read_text()
        i = text.index("PHY", text.index("one-shot foreshadow"))
        block = text[i:text.index("\n.no_galleon_tip\n", i)]
        self.assertLess(block.index("JSL $05E1A7"), block.index("D7GalleonFlags : ORA"))
        self.assertIn("BCC .no_galleon_tip", block)
        self.assertLess(block.index("PHY"), block.index("LDY.b"))
        self.assertLess(block.index("JSL $05E1A7"), block.index("PLY"))
        self.assertIn("$02F0", text)

    def test_kydrog_stagger_is_plain_and_resets(self):
        text = (ROOT / "Sprites/Bosses/kydrog_boss.asm").read_text()
        i = text.index("KydrogBoss_FaroreInterventionLong:")
        body = text[i:text.index("KydrogBoss_DeathSpiritLong:", i)]
        for banned in ("CsDir_", "Sparkle", "05E219", "SprFlash, X : STA", "emerald"):
            self.assertNotIn(banned, body.replace("; Plain", ""))
        for needed in ("SprTimerD, X : BNE .wait_timer", "%SetHarmless(0)", "STZ.w SprMiscD, X",
                       "LDA.b #$01 : STA.w SprAction, X"):
            self.assertIn(needed, body)

    def test_no_stale_ids_in_callers(self):
        for rel in ("Sprites/Bosses/dark_link.asm", "Sprites/NPCs/ferryman.asm", "Sprites/Bosses/kydrog_boss.asm"):
            t = (ROOT / rel).read_text()
            self.assertNotRegex(t, r"ShowUnconditionalMessage\(\$2C8\)")
            self.assertNotIn("!Kydrog_InterventionMsg", t)
        # $2EF (Dark Link handoff) is a reserved placeholder awaiting scawful; no caller yet.
        self.assertNotIn("ShowUnconditionalMessage($2EF)", (ROOT / "Sprites/Bosses/dark_link.asm").read_text())

    def test_install_runs_after_the_overflow_install(self):
        text = (ROOT / "Core/minish_tutorials.asm").read_text()
        self.assertLess(text.index("JSL MessageOverflow_InstallPointers"),
                        text.index("JSL D7Galleon_InstallMessagePointers"))
        self.assertIn('incsrc "Core/d7_galleon_dialogue.asm"', (ROOT / "Sprites/all_sprites.asm").read_text())


if __name__ == "__main__":
    unittest.main()
