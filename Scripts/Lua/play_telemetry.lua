-- Oracle of Secrets — Human Play Telemetry (Mesen2-OOS Lua)
--
-- Records a lightweight, append-only JSONL event log of gameplay sessions:
--   - session_start / session_end (with ROM SHA-256/SHA-1 metadata)
--   - location_enter / location_leave (room or overworld area + frames + per-visit counters)
--   - damage (eighth-heart delta, hearts, HP before/after, fatal flag)
--   - death (true Game Over, separate from bottled fairy revives)
--   - fairy_revive (Module $12 fairy revival branch, sub $0A+)
--   - pause_start / pause_end (Module $0E pause menus only: item/wardrobe, dungeon map,
--     overworld map, save menu; excludes dialogue text $02 and refills/animations)
--   - save (SaveGameFile CPU exec at $00894A / $80894A + deduplicated Module $17 fallback)
--   - heartbeat (periodic dwell checkpoint so abrupt emulator close retains room time)
--
-- Attachment note (Mesen2-OOS):
--   Do NOT pass this script as a positional CLI argument for GUI human play:
--   CommandLineHelper.ShouldHideMainWindow() hides the main window for user .lua CLI args,
--   and ScriptingContext restricts io/os unless the scriptName begins with
--   "mesen_socket_bridge" or "mesen_live_bridge". Attach via:
--     Scripts/Mesen2/mesen2_launch_instance.sh --play-telemetry
--   or:
--     python3 Scripts/QA/play_telemetry.py attach --socket <sock> --out-dir <dir>
--
-- Standalone fallback:
--   If loaded directly from Mesen's Script Window without _G.OOS_PLAY_TELEMETRY_CONFIG,
--   the script reads OOS_PLAY_TELEMETRY_* environment variables (or emu.getScriptDataFolder()),
--   and falls back to emu.log("PLAY_TELEMETRY:" .. json_line) if io.open is unavailable.

local SCHEMA_VERSION = "oos-play-telemetry-v1"

local cfg = _G.OOS_PLAY_TELEMETRY_CONFIG or {}

local function env_or(name, fallback)
  if os and os.getenv then
    local v = os.getenv(name)
    if v and v ~= "" then
      return v
    end
  end
  return fallback
end

local function sanitize_token(raw, fallback)
  local s = tostring(raw or "")
  s = s:gsub("[^A-Za-z0-9._%-]", "_")
  s = s:gsub("^_+", ""):gsub("_+$", "")
  if s == "" then
    return fallback
  end
  return s
end

local function default_out_dir()
  if cfg.out_dir and cfg.out_dir ~= "" then
    return cfg.out_dir
  end
  local env_dir = env_or("OOS_PLAY_TELEMETRY_DIR", "")
  if env_dir ~= "" then
    return env_dir
  end
  if emu and emu.getScriptDataFolder then
    local ok, folder = pcall(emu.getScriptDataFolder)
    if ok and folder and folder ~= "" then
      return folder .. "/play_telemetry"
    end
  end
  return "."
end

local function utc_timestamp()
  if os and os.date then
    local ok, ts = pcall(os.date, "!%Y-%m-%dT%H:%M:%SZ")
    if ok and ts then
      return ts
    end
  end
  return ""
end

local function utc_compact()
  if os and os.date then
    local ok, ts = pcall(os.date, "!%Y%m%dT%H%M%SZ")
    if ok and ts then
      return ts
    end
  end
  return "session"
end

local INSTANCE_ID = tostring(
  cfg.instance_id
    or env_or("MESEN2_INSTANCE", "")
    or env_or("OOS_NATIVE_SESSION_INSTANCE", "")
    or "default"
)
if INSTANCE_ID == "" then
  INSTANCE_ID = "default"
end

local SESSION_ID = tostring(
  cfg.session_id
    or env_or("OOS_PLAY_TELEMETRY_SESSION_ID", "")
    or (sanitize_token(INSTANCE_ID, "default") .. "-" .. utc_compact())
)
if SESSION_ID == "" then
  SESSION_ID = sanitize_token(INSTANCE_ID, "default") .. "-" .. utc_compact()
end

local OUT_DIR = default_out_dir()
local OUTPUT_PATH = tostring(
  cfg.output_path
    or env_or("OOS_PLAY_TELEMETRY_FILE", "")
    or (OUT_DIR .. "/play_telemetry_" .. sanitize_token(SESSION_ID, "session") .. ".jsonl")
)
local ROM_SHA256 = string.lower(tostring(cfg.rom_sha256 or env_or("OOS_PLAY_TELEMETRY_ROM_SHA256", "")))
local CONFIG_ROM_PATH = tostring(cfg.rom_path or "")
local SOURCE_TAG = tostring(cfg.source or env_or("OOS_PLAY_TELEMETRY_SOURCE", "mesen2"))
local HEARTBEAT_FRAMES = tonumber(cfg.heartbeat_frames)
if HEARTBEAT_FRAMES == nil then
  HEARTBEAT_FRAMES = 1800 -- 30 seconds at 60fps
end
HEARTBEAT_FRAMES = math.max(0, math.floor(HEARTBEAT_FRAMES))

-- Verified ALTTP / Oracle of Secrets WRAM, SRAM, and ROM PC addresses
local WRAM = {
  MODULE = 0x7E0010,     -- Main game module ($00..$1B)
  SUBMODULE = 0x7E0011,  -- Module submodule
  INIDISPQ = 0x7E0013,   -- Queued screen brightness
  FRAME_1A = 0x7E001A,   -- Game loop frame counter
  INDOORS = 0x7E001B,    -- 0 = overworld/special, nonzero = dungeon/interior
  LINK_Y = 0x7E0020,     -- Link Y (u16)
  LINK_X = 0x7E0022,     -- Link X (u16)
  AREA = 0x7E008A,       -- Overworld area ID ($00..$3F Kalyxo, $40..$7F Eon Abyss, $80..$BF Special OW)
  ROOM = 0x7E00A0,       -- Underworld room ID (u16, expanded OOSX)
  DUNGEON_ID = 0x7E040C, -- Current dungeon ID ($FF = none)
}

local SRAM = {
  BOTTLE_START = 0x7EF35C, -- 4 bottle slots ($7EF35C..$7EF35F); $06 = bottled fairy
  BOTTLE_COUNT = 4,
  BOTTLE_FAIRY = 0x06,
  MAX_HEALTH = 0x7EF36C,   -- Max health in eighth-hearts (8 = 1 full heart)
  CURR_HEALTH = 0x7EF36D,  -- Current health in eighth-hearts
  DEATH_COUNT = 0x7EF405,  -- Oracle total death count (u16)
}

local PC = {
  SAVE_GAME_FILE_SLOW = 0x00894A,
  SAVE_GAME_FILE_FAST = 0x80894A,
}

local MAX_VALID_MODULE = 0x1B
local MAX_VALID_HEALTH = 0xA8 -- 21 hearts safety ceiling (vanilla max 20 = 0xA0)
local MAX_VALID_ROOM = 0x02FF
local MAX_VALID_AREA = 0xBF

local PLAYABLE_MODULES = {
  [0x07] = true, -- Module07_Underworld
  [0x09] = true, -- Module09_Overworld
  [0x0B] = true, -- Module0B_OverworldSpecial
}

-- Modules that transiently wrap room/area loads without ending gameplay
local TRANSITION_MODULES = {
  [0x06] = true, -- UnderworldLoad
  [0x08] = true, -- OverworldLoad
  [0x0A] = true, -- OverworldSpecialLoad
  [0x0F] = true, -- SpotlightClose
  [0x10] = true, -- SpotlightOpen
  [0x11] = true, -- UnderworldFallingEntrance
  [0x15] = true, -- MirrorWarpFromAga
}

-- Non-gameplay modules that close any active visit
local EXIT_MODULES = {
  [0x00] = true, -- Intro / Triforce
  [0x01] = true, -- FileSelect
  [0x02] = true, -- CopyPlayerFile
  [0x03] = true, -- ErasePlayerFile
  [0x04] = true, -- NamePlayer
  [0x05] = true, -- LoadFile
  [0x14] = true, -- Attract
  [0x17] = true, -- SaveAndQuit
  [0x1A] = true, -- Credits
  [0x1B] = true, -- SpawnSelect
}

-- True pause submodules of Module0E_Interface ($0E).
-- Excludes $02 (dialogue text), $04/$08/$09 (refills), $05 (prayer), $0A (flute).
local PAUSE_SUBMODULES = {
  [0x01] = "item_menu",
  [0x03] = "dungeon_map",
  [0x07] = "overworld_map",
  [0x0B] = "save_menu",
}

local state = {
  started = false,
  ended = false,
  dir_created = false,
  frame = 0,
  last_emu_frame = nil,
  seq = 0,
  rom_meta = nil,
  prev_mod = nil,
  prev_sub = nil,
  prev_hp = nil,
  prev_max_hp = nil,
  active_visit = nil,
  active_pause = nil,
  gameover_episode = nil,
  last_save_frame = -1000,
  save_in_module17 = false,
  last_heartbeat_frame = 0,
}

-- Minimal deterministic JSON serializer (Lua 5.1/5.3/5.4 compatible)
local function json_escape(s)
  s = tostring(s or "")
  s = s:gsub("\\", "\\\\")
  s = s:gsub('"', '\\"')
  s = s:gsub("\n", "\\n")
  s = s:gsub("\r", "\\r")
  s = s:gsub("\t", "\\t")
  s = s:gsub("[%c]", function(c)
    return string.format("\\u%04x", string.byte(c))
  end)
  return s
end

local function json_value(v)
  local t = type(v)
  if v == nil then
    return "null"
  elseif t == "boolean" then
    return v and "true" or "false"
  elseif t == "number" then
    if v ~= v or v == math.huge or v == -math.huge then
      return "null"
    end
    if math.floor(v) == v and math.abs(v) < 9007199254740992 then
      return string.format("%.0f", v)
    end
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

local function parent_dir(path)
  local dir = tostring(path or ""):match("^(.*)/[^/]+$")
  if dir and dir ~= "" then
    return dir
  end
  return "."
end

local function ensure_out_dir()
  if state.dir_created then
    return true
  end
  local dir = parent_dir(OUTPUT_PATH)
  if os and os.execute and dir ~= "." then
    os.execute('mkdir -p "' .. dir:gsub('"', '\\"') .. '"')
  end
  state.dir_created = true
  return true
end

local function write_jsonl_line(line)
  if io and io.open then
    ensure_out_dir()
    local f = io.open(OUTPUT_PATH, "a")
    if f then
      f:write(line .. "\n")
      f:close()
      return true
    end
  end
  if emu and emu.log then
    emu.log("PLAY_TELEMETRY:" .. line)
  end
  return false
end

local function read_u8(addr)
  return emu.read(addr, emu.memType.snesMemory)
end

local function read_u16(addr)
  return read_u8(addr) + (read_u8(addr + 1) * 256)
end

local function refresh_rom_meta()
  local info = {}
  if emu and emu.getRomInfo then
    local ok, res = pcall(emu.getRomInfo)
    if ok and type(res) == "table" then
      info = res
    end
  end
  local sha1 = string.lower(tostring(info.fileSha1Hash or info.sha1Hash or info.sha1 or ""))
  local rom_path = CONFIG_ROM_PATH
  if rom_path == "" then
    rom_path = tostring(info.path or "")
  end
  local rom_sha = (ROM_SHA256 ~= "" and ROM_SHA256) or sha1
  state.rom_meta = {
    rom_name = tostring(info.name or ""),
    rom_path = rom_path,
    rom_sha1 = sha1,
    rom_sha256 = ROM_SHA256,
    rom_sha = rom_sha,
  }
  return state.rom_meta
end

local function get_rom_meta()
  if state.rom_meta == nil or state.rom_meta.rom_sha == "" then
    return refresh_rom_meta()
  end
  return state.rom_meta
end

local function has_fairy_bottle()
  for i = 0, SRAM.BOTTLE_COUNT - 1 do
    if read_u8(SRAM.BOTTLE_START + i) == SRAM.BOTTLE_FAIRY then
      return true
    end
  end
  return false
end

local function format_room(room_id)
  return string.format("0x%04X", room_id)
end

local function format_area(area_id)
  return string.format("0x%02X", area_id)
end

local function make_location_descriptor(mod, indoors, room_id, area_id, dungeon_id)
  if mod == 0x07 then
    if room_id > MAX_VALID_ROOM then
      return nil
    end
    return {
      location_key = "room:" .. format_room(room_id),
      kind = "room",
      room_id = room_id,
      room = format_room(room_id),
      area_id = area_id,
      area = format_area(area_id),
      indoors = (indoors ~= 0),
      module = mod,
      dungeon_id = dungeon_id,
    }
  elseif mod == 0x09 or mod == 0x0B then
    if area_id > MAX_VALID_AREA then
      return nil
    end
    return {
      location_key = "area:" .. format_area(area_id),
      kind = "area",
      room_id = room_id,
      room = format_room(room_id),
      area_id = area_id,
      area = format_area(area_id),
      indoors = false,
      module = mod,
      dungeon_id = dungeon_id,
    }
  end
  return nil
end

local function current_location_fields(fallback_loc)
  local src = state.active_visit or fallback_loc
  if not src then
    return {}
  end
  return {
    location_key = src.location_key,
    kind = src.kind,
    room_id = src.room_id,
    room = src.room,
    area_id = src.area_id,
    area = src.area,
    indoors = src.indoors,
    dungeon_id = src.dungeon_id,
  }
end

local function emit_event(event_type, fields)
  local meta = get_rom_meta()
  state.seq = state.seq + 1
  local payload = {
    schema = SCHEMA_VERSION,
    event = event_type,
    seq = state.seq,
    session_id = SESSION_ID,
    instance = INSTANCE_ID,
    frame = state.frame,
    emu_frame = state.last_emu_frame,
    wall_ts = utc_timestamp(),
    rom_sha = meta.rom_sha,
    rom_sha256 = meta.rom_sha256,
    rom_sha1 = meta.rom_sha1,
  }
  if fields then
    for k, v in pairs(fields) do
      payload[k] = v
    end
  end
  write_jsonl_line(json_value(payload))
end

local function ensure_session_started()
  if state.started then
    return
  end
  state.started = true
  state.ended = false
  local meta = refresh_rom_meta()
  emit_event("session_start", {
    rom_name = meta.rom_name,
    rom_path = meta.rom_path,
    source = SOURCE_TAG,
    fps = 60,
    output_path = OUTPUT_PATH,
  })
end

local function close_pause(reason)
  local p = state.active_pause
  if not p then
    return
  end
  local dur = math.max(0, state.frame - p.enter_frame)
  emit_event("pause_end", {
    pause_kind = p.pause_kind,
    submodule = p.submodule,
    location_key = p.location_key,
    kind = p.kind,
    room_id = p.room_id,
    room = p.room,
    area_id = p.area_id,
    area = p.area,
    indoors = p.indoors,
    enter_frame = p.enter_frame,
    leave_frame = state.frame,
    duration_frames = dur,
    reason = reason or "resume",
  })
  state.active_pause = nil
end

local function close_visit(reason, leave_x, leave_y)
  local v = state.active_visit
  if not v then
    return
  end
  if state.active_pause then
    close_pause(reason or "location_leave")
  end
  local leave_frame = state.frame
  local duration_frames = math.max(0, leave_frame - v.enter_frame)
  local pause_frames = math.min(duration_frames, v.pause_frames or 0)
  local active_frames = math.max(0, duration_frames - pause_frames)
  emit_event("location_leave", {
    location_key = v.location_key,
    kind = v.kind,
    room_id = v.room_id,
    room = v.room,
    area_id = v.area_id,
    area = v.area,
    indoors = v.indoors,
    module = v.module,
    dungeon_id = v.dungeon_id,
    enter_frame = v.enter_frame,
    leave_frame = leave_frame,
    duration_frames = duration_frames,
    active_frames = active_frames,
    pause_frames = pause_frames,
    pause_count = v.pause_count or 0,
    damage_taken = v.damage_taken or 0,
    damage_hits = v.damage_hits or 0,
    deaths = v.deaths or 0,
    fairy_revives = v.fairy_revives or 0,
    saves = v.saves or 0,
    enter_x = v.enter_x,
    enter_y = v.enter_y,
    leave_x = leave_x or v.last_x,
    leave_y = leave_y or v.last_y,
    reason = reason or "transition",
  })
  state.active_visit = nil
end

local function open_visit(loc, link_x, link_y)
  state.active_visit = {
    location_key = loc.location_key,
    kind = loc.kind,
    room_id = loc.room_id,
    room = loc.room,
    area_id = loc.area_id,
    area = loc.area,
    indoors = loc.indoors,
    module = loc.module,
    dungeon_id = loc.dungeon_id,
    enter_frame = state.frame,
    enter_x = link_x,
    enter_y = link_y,
    last_x = link_x,
    last_y = link_y,
    pause_frames = 0,
    pause_count = 0,
    damage_taken = 0,
    damage_hits = 0,
    deaths = 0,
    fairy_revives = 0,
    saves = 0,
  }
  state.last_heartbeat_frame = state.frame
  emit_event("location_enter", {
    location_key = loc.location_key,
    kind = loc.kind,
    room_id = loc.room_id,
    room = loc.room,
    area_id = loc.area_id,
    area = loc.area,
    indoors = loc.indoors,
    module = loc.module,
    dungeon_id = loc.dungeon_id,
    enter_frame = state.frame,
    link_x = link_x,
    link_y = link_y,
  })
end

local function resolve_pending_gameover(reason_if_death, link_x, link_y)
  local ep = state.gameover_episode
  if not ep or ep.resolved then
    return
  end
  if ep.had_fairy then
    ep.resolved = "fairy"
    if state.active_visit then
      state.active_visit.fairy_revives = state.active_visit.fairy_revives + 1
    end
    local loc_fields = current_location_fields(ep.location)
    loc_fields.link_x = link_x or ep.link_x
    loc_fields.link_y = link_y or ep.link_y
    emit_event("fairy_revive", loc_fields)
  else
    ep.resolved = "death"
    if state.active_visit then
      state.active_visit.deaths = state.active_visit.deaths + 1
    end
    local loc_fields = current_location_fields(ep.location)
    loc_fields.death_count_sram = read_u16(SRAM.DEATH_COUNT)
    loc_fields.link_x = link_x or ep.link_x
    loc_fields.link_y = link_y or ep.link_y
    loc_fields.reason = reason_if_death or "game_over"
    emit_event("death", loc_fields)
    close_visit("death", link_x or ep.link_x, link_y or ep.link_y)
  end
end

local function record_save(source, pc_addr)
  ensure_session_started()
  if (state.frame - state.last_save_frame) < 30 then
    return
  end
  state.last_save_frame = state.frame
  if state.active_visit then
    state.active_visit.saves = state.active_visit.saves + 1
  end
  local mod = read_u8(WRAM.MODULE)
  local loc_fields = current_location_fields(nil)
  if not loc_fields.location_key then
    local indoors = read_u8(WRAM.INDOORS)
    local room_id = read_u16(WRAM.ROOM)
    local area_id = read_u8(WRAM.AREA)
    local dungeon_id = read_u8(WRAM.DUNGEON_ID)
    if indoors ~= 0 and room_id <= MAX_VALID_ROOM then
      loc_fields = {
        location_key = "room:" .. format_room(room_id),
        kind = "room",
        room_id = room_id,
        room = format_room(room_id),
        area_id = area_id,
        area = format_area(area_id),
        indoors = true,
        dungeon_id = dungeon_id,
      }
    elseif area_id <= MAX_VALID_AREA then
      loc_fields = {
        location_key = "area:" .. format_area(area_id),
        kind = "area",
        room_id = room_id,
        room = format_room(room_id),
        area_id = area_id,
        area = format_area(area_id),
        indoors = false,
        dungeon_id = dungeon_id,
      }
    end
  end
  loc_fields.source = source
  loc_fields.module = mod
  loc_fields.hp = read_u8(SRAM.CURR_HEALTH)
  loc_fields.max_hp = read_u8(SRAM.MAX_HEALTH)
  loc_fields.death_count_sram = read_u16(SRAM.DEATH_COUNT)
  if pc_addr ~= nil then
    loc_fields.pc = string.format("$%06X", pc_addr)
  end
  emit_event("save", loc_fields)
end

local function on_save_exec(addr, _value)
  local mod = read_u8(WRAM.MODULE)
  local source = "save_game_file"
  if mod == 0x17 then
    source = "save_and_quit"
    state.save_in_module17 = true
  elseif mod == 0x12 then
    source = "game_over_save"
  elseif mod == 0x1A then
    source = "credits"
  elseif mod == 0x0E then
    source = "save_menu"
  end
  record_save(source, addr)
end

local function on_reset()
  if state.started then
    resolve_pending_gameover("spin_aborted", nil, nil)
    close_pause("reset")
    close_visit("reset", nil, nil)
  end
  state.last_emu_frame = nil
  state.prev_mod = nil
  state.prev_sub = nil
  state.prev_hp = nil
  state.prev_max_hp = nil
  state.gameover_episode = nil
  state.save_in_module17 = false
end

local function flush(reason)
  if not state.started or state.ended then
    return
  end
  resolve_pending_gameover("spin_aborted", nil, nil)
  close_pause(reason or "script_ended")
  close_visit(reason or "script_ended", nil, nil)
  state.ended = true
  emit_event("session_end", {
    total_frames = state.frame,
    reason = reason or "script_ended",
    events_emitted = state.seq + 1,
  })
end

local function on_script_ended()
  flush("script_ended")
end

local function read_emu_frame()
  if not (emu and emu.getState) then
    return nil
  end
  local ok, st = pcall(emu.getState)
  if not ok or type(st) ~= "table" then
    return nil
  end
  if type(st.ppu) == "table" and st.ppu.frameCount ~= nil then
    return tonumber(st.ppu.frameCount)
  end
  if st["ppu.frameCount"] ~= nil then
    return tonumber(st["ppu.frameCount"])
  end
  return nil
end

local function on_end_frame()
  state.frame = state.frame + 1
  local emu_frame = read_emu_frame()

  -- Detect savestate load / abrupt rewind or jump so HP deltas across states
  -- never generate false damage events and dwell time never bridges unrelated states.
  if state.last_emu_frame ~= nil and emu_frame ~= nil then
    if emu_frame < state.last_emu_frame or emu_frame > (state.last_emu_frame + 10) then
      if state.started then
        resolve_pending_gameover("spin_aborted", nil, nil)
        close_pause("state_jump")
        close_visit("state_jump", nil, nil)
      end
      state.prev_hp = nil
      state.prev_max_hp = nil
      state.gameover_episode = nil
      state.save_in_module17 = false
    end
  end
  state.last_emu_frame = emu_frame

  ensure_session_started()

  local mod = read_u8(WRAM.MODULE)
  local sub = read_u8(WRAM.SUBMODULE)
  if mod > MAX_VALID_MODULE then
    return
  end

  local indoors = read_u8(WRAM.INDOORS)
  local link_y = read_u16(WRAM.LINK_Y)
  local link_x = read_u16(WRAM.LINK_X)
  local area_id = read_u8(WRAM.AREA)
  local room_id = read_u16(WRAM.ROOM)
  local dungeon_id = read_u8(WRAM.DUNGEON_ID)
  local max_hp = read_u8(SRAM.MAX_HEALTH)
  local hp = read_u8(SRAM.CURR_HEALTH)

  -- 1. Location enter/leave tracking
  if PLAYABLE_MODULES[mod] then
    local loc = make_location_descriptor(mod, indoors, room_id, area_id, dungeon_id)
    if loc then
      if not state.active_visit then
        open_visit(loc, link_x, link_y)
      elseif state.active_visit.location_key ~= loc.location_key then
        close_visit("transition", link_x, link_y)
        open_visit(loc, link_x, link_y)
      else
        state.active_visit.last_x = link_x
        state.active_visit.last_y = link_y
      end
    end
  elseif EXIT_MODULES[mod] then
    if state.active_visit then
      close_visit("module_exit", link_x, link_y)
    end
  end
  -- Note: TRANSITION_MODULES, Module0E (menus/dialogue), and Module12 (death/fairy)
  -- hold the current visit until transition finishes or death confirms.

  -- 2. Pause tracking (Module $0E true pause submodules only)
  local pause_kind = nil
  if mod == 0x0E then
    pause_kind = PAUSE_SUBMODULES[sub]
  end
  if pause_kind ~= nil then
    if not state.active_pause then
      local loc_fields = current_location_fields(nil)
      state.active_pause = {
        pause_kind = pause_kind,
        submodule = sub,
        enter_frame = state.frame,
        location_key = loc_fields.location_key,
        kind = loc_fields.kind,
        room_id = loc_fields.room_id,
        room = loc_fields.room,
        area_id = loc_fields.area_id,
        area = loc_fields.area,
        indoors = loc_fields.indoors,
      }
      if state.active_visit then
        state.active_visit.pause_count = state.active_visit.pause_count + 1
      end
      emit_event("pause_start", {
        pause_kind = pause_kind,
        submodule = sub,
        location_key = loc_fields.location_key,
        kind = loc_fields.kind,
        room_id = loc_fields.room_id,
        room = loc_fields.room,
        area_id = loc_fields.area_id,
        area = loc_fields.area,
        indoors = loc_fields.indoors,
        enter_frame = state.frame,
      })
    end
    if state.active_visit then
      state.active_visit.pause_frames = state.active_visit.pause_frames + 1
    end
  elseif state.active_pause then
    close_pause("resume")
  end

  -- 3. Damage tracking (guarded against SRAM init / file load / max-HP drops)
  local hp_tracking_valid = (max_hp > 0 and max_hp <= MAX_VALID_HEALTH and hp <= max_hp)
  local can_take_damage = (PLAYABLE_MODULES[mod] or mod == 0x12)
  local prev_was_gameplay = (
    state.prev_mod ~= nil
    and (PLAYABLE_MODULES[state.prev_mod] or state.prev_mod == 0x0E or TRANSITION_MODULES[state.prev_mod])
  )
  if hp_tracking_valid and (PLAYABLE_MODULES[mod] or mod == 0x0E or mod == 0x12) then
    if state.prev_hp ~= nil
      and prev_was_gameplay
      and can_take_damage
      and hp < state.prev_hp
      and state.prev_max_hp ~= nil
      and max_hp >= state.prev_max_hp
    then
      local delta = state.prev_hp - hp
      if state.active_visit then
        state.active_visit.damage_taken = state.active_visit.damage_taken + delta
        state.active_visit.damage_hits = state.active_visit.damage_hits + 1
      end
      local loc_fields = current_location_fields(nil)
      loc_fields.amount = delta
      loc_fields.hearts = delta / 8.0
      loc_fields.hp_before = state.prev_hp
      loc_fields.hp_after = hp
      loc_fields.max_hp = max_hp
      loc_fields.fatal = (hp == 0)
      loc_fields.link_x = link_x
      loc_fields.link_y = link_y
      emit_event("damage", loc_fields)
    end
    state.prev_hp = hp
    state.prev_max_hp = max_hp
  elseif EXIT_MODULES[mod] or not hp_tracking_valid then
    state.prev_hp = nil
    state.prev_max_hp = nil
  end

  -- 4. Death vs Fairy Revive tracking (Module $12)
  if mod == 0x12 then
    if state.gameover_episode == nil then
      state.gameover_episode = {
        resolved = false,
        had_fairy = has_fairy_bottle(),
        location = state.active_visit and {
          location_key = state.active_visit.location_key,
          kind = state.active_visit.kind,
          room_id = state.active_visit.room_id,
          room = state.active_visit.room,
          area_id = state.active_visit.area_id,
          area = state.active_visit.area,
          indoors = state.active_visit.indoors,
          dungeon_id = state.active_visit.dungeon_id,
        } or nil,
        link_x = link_x,
        link_y = link_y,
      }
    end
    if not state.gameover_episode.resolved then
      if sub >= 0x0A then
        -- Confirmed fairy revival branch (GameOver_InitializeRevivalFairy+)
        state.gameover_episode.had_fairy = true
        resolve_pending_gameover("game_over", link_x, link_y)
      elseif sub >= 0x06 and sub < 0x0A then
        -- Confirmed Game Over screen (GameOver_LoadGAMEOVR+)
        state.gameover_episode.had_fairy = false
        resolve_pending_gameover("game_over", link_x, link_y)
      end
    end
  elseif state.gameover_episode ~= nil then
    -- Left Module $12 before sub reached $06 or $0A (e.g., fast exit / custom hook)
    resolve_pending_gameover("spin_aborted", link_x, link_y)
    state.gameover_episode = nil
  end

  -- 5. Fallback save detection on leaving Module $17 if SaveGameFile exec did not fire
  if mod == 0x17 then
    -- Waiting for SaveGameFile ($00894A/$80894A) exec callback during Module $17.
  elseif state.prev_mod == 0x17 then
    if not state.save_in_module17 then
      record_save("save_and_quit", nil)
    end
    state.save_in_module17 = false
  end

  -- 6. Periodic dwell heartbeat so abrupt emulator close retains recent room time
  if HEARTBEAT_FRAMES > 0
    and state.active_visit
    and (state.frame - state.last_heartbeat_frame) >= HEARTBEAT_FRAMES
  then
    state.last_heartbeat_frame = state.frame
    local v = state.active_visit
    emit_event("heartbeat", {
      location_key = v.location_key,
      kind = v.kind,
      room_id = v.room_id,
      room = v.room,
      area_id = v.area_id,
      area = v.area,
      indoors = v.indoors,
      visit_enter_frame = v.enter_frame,
      visit_duration_frames = math.max(0, state.frame - v.enter_frame),
      visit_pause_frames = v.pause_frames or 0,
      paused = (state.active_pause ~= nil),
    })
  end

  state.prev_mod = mod
  state.prev_sub = sub
end

if emu and emu.addEventCallback and emu.eventType then
  emu.addEventCallback(on_end_frame, emu.eventType.endFrame)
  if emu.eventType.reset then
    emu.addEventCallback(on_reset, emu.eventType.reset)
  end
  if emu.eventType.scriptEnded then
    emu.addEventCallback(on_script_ended, emu.eventType.scriptEnded)
  end
  if emu.addMemoryCallback and emu.callbackType and emu.callbackType.exec then
    emu.addMemoryCallback(on_save_exec, emu.callbackType.exec, PC.SAVE_GAME_FILE_SLOW, PC.SAVE_GAME_FILE_SLOW)
    emu.addMemoryCallback(on_save_exec, emu.callbackType.exec, PC.SAVE_GAME_FILE_FAST, PC.SAVE_GAME_FILE_FAST)
  end
  if emu.log then
    emu.log(string.format(
      "PLAY_TELEMETRY_READY session=%s instance=%s output=%s",
      SESSION_ID, INSTANCE_ID, OUTPUT_PATH
    ))
  end
end

return {
  schema = SCHEMA_VERSION,
  config = {
    session_id = SESSION_ID,
    instance_id = INSTANCE_ID,
    out_dir = OUT_DIR,
    output_path = OUTPUT_PATH,
    rom_sha256 = ROM_SHA256,
    source = SOURCE_TAG,
    heartbeat_frames = HEARTBEAT_FRAMES,
  },
  wram = WRAM,
  sram = SRAM,
  pc = PC,
  state = state,
  on_end_frame = on_end_frame,
  on_reset = on_reset,
  on_save_exec = on_save_exec,
  on_script_ended = on_script_ended,
  flush = flush,
}
