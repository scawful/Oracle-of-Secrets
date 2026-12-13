"""Offline tests for Scripts/QA/scene_check.py.

Synthetic frames exercise each check against a tiny fake sheet index. One real
LakeSnes capture (Biggoron on $B2, integration Run d2647119, controller only
from a fixture save) is the known-good frame; copies of it with one fault
injected are the known-bad frames. No emulator, no ROM.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import scene_check as sc  # noqa: E402

REAL = ROOT / "Tests" / "fixtures" / "scene_check" / "b2_biggoron_d2647119.scene.gz"


def encode_tile(px: list[int]) -> bytes:
    """64 colour indexes -> 32-byte SNES 4bpp tile."""
    out = bytearray(32)
    for y in range(8):
        for x in range(8):
            v, bit = px[y * 8 + x], 7 - x
            out[2 * y] |= (v & 1) << bit
            out[2 * y + 1] |= ((v >> 1) & 1) << bit
            out[16 + 2 * y] |= ((v >> 2) & 1) << bit
            out[17 + 2 * y] |= ((v >> 3) & 1) << bit
    return bytes(out)


def art(seed: int) -> tuple[int, ...]:
    return tuple(((x * 3 + y * 5 + seed) % 7) + 1 if (x + y + seed) % 3 else 0 for y in range(8) for x in range(8))


class FakeIndex:
    """Two 64-char sheets: $90 (art 1..64) and $91 (art 101..164); spriteset 0 loads $90 in every slot."""

    def __init__(self):
        self.sheets = {0x90: [art(i) for i in range(1, 65)], 0x91: [art(i) for i in range(101, 165)]}
        self.by_char = {}
        for sid, chars in self.sheets.items():
            for i, c in enumerate(chars):
                self.by_char.setdefault(c, set()).add((sid, i))

    def blockset(self, _spriteset):
        return [0x90, 0x90, 0x90, 0x90]

    slot_holds = sc.SheetIndex.slot_holds


class Frame:
    """Builder for a synthetic dump: OBJ page 1 at word $5000, camera (0,0), overworld area $40."""

    def __init__(self, sheet=0x90):
        self.vram = bytearray(0x10000)
        self.cgram = bytearray(512)
        self.oam = bytearray(544)
        self.wram = bytearray(0x2000)
        for i in range(128):
            self.oam[i * 4 + 1] = 0xF0                      # all entries parked off screen
        for i in range(8, 16):                              # OBJ palettes 0..7 loaded (non-black)
            for c in range(1, 16):
                w = 0x1000 + i * 37 + c * 3
                self.cgram[(i * 16 + c) * 2] = w & 0xFF
                self.cgram[(i * 16 + c) * 2 + 1] = w >> 8
        self.load_slot(0, sheet)
        self.wram[sc.MODULE] = 9
        self.wram[sc.AREA] = 0x40
        self.set16(sc.LINK_X, 120)
        self.set16(sc.LINK_Y, 100)
        self.oam_n = 0

    def set16(self, addr, v):
        self.wram[addr] = v & 0xFF
        self.wram[addr + 1] = (v >> 8) & 0xFF

    def load_slot(self, slot, sheet):
        chars = FakeIndex().sheets[sheet]
        for i, c in enumerate(chars):
            off = (0x5000 + (slot * 64 + i) * 16) * 2
            self.vram[off:off + 32] = encode_tile(list(c))

    def obj(self, x, y, tile, *, page=1, pal=0, large=False):
        i = self.oam_n
        self.oam_n += 1
        self.oam[i * 4:i * 4 + 4] = bytes([x & 0xFF, y & 0xFF, tile, (pal << 1) | page | 0x20])
        bits = (1 if x < 0 else 0) | (2 if large else 0)
        self.oam[512 + (i >> 2)] |= bits << ((i & 3) * 2)
        return i

    def sprite(self, slot, sid, x, y, pal=0):
        self.wram[sc.SPR_STATE + slot] = 9
        self.wram[sc.SPR_ID + slot] = sid
        self.wram[sc.SPR_X + slot], self.wram[sc.SPR_XH + slot] = x & 0xFF, x >> 8
        self.wram[sc.SPR_Y + slot], self.wram[sc.SPR_YH + slot] = y & 0xFF, y >> 8
        self.wram[sc.SPR_PROPS + slot] = pal << 1

    def dump(self):
        return sc.SceneDump(rgba=bytes(256 * 224 * 4), vram=bytes(self.vram), cgram=bytes(self.cgram),
                            oam=bytes(self.oam), wram=bytes(self.wram), meta={"frame": 1, "cart_sha256": "0" * 64})


def kinds(report, severity=None):
    return sorted(f["kind"] for f in report["findings"] if severity is None or f["severity"] == severity)


def run(frame, **kw):
    return sc.analyze(frame.dump(), index=FakeIndex(), placed=False, **kw)


class SyntheticFrames(unittest.TestCase):
    def test_known_good_frame_has_no_errors(self):
        f = Frame()
        f.sprite(3, 0x40, 80, 120)
        f.obj(80, 120, 0x05)
        rep = run(f)
        self.assertEqual(rep["counts"]["error"], 0, rep["findings"])
        self.assertEqual(rep["counts"]["warn"], 0, rep["findings"])
        self.assertIn("subject_ok", kinds(rep))
        self.assertEqual(rep["slots"]["slots"][0]["vram_sheet"], 0x90)

    def test_half_loaded_tile(self):
        f = Frame()
        off = (0x5000 + 5 * 16) * 2
        bad = bytearray(f.vram[off:off + 32])
        bad[8:16] = bytes(8)                                 # rows 4..7 never arrived (all planes blank)
        bad[24:32] = bytes(8)
        f.vram[off:off + 32] = bad
        f.obj(80, 120, 0x05)
        self.assertIn("half_loaded", kinds(run(f), "error"))

    def test_partial_custom_overwrite_is_not_half_loaded(self):
        f = Frame()
        off = (0x5000 + 5 * 16) * 2
        bad = bytearray(f.vram[off:off + 32])
        bad[8:16] = bytes([0x5A] * 8)                        # rows 4..7 replaced by other (streamed) art
        f.vram[off:off + 32] = bad
        f.obj(80, 120, 0x05)
        self.assertNotIn("half_loaded", kinds(run(f)))

    def test_unloaded_tile(self):
        f = Frame()
        off = (0x5000 + 7 * 16) * 2
        f.vram[off:off + 32] = bytes(32)
        f.obj(80, 120, 0x07)
        self.assertIn("unloaded_tile", kinds(run(f), "error"))

    def test_streamed_custom_slot_is_not_judged_against_rom_sheets(self):
        f = Frame()
        for i in range(64):                                  # slot 1: art that is in no ROM sheet
            off = (0x5000 + (64 + i) * 16) * 2
            f.vram[off:off + 32] = encode_tile([((i * 7 + p) % 15) + 1 for p in range(64)])
        f.obj(80, 120, 0x41)
        rep = run(f)
        self.assertEqual(rep["counts"]["error"], 0, rep["findings"])
        self.assertIn("custom_slot", kinds(rep, "info"))

    def test_foreign_tile_from_other_sheet(self):
        f = Frame()
        chars = FakeIndex().sheets[0x91]
        off = (0x5000 + 9 * 16) * 2
        f.vram[off:off + 32] = encode_tile(list(chars[30]))
        f.obj(80, 120, 0x09)
        self.assertIn("foreign_tile", kinds(run(f), "warn"))

    def test_palette_row_black(self):
        f = Frame()
        for c in range(16):
            f.cgram[(128 + 5 * 16 + c) * 2:(128 + 5 * 16 + c) * 2 + 2] = b"\0\0"
        f.obj(80, 120, 0x05, pal=5)
        self.assertIn("palette_row_black", kinds(run(f), "error"))

    def test_palette_row_mismatch(self):
        f = Frame()
        f.sprite(2, 0x40, 80, 120, pal=3)
        f.obj(80, 120, 0x05, pal=1)
        f.obj(88, 120, 0x06, pal=1)
        self.assertIn("palette_row_mismatch", kinds(run(f), "info"))

    def test_under_hud_and_outside_visible(self):
        f = Frame()
        f.obj(40, 10, 0x05)                                  # inside the HUD band
        f.obj(100, 212, 0x06)                                # crosses y 216
        k = kinds(run(f), "warn")
        self.assertIn("under_hud", k)
        self.assertIn("oam_outside_visible", k)

    def test_live_sprite_not_drawn_and_declared_invisible(self):
        f = Frame()
        f.sprite(5, 0xF2, 150, 120)
        self.assertIn("not_drawn", kinds(run(f), "warn"))
        rep = run(f, invisible=sc._invisible(["F2@150,120"]))
        self.assertNotIn("not_drawn", kinds(rep))
        self.assertIn("not_drawn_expected", kinds(rep, "info"))

    def test_subject_outside_visible_and_safe(self):
        f = Frame()
        f.set16(sc.LINK_X, 250)
        self.assertIn("subject_outside_visible", kinds(run(f), "error"))
        f.set16(sc.LINK_X, 228)
        self.assertIn("subject_outside_safe", kinds(run(f), "warn"))

    def test_sprite_cut_by_screen_edge(self):
        f = Frame()
        f.sprite(1, 0x40, 250, 120)
        f.obj(250, 120, 0x05, large=True)
        self.assertIn("cut_off", kinds(run(f), "warn"))

    def test_named_subject_missing(self):
        self.assertIn("subject_missing", kinds(run(Frame(), subject=0x77), "error"))

    def test_dump_round_trip_and_sheet(self):
        f = Frame()
        f.obj(80, 120, 0x05)
        d = f.dump()
        with tempfile.TemporaryDirectory() as tmp:
            p = d.write(Path(tmp) / "x.scene.gz")
            d2 = sc.SceneDump.read(p)
            self.assertEqual(d2.vram, d.vram)
            rep = sc.check_dump(d2, Path(tmp), index=FakeIndex(), placed=False, stem="x")
            from PIL import Image
            sheet = Image.open(rep["sheet"])
            self.assertGreaterEqual(sheet.width, 768)
            self.assertEqual(Image.open(rep["pngs"]["3x"]).width, 768)
            self.assertEqual(Image.open(rep["pngs"]["2x"]).width, 512)

    def test_entry_tiles_layout_with_flips(self):
        e = sc.decode_oam(bytes([10, 20, 0x0E, 0x40 | 1] + [0] * 508 + [0x02] + [0] * 31))[0]
        self.assertEqual([t for t, _, _ in sc.entry_tiles(e)], [0x0F, 0x0E, 0x1F, 0x1E])

    def test_mesen_frame_normalize(self):
        from PIL import Image
        self.assertEqual(sc._normalize_mesen_frame(Image.new("RGBA", (512, 448))).size, (256, 224))
        self.assertEqual(sc._normalize_mesen_frame(Image.new("RGBA", (256, 239))).size, (256, 224))


@unittest.skipUnless(REAL.is_file(), "real capture fixture missing")
class RealFrame(unittest.TestCase):
    """Biggoron on $B2 (LakeSnes, d2647119). Known good, then one fault each."""

    def setUp(self):
        self.d = sc.SceneDump.read(REAL)
        self.inv = sc._invisible(["F2:4@1312,3264"])

    def analyze(self, d):
        return sc.analyze(d, placed=False, invisible=self.inv)

    def test_known_good(self):
        rep = self.analyze(self.d)
        self.assertEqual(rep["context"]["where"], "area $B2")
        self.assertEqual(rep["context"]["link_world"], [1312, 3286])
        self.assertEqual(rep["counts"]["error"], 0, rep["findings"])
        self.assertEqual(rep["counts"]["warn"], 0, rep["findings"])
        self.assertGreater(rep["frame_vs_vram"]["ratio"], 0.7)    # the picture is this VRAM/OAM

    def test_without_declaration_the_voice_point_is_flagged(self):
        rep = sc.analyze(self.d, placed=False)
        self.assertIn("not_drawn", kinds(rep, "warn"))

    def test_black_obj_palette_rows(self):
        cg = bytearray(self.d.cgram)
        cg[256:512] = bytes(256)
        rep = self.analyze(sc.SceneDump(**{**self.d.__dict__, "cgram": bytes(cg)}))
        self.assertIn("palette_row_black", kinds(rep, "error"))
        self.assertLess(rep["frame_vs_vram"]["ratio"], 0.2)

    def test_camera_leaves_link_outside(self):
        w = bytearray(self.d.wram)
        cam = (1312 - 250) & 0xFFFF
        w[sc.CAM_X], w[sc.CAM_X + 1] = cam & 0xFF, cam >> 8
        rep = self.analyze(sc.SceneDump(**{**self.d.__dict__, "wram": bytes(w)}))
        self.assertIn("subject_outside_visible", kinds(rep, "error"))

    def test_obj_pushed_under_hud(self):
        oam = bytearray(self.d.oam)
        first = next(e.index for e in sc.drawn_entries(self.d))
        oam[first * 4 + 1] = 8
        rep = self.analyze(sc.SceneDump(**{**self.d.__dict__, "oam": bytes(oam)}))
        self.assertIn("under_hud", kinds(rep, "warn"))


class CaptureLoadSramTests(unittest.TestCase):
    def _run_capture(self, *, load_sram_ok: bool):
        f = Frame()
        f.sprite(3, 0x40, 80, 120)
        f.obj(80, 120, 0x05)
        dump = f.dump()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rom_path = root / "rom.sfc"
            rom_bytes = b"\x00" * 64
            rom_path.write_bytes(rom_bytes)
            sram_path = root / "save.srm"
            sram_path.write_bytes(b"\xEE" * 192)
            out_dir = root / "out"

            class _FakeCaptureRuntime:
                def __init__(self, rb: bytes) -> None:
                    self.rom_bytes = rb
                    self.resets: list[bool] = []
                    self.boot_calls: list[tuple[int, bool, bool]] = []
                    self.steps: list[tuple[int, object]] = []
                    self.closed = False

                def __enter__(self) -> _FakeCaptureRuntime:
                    return self

                def __exit__(self, *_exc: object) -> None:
                    self.closed = True

                def load_sram(self, _blob: bytes) -> bool:
                    return load_sram_ok

                def reset(self, *, hard: bool = True) -> None:
                    self.resets.append(hard)

                def boot_to_playable(self, *, slot: int = 1, use_cache: bool = True, seed_sram: bool = True) -> None:
                    self.boot_calls.append((slot, use_cache, seed_sram))

                def step(self, frames: int, buttons: object = "") -> None:
                    self.steps.append((frames, buttons))

                def scene_dump(self) -> dict[str, object]:
                    return {
                        "rgba": dump.rgba,
                        "vram": dump.vram,
                        "cgram": dump.cgram,
                        "oam": dump.oam,
                        "wram": dump.wram,
                        "save": dump.save,
                        "ppu": dict(dump.ppu),
                    }

            holder: dict[str, _FakeCaptureRuntime] = {}

            def _make_rt(rb: bytes) -> _FakeCaptureRuntime:
                rt = _FakeCaptureRuntime(rb)
                holder["rt"] = rt
                return rt

            args = types.SimpleNamespace(
                rom=str(rom_path), rom_sha=None, tape=None, at="1", out=str(out_dir),
                state=None, sram=str(sram_path), boot=True, label="test", provenance="fixture",
                subject=None, no_placed=True, invisible=None,
            )
            fake_lg = types.SimpleNamespace(LakeSnesRuntime=_make_rt)
            with mock.patch.object(sc, "SheetIndex", side_effect=lambda _rb: FakeIndex()), \
                 mock.patch.dict(sys.modules, {"lakesnes_gauntlet": fake_lg}), \
                 contextlib.redirect_stdout(io.StringIO()):
                if not load_sram_ok:
                    with self.assertRaises(RuntimeError) as ctx:
                        sc.cmd_capture(args)
                    self.assertIn("load_sram returned False", str(ctx.exception))
                    self.assertIn("size=192", str(ctx.exception))
                    return None, holder["rt"], (out_dir / "scene_check.json").exists(), (out_dir / "f000001.scene.gz").exists()
                rc = sc.cmd_capture(args)
                return rc, holder["rt"], (out_dir / "scene_check.json").is_file(), (out_dir / "f000001.scene.gz").is_file()

    def test_cmd_capture_sram_false_refuses_before_reset(self) -> None:
        rc, rt, has_json, has_dump = self._run_capture(load_sram_ok=False)
        self.assertIsNone(rc)
        self.assertEqual(rt.resets, [])
        self.assertEqual(rt.boot_calls, [])
        self.assertEqual(rt.steps, [])
        self.assertFalse(has_json)
        self.assertFalse(has_dump)
        self.assertTrue(rt.closed)

    def test_cmd_capture_sram_true_captures_and_writes_outputs_control(self) -> None:
        rc, rt, has_json, has_dump = self._run_capture(load_sram_ok=True)
        self.assertEqual(rc, 0)
        self.assertEqual(rt.resets, [True])
        self.assertEqual(rt.boot_calls, [(1, False, False)])
        self.assertEqual(len(rt.steps), 1)
        self.assertTrue(has_json)
        self.assertTrue(has_dump)
        self.assertTrue(rt.closed)


if __name__ == "__main__":
    unittest.main()
