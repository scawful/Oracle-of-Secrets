#!/usr/bin/env python3
"""Focused LakeSnes performance and behavioral parity tests for Octorok & MinishHop diagonal fixes."""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import sys
import subprocess  # noqa: E402
import tempfile
import unittest

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes  # noqa: E402
import test_abyss_fastrom_perf as afp  # noqa: E402
from test_custom_sprite_death_audit import (  # noqa: E402
    EnemyCpuRunner,
    SPR_ACTION,
    SPR_FLASH,
    SPR_FRAME,
    SPR_MISCC,
    SPR_MISCG,
    SPR_STATE,
    SPR_SUBTYPE,
    SPR_TIMERA,
    SPR_TIMERD,
    SPR_TYPE,
    build_all_enemies_rom,
)
from test_wolfos_combat import find_asar  # noqa: E402

ROM_PATH = ROOT / "Roms" / "oos168x.sfc"
SYM_PATH = ROOT / "Roms" / "oos168x.sym"
OCTOROK_ASM = ROOT / "Sprites" / "Enemies" / "octorok.asm"

SPR_DEATH = 0x0EF0
SPR_TIMERB = 0x0E00
SPR_MISCD = 0x0E90
SPR_MISCF = 0x0EB0
SPR_COLL = 0x0E70
FRAME_COUNTER = 0x001A
CAM_X = 0x00E2
CAM_Y = 0x00E8


def _setup_octoroks(h: afp.AbyssHarness, count: int, *, subtype: int = 0, barrage: bool = False) -> None:
    for s in range(16):
        h.wb(0x7E0DD0 + s, 0x00)
    lx = h.rw(afp.ADDR_LINK_X)
    ly = h.rw(afp.ADDR_LINK_Y)
    offsets = [(-48, -48), (48, -48), (-48, 48), (48, 48)]
    for s in range(count):
        dx, dy = offsets[s % 4]
        sx = (lx + dx) & 0xFFFF
        sy = (ly + dy) & 0xFFFF
        h.wb(0x7E0DD0 + s, 0x09)
        h.wb(0x7E0E20 + s, 0x08)
        h.wb(0x7E0E30 + s, subtype)
        h.wb(0x7E0D10 + s, sx & 0xFF)
        h.wb(0x7E0D30 + s, (sx >> 8) & 0xFF)
        h.wb(0x7E0D00 + s, sy & 0xFF)
        h.wb(0x7E0D20 + s, (sy >> 8) & 0xFF)
        h.wb(0x7E0DE0 + s, s & 0x03)
        h.wb(0x7E0DF0 + s, 0x40)
        h.wb(0x7E0EB0 + s, 1 if barrage else 0)
        h.wb(0x7E0E90 + s, 0x00)
        h.wb(0x7E0DB0 + s, 0x00)
        h.wb(0x7E0ED0 + s, 0x00)
        h.wb(0x7E0E40 + s, 0x06)
        h.wb(0x7E0E50 + s, 0x02)
        h.wb(0x7E0CD2 + s, 0x01)
        h.wb(0x7E0E60 + s, 0x00)
        h.wb(0x7E0F50 + s, 0x00)
        h.wb(0x7E0F60 + s, 0x00)
        h.wb(0x7E0B6B + s, 0x00)
        h.wb(0x7E0BE0 + s, 0x02)
        h.wb(0x7E0CAA + s, 0x40)
        h.wb(0x7E0D80 + s, 0x04 if subtype else 0x00)
        h.wb(0x7E0D90 + s, 0x08 if subtype else 0x00)
        h.wb(0x7E0DC0 + s, 0x00)
        h.wb(0x7E0D40 + s, 0x00)
        h.wb(0x7E0D50 + s, 0x00)
        h.wb(0x7E0EA0 + s, 0x00)
        h.wb(0x7E0E70 + s, 0x00)
        h.wb(0x7E0F00 + s, 0x00)
        h.wb(0x7E0B89 + s, 0x00)
        h.wb(0x7FF9C2 + s, 0x00)


@unittest.skipUnless(find_asar() and find_lakesnes(root=ROOT), "asar and LakeSnes required")
class OctorokUnitOptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pack = build_all_enemies_rom()

    def _runner(self) -> EnemyCpuRunner:
        r = EnemyCpuRunner(self.pack)
        self.addCleanup(r.close)
        return r

    def test_fastrom_properties_declaration(self) -> None:
        src = OCTOROK_ASM.read_text(encoding="utf-8")
        self.assertRegex(
            src,
            r"%Set_Sprite_Properties\(\s*Sprite_Octorok_Prep\|\$800000\s*,\s*Sprite_Octorok_Long\|\$800000\s*\)",
        )

    def test_move_damage_flash_fast_skip_and_collision_stagger(self) -> None:
        r = self._runner()
        move_entry = self.pack.labels["Sprite_Octorok_Move"]

        # SprDeath == 0: skips Sprite_DamageFlash_Long and clears SprFlash directly.
        r.ram[:] = b"\x00" * len(r.ram)
        r.calls.clear()
        r.put(SPR_TYPE + 0, 0x08)
        r.put(SPR_TIMERA + 0, 0x20)
        r.put(SPR_FLASH + 0, 0x07)
        r.put(SPR_DEATH + 0, 0x00)
        r.put(FRAME_COUNTER, 0x00)  # (0 ^ 0) & 3 == 0 -> check collision
        r.call_jsr(move_entry, x=0)
        self.assertNotIn("Sprite_DamageFlash_Long", r.calls)
        self.assertEqual(r.get(SPR_FLASH + 0), 0x00)
        self.assertIn("Sprite_CheckIfRecoiling", r.calls)
        self.assertLess(r.calls.index("Sprite_CheckIfRecoiling"), r.calls.index("Sprite_Move"))
        self.assertIn("Sprite_CheckTileCollision", r.calls)

        # SprDeath != 0: invokes Sprite_DamageFlash_Long; slot 1 on frame 0 skips collision;
        # slot 1 on frame 1 runs collision and flips direction when $0E70 != 0.
        r.ram[:] = b"\x00" * len(r.ram)
        r.calls.clear()
        r.put(SPR_TYPE + 1, 0x08)
        r.put(SPR_TIMERA + 1, 0x20)
        r.put(SPR_DEATH + 1, 0x10)
        r.put(FRAME_COUNTER, 0x00)  # (1 ^ 0) & 3 == 1 -> skip
        r.call_jsr(move_entry, x=1)
        self.assertIn("Sprite_DamageFlash_Long", r.calls)
        self.assertNotIn("Sprite_CheckTileCollision", r.calls)

        r.calls.clear()
        r.put(SPR_MISCC + 1, 0x02)  # Down
        r.put(FRAME_COUNTER, 0x01)  # (1 ^ 1) & 3 == 0 -> run
        r.put(SPR_COLL + 1, 0x01)
        r.call_jsr(move_entry, x=1)
        self.assertIn("Sprite_CheckTileCollision", r.calls)
        self.assertEqual(r.get(SPR_MISCC + 1), 0x03)  # Flipped Down -> Up

    def test_inline_animation_toggle_land_and_water_conversion(self) -> None:
        r = self._runner()
        land_main = self.pack.labels["Sprite_Octorok_Main"]
        water_main = self.pack.labels["Sprite_WaterOctorok_Main"]

        # Land Octorok: clamps out-of-range frame into [2*action, 2*action+1] and toggles when SprTimerB == 0.
        r.ram[:] = b"\x00" * len(r.ram)
        r.put(SPR_TYPE + 2, 0x08)
        r.put(SPR_TIMERA + 2, 0x20)
        r.put(SPR_MISCC + 2, 0x02)  # action = 0 (Down: frames 0..1)
        r.put(SPR_FRAME + 2, 0x06)  # stale Right frame -> clamped to 0, toggled to 1
        r.put(SPR_TIMERB + 2, 0x00)
        r.call_jsr(land_main, x=2)
        self.assertEqual(r.get(SPR_ACTION + 2), 0x00)
        self.assertEqual(r.get(SPR_FRAME + 2), 0x01)
        self.assertEqual(r.get(SPR_TIMERB + 2), 0x0A)

        # Next frame while SprTimerB > 0 preserves current frame.
        r.put(SPR_TIMERB + 2, 0x05)
        r.call_jsr(land_main, x=2)
        self.assertEqual(r.get(SPR_FRAME + 2), 0x01)

        # Water tiletype $08 / $09 converts Land Octorok to Water Octorok (subtype 1, action 4, frame 8).
        for tt in (0x08, 0x09):
            r.ram[:] = b"\x00" * len(r.ram)
            r.put(SPR_TYPE + 2, 0x08)
            r.put(SPR_TIMERA + 2, 0x20)
            r.put(SPR_SUBTYPE + 2, 0x00)
            r.put(SPR_MISCG + 2, 0x03)
            r._write(0x7FF9C2 + 2, tt)
            r.call_jsr(land_main, x=2)
            self.assertEqual(r.get(SPR_SUBTYPE + 2), 0x01)
            self.assertEqual(r.get(SPR_ACTION + 2), 0x04)
            self.assertEqual(r.get(SPR_FRAME + 2), 0x08)
            self.assertEqual(r.get(SPR_MISCG + 2), 0x00)

        # Water Octorok hidden action (4) keeps frame 8; attack action toggles pair.
        r.ram[:] = b"\x00" * len(r.ram)
        r.put(SPR_ACTION + 1, 0x04)
        r.put(SPR_TIMERA + 1, 0x20)
        r.put(SPR_FRAME + 1, 0x02)
        r.put(SPR_TIMERB + 1, 0x00)
        r.call_jsr(water_main, x=1)
        self.assertEqual(r.get(SPR_FRAME + 1), 0x08)
        self.assertEqual(r.get(SPR_TIMERB + 1), 0x0A)

        r.put(SPR_ACTION + 1, 0x02)  # Left (frames 4..5)
        r.put(SPR_FRAME + 1, 0x04)
        r.put(SPR_TIMERB + 1, 0x00)
        r.call_jsr(water_main, x=1)
        self.assertEqual(r.get(SPR_FRAME + 1), 0x05)

    def test_offscreen_rock_spawn_culled_while_onscreen_and_direct_spawn_work(self) -> None:
        r = self._runner()
        single = self.pack.labels["Octorok_ShootSingle"]
        fourway = self.pack.labels["Octorok_Shoot4Ways"]
        barrage = self.pack.labels["Octorock_ShootEmUp"]

        for label, entry, timer_val in (
            ("single", single, 0x1C),
            ("fourway", fourway, 0x08),
        ):
            with self.subTest(mode=label, screen="offscreen"):
                r.ram[:] = b"\x00" * len(r.ram)
                r.calls.clear()
                r.put16(CAM_X, 0x0400)
                r.put16(CAM_Y, 0x0400)
                r.put(0x0D10 + 1, 0x00)
                r.put(0x0D30 + 1, 0x01)
                r.put(0x0D00 + 1, 0x00)
                r.put(0x0D20 + 1, 0x01)
                r.put(SPR_TIMERA + 1, timer_val)
                r.call_jsr(entry, x=1)
                self.assertNotIn("Sprite_SpawnDynamically", r.calls)
                self.assertNotIn("SpriteSFX_QueueSFX2WithPan", r.calls)

            with self.subTest(mode=label, screen="onscreen"):
                r.ram[:] = b"\x00" * len(r.ram)
                r.calls.clear()
                r.put16(CAM_X, 0x0400)
                r.put16(CAM_Y, 0x0400)
                r.put(0x0D10 + 1, 0x80)
                r.put(0x0D30 + 1, 0x04)
                r.put(0x0D00 + 1, 0x60)
                r.put(0x0D20 + 1, 0x04)
                r.put(SPR_TIMERA + 1, timer_val)
                r.call_jsr(entry, x=1)
                self.assertIn("SpriteSFX_QueueSFX2WithPan", r.calls)
                self.assertIn("Sprite_SpawnDynamically", r.calls)

        # Barrage entry/preserve/exit parity
        r.ram[:] = b"\x00" * len(r.ram)
        r.put(SPR_STATE + 0, 0x09)
        r.put(SPR_MISCD + 0, 0x00)
        r.put(SPR_TIMERD + 0, 0x00)
        r.random_val = 0x00
        r.call_jsr(barrage, x=0)
        self.assertEqual(r.get(SPR_MISCD + 0), 0x01)
        self.assertEqual(r.get(SPR_TIMERD + 0), 0x20)

        r.put(SPR_TIMERD + 0, 0x0A)
        r.call_jsr(barrage, x=0)
        self.assertEqual(r.get(SPR_TIMERD + 0), 0x0A)

        r.put(SPR_TIMERD + 0, 0x00)
        r.random_val = 0x01
        r.call_jsr(barrage, x=0)
        self.assertEqual(r.get(SPR_MISCD + 0), 0x00)


@unittest.skipUnless(
    find_lakesnes(root=ROOT) and ROM_PATH.is_file() and SYM_PATH.is_file(),
    "Full ROM, sym, and LakeSnes required",
)
class OctorokFullRomLakeSnesPerfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom = ROM_PATH.read_bytes()
        cls.syms = afp.parse_wla_symbols(SYM_PATH)
        cls._td = tempfile.TemporaryDirectory(prefix="oos-octo-perf-")
        cls.lib = afp.compile_abyss_lib(Path(cls._td.name), find_lakesnes(root=ROOT))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def test_fastrom_sprite_table_pointers_and_budgets(self) -> None:
        def pc(addr: int) -> int:
            return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)

        main_ptr = int.from_bytes(
            self.rom[pc(self.syms["NewSprRoutinesLong"]) + 0x18 : pc(self.syms["NewSprRoutinesLong"]) + 0x1B],
            "little",
        )
        prep_ptr = int.from_bytes(
            self.rom[pc(self.syms["NewSprPrepRoutinesLong"]) + 0x18 : pc(self.syms["NewSprPrepRoutinesLong"]) + 0x1B],
            "little",
        )
        self.assertEqual(main_ptr, self.syms["Sprite_Octorok_Long"] | 0x800000)
        self.assertEqual(prep_ptr, self.syms["Sprite_Octorok_Prep"] | 0x800000)

        h = afp.AbyssHarness(self.lib, self.rom)
        self.addCleanup(h.close)
        h.boot_to_gameplay()
        h.warp_overworld_area(world=0x00, via_room=0x0104, hour=11)
        sx, sy = h.rw(afp.ADDR_LINK_X), h.rw(afp.ADDR_LINK_Y)

        # Measure live Wall Bounce walking Up toward Link's house wall
        _setup_octoroks(h, 1)
        h.wb(0x7E0D10, sx & 0xFF)
        h.wb(0x7E0D30, (sx >> 8) & 0xFF)
        h.wb(0x7E0D00, (sy + 32) & 0xFF)
        h.wb(0x7E0D20, ((sy + 32) >> 8) & 0xFF)
        h.wb(0x7E0DE0, 3)  # Up
        h.wb(0x7E0DF0, 0x7F)
        h.wb(0x7E0EB0, 0)
        min_y = 0xFFFF
        bounced = False
        for _ in range(45):
            h.step_frames(1)
            oy = h.rb(0x7E0D00) | (h.rb(0x7E0D20) << 8)
            min_y = min(min_y, oy)
            if (h.rb(0x7E0DE0) & 3) == 2:
                bounced = True
        self.assertTrue(bounced, "Octorok must bounce downward cleanly at Link's house wall")
        self.assertGreaterEqual(min_y, sy - 8, f"Octorok clipped through wall (min_y={min_y}, sy={sy})")

        # Measure live Land -> Water conversion via SprTileType $08
        _setup_octoroks(h, 1)
        h.wb(0x7FF9C2, 0x08)
        h.step_frames(1)
        self.assertEqual(h.rb(0x7E0E30), 0x01, "Land Octorok must convert to Water Octorok on tiletype $08")
        self.assertEqual(h.rb(0x7E0D80), 0x04)
        self.assertEqual(h.rb(0x7E0D90), 0x08)

    def test_4octo_diagonal_cycle_budget_and_minish_probe_budget(self) -> None:
        prof_c = afp.C_HARNESS_SRC + r"""
typedef struct { uint32_t a1; uint32_t a2; } Watch;
typedef struct { int id; uint16_t sp; uint64_t t0; } Frame;
static Watch g_w[8];
static int g_nw = 0;
static uint64_t g_mc[8], g_cnt[8], g_cum = 0;
static Frame g_st[64];
static int g_sp = 0;
void op_reset(void) { g_nw = 0; g_sp = 0; memset(g_mc, 0, sizeof(g_mc)); memset(g_cnt, 0, sizeof(g_cnt)); }
int op_add(uint32_t a1, uint32_t a2) { int id = g_nw++; g_w[id].a1 = a1; g_w[id].a2 = a2; return id; }
static uint8_t op_r(void* m, uint32_t adr) {
  Snes* s = (Snes*)m; bool vb = s->inVblank; uint64_t pc0 = s->cycles; uint64_t a0 = g_cum;
  uint32_t pc24 = ((uint32_t)s->cpu->k << 16) | ((s->cpu->pc - 1) & 0xFFFFu);
  if (!s->inNmi && adr == pc24) {
    uint16_t sp = s->cpu->sp;
    while (g_sp > 0 && sp > g_st[g_sp - 1].sp) {
      Frame* f = &g_st[--g_sp];
      g_mc[f->id] += (a0 - f->t0); g_cnt[f->id] += 1;
    }
    for (int i = 0; i < g_nw; i++) {
      if (pc24 == g_w[i].a1 || pc24 == g_w[i].a2) {
        if (g_sp > 0 && g_st[g_sp-1].id == i && g_st[g_sp-1].sp == sp) continue;
        if (g_sp < 64) { g_st[g_sp++] = (Frame){i, sp, a0}; }
      }
    }
  }
  uint8_t v = g_hook_ctx->orig_read(m, adr);
  uint32_t npc = ((uint32_t)s->cpu->k << 16) | s->cpu->pc;
  uint64_t dt = s->cycles - pc0;
  record_step(s, npc, vb, dt);
  if (!vb && !((npc >= 0x008030u && npc <= 0x008040u) || s->cpu->waiting)) g_cum += dt;
  return v;
}
static void op_w(void* m, uint32_t a, uint8_t v) {
  Snes* s = (Snes*)m; bool vb = s->inVblank; uint64_t pc0 = s->cycles;
  g_hook_ctx->orig_write(m, a, v);
  record_step(s, ((uint32_t)s->cpu->k << 16) | s->cpu->pc, vb, s->cycles - pc0);
}
static void op_i(void* m, bool w) {
  Snes* s = (Snes*)m; bool vb = s->inVblank; uint64_t pc0 = s->cycles;
  g_hook_ctx->orig_idle(m, w);
  record_step(s, ((uint32_t)s->cpu->k << 16) | s->cpu->pc, vb, s->cycles - pc0);
}
void op_run(AbyssCtx* ctx, int n, int* out_lags) {
  Snes* s = ctx->snes; g_hook_ctx = ctx; memset(g_mc, 0, sizeof(g_mc)); memset(g_cnt, 0, sizeof(g_cnt)); g_sp = 0;
  int lags = 0; s->cpu->read = op_r; s->cpu->write = op_w; s->cpu->idle = op_i;
  for (int i = 0; i < n; i++) {
    g_act_mc = g_wait_mc = g_nmi_mc = g_saw_wait = g_lag = 0; g_prev_vblank = s->inVblank ? 1 : 0;
    snes_runFrame(s); lags += g_lag;
  }
  s->cpu->read = ctx->orig_read; s->cpu->write = ctx->orig_write; s->cpu->idle = ctx->orig_idle;
  *out_lags = lags;
}
void op_stat(int id, uint64_t* c, uint64_t* mc) { *c = g_cnt[id]; *mc = g_mc[id]; }
"""
        lakesnes = find_lakesnes(root=ROOT)
        with tempfile.TemporaryDirectory(prefix="oos-octo-prof-") as td:
            c_file = Path(td) / "prof.c"
            lib_path = Path(td) / "libprof.dylib"
            c_file.write_text(prof_c, encoding="utf-8")
            c_srcs = sorted(str(p) for p in (lakesnes / "snes").glob("*.c"))
            subprocess.run(
                ["cc", "-shared", "-fPIC", "-O2", f"-I{lakesnes}", *c_srcs, str(c_file), "-o", str(lib_path)],
                check=True,
            )
            lib = C.CDLL(str(lib_path))
            lib.abyss_create.argtypes = [C.c_char_p, C.c_int]
            lib.abyss_create.restype = C.c_void_p
            lib.abyss_destroy.argtypes = [C.c_void_p]
            lib.abyss_reset.argtypes = [C.c_void_p, C.c_bool]
            lib.abyss_set_button.argtypes = [C.c_void_p, C.c_int, C.c_bool]
            lib.abyss_clear_buttons.argtypes = [C.c_void_p]
            lib.abyss_rb.argtypes = [C.c_void_p, C.c_uint32]
            lib.abyss_rb.restype = C.c_uint8
            lib.abyss_wb.argtypes = [C.c_void_p, C.c_uint32, C.c_uint8]
            lib.abyss_get_fastmem.argtypes = [C.c_void_p]
            lib.abyss_get_fastmem.restype = C.c_int
            lib.abyss_run_frames.argtypes = [C.c_void_p, C.c_int]
            lib.op_reset.argtypes = []
            lib.op_add.argtypes = [C.c_uint32, C.c_uint32]
            lib.op_add.restype = C.c_int
            lib.op_run.argtypes = [C.c_void_p, C.c_int, C.POINTER(C.c_int)]
            lib.op_stat.argtypes = [C.c_int, C.POINTER(C.c_uint64), C.POINTER(C.c_uint64)]

            h = afp.AbyssHarness(lib, self.rom)
            self.addCleanup(h.close)
            h.boot_to_gameplay()
            h.warp_overworld_area(world=0x00, via_room=0x0104, hour=11)
            sx, sy = h.rw(afp.ADDR_LINK_X), h.rw(afp.ADDR_LINK_Y)
            h.ww(afp.ADDR_LINK_X, sx - 40)
            h.ww(afp.ADDR_LINK_Y, sy + 48)
            h.step_frames(2)
            _setup_octoroks(h, 4)

            lib.op_reset()
            octo_a = self.syms["Sprite_Octorok_Long"]
            minish_a = self.syms["MinishHop_ProbePreCollision"]
            w_oct = lib.op_add(octo_a & 0x7FFFFF, octo_a | 0x800000)
            w_min = lib.op_add(minish_a & 0x7FFFFF, minish_a | 0x800000)

            lib.abyss_clear_buttons(h.ctx)
            lib.abyss_set_button(h.ctx, afp.BTN_UP, True)
            lib.abyss_set_button(h.ctx, afp.BTN_RIGHT, True)
            lags = C.c_int()
            lib.op_run(h.ctx, 40, C.byref(lags))
            lib.abyss_clear_buttons(h.ctx)

            oc, omc = C.c_uint64(), C.c_uint64()
            mc, mmc = C.c_uint64(), C.c_uint64()
            lib.op_stat(w_oct, C.byref(oc), C.byref(omc))
            lib.op_stat(w_min, C.byref(mc), C.byref(mmc))
            octo_avg = omc.value / max(1, oc.value)
            minish_avg = mmc.value / max(1, mc.value)

            self.assertLessEqual(octo_avg, 15000.0, f"Octorok regression: {octo_avg:.1f} mc/call")
            self.assertLessEqual(minish_avg, 16000.0, f"MinishHop diagonal regression: {minish_avg:.1f} mc/call")
            self.assertLessEqual(lags.value, 6, f"4-Octorok UR diagonal lagged {lags.value}/40 frames")


if __name__ == "__main__":
    unittest.main()
