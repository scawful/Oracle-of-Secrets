; Defines common macros for the project.

; Set to 1 to enable global debug printing, 0 to disable.
!DEBUG = 1

; --- Module Disable Flags ---
; Set to 1 to DISABLE a module entirely (for bug isolation).
; When disabled, all hooks/patches from that module are excluded from assembly.
; WARNING: Disabling a module may cause linker errors if other modules
;          reference its symbols. See Oracle_main.asm for dependency notes.
!DISABLE_MUSIC     = 0

; Intro cutscene song IDs ($012C). Rain stays vanilla $03; Deku uses OW aux $12.
if !DISABLE_MUSIC == 0
  !Song_Rain       = $03
  !Song_DekuTheme  = $12
else
  !Song_Rain       = $03
  !Song_DekuTheme  = $03
endif

!DISABLE_OVERWORLD = 0
!DISABLE_DUNGEON   = 0
!DISABLE_SPRITES   = 0
!DISABLE_MASKS     = 0
!DISABLE_ITEMS     = 0
!DISABLE_MENU      = 0
!DISABLE_PATCHES   = 0

; --- Feature Toggle Flags ---
; Active RC features default to 1. Set to 0 to isolate a defect.
; Override these via Config/feature_flags.asm (generate with Scripts/Build/set_feature_flags.py).
; Sky room sky layer ($A0 proof): sheet EA slot6, row6 colours, BG1 fill.
!ENABLE_SKY_ROOM_SKY                = 1
; Sky overworld source art; the live project ROM carries the Sky maps ($87/$94).
!ENABLE_SKY_OVERWORLD_GRAPHICS      = 1
; Selected Sky map collision and tower entrance recognition. Required once the
; project ROM's room $0090 exit points at Sky map $87 (sky_d8_award.asm assert).
!ENABLE_SKY_OVERWORLD_ROUTE         = 1
; Native Sky calm overlay uses saved page9C graphics/palette; rain stays host.
!ENABLE_SKY_OVERLAY_SOURCE_PROFILE  = 1
; Five authored Glacia ice-block rooms use chutes for block return and damage pits for Link.
; AF/BF pit-damage reset shipped unconditionally (DNG-01); this flag adds AE/CF/DD + chute AI.
!ENABLE_D5_GLACIA_CHUTES            = 0
; 16-bit WaterFillTable tile_count (dw instead of db, capacity >255 tiles for widened $027).
; Default 0 while live $027 has 222 tiles and yaze (water_fill_zone.cc) serializes db counts;
; enable (=1) alongside the yaze dw writer when a >255-tile $027 basin lands.
!ENABLE_WATER_FILL_16BIT_COUNT       = 0
; D4 Living Water room-layout-coupled runtime hooks ($036/$037/$038/$045).
; Pure Bank $6F mechanics/Boss/Baby/Quest code stays active; room hooks stay off until Wave 5 layouts land.
!ENABLE_D4_LIVING_WATER_ROOMS       = 0
!ENABLE_MINECART_CART_SHUTTERS       = 0
; Room97 Bombchu shutter gate: off since the D6 Rail Layout $97 (scawful 2026-12-01)
; has no north shutter; the handler asserts the old door set when enabled.
!ENABLE_D6_CHU_GATE_97              = 0
!ENABLE_MINECART_LIFT_TOSS           = 0
!ENABLE_OCARINA_SONG_TINT            = 0
; Aux ABI 1 needs an explicitly bound authoring table; preserve ordinary ROMs.
!ENABLE_OW_AUX_EXTENSION              = 1
; M2 pause menu (decisions.org 2026-09-28: "Masks & Rings page after the M1
; playtest: layout A, one ring", "Masks stay Y items"). Permanent.
; One ring: one worn ring (RingSlot1). A new ring replaces the worn one; A on
; the worn ring takes it off. Ring effects read slot 1 only. File load moves
; an old save's slot 2/3 ring into an empty slot 1 and clears slots 2-3. The
; Quest page draws no rings.
; Page loop: L and R always move one page, wrapping Masks&Rings <- Items ->
; Quest; the Items "Y:RINGS" prompt and Y shortcut are removed.
; Map page (v4): a fourth page, Items -> Equipment -> Quest -> Map
; -> Items. Map opens the field map; the dungeon row sits under it. The six
; songs move from Equipment to the Quest bottom row.
; WRAM: MenuMapTravel_Pending $7E1EFF (Core/symbols.asm).
; D8 Sky boss (sprite $C3, Sprites/Bosses/d8_boss.asm):
; Somaria-socket qualified cycles, credited-hit counter, three stages;
; room $96 uses dungeon spriteset $2D (base ROM PC 0x110AB7).
!ENABLE_D8_FARORE_GRAPHICS          = 1 ; D8 Farore low4bpp, presence & companion polish

; Horse Form (!CurrentMask = $09) + Toto Ranch NPC ($2D) + fence jumps:
; Off until prototype art and behavior review are complete.
!ENABLE_HORSE_FORM                  = 1
; Park Epona where Link last dismounted outdoors (any OW area, not Ranch-only).
; Off by default on master; this stack enables it for A5 fold proof. WRAM-only.
!ENABLE_HORSE_PARK_ANYWHERE         = 1

; Lyra talkers: talk-only ShopMan ($BB) NPCs on the Lyra crescent island
; (parent $B3); placeholder text, no gates yet (Sprites/NPCs/lyra_talker.asm).
; Needs EARLY_GAME_BALANCE (its $BB dispatch).
!ENABLE_LYRA_TALKERS                = 1
; Sky talkers: Wind Tribe ($3E) and Loomi villagers ($2F) on OW $84-$8F and rooms
; $00F7/$0129. Their lines are placeholder $013B until the Sky text pack is approved,
; so 1.0 hides them (Elder Gentari and the 4F emissary stay). Dungeons/sky_d8_gate.asm.
!ENABLE_SKY_TALKERS                 = 0
; Dev/beta testing harness in Bank $3C (Util/item_cheat.asm): non-destructive
; L+R+X kit grant, runtime cache reinit, and WarpDispatcher (including Special
; Overworld $80-$BF cached-exit load and dungeon room fall). Default off so
; shipping ROM bytes are unchanged; opt in with --enable ENABLE_DEBUG_TOOLS.
!ENABLE_DEBUG_TOOLS                 = 0
; Native BRK/COP crash handler (Core/crash_handler.asm): SRAM crash record at
; $701E00 (Scripts/QA/crash_record.py) and a red hex crash screen. Beta default on.
!ENABLE_CRASH_HANDLER               = 1
; Test-only RNG seed pin (Core/rng_pin.asm): GetRandomInt ignores the PPU
; H-counter so recorded controller tapes replay across builds. QA/replay builds
; only (--enable ENABLE_RNG_PIN); never on in tester or shipping builds.
!ENABLE_RNG_PIN                     = 0
; Invisible Kalyxo Castle ($0B <-> $4B) breach spot warp at ($07C0, $0400):
; Flagged off until physical breach tile/event is placed and wired.
!ENABLE_FINALE_BREACH_SPOT_WARP     = 0
; Temporary Beta 1 in-game activation rules & grant hooks (Core/beta1_temp_unlocks.asm).
!ENABLE_BETA1_TEMP_UNLOCKS          = 1 ; [BETA1_TEMP_REMOVE_FOR_1_0]
; Act I beta: rockslide on the Beach Path -> Red Rock Desert bridge until D3 (Overworld/act1_redrock_gate.asm).
!ENABLE_ACT1_REDROCK_GATE           = 1 ; [ACT1_REDROCK_GATE_REMOVE]
; Minish World Content & Interactions (ground Minish NPCs via Sprite_Loomi $2F
; subtypes $09..$0D in OOSR v2 rooms $014B-$014F, scale-aware burrow/talk, and
; expanded dialogue $02AF..$02B7). Off by default until scawful approves 1.0
; inclusion; existing Act 1 / D1 / Abyss Minish core stays unconditionally active.
!ENABLE_MINISH_WORLD_CONTENT        = 0

; --- Section-specific Log Flags ---
; Set these to 1 to see detailed logs for that section, or 0 to hide them.
!LOG_MUSIC     = 1
!LOG_OVERWORLD = 1
!LOG_DUNGEON   = 1
!LOG_SPRITES   = 1
!LOG_MASKS     = 1
!LOG_ITEMS     = 1
!LOG_MENU      = 1

; =========================================================
; print_debug
;
; Purpose: Prints a message and the current PC value during assembly, 
;          but only if !DEBUG is enabled.
;
; Parameters:
;   message: The string to be printed.
; =========================================================
macro print_debug(message)
  if !DEBUG == 1
    print "<message> ", pc
  endif
endmacro

; =========================================================
; log_section
;
; Purpose: Prints a header for a major section during assembly.
;
; Parameters:
;   name: The section name to log.
;   flag: A boolean flag (e.g. !LOG_SPRITES) to control visibility.
; =========================================================
macro log_section(name, flag)
    if !DEBUG == 1 && <flag> == 1
        print ""
        print "---  <name>  ---"
        print ""
    endif
endmacro

; =========================================================
; log_start
;
; Purpose: Prints a standardized log message for the start of a named block.
;
; Parameters:
;   name: The block name.
;   flag: Control flag.
; =========================================================
macro log_start(name, flag)
    if !DEBUG == 1 && <flag> == 1
        print "$", pc, " > <name>"
    endif
endmacro

; =========================================================
; log_end
;
; Purpose: Prints a standardized log message for the end of a named block.
;
; Parameters:
;   name: The block name.
;   flag: Control flag.
; =========================================================
macro log_end(name, flag)
    if !DEBUG == 1 && <flag> == 1
        print "$", pc, " < <name>"
    endif
endmacro

; =========================================================
; OOS_LongEntry / OOS_LongExit
;
; Purpose: Standardize ABI handling for long-entry routines.
;          Preserves P and DB so caller M/X and data bank are restored.
;
; Usage:
;   OOS_LongEntry
;     ; SEP/REP as needed
;   ...
;   OOS_LongExit
; =========================================================
macro OOS_LongEntry()
    PHP
    PHB
    PHK
    PLB
endmacro

macro OOS_LongExit()
    PLB
    PLP
    RTL
endmacro

; =========================================================
; OOS_Hook / OOS_HookMx
;
; Purpose: Standardize hook declarations for hooks.json generation.
;          These macros only set org + emit an @hook tag for tooling.
;
; Usage:
;   %OOS_Hook($02C0C3, jsl, NewOverworld_SetCameraBounds, Overworld_SetCameraBounds)
;   %OOS_HookMx($02C0C3, jsl, NewOverworld_SetCameraBounds, Overworld_SetCameraBounds, 16, 8)
; =========================================================
macro OOS_Hook(addr, kind, target, name)
    org <addr>
    ; @hook module=Util name=<name> kind=<kind> target=<target>
endmacro

macro OOS_HookMx(addr, kind, target, name, expected_m, expected_x)
    org <addr>
    ; @hook module=Util name=<name> kind=<kind> target=<target> expected_m=<expected_m> expected_x=<expected_x>
endmacro


; Build-derived native reader mode. Direct legacy assembly stays disabled.
!SPECIAL_OVERWORLD_NATIVE = 0
; Entrance and trigger readers also assemble without generated native data.
; Only the authenticated experimental compiler may override this later.
!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0
