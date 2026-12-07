-- Oracle of Secrets Mesen2-OOS Runtime Tripwires
-- Loaded automatically by Scripts/Agents/native_session.py (default on; --no-tripwires to opt out)
-- or standalone via Mesen2-OOS `--lua Scripts/Lua/tripwires.lua`.
--
-- Monitors every frame for:
--   1. lag          : NMI fired since previous endFrame while $7E001A failed to advance
--   2. lag_streak   : Consecutive lag frames >= lag_streak_threshold
--   3. module_zero  : $7E0010 == 0x00 after leaving title (unexpected softlock/jump to init)
--   4. oam_bounds   : Active/visible OAM entry outside 0..255 x 24..216
--   5. oam_overflow : ALTTP OAM Region B ($7E0FE2 > $0200) or Region C ($7E0FE4 > $0030) overflow
--   6. black_screen : Forced blank / zero brightness held outside normal transitions/exempt modules
--   7. stuck        : Stalled transition ($7E0011 ~= 0 unchanged for >= 180 frames); settled D-pad
--                     stall detection is opt-in via cfg.stuck_input = true
--   8. midframe_forced_blank   : $2100 INIDISP bit 7 set during scanlines 1..224 while playable & lit
--   9. active_display_ppu_dma  : $420B MDMAEN DMA to $2104/$2118/$2119/$2122 during scanlines 1..224 while unblanked
--  10. active_display_ppu_write: Direct CPU write to $2104/$2118/$2119/$2122 during scanlines 1..224 while unblanked
--
-- Hit caps:
--   * max_hits_per_rule (default 3) and max_hits_total (default 12) cap PNG + .mss capture per run.
--     After reaching a cap, hits continue counting in memory and write one final JSONL summary
--     row per suppressed rule (with suppressed_count) on script end / flush_summary().
--     Script end is only reached when Mesen unloads the script; a session that is torn down by
--     killing the process never gets there, so the same rows are also kept current in
--     tripwires_summary.json (rewritten on every suppressed hit).
--
-- False-positive filtering notes (transitions & menus):
--   * Transitions ($7E0011 ~= 0): Room scrolls, mosaic fades, and DMA bursts routinely skip an NMI
--     update, darken the screen via INIDISP, and sweep OAM sprites across overscan edges.
--     Single-frame `lag` is also held back for module_settle_frames (default 8) after any
--     $7E0010/$7E0011 change: the first overworld frame after a file load ran long once in the
--     2026-12-07 live proof (frame 1638, spotlight still opening, $7E0011 already 0).
--     Single-frame `lag` and short `black_screen` fades (< transition_black_screen_frames) are
--     suppressed when $7E0011 ~= 0, while `oam_bounds` only checks settled frames ($7E0011 == 0).
--     A hung transition ($7E0011 ~= 0 unchanged past transition_stuck_frames) still triggers `stuck`.
--   * Menus / File Select / Cutscenes ($7E0010 in {0x00..0x04, 0x0E, 0x14, 0x1A}): HUD curtains,
--     subscreen overlays, and message boxes place sprites in Y < 24 or Y > 216 and pause Link
--     movement; `oam_bounds` and input `stuck` are gated to settled playable modules {0x07, 0x09, 0x0B}.
--   * ALTTP parked OAM slots: Inactive hardware OAM slots are parked at Y >= 0xF0 (240..255) and
--     often X MSB = 1; these hidden slots are ignored by `oam_bounds`.
--
-- Mesen2-OOS C++ constraints respected here:
--   * emu.createSavestate() ONLY works inside emu.callbackType.exec for cpuType.snes. Hits detected
--     in endFrame capture screenshot + JSONL immediately and arm a one-shot exec callback to write
--     the `.mss` savestate + `.mss.sha256.json` sidecar (compatible with Scripts/QA/savestate_guard.py).
--   * `io` / `os` require ScriptAllowIoOsAccess or a bridge script name prefix ("mesen_socket_bridge*"
--     / "mesen_live_bridge*"). When `io` is unavailable, hits still emit structured JSON via emu.log().

local cfg = _G.OOS_TRIPWIRE_CONFIG or {}

local function env_or(name, default)
  if os and os.getenv then
    local val = os.getenv(name)
    if val ~= nil and val ~= "" then
      return val
    end
  end
  return default
end

local function resolve_out_dir()
  local dir = cfg.out_dir or env_or("OOS_NATIVE_TRIPWIRE_DIR", nil)
  if (not dir or dir == "") and emu and emu.getScriptDataFolder then
    dir = emu.getScriptDataFolder()
  end
  if not dir or dir == "" then
    dir = "."
  end
  return dir
end

local OUT_DIR = resolve_out_dir()
local INSTANCE_ID = tostring(cfg.instance_id or env_or("OOS_NATIVE_SESSION_INSTANCE", "mesen"))
local ROM_SHA256 = cfg.rom_sha256 or env_or("OOS_TRIPWIRE_ROM_SHA256", "")

local THRESHOLDS = {
  warmup_frames = tonumber(cfg.warmup_frames) or 120,
  lag_streak_frames = tonumber(cfg.lag_streak_frames) or 4,
  module_settle_frames = tonumber(cfg.module_settle_frames) or 8,
  black_screen_frames = tonumber(cfg.black_screen_frames) or 12,
  transition_black_screen_frames = tonumber(cfg.transition_black_screen_frames) or 45,
  stuck_frames = tonumber(cfg.stuck_frames) or 120,
  transition_stuck_frames = tonumber(cfg.transition_stuck_frames) or 180,
  stuck_input = (cfg.stuck_input == true),
  rule_cooldown_frames = tonumber(cfg.rule_cooldown_frames) or 60,
  max_hits_per_rule = tonumber(cfg.max_hits_per_rule) or 3,
  max_hits_total = tonumber(cfg.max_hits_total) or 12,
  oam_x_min = tonumber(cfg.oam_x_min) or 0,
  oam_x_max = tonumber(cfg.oam_x_max) or 255,
  oam_y_min = tonumber(cfg.oam_y_min) or 24,
  oam_y_max = tonumber(cfg.oam_y_max) or 216,
}

-- Vanilla ALTTP / OoS Module_MainRouting ($008061..$00807C, usdasm/bank_00.asm:87-120)
-- defines modules 0x00..0x1B; values above 0x1B are uninitialized/garbage WRAM.
local MAX_VALID_MODULE = 0x1B

local PLAYABLE_MODULES = {
  [0x07] = true, -- Module07_Underworld (dungeon, #_008068)
  [0x09] = true, -- Module09_Overworld (overworld, #_00806A)
  [0x0B] = true, -- Module0B_OverworldSpecial (special overworld, #_00806C)
}

-- Gameplay-family modules (usdasm/bank_00.asm:94-120, Pool Module_MainRouting):
-- playable gameplay (0x07/0x09/0x0B), interface/menu (0x0E), and transitions between them.
-- Excludes 0x00..0x05 (intro/file select/load), 0x0C..0x0D (cutscenes), 0x12..0x14
-- (game over/pendant/attract), and 0x16..0x1B (crystal/save-quit/ganon/triforce/credits/spawn).
local GAMEPLAY_FAMILY_MODULES = {
  [0x06] = true, -- Module06_UnderworldLoad (#_008067)
  [0x07] = true, -- Module07_Underworld (#_008068)
  [0x08] = true, -- Module08_OverworldLoad (#_008069)
  [0x09] = true, -- Module09_Overworld (#_00806A)
  [0x0A] = true, -- Module0A_OverworldSpecialLoad (#_00806B)
  [0x0B] = true, -- Module0B_OverworldSpecial (#_00806C)
  [0x0E] = true, -- Module0E_Interface (#_00806F)
  [0x0F] = true, -- Module0F_SpotlightClose (#_008070)
  [0x10] = true, -- Module10_SpotlightOpen (#_008071)
  [0x11] = true, -- Module11_UnderworldFallingEntrance (#_008072)
  [0x15] = true, -- Module15_MirrorWarpFromAga (#_008076)
}

local BLACK_SCREEN_EXEMPT_MODULES = {
  [0x00] = true, -- Logo / Triforce / Init
  [0x14] = true, -- Attract / spotlight cutscene
  [0x1A] = true, -- Ending / credits
}

local WRAM = {
  MODULE = 0x7E0010,
  SUBMODULE = 0x7E0011,
  INIDISPQ = 0x7E0013,
  FRAME_1A = 0x7E001A,
  INDOORS = 0x7E001B,
  LINK_Y = 0x7E0020,
  LINK_X = 0x7E0022,
  AREA = 0x7E008A,
  ROOM = 0x7E00A0,
  OAM_REGION_B_CURSOR = 0x7E0FE2,
  OAM_REGION_C_CURSOR = 0x7E0FE4,
}

local state = {
  frame_index = 0,
  session_frames = 0,
  nmi_count = 0,
  nmi_fired_this_frame = false,
  prev_1a = nil,
  lag_streak = 0,
  last_modsub_key = nil,
  frames_since_modsub_change = 0,
  seen_playable = false,
  seen_non_blank = false,
  black_streak = 0,
  stuck_frames = 0,
  transition_stuck_frames = 0,
  last_pos_key = nil,
  last_transition_key = nil,
  hit_count = 0,
  rule_hits = {},
  suppressed_counts = {},
  last_suppressed_ctx = {},
  summary_emitted = {},
  last_hit_frame = {},
  dir_created = false,
  pending_savestates = {},
  exec_cb_ref = nil,
  forced_blank_live = true,
  pending_ppu_events = {},
}

local PPU_MEM_PORTS = {
  [0x04] = "OAMDATA",
  [0x18] = "VMDATAL",
  [0x19] = "VMDATAH",
  [0x22] = "CGDATA",
}

local function json_escape(s)
  s = tostring(s or "")
  s = s:gsub("\\", "\\\\")
  s = s:gsub('"', '\\"')
  s = s:gsub("\n", "\\n")
  s = s:gsub("\r", "\\r")
  s = s:gsub("\t", "\\t")
  return s
end

local function json_value(v)
  local t = type(v)
  if v == nil then
    return "null"
  elseif t == "boolean" then
    return v and "true" or "false"
  elseif t == "number" then
    return tostring(v)
  elseif t == "table" then
    local is_array = (#v > 0)
    local parts = {}
    if is_array then
      for i = 1, #v do
        parts[#parts + 1] = json_value(v[i])
      end
      return "[" .. table.concat(parts, ",") .. "]"
    else
      local keys = {}
      for k in pairs(v) do
        keys[#keys + 1] = tostring(k)
      end
      table.sort(keys)
      for _, k in ipairs(keys) do
        parts[#parts + 1] = '"' .. json_escape(k) .. '":' .. json_value(v[k])
      end
      return "{" .. table.concat(parts, ",") .. "}"
    end
  end
  return '"' .. json_escape(v) .. '"'
end

local function ensure_out_dir()
  if state.dir_created then
    return true
  end
  if os and os.execute and OUT_DIR ~= "." then
    os.execute('mkdir -p "' .. OUT_DIR:gsub('"', '\\"') .. '"')
  end
  state.dir_created = true
  return true
end

local function write_binary_file(path, data)
  if not io or not io.open or not data then
    return false
  end
  ensure_out_dir()
  local f = io.open(path, "wb")
  if not f then
    return false
  end
  f:write(data)
  f:close()
  return true
end

local function append_line(path, line)
  if not io or not io.open then
    return false
  end
  ensure_out_dir()
  local f = io.open(path, "a")
  if not f then
    return false
  end
  f:write(line .. "\n")
  f:close()
  return true
end

local function write_text_file(path, text)
  if not io or not io.open then
    return false
  end
  ensure_out_dir()
  local f = io.open(path, "w")
  if not f then
    return false
  end
  f:write(text)
  f:close()
  return true
end

local function read_u8(addr)
  return emu.read(addr, emu.memType.snesMemory)
end

local function read_u16(addr)
  return read_u8(addr) + (read_u8(addr + 1) * 256)
end

local function get_rom_meta()
  local info = {}
  if emu and emu.getRomInfo then
    local ok, res = pcall(emu.getRomInfo)
    if ok and type(res) == "table" then
      info = res
    end
  end
  local sha1 = info.fileSha1Hash or ""
  return {
    name = info.name or "",
    path = info.path or "",
    rom_sha1 = sha1,
    rom_sha256 = ROM_SHA256,
    rom_sha = (ROM_SHA256 ~= "" and ROM_SHA256) or sha1,
  }
end

local function inspect_screen(emu_state)
  local ppu = (emu_state and emu_state.ppu) or {}
  local forced_blank = ppu.forcedBlank
  local brightness = ppu.screenBrightness
  if forced_blank == nil or brightness == nil then
    local inidisp = read_u8(WRAM.INIDISPQ)
    if forced_blank == nil then
      forced_blank = (inidisp >= 128)
    end
    if brightness == nil then
      brightness = inidisp % 16
    end
  end
  local is_black = forced_blank or (brightness == 0)
  return is_black, forced_blank, brightness
end

local function inspect_oam()
  local violations = {}
  local active_count = 0
  if not emu or not emu.memType or not emu.memType.snesSpriteRam then
    return active_count, violations
  end
  for i = 0, 127 do
    local base = i * 4
    local x_lo = emu.read(base, emu.memType.snesSpriteRam)
    local y = emu.read(base + 1, emu.memType.snesSpriteRam)
    local tile = emu.read(base + 2, emu.memType.snesSpriteRam)
    local props = emu.read(base + 3, emu.memType.snesSpriteRam)
    local hi_byte = emu.read(512 + math.floor(i / 4), emu.memType.snesSpriteRam)
    local shift_div = (2 ^ ((i % 4) * 2))
    local hi_bits = math.floor(hi_byte / shift_div) % 4
    local x_msb = hi_bits % 2
    local is_large = (math.floor(hi_bits / 2) % 2) == 1
    local x9 = x_lo + (x_msb * 256)

    -- ALTTP hides unused OAM slots at Y >= 0xE0 (typically 0xF0 = 240..255).
    local is_parked = (y >= 0xE0)
    if not is_parked then
      active_count = active_count + 1
      local y_out = (y < THRESHOLDS.oam_y_min) or (y > THRESHOLDS.oam_y_max)
      -- Sprites partially entering/leaving the left edge use 9-bit signed X in 496..511 (-16..-1).
      local x_out = (x9 > THRESHOLDS.oam_x_max) and (x9 < 496)
      if y_out or x_out then
        violations[#violations + 1] = {
          slot = i,
          x = (x9 >= 256) and (x9 - 512) or x9,
          x9 = x9,
          y = y,
          tile = tile,
          props = props,
          large = is_large,
        }
      end
    end
  end
  return active_count, violations
end

local function has_directional_input()
  if not emu or not emu.getInput then
    return false
  end
  local ok, inp = pcall(emu.getInput, 0)
  if not ok or type(inp) ~= "table" then
    return false
  end
  return (inp.up or inp.down or inp.left or inp.right) and true or false
end

local function finish_pending_savestate()
  local jobs = state.pending_savestates
  if not jobs or #jobs == 0 then
    return
  end
  state.pending_savestates = {}
  if not emu or not emu.createSavestate then
    return
  end
  local ok, raw = pcall(emu.createSavestate)
  if not ok or not raw or raw == "" then
    if emu and emu.log then
      emu.log("TRIPWIRE_SAVESTATE_ERR:" .. tostring(raw))
    end
    return
  end
  for _, job in ipairs(jobs) do
    if write_binary_file(job.savestate_path, raw) then
      local sidecar = {
        schema = "oos-tripwire-savestate-v1",
        rule = job.rule,
        frame = job.frame,
        room = job.room,
        area = job.area,
        module = job.module,
        sub = job.sub,
        rom_path = job.rom.path,
        rom_sha1 = job.rom.rom_sha1,
        rom_sha256 = job.rom.rom_sha256 ~= "" and job.rom.rom_sha256 or nil,
        savestate = job.savestate_path,
        screenshot = job.screenshot_path,
      }
      write_text_file(job.savestate_path .. ".sha256.json", json_value(sidecar) .. "\n")
    end
  end
end

local function disarm_exec_callback()
  if state.exec_cb_ref ~= nil and (#state.pending_savestates == 0) then
    if emu and emu.removeMemoryCallback and emu.callbackType then
      pcall(emu.removeMemoryCallback, state.exec_cb_ref, emu.callbackType.exec, 0x008000, 0xFFFFFF)
    end
    state.exec_cb_ref = nil
  end
end

local function arm_savestate_capture(job)
  state.pending_savestates[#state.pending_savestates + 1] = job
  if state.exec_cb_ref == nil and emu and emu.addMemoryCallback and emu.callbackType then
    state.exec_cb_ref = emu.addMemoryCallback(
      finish_pending_savestate,
      emu.callbackType.exec,
      0x008000,
      0xFFFFFF
    )
  end
end

local function flush_summary()
  local jsonl_path = OUT_DIR .. "/tripwires.jsonl"
  local rules = {}
  for rule, count in pairs(state.suppressed_counts) do
    if count and count > 0 and not state.summary_emitted[rule] then
      rules[#rules + 1] = rule
    end
  end
  table.sort(rules)
  if #rules == 0 then
    return 0
  end
  local rom = get_rom_meta()
  local written = 0
  for _, rule in ipairs(rules) do
    local suppressed = state.suppressed_counts[rule] or 0
    local emitted = state.rule_hits[rule] or 0
    local last_ctx = state.last_suppressed_ctx[rule] or {
      frame = state.frame_index,
      room = 0,
      area = 0,
      module = 0,
      sub = 0,
      reason = "",
    }
    local summary = {
      schema = "oos-tripwire-summary-v1",
      kind = "summary",
      instance = INSTANCE_ID,
      rule = rule,
      emitted_count = emitted,
      suppressed_count = suppressed,
      total_count = emitted + suppressed,
      max_hits_per_rule = THRESHOLDS.max_hits_per_rule,
      max_hits_total = THRESHOLDS.max_hits_total,
      frame = last_ctx.frame,
      room = string.format("0x%04X", last_ctx.room),
      room_id = last_ctx.room,
      area = string.format("0x%02X", last_ctx.area),
      area_id = last_ctx.area,
      module = string.format("0x%02X", last_ctx.module),
      sub = string.format("0x%02X", last_ctx.sub),
      reason = string.format("%s (%d suppressed after cap)", last_ctx.reason or rule, suppressed),
      rom_sha = rom.rom_sha,
      rom_sha1 = rom.rom_sha1,
      rom_sha256 = rom.rom_sha256,
      rom_path = rom.path,
    }
    local line = json_value(summary)
    append_line(jsonl_path, line)
    if emu and emu.log then
      emu.log("TRIPWIRE_SUMMARY:" .. line)
    end
    state.summary_emitted[rule] = true
    written = written + 1
  end
  return written
end

-- Mesen's socket LOADSCRIPT path never unloads a script and a killed process fires no
-- scriptEnded event, so the suppressed-hit totals are also kept in a small snapshot file that
-- is rewritten whenever a count changes. native_session.py folds it into tripwires.jsonl on close.
local function write_summary_snapshot()
  local rules = {}
  for rule, count in pairs(state.suppressed_counts) do
    if count and count > 0 then
      rules[#rules + 1] = rule
    end
  end
  table.sort(rules)
  if #rules == 0 then
    return false
  end
  local rom = get_rom_meta()
  local rows = {}
  for _, rule in ipairs(rules) do
    local suppressed = state.suppressed_counts[rule]
    local emitted = state.rule_hits[rule] or 0
    local c = state.last_suppressed_ctx[rule]
    rows[#rows + 1] = {
      schema = "oos-tripwire-summary-v1",
      kind = "summary",
      instance = INSTANCE_ID,
      rule = rule,
      emitted_count = emitted,
      suppressed_count = suppressed,
      total_count = emitted + suppressed,
      max_hits_per_rule = THRESHOLDS.max_hits_per_rule,
      max_hits_total = THRESHOLDS.max_hits_total,
      frame = c.frame,
      room = string.format("0x%04X", c.room),
      room_id = c.room,
      area = string.format("0x%02X", c.area),
      area_id = c.area,
      module = string.format("0x%02X", c.module),
      sub = string.format("0x%02X", c.sub),
      reason = string.format("%s (%d suppressed after cap)", c.reason or rule, suppressed),
      rom_sha = rom.rom_sha,
      rom_sha1 = rom.rom_sha1,
      rom_sha256 = rom.rom_sha256,
      rom_path = rom.path,
    }
  end
  return write_text_file(OUT_DIR .. "/tripwires_summary.json", json_value({
    schema = "oos-tripwire-summary-snapshot-v1",
    instance = INSTANCE_ID,
    hit_count = state.hit_count,
    summaries = rows,
  }) .. "\n")
end

local function emit_hit(rule, reason, ctx, detail)
  local prev_hit = state.last_hit_frame[rule]
  if prev_hit and (ctx.frame - prev_hit) < THRESHOLDS.rule_cooldown_frames then
    return
  end
  state.last_hit_frame[rule] = ctx.frame

  local rule_count = state.rule_hits[rule] or 0
  if rule_count >= THRESHOLDS.max_hits_per_rule or state.hit_count >= THRESHOLDS.max_hits_total then
    state.suppressed_counts[rule] = (state.suppressed_counts[rule] or 0) + 1
    state.last_suppressed_ctx[rule] = {
      frame = ctx.frame,
      room = ctx.room,
      area = ctx.area,
      module = ctx.module,
      sub = ctx.sub,
      reason = reason,
    }
    write_summary_snapshot()
    return
  end

  state.rule_hits[rule] = rule_count + 1
  state.hit_count = state.hit_count + 1

  local rom = get_rom_meta()
  local safe_rule = rule:gsub("[^%w_%-]", "_")
  local stem = string.format("%s/hit_%04d_f%d_%s", OUT_DIR, state.hit_count, ctx.frame, safe_rule)
  local png_path = stem .. ".png"
  local state_path = stem .. ".mss"
  local jsonl_path = OUT_DIR .. "/tripwires.jsonl"

  local saved_png = nil
  if emu and emu.takeScreenshot then
    local ok, png = pcall(emu.takeScreenshot)
    if ok and png and png ~= "" and write_binary_file(png_path, png) then
      saved_png = png_path
    end
  end

  local planned_state = (io and io.open) and state_path or nil
  if planned_state then
    arm_savestate_capture({
      rule = rule,
      frame = ctx.frame,
      room = ctx.room,
      area = ctx.area,
      module = ctx.module,
      sub = ctx.sub,
      rom = rom,
      savestate_path = state_path,
      screenshot_path = saved_png,
    })
  end

  local record = {
    schema = "oos-tripwire-hit-v1",
    kind = "hit",
    instance = INSTANCE_ID,
    hit_index = state.hit_count,
    frame = ctx.frame,
    nmi_count = state.nmi_count,
    frame_1a = ctx.frame_1a,
    room = string.format("0x%04X", ctx.room),
    room_id = ctx.room,
    area = string.format("0x%02X", ctx.area),
    area_id = ctx.area,
    indoors = ctx.indoors,
    module = string.format("0x%02X", ctx.module),
    sub = string.format("0x%02X", ctx.sub),
    rule = rule,
    reason = reason,
    rom_sha = rom.rom_sha,
    rom_sha1 = rom.rom_sha1,
    rom_sha256 = rom.rom_sha256,
    rom_path = rom.path,
    screenshot = saved_png,
    savestate = planned_state,
    savestate_sidecar = planned_state and (planned_state .. ".sha256.json") or nil,
    detail = detail,
  }
  local line = json_value(record)
  append_line(jsonl_path, line)
  if emu and emu.log then
    emu.log("TRIPWIRE_HIT:" .. line)
  end
end

local function on_nmi()
  state.nmi_fired_this_frame = true
  state.nmi_count = state.nmi_count + 1
end

local function reset_unarmed_streaks()
  state.lag_streak = 0
  state.black_streak = 0
  state.stuck_frames = 0
  state.transition_stuck_frames = 0
  state.last_pos_key = nil
  state.last_transition_key = nil
end

local function on_reset()
  state.session_frames = 0
  state.nmi_fired_this_frame = false
  state.prev_1a = nil
  state.last_modsub_key = nil
  state.frames_since_modsub_change = 0
  state.seen_playable = false
  state.seen_non_blank = false
  state.forced_blank_live = true
  state.pending_ppu_events = {}
  reset_unarmed_streaks()
  state.pending_savestates = {}
  disarm_exec_callback()
end

local function on_end_frame()
  disarm_exec_callback()

  local emu_state = (emu and emu.getState) and emu.getState() or {}
  local ppu_frame = (emu_state.ppu and emu_state.ppu.frameCount) or nil
  state.frame_index = ppu_frame or (state.frame_index + 1)
  state.session_frames = state.session_frames + 1

  local mod = read_u8(WRAM.MODULE)
  local sub = read_u8(WRAM.SUBMODULE)
  local frame_1a = read_u8(WRAM.FRAME_1A)
  local indoors = read_u8(WRAM.INDOORS)
  local link_y = read_u16(WRAM.LINK_Y)
  local link_x = read_u16(WRAM.LINK_X)
  local area = read_u8(WRAM.AREA)
  local room = read_u16(WRAM.ROOM)
  local region_b = read_u16(WRAM.OAM_REGION_B_CURSOR)
  local region_c = read_u16(WRAM.OAM_REGION_C_CURSOR)

  -- Ignore the initial warmup window after script load/reset and reject garbage modules (> 0x1B).
  if state.session_frames <= THRESHOLDS.warmup_frames or mod > MAX_VALID_MODULE then
    reset_unarmed_streaks()
    state.prev_1a = frame_1a
    state.nmi_fired_this_frame = false
    return
  end

  if PLAYABLE_MODULES[mod] then
    state.seen_playable = true
  end

  -- The frame a module or submodule hands over (file load -> overworld, scroll end, menu close)
  -- routinely runs long once. Count frames since the last change so single-frame `lag` can
  -- wait for the game to settle; lag_streak still sees a real stall there.
  local modsub_key = mod * 256 + sub
  if modsub_key ~= state.last_modsub_key then
    state.last_modsub_key = modsub_key
    state.frames_since_modsub_change = 0
  else
    state.frames_since_modsub_change = state.frames_since_modsub_change + 1
  end
  local settling = state.frames_since_modsub_change < THRESHOLDS.module_settle_frames

  local is_playable = PLAYABLE_MODULES[mod] == true
  local in_transition = (sub ~= 0)
  local armed = state.seen_playable and (GAMEPLAY_FAMILY_MODULES[mod] == true)
  local ctx = {
    frame = state.frame_index,
    frame_1a = frame_1a,
    module = mod,
    sub = sub,
    indoors = indoors,
    room = room,
    area = area,
    link_x = link_x,
    link_y = link_y,
  }

  -- 3. Module 0 outside title: only triggers if gameplay had genuinely started post-warmup.
  if state.seen_playable and mod == 0x00 then
    emit_hit("module_zero", "$7E0010 returned to 0x00 after gameplay started", ctx, {
      seen_playable = state.seen_playable,
    })
  end

  -- Every rule except module_zero requires seen_playable AND a gameplay-family module.
  -- lag_streak and other streak counters never accumulate outside the armed set.
  if not armed then
    reset_unarmed_streaks()
    state.pending_ppu_events = {}
    state.prev_1a = frame_1a
    state.nmi_fired_this_frame = false
    return
  end

  -- 8, 9 & 10. Live PPU transfer & mid-frame forced blank violations captured during this frame:
  if #state.pending_ppu_events > 0 then
    local events = state.pending_ppu_events
    state.pending_ppu_events = {}
    for _, ev in ipairs(events) do
      emit_hit(ev.rule, ev.reason, ctx, ev.detail)
    end
  end

  -- 1 & 2. Game-loop lag & lag streaks:
  -- NMI fired on this video frame, but the main game loop counter ($7E001A) did not advance.
  -- Skip isolated 1-frame lag during $7E0011 transitions (bulk VRAM DMA fades).
  if state.nmi_fired_this_frame and state.prev_1a ~= nil and frame_1a == state.prev_1a then
    state.lag_streak = state.lag_streak + 1
    if not in_transition and not settling then
      emit_hit("lag", string.format("NMI fired but $7E001A stalled at 0x%02X", frame_1a), ctx, {
        prev_1a = state.prev_1a,
        lag_streak = state.lag_streak,
      })
    end
    if state.lag_streak >= THRESHOLDS.lag_streak_frames then
      emit_hit("lag_streak", string.format("Lag streak %d frames ($7E001A=0x%02X)", state.lag_streak, frame_1a), ctx, {
        lag_streak = state.lag_streak,
        in_transition = in_transition,
      })
    end
  else
    state.lag_streak = 0
  end
  state.prev_1a = frame_1a
  state.nmi_fired_this_frame = false

  -- 4 & 5. OAM bounds (0..255 x 24..216) and OAM buffer overflow:
  local active_oam, oam_violations = inspect_oam()
  if region_b > 0x0200 or region_c > 0x0030 then
    emit_hit("oam_overflow", string.format("OAM cursor overflow B=0x%04X C=0x%04X", region_b, region_c), ctx, {
      region_b_cursor = region_b,
      region_c_cursor = region_c,
      active_oam = active_oam,
    })
  end
  if is_playable and not in_transition and #oam_violations > 0 then
    local sample = oam_violations[1]
    emit_hit(
      "oam_bounds",
      string.format("OAM slot %d at (%d, %d) outside %d..%d x %d..%d", sample.slot, sample.x, sample.y,
        THRESHOLDS.oam_x_min, THRESHOLDS.oam_x_max, THRESHOLDS.oam_y_min, THRESHOLDS.oam_y_max),
      ctx,
      {
        violation_count = #oam_violations,
        sample = sample,
        active_oam = active_oam,
      }
    )
  end

  -- 6. Black screen:
  local is_black, forced_blank, brightness = inspect_screen(emu_state)
  if not is_black then
    state.seen_non_blank = true
  end
  if is_black and state.seen_non_blank and not BLACK_SCREEN_EXEMPT_MODULES[mod] then
    state.black_streak = state.black_streak + 1
    local cutoff = in_transition and THRESHOLDS.transition_black_screen_frames or THRESHOLDS.black_screen_frames
    if state.black_streak >= cutoff then
      emit_hit("black_screen", string.format("Black screen for %d frames (forcedBlank=%s, brightness=%d)",
        state.black_streak, tostring(forced_blank), brightness), ctx, {
        black_streak = state.black_streak,
        forced_blank = forced_blank,
        brightness = brightness,
        in_transition = in_transition,
      })
    end
  else
    state.black_streak = 0
  end

  -- 7. Stuck detection:
  -- Default: stalled transition only ($7E0011 ~= 0 unchanged for >= transition_stuck_frames).
  -- Settled-play D-pad stall detection is opt-in via cfg.stuck_input = true.
  if THRESHOLDS.stuck_input and is_playable and not in_transition then
    state.transition_stuck_frames = 0
    state.last_transition_key = nil
    local pos_key = string.format("%d:%d:%d:%d:%d", mod, indoors, area, room, link_x * 65536 + link_y)
    if has_directional_input() and pos_key == state.last_pos_key then
      state.stuck_frames = state.stuck_frames + 1
      if state.stuck_frames >= THRESHOLDS.stuck_frames then
        emit_hit("stuck", string.format("Link stalled at (%d,%d) room=0x%04X for %d frames under input",
          link_x, link_y, room, state.stuck_frames), ctx, {
          link_x = link_x,
          link_y = link_y,
          stuck_frames = state.stuck_frames,
        })
      end
    else
      state.stuck_frames = 0
      state.last_pos_key = pos_key
    end
  elseif state.seen_playable and in_transition then
    state.stuck_frames = 0
    state.last_pos_key = nil
    local t_key = string.format("%d:%d:%d:%d", mod, sub, area, room)
    if t_key == state.last_transition_key then
      state.transition_stuck_frames = state.transition_stuck_frames + 1
      if state.transition_stuck_frames >= THRESHOLDS.transition_stuck_frames then
        emit_hit("stuck", string.format("Transition stalled mod=0x%02X sub=0x%02X room=0x%04X for %d frames",
          mod, sub, room, state.transition_stuck_frames), ctx, {
          transition_stuck_frames = state.transition_stuck_frames,
          in_transition = true,
        })
      end
    else
      state.transition_stuck_frames = 0
      state.last_transition_key = t_key
    end
  else
    state.stuck_frames = 0
    state.transition_stuck_frames = 0
    state.last_pos_key = nil
    state.last_transition_key = nil
  end
end

local function get_live_ppu_pos()
  local st = (emu and emu.getState and emu.getState()) or {}
  local sl = tonumber(st["ppu.scanline"] or st.scanline) or 0
  local hc = tonumber(st["ppu.cycle"] or st.cycle) or 0
  local pc = tonumber(st["cpu.pc"] or st.pc) or 0
  local k = tonumber(st["cpu.k"] or st.k) or 0
  return sl, hc, (k * 65536) + pc
end

local function queue_ppu_event(rule, reason, detail)
  -- Keep at most 1 queued event per rule per frame so high-rate loops stay fast.
  for _, ev in ipairs(state.pending_ppu_events) do
    if ev.rule == rule then
      ev.detail.frame_event_count = (ev.detail.frame_event_count or 1) + 1
      return
    end
  end
  detail.frame_event_count = 1
  state.pending_ppu_events[#state.pending_ppu_events + 1] = {
    rule = rule,
    reason = reason,
    detail = detail,
  }
end

local function on_inidisp_write(_addr, value)
  local is_fb = (value >= 128)
  if is_fb and (not state.forced_blank_live) then
    local sl, hc, pc24 = get_live_ppu_pos()
    if sl >= 1 and sl <= 224 then
      local mod = read_u8(WRAM.MODULE)
      local sub = read_u8(WRAM.SUBMODULE)
      local iq = read_u8(WRAM.INIDISPQ)
      if PLAYABLE_MODULES[mod] and sub == 0 and iq < 128 then
        queue_ppu_event(
          "midframe_forced_blank",
          string.format("Mid-frame $2100=0x%02X at sl=%d hc=%d pc=$%06X", value, sl, hc, pc24),
          {
            reg = "$2100",
            value = string.format("0x%02X", value),
            scanline = sl,
            hclock = hc,
            pc = string.format("$%06X", pc24),
          }
        )
      end
    end
  end
  state.forced_blank_live = is_fb
end

local function on_mdmaen_write(_addr, value)
  if value == 0 or state.forced_blank_live then
    return
  end
  local sl, hc, pc24 = get_live_ppu_pos()
  if sl < 1 or sl > 224 then
    return
  end
  for ch = 0, 7 do
    if (math.floor(value / (2 ^ ch)) % 2) == 1 then
      local base = 0x004300 + (ch * 0x10)
      local ctrl = read_u8(base + 0)
      local b_adr = read_u8(base + 1)
      local port_name = PPU_MEM_PORTS[b_adr]
      if ctrl < 128 and port_name ~= nil then
        local sz = read_u8(base + 5) + (read_u8(base + 6) * 256)
        if sz == 0 then
          sz = 65536
        end
        local src24 = read_u8(base + 2) + (read_u8(base + 3) * 256) + (read_u8(base + 4) * 65536)
        queue_ppu_event(
          "active_display_ppu_dma",
          string.format("Active-display DMA ch%d -> $21%02X (%s) %d B at sl=%d pc=$%06X",
            ch, b_adr, port_name, sz, sl, pc24),
          {
            channel = ch,
            reg = string.format("$21%02X", b_adr),
            port = port_name,
            src = string.format("$%06X", src24),
            size = sz,
            scanline = sl,
            hclock = hc,
            pc = string.format("$%06X", pc24),
          }
        )
      end
    end
  end
end

local function on_direct_ppu_write(addr, value)
  if state.forced_blank_live then
    return
  end
  local sl, hc, pc24 = get_live_ppu_pos()
  if sl < 1 or sl > 224 then
    return
  end
  local port = addr % 256
  local port_name = PPU_MEM_PORTS[port] or "PPU"
  queue_ppu_event(
    "active_display_ppu_write",
    string.format("Active-display CPU write $21%02X (%s)=0x%02X at sl=%d pc=$%06X",
      port, port_name, value, sl, pc24),
    {
      reg = string.format("$21%02X", port),
      port = port_name,
      value = string.format("0x%02X", value),
      scanline = sl,
      hclock = hc,
      pc = string.format("$%06X", pc24),
    }
  )
end

if emu and emu.addEventCallback and emu.eventType then
  emu.addEventCallback(on_nmi, emu.eventType.nmi)
  emu.addEventCallback(on_end_frame, emu.eventType.endFrame)
  emu.addEventCallback(on_reset, emu.eventType.reset)
  if emu.addMemoryCallback and emu.callbackType and emu.callbackType.write then
    emu.addMemoryCallback(on_inidisp_write, emu.callbackType.write, 0x002100, 0x002100)
    emu.addMemoryCallback(on_mdmaen_write, emu.callbackType.write, 0x00420B, 0x00420B)
    emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002104, 0x002104)
    emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002118, 0x002119)
    emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002122, 0x002122)
  end
  if emu.eventType.scriptEnded then
    emu.addEventCallback(flush_summary, emu.eventType.scriptEnded)
  end
  if emu.log then
    emu.log(string.format("TRIPWIRES_READY out_dir=%s instance=%s", OUT_DIR, INSTANCE_ID))
  end
end

return {
  thresholds = THRESHOLDS,
  state = state,
  on_nmi = on_nmi,
  on_end_frame = on_end_frame,
  on_reset = on_reset,
  on_inidisp_write = on_inidisp_write,
  on_mdmaen_write = on_mdmaen_write,
  on_direct_ppu_write = on_direct_ppu_write,
  flush_summary = flush_summary,
  write_summary_snapshot = write_summary_snapshot,
}
