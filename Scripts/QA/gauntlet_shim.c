/*
 * gauntlet_shim.c - In-process LakeSnes headless QA shim for Oracle of Secrets.
 *
 * Links directly against lakesnes/snes/{snes,snes_other,cpu,apu,spc,dsp,ppu,dma,cart,input,statehandler}.c
 * and exposes clean frame stepping, 256x224 RGBA/XRGB framebuffer extraction, live WRAM/VRAM/OAM/CGRAM/PPU
 * inspection, and cycle-accurate NMI/DMA/forced-blank telemetry with zero lock contention.
 */

#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

#include "snes.h"
#include "cpu.h"
#include "apu.h"
#include "ppu.h"
#include "dma.h"
#include "cart.h"
#include "input.h"

#define GAUNTLET_DMA_LOG_CAP 128
#define GAUNTLET_PC_TRAIL_CAP 256
#define GAUNTLET_OAM_ALLOC_CAP 96

typedef struct GauntletDmaEvent {
  uint32_t frame;
  uint16_t vpos;
  uint8_t  in_vblank;
  uint8_t  channel;
  uint8_t  b_adr;
  uint8_t  mode;
  uint8_t  reserved[2];
  uint32_t src_addr24;
  uint16_t dst_vram_word;
  uint16_t pad16;
  uint32_t size;
  uint32_t pc24;
} GauntletDmaEvent;

typedef struct GauntletFrameStats {
  uint32_t frame_index;
  uint32_t reserved0;
  uint64_t total_mc;
  uint64_t active_mc;
  uint64_t nmi_mc;
  uint32_t nmi_dma_bytes;
  uint32_t midframe_dma_bytes;
  uint32_t forced_blank_pc;
  uint32_t slot1_last_src;
  uint32_t slot1_last_pc;
  uint32_t slot3_last_src;
  uint32_t slot3_last_pc;
  uint16_t vblank_end_vpos;
  uint16_t vblank_end_hpos;
  uint16_t midframe_forced_blank_lines;
  uint16_t forced_blank_vpos;
  uint16_t slot1_dma_count;
  uint16_t slot3_dma_count;
  uint8_t  lag_frame;
  uint8_t  lag_byte_at_nmi;
  uint8_t  inidisp_end;
  uint8_t  brightness;
  uint8_t  forced_blank;
  uint8_t  cgadsub;
  uint8_t  cgwsel;
  uint8_t  tm;
  uint8_t  ts;
  uint8_t  ppu_mode;
  uint8_t  fast_mem;
  uint8_t  range_over;
  uint8_t  time_over;
  uint8_t  mosaic_size;
  uint8_t  mosaic_layers;
  uint8_t  nmi_sampled;
  uint32_t end_pc;
  uint32_t wild_pc;
  uint32_t oam_overflow_pc;
  uint16_t oam_overflow_addr;
  uint16_t reserved2;
  uint32_t spc_wait_ops;
  uint32_t active_ops;
  uint32_t active_display_ppu_dma_bytes;
  uint32_t active_display_ppu_dma_pc;
  uint16_t active_display_ppu_dma_vpos;
  uint16_t active_display_ppu_dma_count;
  /* Sprite OAM allocator ($0DBB0A) windows: a STA ($90/$92) past the window
     handed out at the same base, or two allocations in one frame overlapping. */
  uint32_t oam_alloc_overrun_pc;
  uint16_t oam_alloc_overrun_addr;
  uint16_t oam_alloc_overrun_base;
  uint16_t oam_alloc_overrun_size;
  uint16_t oam_alloc_overlap_base;
  uint16_t oam_alloc_overlap_size;
  uint16_t oam_alloc_overlap_with;
  uint16_t oam_alloc_overlap_with_size;
  uint16_t oam_alloc_overlap_sprite; /* type << 8 | slot ($0FA0) */
  uint32_t oam_alloc_count;
  uint16_t oam_alloc_overrun_sprite; /* type << 8 | slot ($0FA0) */
  uint16_t oam_alloc_overrun_e40;    /* that sprite's $0E40 at the write */
  uint32_t oam_alloc_overlap_caller;      /* JSL return (24-bit) of the new allocation */
  uint32_t oam_alloc_overlap_with_caller; /* JSL return of the earlier one */
  uint32_t oam_alloc_overrun_caller;      /* JSL return that allocated the overrun window */
  /* Vanilla kill-frame write (counted, not failed): the hit that kills a sprite runs
     inside Sprite_TimersAndOAM after the window was sized from $0E40 ($0683F5-$068413),
     then adds 4 (state 6, NormalMob_TimeToDie $06F10B) or 2 (state 7 burn, $06EEEC) to
     $0E40. The sprite draws once more with the bigger count and its shadow (or last tile)
     lands up to that many slots past its window. See gauntlet_oam_kill_frame_match. */
  uint32_t oam_kill_frame_pc;
  uint16_t oam_kill_frame_addr;
  uint16_t oam_kill_frame_base;
  uint16_t oam_kill_frame_size;
  uint16_t oam_kill_frame_sprite;  /* type << 8 | slot */
  uint8_t  oam_kill_frame_e40;
  uint8_t  oam_kill_frame_state;
  uint16_t oam_kill_frame_slots;   /* bitmask of sprite slots that made a kill-frame write */
  uint16_t oam_alloc_overrun_state; /* $0DD0 of the sprite at the hard overrun */
  uint16_t oam_absorb_shadow_slots;  /* bitmask of sprite slots that made an absorbable shadow write */
  /* Vanilla absorbable shadow write (counted, not failed): while a fresh drop's $0E10 timer
     runs, SpriteDraw_Absorbable ($06D247-$06D24E) re-allocates a fixed 12 bytes (3 slots)
     from region C, but SpriteDraw_Shadow ($06DC9B) stores at slot ($0E40 & $1F), which is 3
     for $DC-$DE/$E1/$E2 ($0E40 = $83): the shadow lands 1 slot past the window. See
     gauntlet_oam_absorb_shadow_match. */
  uint32_t oam_absorb_shadow_pc;
  uint16_t oam_absorb_shadow_addr;
  uint16_t oam_absorb_shadow_base;
  uint16_t oam_absorb_shadow_size;
  uint16_t oam_absorb_shadow_sprite; /* type << 8 | slot */
  uint8_t  oam_absorb_shadow_e40;
  uint8_t  oam_absorb_shadow_state;
  uint16_t reserved4;
} GauntletFrameStats;

typedef struct GauntletPpuSnapshot {
  uint16_t obj_tile_adr1;
  uint16_t obj_tile_adr2;
  uint16_t bg_tilemap_adr[4];
  uint16_t bg_tile_adr[4];
  uint16_t bg_hscroll[4];
  uint16_t bg_vscroll[4];
  uint8_t  inidisp;
  uint8_t  brightness;
  uint8_t  forced_blank;
  uint8_t  obj_size;
  uint8_t  obj_priority;
  uint8_t  mode;
  uint8_t  bg3_priority;
  uint8_t  tm;
  uint8_t  ts;
  uint8_t  tmw;
  uint8_t  tsw;
  uint8_t  cgwsel;
  uint8_t  cgadsub;
  uint8_t  fixed_r;
  uint8_t  fixed_g;
  uint8_t  fixed_b;
  uint8_t  overscan;
  uint8_t  interlace;
  uint8_t  range_over;
  uint8_t  time_over;
} GauntletPpuSnapshot;

typedef struct GauntletCpuState {
  uint16_t a;
  uint16_t x;
  uint16_t y;
  uint16_t sp;
  uint16_t pc;
  uint16_t dp;
  uint8_t  k;
  uint8_t  db;
  uint8_t  mf;
  uint8_t  xf;
  uint8_t  e;
  uint8_t  waiting;
  uint8_t  stopped;
  uint8_t  fast_mem;
  uint32_t frame_count;
  uint64_t cycles;
} GauntletCpuState;

typedef struct GauntletContext {
  Snes* snes;
  uint16_t nmi_vector;
  uint8_t* raw_pixels; /* 512 * 480 * 4 bytes */
  GauntletDmaEvent dma_log[GAUNTLET_DMA_LOG_CAP];
  uint32_t dma_log_total;
  uint32_t dma_log_head;
  uint32_t pc_trail[GAUNTLET_PC_TRAIL_CAP];
  uint32_t pc_trail_total;
  uint32_t pc_trail_head;
  uint32_t rom_bank_count;
  uint16_t oam_alloc_base[GAUNTLET_OAM_ALLOC_CAP]; /* OAM byte offset ($90 - $0800) */
  uint16_t oam_alloc_size[GAUNTLET_OAM_ALLOC_CAP]; /* bytes */
  uint32_t oam_alloc_n;
  uint16_t oam_alloc_pending;
  uint32_t oam_alloc_pending_caller;
  uint8_t  oam_alloc_pending_valid; /* set at $0DBB0A, consumed at $0DBB56 (an interrupt taken at $0DBB56 revisits it) */
  uint32_t oam_alloc_caller[GAUNTLET_OAM_ALLOC_CAP];
  uint8_t  oam_alloc_slot[GAUNTLET_OAM_ALLOC_CAP]; /* $0FA0 at the allocation (debug dump) */
} GauntletContext;

static inline bool is_valid_lorom_code_pc(uint32_t pc24, uint32_t max_banks) {
  uint8_t bank = (uint8_t)((pc24 >> 16) & 0xFFu);
  uint16_t adr = (uint16_t)(pc24 & 0xFFFFu);
  if (bank == 0x7Eu || bank == 0x7Fu) return false;
  if (adr < 0x8000u) return false;
  uint8_t lo_bank = bank & 0x7Fu;
  if (max_banks > 0 && lo_bank >= max_banks) return false;
  return true;
}

static inline bool peek_lorom_byte(const Snes* snes, uint32_t pc24, uint8_t* out) {
  if (!snes || !snes->cart || !snes->cart->rom || snes->cart->romSize == 0) return false;
  uint8_t bank = (uint8_t)((pc24 >> 16) & 0xFFu);
  uint16_t adr = (uint16_t)(pc24 & 0xFFFFu);
  if (bank == 0x7Eu || bank == 0x7Fu || adr < 0x8000u) return false;
  uint32_t off = (((uint32_t)(bank & 0x7Fu) << 15) | (uint32_t)(adr & 0x7FFFu));
  if (off >= snes->cart->romSize) off &= (snes->cart->romSize - 1u);
  *out = snes->cart->rom[off];
  return true;
}

/* Kill-frame pattern (option A, f6_shadow_oam_review.md). All of:
   - the writing sprite's $0DD0 is 6 (killed, +4 slots) or 7 (burned, +2 slots);
   - the window is the one Sprite_TimersAndOAM allocated for that same sprite slot
     (JSL returns $06840A/$068410/$068416 = regions F/D/A), so the store comes from the
     sprite's own draw; the vanilla shadow store $06DC64-$06DCCE is one such store;
   - the window was sized from the pre-kill count: (e40 & $1F) + 1 == slots + increment;
   - the store is at most `increment` slots past the window.
   Anything else stays a hard oam_alloc_overrun. store_slot is the OAM slot of the
   store relative to the window base; window_size is in bytes. */
static inline int kill_frame_match(uint8_t state, uint8_t e40, uint16_t window_size, uint32_t store_slot,
                                   uint32_t window_caller, int same_slot) {
  uint32_t inc = (state == 0x06u) ? 4u : (state == 0x07u) ? 2u : 0u;
  if (inc == 0 || !same_slot || window_size == 0 || (window_size & 3u) != 0) return 0;
  uint32_t caller = window_caller & 0x7FFFFFu;
  if (caller != 0x068416u && caller != 0x068410u && caller != 0x06840Au) return 0;
  uint32_t slots = (uint32_t)window_size / 4u;
  if ((uint32_t)(e40 & 0x1Fu) + 1u != slots + inc) return 0;
  if (store_slot < slots || store_slot >= slots + inc) return 0;
  return 1;
}

/* Exported for unit tests of the classifier alone. */
int gauntlet_oam_kill_frame_match(uint8_t state, uint8_t e40, uint16_t window_size, uint32_t store_slot,
                                  uint32_t window_caller, int same_slot) {
  return kill_frame_match(state, e40, window_size, store_slot, window_caller, same_slot);
}

/* Absorbable shadow pattern (F6c). All of:
   - the window is SpriteDraw_Absorbable's region C allocation (JSL return $06D251):
     a fixed 12 bytes (3 slots), taken while the drop's $0E10 timer is non-zero
     (Sprite_SpawnSecret $0682CE sets $30 for pot/bush/rock drops);
   - same sprite slot, a vanilla absorbable type ($D8-$E6) with (e40 & $1F) == 3;
   - the store comes from vanilla SpriteDraw_Shadow ($06DC64-$06DCEE) at slot 3 of the
     window (one slot past it), and that slot is still inside region C ($0000-$002F),
     so it cannot reach region A's windows ($0030+), which earlier sprites already own.
   Anything else stays a hard oam_alloc_overrun. window_base is the OAM byte offset. */
static inline int absorb_shadow_match(uint8_t type, uint8_t e40, uint16_t window_base, uint16_t window_size,
                                      uint32_t store_slot, uint32_t window_caller, int same_slot,
                                      uint32_t store_pc) {
  if (!same_slot || window_size != 12u) return 0;
  if ((window_caller & 0x7FFFFFu) != 0x06D251u) return 0;
  if (type < 0xD8u || type > 0xE6u || (e40 & 0x1Fu) != 3u) return 0;
  uint32_t pc = store_pc & 0x7FFFFFu;
  if (pc < 0x06DC64u || pc > 0x06DCEEu) return 0;
  if (store_slot != 3u) return 0;
  if ((uint32_t)window_base + (store_slot + 1u) * 4u > 0x30u) return 0;
  return 1;
}

/* Exported for unit tests of the classifier alone. */
int gauntlet_oam_absorb_shadow_match(uint8_t type, uint8_t e40, uint16_t window_base, uint16_t window_size,
                                     uint32_t store_slot, uint32_t window_caller, int same_slot,
                                     uint32_t store_pc) {
  return absorb_shadow_match(type, e40, window_base, window_size, store_slot, window_caller, same_slot,
                             store_pc);
}

/* Vanilla allocator ABI: $0683D3 OAM_ResetRegionBases starts a sprite frame;
   $0DBB0A (.execute) enters with A8 = bytes; $0DBB56 runs right after $90/$92
   hold the final allocation (every path, including Oracle's guard, ends there). */
static inline void track_oam_alloc(GauntletContext* ctx, GauntletFrameStats* stats, uint32_t op_pc) {
  const Snes* snes = ctx->snes;
  const Cpu* cpu = snes->cpu;
  uint32_t masked = op_pc & 0x7FFFFFu;
  if (masked == 0x0683D3u) {
    ctx->oam_alloc_n = 0;
    return;
  }
  if (masked == 0x0DBB0Au) {
    ctx->oam_alloc_pending = (uint16_t)(cpu->a & 0xFFu);
    ctx->oam_alloc_pending_valid = 1;
    {
      /* .execute is JSR.d from $0DBA99 after PHB: SP+1..2 JSR ret, SP+3 DBR, SP+4..6 JSL ret. */
      uint16_t sp = cpu->sp;
      ctx->oam_alloc_pending_caller = (uint32_t)snes->ram[(uint16_t)(sp + 4u)] |
          ((uint32_t)snes->ram[(uint16_t)(sp + 5u)] << 8) | ((uint32_t)snes->ram[(uint16_t)(sp + 6u)] << 16);
    }
    return;
  }
  if (masked == 0x0DBB56u) {
    if (!ctx->oam_alloc_pending_valid) return;
    ctx->oam_alloc_pending_valid = 0;
    uint16_t base = (uint16_t)(((uint16_t)snes->ram[0x90] | ((uint16_t)snes->ram[0x91] << 8)) - 0x0800u);
    uint16_t size = ctx->oam_alloc_pending;
    stats->oam_alloc_count++;
    if (size == 0) return;
    for (uint32_t i = 0; i < ctx->oam_alloc_n; i++) {
      uint16_t b = ctx->oam_alloc_base[i], z = ctx->oam_alloc_size[i];
      if (base < (uint16_t)(b + z) && b < (uint16_t)(base + size)) {
        if (stats->oam_alloc_overlap_size == 0) {
          uint8_t slot = snes->ram[0x0FA0] & 0x0Fu;
          stats->oam_alloc_overlap_base = base;
          stats->oam_alloc_overlap_size = size;
          stats->oam_alloc_overlap_with = b;
          stats->oam_alloc_overlap_with_size = z;
          stats->oam_alloc_overlap_sprite = (uint16_t)(((uint16_t)snes->ram[0x0E20u + slot] << 8) | slot);
          stats->oam_alloc_overlap_caller = ctx->oam_alloc_pending_caller;
          stats->oam_alloc_overlap_with_caller = ctx->oam_alloc_caller[i];
          if (getenv("OOS_OAM_ALLOC_DEBUG")) {
            fprintf(stderr, "oam_alloc_overlap frame=%u new=$%03X+%u caller=$%06X slot=%u fb3=%u table:",
                    (unsigned)snes->frames, base, size, (unsigned)ctx->oam_alloc_pending_caller, slot,
                    snes->ram[0x0FB3]);
            for (uint32_t k = 0; k < ctx->oam_alloc_n; k++) {
              fprintf(stderr, " $%03X+%u@$%06X", ctx->oam_alloc_base[k], ctx->oam_alloc_size[k],
                      (unsigned)ctx->oam_alloc_caller[k]);
            }
            fprintf(stderr, "\n");
          }
        }
        break;
      }
    }
    if (ctx->oam_alloc_n < GAUNTLET_OAM_ALLOC_CAP) {
      ctx->oam_alloc_base[ctx->oam_alloc_n] = base;
      ctx->oam_alloc_size[ctx->oam_alloc_n] = size;
      ctx->oam_alloc_caller[ctx->oam_alloc_n] = ctx->oam_alloc_pending_caller;
      ctx->oam_alloc_slot[ctx->oam_alloc_n] = snes->ram[0x0FA0] & 0x0Fu;
      ctx->oam_alloc_n++;
    }
    return;
  }
  if (stats->oam_alloc_overrun_pc != 0 || ctx->oam_alloc_n == 0) return;
  uint8_t op = 0;
  if (!peek_lorom_byte(snes, op_pc, &op)) return;
  if (op != 0x91u && op != 0x92u) return;
  if (cpu->dp != 0) return;
  uint8_t db = cpu->db;
  if (db != 0x7Eu && (db & 0x7Fu) >= 0x40u) return;
  uint8_t dp = 0;
  if (!peek_lorom_byte(snes, (op_pc & 0xFF0000u) | ((op_pc + 1u) & 0xFFFFu), &dp)) return;
  if (dp != 0x90u && dp != 0x92u) return;
  uint16_t ptr = (uint16_t)snes->ram[dp] | ((uint16_t)snes->ram[dp + 1u] << 8);
  uint16_t idx = (op == 0x91u) ? (cpu->xf ? (cpu->y & 0xFFu) : cpu->y) : 0u;
  uint32_t last = (uint32_t)idx + (cpu->mf ? 0u : 1u);
  uint16_t off;
  if (dp == 0x90u) {
    if (ptr < 0x0800u || ptr >= 0x0A00u) return;
    off = (uint16_t)(ptr - 0x0800u);
  } else {
    if (ptr < 0x0A20u || ptr >= 0x0AA0u) return;
    off = (uint16_t)((ptr - 0x0A20u) * 4u);
  }
  /* Exact-base match only: code that moves $90 itself is not judged. */
  for (uint32_t i = ctx->oam_alloc_n; i-- > 0;) {
    if (ctx->oam_alloc_base[i] != off) continue;
    uint16_t z = ctx->oam_alloc_size[i];
    uint32_t limit = (dp == 0x90u) ? z : (uint32_t)(z / 4u);
    if (last >= limit) {
      uint8_t slot = snes->ram[0x0FA0] & 0x0Fu;
      uint8_t state = snes->ram[0x0DD0u + slot];
      uint8_t e40 = snes->ram[0x0E40u + slot];
      uint32_t store_slot = (dp == 0x90u) ? (last / 4u) : last;
      if (kill_frame_match(state, e40, z, store_slot, ctx->oam_alloc_caller[i],
                           ctx->oam_alloc_slot[i] == slot)) {
        if (stats->oam_kill_frame_slots == 0) {
          stats->oam_kill_frame_pc = op_pc;
          stats->oam_kill_frame_addr = (uint16_t)(ptr + idx);
          stats->oam_kill_frame_base = (uint16_t)(0x0800u + off);
          stats->oam_kill_frame_size = z;
          stats->oam_kill_frame_sprite = (uint16_t)(((uint16_t)snes->ram[0x0E20u + slot] << 8) | slot);
          stats->oam_kill_frame_e40 = e40;
          stats->oam_kill_frame_state = state;
        }
        stats->oam_kill_frame_slots |= (uint16_t)(1u << slot);
        return;
      }
      uint8_t type = snes->ram[0x0E20u + slot];
      if (absorb_shadow_match(type, e40, off, z, store_slot, ctx->oam_alloc_caller[i],
                              ctx->oam_alloc_slot[i] == slot, op_pc)) {
        if (stats->oam_absorb_shadow_slots == 0) {
          stats->oam_absorb_shadow_pc = op_pc;
          stats->oam_absorb_shadow_addr = (uint16_t)(ptr + idx);
          stats->oam_absorb_shadow_base = (uint16_t)(0x0800u + off);
          stats->oam_absorb_shadow_size = z;
          stats->oam_absorb_shadow_sprite = (uint16_t)(((uint16_t)type << 8) | slot);
          stats->oam_absorb_shadow_e40 = e40;
          stats->oam_absorb_shadow_state = state;
        }
        stats->oam_absorb_shadow_slots |= (uint16_t)(1u << slot);
        return;
      }
      stats->oam_alloc_overrun_pc = op_pc;
      stats->oam_alloc_overrun_addr = (uint16_t)(ptr + idx);
      stats->oam_alloc_overrun_base = (uint16_t)(0x0800u + off);
      stats->oam_alloc_overrun_size = z;
      stats->oam_alloc_overrun_caller = ctx->oam_alloc_caller[i];
      stats->oam_alloc_overrun_sprite = (uint16_t)(((uint16_t)snes->ram[0x0E20u + slot] << 8) | slot);
      stats->oam_alloc_overrun_e40 = e40;
      stats->oam_alloc_overrun_state = state;
      if (getenv("OOS_OAM_ALLOC_DEBUG")) {
        fprintf(stderr, "oam_alloc_overrun frame=%u pc=$%06X addr=$%04X slot=%u e40=$%02X state=$%02X table:",
                (unsigned)snes->frames, (unsigned)op_pc, (unsigned)(ptr + idx), slot, e40, state);
        for (uint32_t k = 0; k < ctx->oam_alloc_n; k++) {
          fprintf(stderr, " $%03X+%u@$%06X/s%u", ctx->oam_alloc_base[k], ctx->oam_alloc_size[k],
                  (unsigned)ctx->oam_alloc_caller[k], ctx->oam_alloc_slot[k]);
        }
        fprintf(stderr, "\n");
      }
    }
    return;
  }
}

static inline void check_opcode_tripwires(
    GauntletContext* ctx,
    GauntletFrameStats* stats,
    uint32_t op_pc,
    bool in_active) {
  ctx->pc_trail[ctx->pc_trail_head] = op_pc;
  ctx->pc_trail_head = (ctx->pc_trail_head + 1u) & (GAUNTLET_PC_TRAIL_CAP - 1u);
  ctx->pc_trail_total++;

  bool valid_pc = is_valid_lorom_code_pc(op_pc, ctx->rom_bank_count);
  if (!valid_pc && stats->wild_pc == 0) {
    stats->wild_pc = op_pc;
  }

  if (in_active) {
    stats->active_ops++;
    uint32_t masked = op_pc & 0x7FFFFFu;
    if (masked >= 0x008891u && masked <= 0x008894u) {
      stats->spc_wait_ops++;
    }
  }

  if (valid_pc) track_oam_alloc(ctx, stats, op_pc);

  if (stats->oam_overflow_pc == 0 && valid_pc) {
    const Snes* snes = ctx->snes;
    const Cpu* cpu = snes->cpu;
    uint8_t op = 0;
    if (!peek_lorom_byte(snes, op_pc, &op)) return;
    if (op == 0x91u || op == 0x92u) {
      /* STA ($dp),Y or STA ($dp) */
      if (cpu->dp != 0) return;
      uint8_t db = cpu->db;
      if (db != 0x7Eu && (db & 0x7Fu) >= 0x40u) return;
      uint8_t dp = 0;
      if (!peek_lorom_byte(snes, (op_pc & 0xFF0000u) | ((op_pc + 1u) & 0xFFFFu), &dp)) return;
      if (dp != 0x90u && dp != 0x92u) return;
      uint16_t base = (uint16_t)snes->ram[dp] | ((uint16_t)snes->ram[dp + 1u] << 8);
      uint16_t idx = (op == 0x91u) ? (cpu->xf ? (cpu->y & 0xFFu) : cpu->y) : 0u;
      uint32_t eff = (uint32_t)base + (uint32_t)idx;
      uint32_t end = eff + (cpu->mf ? 0u : 1u);
      if (dp == 0x90u && base >= 0x0800u && base < 0x0C00u && end >= 0x0A00u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      } else if (dp == 0x92u && base >= 0x0A20u && base < 0x0C00u && end >= 0x0AA0u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      }
    } else if (op == 0x99u || op == 0x9Du) {
      /* STA abs,Y or STA abs,X */
      uint8_t db = cpu->db;
      if (db != 0x7Eu && (db & 0x7Fu) >= 0x40u) return;
      uint8_t lo = 0, hi = 0;
      uint32_t bank_hi = op_pc & 0xFF0000u;
      if (!peek_lorom_byte(snes, bank_hi | ((op_pc + 1u) & 0xFFFFu), &lo)) return;
      if (!peek_lorom_byte(snes, bank_hi | ((op_pc + 2u) & 0xFFFFu), &hi)) return;
      uint16_t base = (uint16_t)lo | ((uint16_t)hi << 8);
      if (!((base >= 0x0800u && base < 0x0A00u) || (base >= 0x0A20u && base < 0x0AA0u))) return;
      uint16_t idx = (op == 0x99u)
                         ? (cpu->xf ? (cpu->y & 0xFFu) : cpu->y)
                         : (cpu->xf ? (cpu->x & 0xFFu) : cpu->x);
      uint32_t eff = (uint32_t)base + (uint32_t)idx;
      uint32_t end = eff + (cpu->mf ? 0u : 1u);
      if (base < 0x0A00u && end >= 0x0A00u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      } else if (base >= 0x0A20u && end >= 0x0AA0u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      }
    } else if (op == 0x9Fu) {
      /* STA long,X */
      uint8_t lo = 0, hi = 0, b = 0;
      uint32_t bank_hi = op_pc & 0xFF0000u;
      if (!peek_lorom_byte(snes, bank_hi | ((op_pc + 1u) & 0xFFFFu), &lo)) return;
      if (!peek_lorom_byte(snes, bank_hi | ((op_pc + 2u) & 0xFFFFu), &hi)) return;
      if (!peek_lorom_byte(snes, bank_hi | ((op_pc + 3u) & 0xFFFFu), &b)) return;
      if (b != 0x7Eu && (b & 0x7Fu) >= 0x40u) return;
      uint16_t base = (uint16_t)lo | ((uint16_t)hi << 8);
      if (!((base >= 0x0800u && base < 0x0A00u) || (base >= 0x0A20u && base < 0x0AA0u))) return;
      uint16_t idx = cpu->xf ? (cpu->x & 0xFFu) : cpu->x;
      uint32_t eff = (uint32_t)base + (uint32_t)idx;
      uint32_t end = eff + (cpu->mf ? 0u : 1u);
      if (base < 0x0A00u && end >= 0x0A00u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      } else if (base >= 0x0A20u && end >= 0x0AA0u) {
        stats->oam_overflow_pc = op_pc;
        stats->oam_overflow_addr = (uint16_t)(eff & 0xFFFFu);
      }
    }
  }
}

static uint8_t pack_layers(const Ppu* ppu, bool sub) {
  uint8_t mask = 0;
  for (int i = 0; i < 5; i++) {
    bool en = sub ? ppu->layer[i].subScreenEnabled : ppu->layer[i].mainScreenEnabled;
    if (en) mask |= (uint8_t)(1u << i);
  }
  return mask;
}

static uint8_t pack_layer_windows(const Ppu* ppu, bool sub) {
  uint8_t mask = 0;
  for (int i = 0; i < 5; i++) {
    bool en = sub ? ppu->layer[i].subScreenWindowed : ppu->layer[i].mainScreenWindowed;
    if (en) mask |= (uint8_t)(1u << i);
  }
  return mask;
}

static uint8_t pack_cgadsub(const Ppu* ppu) {
  uint8_t val = 0;
  if (ppu->subtractColor) val |= 0x80;
  if (ppu->halfColor) val |= 0x40;
  for (int i = 0; i < 6; i++) {
    if (ppu->mathEnabled[i]) val |= (uint8_t)(1u << i);
  }
  return val;
}

static uint8_t pack_cgwsel(const Ppu* ppu) {
  uint8_t val = 0;
  val |= (uint8_t)((ppu->clipMode & 3) << 6);
  val |= (uint8_t)((ppu->preventMathMode & 3) << 4);
  if (ppu->addSubscreen) val |= 0x02;
  if (ppu->directColor) val |= 0x01;
  return val;
}

static void record_dma_trigger(
    GauntletContext* ctx,
    GauntletFrameStats* stats,
    uint32_t op_pc,
    bool in_vblank_phase) {
  Snes* snes = ctx->snes;
  Dma* dma = snes->dma;
  uint16_t vram_word = snes->ppu->vramPointer;
  for (int c = 0; c < 8; c++) {
    if (!dma->channel[c].dmaActive) continue;
    uint32_t sz = dma->channel[c].size ? (uint32_t)dma->channel[c].size : 0x10000u;
    uint32_t src24 = ((uint32_t)dma->channel[c].aBank << 16) | dma->channel[c].aAdr;
    if (in_vblank_phase) {
      stats->nmi_dma_bytes += sz;
    } else {
      stats->midframe_dma_bytes += sz;
      bool is_ppu_mem_write =
          ((dma->channel[c].mode & 0x80) == 0) &&
          (dma->channel[c].bAdr == 0x04 || dma->channel[c].bAdr == 0x18 ||
           dma->channel[c].bAdr == 0x19 || dma->channel[c].bAdr == 0x22);
      if (is_ppu_mem_write && !snes->ppu->forcedBlank) {
        stats->active_display_ppu_dma_bytes += sz;
        stats->active_display_ppu_dma_count++;
        if (stats->active_display_ppu_dma_pc == 0) {
          stats->active_display_ppu_dma_pc = op_pc;
          stats->active_display_ppu_dma_vpos = snes->vPos;
        }
      }
    }
    if ((dma->channel[c].mode & 0x80) == 0 && (dma->channel[c].bAdr == 0x18 || dma->channel[c].bAdr == 0x19)) {
      uint32_t start_w = vram_word;
      uint32_t end_w = vram_word + (sz >> 1);
      if (start_w < 0x5800u && end_w > 0x5400u) {
        stats->slot1_dma_count++;
        stats->slot1_last_src = src24;
        stats->slot1_last_pc = op_pc;
      }
      if (start_w < 0x6000u && end_w > 0x5800u) {
        stats->slot3_dma_count++;
        stats->slot3_last_src = src24;
        stats->slot3_last_pc = op_pc;
      }
      if (snes->ppu->vramIncrement == 1) {
        vram_word = (uint16_t)((vram_word + (sz >> 1)) & 0x7FFFu);
      }
    }
    GauntletDmaEvent* ev = &ctx->dma_log[ctx->dma_log_head];
    ev->frame = snes->frames;
    ev->vpos = snes->vPos;
    ev->in_vblank = in_vblank_phase ? 1 : 0;
    ev->channel = (uint8_t)c;
    ev->b_adr = dma->channel[c].bAdr;
    ev->mode = dma->channel[c].mode;
    ev->reserved[0] = 0;
    ev->reserved[1] = 0;
    ev->src_addr24 = src24;
    ev->dst_vram_word = snes->ppu->vramPointer;
    ev->pad16 = 0;
    ev->size = sz;
    ev->pc24 = op_pc;
    ctx->dma_log_head = (ctx->dma_log_head + 1u) % GAUNTLET_DMA_LOG_CAP;
    ctx->dma_log_total++;
  }
}

GauntletContext* gauntlet_create(void) {
  GauntletContext* ctx = (GauntletContext*)calloc(1, sizeof(GauntletContext));
  if (!ctx) return NULL;
  ctx->snes = snes_init();
  if (!ctx->snes) {
    free(ctx);
    return NULL;
  }
  ctx->raw_pixels = (uint8_t*)calloc(512u * 480u * 4u, 1);
  if (!ctx->raw_pixels) {
    snes_free(ctx->snes);
    free(ctx);
    return NULL;
  }
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  ctx->nmi_vector = 0x80C9;
  return ctx;
}

void gauntlet_destroy(GauntletContext* ctx) {
  if (!ctx) return;
  if (ctx->snes) snes_free(ctx->snes);
  if (ctx->raw_pixels) free(ctx->raw_pixels);
  free(ctx);
}

int gauntlet_load_rom(GauntletContext* ctx, const uint8_t* data, int length) {
  if (!ctx || !ctx->snes || !data || length <= 0) return 0;
  if (!snes_loadRom(ctx->snes, data, length)) return 0;
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  uint8_t lo = snes_read(ctx->snes, 0x00FFEA);
  uint8_t hi = snes_read(ctx->snes, 0x00FFEB);
  ctx->nmi_vector = (uint16_t)lo | ((uint16_t)hi << 8);
  ctx->dma_log_total = 0;
  ctx->dma_log_head = 0;
  ctx->pc_trail_total = 0;
  ctx->pc_trail_head = 0;
  uint32_t banks = ((uint32_t)length + 0x7FFFu) / 0x8000u;
  ctx->rom_bank_count = banks > 128u ? 128u : banks;
  return 1;
}

void gauntlet_reset(GauntletContext* ctx, int hard) {
  if (!ctx || !ctx->snes) return;
  snes_reset(ctx->snes, hard != 0);
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  ctx->dma_log_total = 0;
  ctx->dma_log_head = 0;
  ctx->pc_trail_total = 0;
  ctx->pc_trail_head = 0;
}

int gauntlet_load_sram(GauntletContext* ctx, const uint8_t* data, int size) {
  if (!ctx || !ctx->snes || !data || size <= 0) return 0;
  return snes_loadBattery(ctx->snes, (uint8_t*)data, size) ? 1 : 0;
}

int gauntlet_save_sram(GauntletContext* ctx, uint8_t* out_data, int max_size) {
  if (!ctx || !ctx->snes) return 0;
  int needed = snes_saveBattery(ctx->snes, NULL);
  if (!out_data) return needed;
  if (needed <= 0 || max_size < needed) return 0;
  return snes_saveBattery(ctx->snes, out_data) ? needed : 0;
}

int gauntlet_state_size(GauntletContext* ctx) {
  if (!ctx || !ctx->snes) return 0;
  return snes_saveState(ctx->snes, NULL);
}

int gauntlet_save_state(GauntletContext* ctx, uint8_t* out_data, int max_size) {
  if (!ctx || !ctx->snes || !out_data) return 0;
  int needed = snes_saveState(ctx->snes, NULL);
  if (needed <= 0 || max_size < needed) return 0;
  return snes_saveState(ctx->snes, out_data);
}

int gauntlet_load_state(GauntletContext* ctx, const uint8_t* data, int size) {
  if (!ctx || !ctx->snes || !data || size <= 0) return 0;
  bool ok = snes_loadState(ctx->snes, (uint8_t*)data, size);
  if (ok) snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  return ok ? 1 : 0;
}

void gauntlet_set_button(GauntletContext* ctx, int player, int button, int pressed) {
  if (!ctx || !ctx->snes) return;
  snes_setButtonState(ctx->snes, player, button, pressed != 0);
}

void gauntlet_set_buttons_mask(GauntletContext* ctx, int player, uint16_t mask) {
  if (!ctx || !ctx->snes) return;
  Input* inp = (player == 2) ? ctx->snes->input2 : ctx->snes->input1;
  if (inp) inp->currentState = mask;
}

void gauntlet_run_frame(GauntletContext* ctx, GauntletFrameStats* out_stats) {
  if (!ctx || !ctx->snes) return;
  Snes* snes = ctx->snes;
  GauntletFrameStats stats;
  memset(&stats, 0, sizeof(stats));
  ctx->oam_alloc_n = 0;

  uint64_t start_cycles = snes->cycles;
  bool nmi_entered = false;
  bool in_nmi_handler = false;
  bool dma_counted = false;
  uint16_t nmi_entry_sp = 0;
  uint64_t nmi_start_cycles = 0;
  bool active_idle_reached = false;
  uint64_t active_start_cycles = 0;
  uint8_t line_sampled[225];
  memset(line_sampled, 0, sizeof(line_sampled));

  /* Phase 1: finish current VBlank (runs NMI handler for previous frame) */
  while (snes->inVblank) {
    uint32_t op_pc = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;
    if (!nmi_entered && snes->cpu->k == 0 && snes->cpu->pc == ctx->nmi_vector) {
      nmi_entered = true;
      stats.nmi_sampled = 1;
      in_nmi_handler = true;
      nmi_entry_sp = snes->cpu->sp;
      nmi_start_cycles = snes->cycles;
      stats.lag_byte_at_nmi = snes->ram[0x12];
      stats.lag_frame = (stats.lag_byte_at_nmi != 0) ? 1 : 0;
    }

    check_opcode_tripwires(ctx, &stats, op_pc, false);
    cpu_runOpcode(snes->cpu);

    if (snes->dma->dmaState == 1) {
      if (!dma_counted) {
        record_dma_trigger(ctx, &stats, op_pc, true);
        dma_counted = true;
      }
    } else {
      dma_counted = false;
    }

    if (in_nmi_handler && snes->cpu->sp >= (uint16_t)(nmi_entry_sp + 4)) {
      in_nmi_handler = false;
      stats.vblank_end_vpos = snes->inVblank ? snes->vPos : (uint16_t)(262 + snes->vPos);
      stats.vblank_end_hpos = snes->hPos;
      stats.nmi_mc = snes->cycles - nmi_start_cycles;
    }
  }

  /* Phase 2: run active scanlines 0..224 until next VBlank */
  active_start_cycles = snes->cycles;
  uint32_t frame = snes->frames;
  while (!snes->inVblank && frame == snes->frames) {
    uint32_t op_pc = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;
    bool was_fb = snes->ppu->forcedBlank;
    uint16_t pre_vpos = snes->vPos;
    uint16_t pre_hpos = snes->hPos;

    check_opcode_tripwires(ctx, &stats, op_pc, true);
    cpu_runOpcode(snes->cpu);

    if (in_nmi_handler && snes->cpu->sp >= (uint16_t)(nmi_entry_sp + 4)) {
      in_nmi_handler = false;
      stats.vblank_end_vpos = (uint16_t)(262 + snes->vPos);
      stats.vblank_end_hpos = snes->hPos;
      stats.nmi_mc = snes->cycles - nmi_start_cycles;
    }

    if (snes->dma->dmaState == 1) {
      if (!dma_counted) {
        record_dma_trigger(ctx, &stats, op_pc, snes->inVblank);
        dma_counted = true;
      }
    } else {
      dma_counted = false;
    }

    if (!snes->inVblank && snes->vPos >= 1 && snes->vPos <= 224) {
      if (!was_fb && snes->ppu->forcedBlank && stats.forced_blank_pc == 0) {
        stats.forced_blank_pc = op_pc;
        stats.forced_blank_vpos = snes->vPos;
      }
    }

    /* Sample line forced-blank status when crossing hPos 512 (ppu_runLine) */
    uint16_t cur_vpos = snes->inVblank ? 225 : snes->vPos;
    for (int ln = (int)(pre_vpos > 0 ? pre_vpos : 1); ln <= 224 && ln <= (int)cur_vpos; ln++) {
      if (line_sampled[ln]) continue;
      bool passed = (ln < (int)cur_vpos) || (ln == (int)cur_vpos && snes->hPos >= 512);
      if (passed) {
        line_sampled[ln] = 1;
        bool fb_at_line = (ln == (int)cur_vpos && snes->hPos >= 512)
                              ? snes->ppu->forcedBlank
                              : ((ln == (int)pre_vpos && pre_hpos < 512) ? was_fb : snes->ppu->forcedBlank);
        if (fb_at_line) {
          stats.midframe_forced_blank_lines++;
          if (stats.forced_blank_vpos == 0) {
            stats.forced_blank_vpos = (uint16_t)ln;
          }
        }
      }
    }

    /* Track active_mc up to ALTTP main wait loop ($00:8034..$00:8037 with $12 == 0) */
    if (!active_idle_reached) {
      if (!in_nmi_handler && snes->cpu->k == 0 &&
          (snes->cpu->pc == 0x8034 || snes->cpu->pc == 0x8036) &&
          snes->ram[0x12] == 0) {
        stats.active_mc = snes->cycles - active_start_cycles;
        active_idle_reached = true;
      }
    }
  }

  if (!active_idle_reached) {
    stats.active_mc = snes->cycles - active_start_cycles;
  }
  if (in_nmi_handler) {
    stats.vblank_end_vpos = 500; /* NMI did not finish within the frame */
    stats.vblank_end_hpos = snes->hPos;
    stats.nmi_mc = snes->cycles - nmi_start_cycles;
  }

  int catchup = (int)snes->apuCatchupCycles;
  if (catchup > 0) {
    int ran = apu_runCycles(snes->apu, catchup);
    snes->apuCatchupCycles -= (double)ran;
  }

  stats.frame_index = snes->frames;
  stats.total_mc = snes->cycles - start_cycles;
  stats.brightness = snes->ppu->brightness & 0x0Fu;
  stats.forced_blank = snes->ppu->forcedBlank ? 1 : 0;
  stats.inidisp_end = (uint8_t)((stats.forced_blank ? 0x80 : 0) | stats.brightness);
  stats.cgadsub = pack_cgadsub(snes->ppu);
  stats.cgwsel = pack_cgwsel(snes->ppu);
  stats.tm = pack_layers(snes->ppu, false);
  stats.ts = pack_layers(snes->ppu, true);
  stats.ppu_mode = snes->ppu->mode;
  stats.mosaic_size = snes->ppu->mosaicSize;
  for (int i = 0; i < 4; i++) {
    if (snes->ppu->bgLayer[i].mosaicEnabled) stats.mosaic_layers |= 1u << i;
  }
  stats.fast_mem = snes->fastMem ? 1 : 0;
  stats.range_over = snes->ppu->rangeOver ? 1 : 0;
  stats.time_over = snes->ppu->timeOver ? 1 : 0;
  stats.end_pc = ((uint32_t)snes->cpu->k << 16) | snes->cpu->pc;

  if (out_stats) *out_stats = stats;
}

int gauntlet_run_frames(GauntletContext* ctx, int count, GauntletFrameStats* out_stats_array) {
  if (!ctx || !ctx->snes || count <= 0) return 0;
  for (int i = 0; i < count; i++) {
    GauntletFrameStats* dst = out_stats_array ? &out_stats_array[i] : NULL;
    gauntlet_run_frame(ctx, dst);
  }
  return count;
}

void gauntlet_get_pixels_rgba(GauntletContext* ctx, uint8_t* out_rgba_256x224) {
  if (!ctx || !ctx->snes || !out_rgba_256x224) return;
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  snes_setPixels(ctx->snes, ctx->raw_pixels);
  int y_base = ctx->snes->ppu->frameOverscan ? 2 : 16;
  for (int y = 0; y < 224; y++) {
    const uint8_t* src_row = ctx->raw_pixels + (size_t)(y * 2 + y_base) * 2048u;
    uint8_t* dst_row = out_rgba_256x224 + (size_t)y * 256u * 4u;
    for (int x = 0; x < 256; x++) {
      const uint8_t* sp = src_row + x * 8;
      dst_row[x * 4 + 0] = sp[6]; /* R */
      dst_row[x * 4 + 1] = sp[5]; /* G */
      dst_row[x * 4 + 2] = sp[4]; /* B */
      dst_row[x * 4 + 3] = 255;   /* A */
    }
  }
}

void gauntlet_get_pixels_xrgb(GauntletContext* ctx, uint8_t* out_xrgb_256x224) {
  if (!ctx || !ctx->snes || !out_xrgb_256x224) return;
  snes_setPixelFormat(ctx->snes, pixelFormatXRGB);
  snes_setPixels(ctx->snes, ctx->raw_pixels);
  int y_base = ctx->snes->ppu->frameOverscan ? 2 : 16;
  for (int y = 0; y < 224; y++) {
    const uint8_t* src_row = ctx->raw_pixels + (size_t)(y * 2 + y_base) * 2048u;
    uint8_t* dst_row = out_xrgb_256x224 + (size_t)y * 256u * 4u;
    for (int x = 0; x < 256; x++) {
      const uint8_t* sp = src_row + x * 8;
      dst_row[x * 4 + 0] = sp[4]; /* B */
      dst_row[x * 4 + 1] = sp[5]; /* G */
      dst_row[x * 4 + 2] = sp[6]; /* R */
      dst_row[x * 4 + 3] = 0;     /* X */
    }
  }
}

uint8_t* gauntlet_wram_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes) ? ctx->snes->ram : NULL;
}

uint16_t* gauntlet_vram_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->ppu) ? ctx->snes->ppu->vram : NULL;
}

uint16_t* gauntlet_oam_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->ppu) ? ctx->snes->ppu->oam : NULL;
}

uint8_t* gauntlet_high_oam_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->ppu) ? ctx->snes->ppu->highOam : NULL;
}

uint16_t* gauntlet_cgram_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->ppu) ? ctx->snes->ppu->cgram : NULL;
}

const uint8_t* gauntlet_rom_ptr(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->cart) ? ctx->snes->cart->rom : NULL;
}

uint32_t gauntlet_rom_size(GauntletContext* ctx) {
  return (ctx && ctx->snes && ctx->snes->cart) ? ctx->snes->cart->romSize : 0;
}

uint8_t gauntlet_read_wram8(GauntletContext* ctx, uint32_t addr) {
  if (!ctx || !ctx->snes) return 0;
  uint32_t off = addr & 0x1FFFFu;
  if ((addr >> 16) == 0x7E) off = addr & 0xFFFFu;
  else if ((addr >> 16) == 0x7F) off = 0x10000u | (addr & 0xFFFFu);
  return ctx->snes->ram[off];
}

uint16_t gauntlet_read_wram16(GauntletContext* ctx, uint32_t addr) {
  uint8_t lo = gauntlet_read_wram8(ctx, addr);
  uint8_t hi = gauntlet_read_wram8(ctx, addr + 1u);
  return (uint16_t)lo | ((uint16_t)hi << 8);
}

void gauntlet_write_wram8(GauntletContext* ctx, uint32_t addr, uint8_t val) {
  if (!ctx || !ctx->snes) return;
  uint32_t off = addr & 0x1FFFFu;
  if ((addr >> 16) == 0x7E) off = addr & 0xFFFFu;
  else if ((addr >> 16) == 0x7F) off = 0x10000u | (addr & 0xFFFFu);
  ctx->snes->ram[off] = val;
}

void gauntlet_write_wram16(GauntletContext* ctx, uint32_t addr, uint16_t val) {
  gauntlet_write_wram8(ctx, addr, (uint8_t)(val & 0xFFu));
  gauntlet_write_wram8(ctx, addr + 1u, (uint8_t)((val >> 8) & 0xFFu));
}

uint8_t gauntlet_read_bus8(GauntletContext* ctx, uint32_t addr24) {
  if (!ctx || !ctx->snes) return 0;
  return snes_read(ctx->snes, addr24);
}

void gauntlet_write_bus8(GauntletContext* ctx, uint32_t addr24, uint8_t val) {
  if (!ctx || !ctx->snes) return;
  snes_write(ctx->snes, addr24, val);
}

void gauntlet_get_ppu_snapshot(GauntletContext* ctx, GauntletPpuSnapshot* out_ppu) {
  if (!ctx || !ctx->snes || !ctx->snes->ppu || !out_ppu) return;
  const Ppu* ppu = ctx->snes->ppu;
  memset(out_ppu, 0, sizeof(*out_ppu));
  out_ppu->obj_tile_adr1 = ppu->objTileAdr1;
  out_ppu->obj_tile_adr2 = ppu->objTileAdr2;
  for (int i = 0; i < 4; i++) {
    out_ppu->bg_tilemap_adr[i] = ppu->bgLayer[i].tilemapAdr;
    out_ppu->bg_tile_adr[i] = ppu->bgLayer[i].tileAdr;
    out_ppu->bg_hscroll[i] = ppu->bgLayer[i].hScroll;
    out_ppu->bg_vscroll[i] = ppu->bgLayer[i].vScroll;
  }
  out_ppu->brightness = ppu->brightness & 0x0Fu;
  out_ppu->forced_blank = ppu->forcedBlank ? 1 : 0;
  out_ppu->inidisp = (uint8_t)((out_ppu->forced_blank ? 0x80 : 0) | out_ppu->brightness);
  out_ppu->obj_size = ppu->objSize;
  out_ppu->obj_priority = ppu->objPriority ? 1 : 0;
  out_ppu->mode = ppu->mode;
  out_ppu->bg3_priority = ppu->bg3priority ? 1 : 0;
  out_ppu->tm = pack_layers(ppu, false);
  out_ppu->ts = pack_layers(ppu, true);
  out_ppu->tmw = pack_layer_windows(ppu, false);
  out_ppu->tsw = pack_layer_windows(ppu, true);
  out_ppu->cgwsel = pack_cgwsel(ppu);
  out_ppu->cgadsub = pack_cgadsub(ppu);
  out_ppu->fixed_r = ppu->fixedColorR;
  out_ppu->fixed_g = ppu->fixedColorG;
  out_ppu->fixed_b = ppu->fixedColorB;
  out_ppu->overscan = ppu->overscan ? 1 : 0;
  out_ppu->interlace = ppu->interlace ? 1 : 0;
  out_ppu->range_over = ppu->rangeOver ? 1 : 0;
  out_ppu->time_over = ppu->timeOver ? 1 : 0;
}

void gauntlet_get_cpu_state(GauntletContext* ctx, GauntletCpuState* out_cpu) {
  if (!ctx || !ctx->snes || !ctx->snes->cpu || !out_cpu) return;
  const Cpu* c = ctx->snes->cpu;
  out_cpu->a = c->a;
  out_cpu->x = c->x;
  out_cpu->y = c->y;
  out_cpu->sp = c->sp;
  out_cpu->pc = c->pc;
  out_cpu->dp = c->dp;
  out_cpu->k = c->k;
  out_cpu->db = c->db;
  out_cpu->mf = c->mf ? 1 : 0;
  out_cpu->xf = c->xf ? 1 : 0;
  out_cpu->e = c->e ? 1 : 0;
  out_cpu->waiting = c->waiting ? 1 : 0;
  out_cpu->stopped = c->stopped ? 1 : 0;
  out_cpu->fast_mem = ctx->snes->fastMem ? 1 : 0;
  out_cpu->frame_count = ctx->snes->frames;
  out_cpu->cycles = ctx->snes->cycles;
}

int gauntlet_get_dma_log(
    GauntletContext* ctx,
    GauntletDmaEvent* out_events,
    int max_events,
    uint32_t* out_total_count) {
  if (!ctx) return 0;
  if (out_total_count) *out_total_count = ctx->dma_log_total;
  if (!out_events || max_events <= 0) return 0;
  uint32_t avail = ctx->dma_log_total < GAUNTLET_DMA_LOG_CAP
                       ? ctx->dma_log_total
                       : GAUNTLET_DMA_LOG_CAP;
  uint32_t n = (uint32_t)max_events < avail ? (uint32_t)max_events : avail;
  uint32_t start = (ctx->dma_log_head + GAUNTLET_DMA_LOG_CAP - n) % GAUNTLET_DMA_LOG_CAP;
  for (uint32_t i = 0; i < n; i++) {
    out_events[i] = ctx->dma_log[(start + i) % GAUNTLET_DMA_LOG_CAP];
  }
  return (int)n;
}

int gauntlet_get_pc_trail(
    GauntletContext* ctx,
    uint32_t* out_pcs,
    int max_pcs,
    uint32_t* out_total_count) {
  if (!ctx) return 0;
  if (out_total_count) *out_total_count = ctx->pc_trail_total;
  if (!out_pcs || max_pcs <= 0) return 0;
  uint32_t avail = ctx->pc_trail_total < GAUNTLET_PC_TRAIL_CAP
                       ? ctx->pc_trail_total
                       : GAUNTLET_PC_TRAIL_CAP;
  uint32_t n = (uint32_t)max_pcs < avail ? (uint32_t)max_pcs : avail;
  uint32_t start = (ctx->pc_trail_head + GAUNTLET_PC_TRAIL_CAP - n) & (GAUNTLET_PC_TRAIL_CAP - 1u);
  for (uint32_t i = 0; i < n; i++) {
    out_pcs[i] = ctx->pc_trail[(start + i) & (GAUNTLET_PC_TRAIL_CAP - 1u)];
  }
  return (int)n;
}

/* Test entry point: call one long routine (e.g. Sprite_ExecuteSingle_long $0684DA) on the
   loaded ROM with the per-opcode OAM tripwires active, outside the frame loop. WRAM is
   whatever the caller wrote. Native mode, M/X 8-bit, D=0, the RTL frame at $01FD-$01FF
   (S=$01FC), NMI/IRQ masked for the call. Returns the opcode count, or -1 when the routine did not RTL within max_ops. */
int gauntlet_debug_call_long(GauntletContext* ctx, uint32_t pc24, uint16_t x, uint8_t db, int max_ops,
                             GauntletFrameStats* out_stats) {
  if (!ctx || !ctx->snes || !out_stats || max_ops <= 0) return -1;
  Snes* snes = ctx->snes;
  Cpu* cpu = snes->cpu;
  const uint32_t sentinel = 0x6FFFFFu; /* RTL lands here; never executed */
  bool nmi = snes->nmiEnabled, hirq = snes->hIrqEnabled, virq = snes->vIrqEnabled;
  snes->nmiEnabled = snes->hIrqEnabled = snes->vIrqEnabled = false;
  cpu->e = false;
  cpu->mf = cpu->xf = true;
  cpu->i = true;
  cpu->d = false;
  cpu->waiting = cpu->stopped = false;
  cpu->irqWanted = cpu->nmiWanted = cpu->intWanted = cpu->resetWanted = false;
  cpu->dp = 0;
  cpu->db = db;
  cpu->a = 0;
  cpu->x = x;
  cpu->y = 0;
  snes->ram[0x01FF] = (uint8_t)(sentinel >> 16);
  snes->ram[0x01FE] = (uint8_t)(((sentinel & 0xFFFFu) - 1u) >> 8);
  snes->ram[0x01FD] = (uint8_t)((sentinel & 0xFFFFu) - 1u);
  cpu->sp = 0x01FC;
  cpu->k = (uint8_t)(pc24 >> 16);
  cpu->pc = (uint16_t)(pc24 & 0xFFFFu);
  memset(out_stats, 0, sizeof(*out_stats));
  ctx->oam_alloc_n = 0;
  ctx->oam_alloc_pending_valid = 0;
  int ops = 0;
  for (; ops < max_ops; ops++) {
    uint32_t op_pc = ((uint32_t)cpu->k << 16) | cpu->pc;
    if (op_pc == sentinel) break;
    check_opcode_tripwires(ctx, out_stats, op_pc, false);
    cpu_runOpcode(cpu);
  }
  snes->nmiEnabled = nmi;
  snes->hIrqEnabled = hirq;
  snes->vIrqEnabled = virq;
  return ops < max_ops ? ops : -1;
}
