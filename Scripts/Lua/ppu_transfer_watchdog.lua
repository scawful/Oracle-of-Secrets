-- =============================================================================
-- Scripts/Lua/ppu_transfer_watchdog.lua
-- Always-on Mesen2-OOS cycle-accurate PPU transfer & forced-blank watchdog.
--
-- Catches two classes of SNES hardware bugs that pixel-only / keyframe checks miss:
--   1. Mid-frame forced blanking ($2100 bit 7 = 1 during scanlines 1..224 while
--      gameplay is active & lit: $10 in {07,09,0B}, $11 == 0, ($13 & $80) == 0).
--   2. Live active-display VRAM/CGRAM/OAM writes or DMA ($420B -> $2104/$2118/
--      $2119/$2122, or direct CPU writes) while scanline in 1..224 and NOT in
--      forced blank — which real SNES hardware silently drops or misaddresses.
--
-- Usage:
--   Load in Mesen2-OOS (or pass via native_session.py / mesen2-oos --lua).
--   Optional env vars:
--     OOS_PPU_WATCHDOG_OUT  - path to write JSON report (flushed every 60 frames)
--     OOS_PPU_WATCHDOG_HUD  - "0" to disable on-screen overlay
-- =============================================================================

local OUT_PATH = os.getenv("OOS_PPU_WATCHDOG_OUT")
local SHOW_HUD = (os.getenv("OOS_PPU_WATCHDOG_HUD") ~= "0")
local MAX_VIOLATIONS = 64

local MODE_ADDR      = 0x7E0010
local SUBMOD_ADDR    = 0x7E0011
local INIDISP_Q_ADDR = 0x7E0013
local INDOORS_ADDR   = 0x7E001B
local AREA_ADDR      = 0x7E008A
local ROOM_LO_ADDR   = 0x7E00A0
local ROOM_HI_ADDR   = 0x7E00A1

local PPU_MEM_PORTS = {
    [0x04] = "OAMDATA",
    [0x18] = "VMDATAL",
    [0x19] = "VMDATAH",
    [0x22] = "CGDATA",
}

local PLAYABLE_MODES = {
    [0x07] = true, -- Underworld
    [0x09] = true, -- Overworld
    [0x0B] = true, -- Overworld transition/special
}

local stats = {
    frames_audited = 0,
    midframe_forced_blank_events = 0,
    active_display_ppu_dma_count = 0,
    active_display_ppu_dma_bytes = 0,
    active_display_vram_writes = 0,
    vblank_nmi_overrun_frames = 0,
    max_active_dma_scanline = 0,
    violations = {},
}

local forced_blank_live = true
local frame_had_overrun = false

local function get_ppu_pos()
    local st = emu.getState()
    local sl = st["ppu.scanline"] or st.scanline or 0
    local hc = st["ppu.cycle"] or st.cycle or 0
    local pc = st["cpu.pc"] or st.pc or 0
    local k  = st["cpu.k"] or st.k or 0
    local pc24 = (k * 65536) + pc
    return sl, hc, pc24
end

local function get_game_ctx()
    local m = emu.read(MODE_ADDR, emu.memType.snesMemory)
    local sub = emu.read(SUBMOD_ADDR, emu.memType.snesMemory)
    local iq = emu.read(INIDISP_Q_ADDR, emu.memType.snesMemory)
    local ind = emu.read(INDOORS_ADDR, emu.memType.snesMemory)
    local area = emu.read(AREA_ADDR, emu.memType.snesMemory)
    local room = emu.read(ROOM_LO_ADDR, emu.memType.snesMemory)
        + emu.read(ROOM_HI_ADDR, emu.memType.snesMemory) * 256
    return m, sub, iq, ind, area, room
end

local function record_violation(kind, sl, hc, pc24, extra)
    if #stats.violations < MAX_VIOLATIONS then
        local m, sub, iq, ind, area, room = get_game_ctx()
        local ev = {
            kind = kind,
            frame = stats.frames_audited,
            scanline = sl,
            hclock = hc,
            pc = string.format("$%06X", pc24),
            module = string.format("$%02X", m),
            submod = string.format("$%02X", sub),
            inidisp_q = string.format("$%02X", iq),
            indoors = ind,
            area = string.format("$%02X", area),
            room = string.format("$%04X", room),
        }
        if extra then
            for k, v in pairs(extra) do
                ev[k] = v
            end
        end
        table.insert(stats.violations, ev)
        emu.log(string.format(
            "[PPU-WATCHDOG] %s f=%d sl=%d hc=%d pc=$%06X mod=$%02X/$%02X area=$%02X room=$%04X",
            kind, stats.frames_audited, sl, hc, pc24, m, sub, area, room
        ))
    end
end

local function json_escape(s)
    return tostring(s):gsub("\\", "\\\\"):gsub('"', '\\"')
end

local function encode_json(val)
    local t = type(val)
    if t == "number" then
        return tostring(val)
    elseif t == "boolean" then
        return val and "true" or "false"
    elseif t == "string" then
        return '"' .. json_escape(val) .. '"'
    elseif t == "table" then
        local is_arr = (#val > 0)
        if not is_arr then
            for k, _ in pairs(val) do
                if type(k) ~= "number" then
                    is_arr = false
                    break
                end
            end
        end
        local parts = {}
        if is_arr then
            for i = 1, #val do
                parts[#parts + 1] = encode_json(val[i])
            end
            return "[" .. table.concat(parts, ",") .. "]"
        else
            local keys = {}
            for k, _ in pairs(val) do
                keys[#keys + 1] = k
            end
            table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
            for _, k in ipairs(keys) do
                parts[#parts + 1] = '"' .. json_escape(k) .. '":' .. encode_json(val[k])
            end
            return "{" .. table.concat(parts, ",") .. "}"
        end
    end
    return "null"
end

local function flush_report()
    if not OUT_PATH or OUT_PATH == "" then return end
    local ok_pass = (
        stats.midframe_forced_blank_events == 0
        and stats.active_display_ppu_dma_count == 0
        and stats.active_display_vram_writes == 0
        and stats.vblank_nmi_overrun_frames == 0
    )
    local payload = {
        passed = ok_pass,
        frames_audited = stats.frames_audited,
        midframe_forced_blank_events = stats.midframe_forced_blank_events,
        active_display_ppu_dma_count = stats.active_display_ppu_dma_count,
        active_display_ppu_dma_bytes = stats.active_display_ppu_dma_bytes,
        active_display_vram_writes = stats.active_display_vram_writes,
        vblank_nmi_overrun_frames = stats.vblank_nmi_overrun_frames,
        max_active_dma_scanline = stats.max_active_dma_scanline,
        violations = stats.violations,
    }
    local f = io.open(OUT_PATH, "w")
    if f then
        f:write(encode_json(payload) .. "\n")
        f:close()
    end
end

-- 1. Watch $2100 INIDISP writes for mid-frame forced blanking
emu.addMemoryCallback(function(addr, value)
    local is_fb = ((value & 0x80) ~= 0)
    local sl, hc, pc24 = get_ppu_pos()
    if is_fb and (not forced_blank_live) and sl >= 1 and sl <= 224 then
        local m, sub, iq = get_game_ctx()
        if PLAYABLE_MODES[m] and sub == 0 and ((iq & 0x80) == 0) then
            stats.midframe_forced_blank_events = stats.midframe_forced_blank_events + 1
            frame_had_overrun = true
            record_violation("midframe_forced_blank", sl, hc, pc24, {
                reg = "$2100",
                value = string.format("$%02X", value),
            })
        end
    end
    forced_blank_live = is_fb
end, emu.callbackType.write, 0x002100, 0x002100)

-- 2. Watch $420B MDMAEN writes for active-display VRAM/CGRAM/OAM DMA while unblanked
emu.addMemoryCallback(function(addr, value)
    if value == 0 then return end
    local sl, hc, pc24 = get_ppu_pos()
    if sl < 1 or sl > 224 or forced_blank_live then return end
    for ch = 0, 7 do
        if (value & (1 << ch)) ~= 0 then
            local base = 0x004300 + (ch * 0x10)
            local ctrl = emu.read(base + 0, emu.memType.snesMemory)
            local b_adr = emu.read(base + 1, emu.memType.snesMemory)
            local port_name = PPU_MEM_PORTS[b_adr]
            if ((ctrl & 0x80) == 0) and port_name ~= nil then
                local sz = emu.read(base + 5, emu.memType.snesMemory)
                    + emu.read(base + 6, emu.memType.snesMemory) * 256
                if sz == 0 then sz = 65536 end
                local src24 = emu.read(base + 2, emu.memType.snesMemory)
                    + emu.read(base + 3, emu.memType.snesMemory) * 256
                    + emu.read(base + 4, emu.memType.snesMemory) * 65536
                stats.active_display_ppu_dma_count = stats.active_display_ppu_dma_count + 1
                stats.active_display_ppu_dma_bytes = stats.active_display_ppu_dma_bytes + sz
                if sl > stats.max_active_dma_scanline then
                    stats.max_active_dma_scanline = sl
                end
                frame_had_overrun = true
                record_violation("active_display_ppu_dma", sl, hc, pc24, {
                    channel = ch,
                    reg = string.format("$21%02X (%s)", b_adr, port_name),
                    src = string.format("$%06X", src24),
                    size = sz,
                })
            end
        end
    end
end, emu.callbackType.write, 0x00420B, 0x00420B)

-- 3. Watch direct CPU writes to $2104 (OAMDATA), $2118-$2119 (VMDATA), $2122 (CGDATA)
local function on_direct_ppu_write(addr, value)
    local sl, hc, pc24 = get_ppu_pos()
    if sl < 1 or sl > 224 or forced_blank_live then return end
    stats.active_display_vram_writes = stats.active_display_vram_writes + 1
    frame_had_overrun = true
    local port = addr & 0xFF
    record_violation("active_display_ppu_write", sl, hc, pc24, {
        reg = string.format("$21%02X (%s)", port, PPU_MEM_PORTS[port] or "PPU"),
        value = string.format("$%02X", value),
    })
end

emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002104, 0x002104)
emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002118, 0x002119)
emu.addMemoryCallback(on_direct_ppu_write, emu.callbackType.write, 0x002122, 0x002122)

-- 4. Per-frame counter, HUD indicator & periodic JSON flush
emu.addEventCallback(function()
    stats.frames_audited = stats.frames_audited + 1
    if frame_had_overrun then
        stats.vblank_nmi_overrun_frames = stats.vblank_nmi_overrun_frames + 1
        frame_had_overrun = false
    end
    if SHOW_HUD then
        local total_bad = stats.midframe_forced_blank_events
            + stats.active_display_ppu_dma_count
            + stats.active_display_vram_writes
        if total_bad == 0 then
            emu.drawString(4, 214, string.format("PPU-WD OK f=%d", stats.frames_audited), 0x8000FF80, 0x80000000)
        else
            emu.drawString(
                4, 214,
                string.format("PPU-WD ERR fb=%d dma=%d wr=%d",
                    stats.midframe_forced_blank_events,
                    stats.active_display_ppu_dma_count,
                    stats.active_display_vram_writes),
                0xFFFF4040, 0xC0000000
            )
        end
    end
    if OUT_PATH and OUT_PATH ~= "" and (stats.frames_audited % 60 == 0) then
        flush_report()
    end
end, emu.eventType.endFrame)

emu.log("[PPU-WATCHDOG] Active: monitoring $2100 INIDISP, $420B MDMAEN, $2104/$2118/$2119/$2122.")
