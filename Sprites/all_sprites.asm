; =========================================================

incsrc Core/sprite_macros.asm
incsrc "Sprites/sprite_registry_ids.asm"
!ABYSS_GBC_ENEMIES_NMI_DEFINED = 1

; =========================================================
; Bank $30
org    $308000
%log_start("Bank 30", !LOG_SPRITES)

incsrc Core/sprite_new_table.asm

; Bank $6B: Ferryman NPC & Overworld dock staging (zero bytes in Bank $2B/$30-$32)
pushpc
org $6B8000
  incsrc "Sprites/NPCs/ferryman.asm"
pullpc

%log_start("Sprite_Farore", !LOG_SPRITES)
incsrc "Sprites/NPCs/farore.asm"
%log_end("Sprite_Farore", !LOG_SPRITES)

%log_start("hyrule_dream", !LOG_SPRITES)
incsrc "Sprites/NPCs/hyrule_dream.asm"
%log_end("hyrule_dream", !LOG_SPRITES)

%log_start("Sprite_KydrogNPC", !LOG_SPRITES)
  ; The glade arrival and ambush grow Kydrog past bank $30's free space.
  ; Bank $3B mirrors low WRAM like $30, and its tail after the GBC form is
  ; unused (Masks/all_masks.asm asserts the GBC form stays below $3BF400).
  pushpc
  org $3BF400
    incsrc "Sprites/Bosses/kydrog.asm"
    assert pc() <= $3C0000, "Kydrog (glade ambush) crossed bank $3B"
  pullpc
%log_end("Sprite_KydrogNPC", !LOG_SPRITES)

%log_start("Sprite_MakuTree", !LOG_SPRITES)
incsrc "Sprites/NPCs/maku_tree.asm"
%log_end("Sprite_MakuTree", !LOG_SPRITES)

%log_start("Sprite_MaskSalesman", !LOG_SPRITES)
incsrc "Sprites/NPCs/mask_salesman.asm"
%log_end("Sprite_MaskSalesman", !LOG_SPRITES)

%log_start("windmill_guy", !LOG_SPRITES)
incsrc "Sprites/NPCs/windmill_guy.asm"
%log_end("windmill_guy", !LOG_SPRITES)

; Wayward Village <-> Loom Ranch Waves 1 & 2 ($30 traveling NPCs + quests,
; $3D Ranch Girl Malon upgrade, $07 Sub $01 Wise Staff Elder upgrade,
; WaywardTravel_Tick): owns Bank $34 slice $34BC00-$34DFFF (pushpc/pullpc ->
; 0 bytes in Bank $30, Bank $32, and Bank $2B). Included before bean_vendor.asm,
; ranch_girl.asm, and punching_goron_gfx.asm so all !WAYWARD_* guards are active.
%log_start("goron_villager_cast", !LOG_SPRITES)
incsrc "Sprites/NPCs/goron_villager_cast.asm"
%log_end("goron_villager_cast", !LOG_SPRITES)

%log_start("mm_deku_cast", !LOG_SPRITES)
incsrc "Sprites/NPCs/mm_deku_cast.asm"
%log_end("mm_deku_cast", !LOG_SPRITES)

%log_start("sea_zora_cast", !LOG_SPRITES)
incsrc "Sprites/NPCs/sea_zora_cast.asm"
%log_end("sea_zora_cast", !LOG_SPRITES)

if !DISABLE_ITEMS == 0
  !WAYWARD_TRADING_HOOKS = 1
endif
%log_start("wayward_villager", !LOG_SPRITES)
incsrc "Sprites/NPCs/wayward_villager.asm"
%log_end("wayward_villager", !LOG_SPRITES)

; Multi-tier authentic Minish Cap Hylian Spear Guards ($BC / Slot 1 == $49):
; owns Bank $5E slice $5EE000-$5EEFFF (pushpc/pullpc -> 0 B in Banks $30/$32/$2B).
; Included after wayward_villager.asm (tail chain) and before stalfos_patrol.asm
; and deku_baba.asm so !HYLIAN_GUARD_NMI_UPLOAD is active for both.
%log_start("hylian_guard", !LOG_SPRITES)
incsrc "Sprites/Enemies/hylian_guard.asm"
%log_end("hylian_guard", !LOG_SPRITES)

%log_start("village_elder", !LOG_SPRITES)
incsrc "Sprites/NPCs/village_elder.asm"
incsrc "Sprites/NPCs/bean_vendor.asm"
%log_end("village_elder", !LOG_SPRITES)

%log_start("octoboss", !LOG_SPRITES)
incsrc "Sprites/Bosses/octoboss.asm"
%log_end("octoboss", !LOG_SPRITES)

%log_start("mermaid", !LOG_SPRITES)
incsrc "Sprites/NPCs/mermaid.asm"
%log_end("mermaid", !LOG_SPRITES)

%log_start("maple", !LOG_SPRITES)
incsrc "Sprites/NPCs/maple.asm"
%log_end("maple", !LOG_SPRITES)

%log_start("maple_event", !LOG_SPRITES)
incsrc "Sprites/NPCs/maple_event.asm"
%log_end("maple_event", !LOG_SPRITES)

; Wisdom dream scene: whole file under !ENABLE_DREAM_WISDOM_SCENE.
%log_start("dream_wisdom", !LOG_SPRITES)
incsrc "Sprites/NPCs/dream_wisdom.asm"
%log_end("dream_wisdom", !LOG_SPRITES)

; Dream room BG sheets: !ENABLE_DREAM_ROOM_SHEETS and the Wisdom scene.
%log_start("dream_rooms", !LOG_SPRITES)
incsrc "Sprites/NPCs/dream_rooms.asm"
%log_end("dream_rooms", !LOG_SPRITES)

; Power dream scene: whole file under !ENABLE_DREAM_POWER_SCENE.
%log_start("dream_power", !LOG_SPRITES)
incsrc "Sprites/NPCs/dream_power.asm"
%log_end("dream_power", !LOG_SPRITES)

!ABYSS_MINIBOSS_HOOKS = 1
%log_start("manhandla", !LOG_SPRITES)
!GROTTO_MANHANDLA_NMI = 1
incsrc "Sprites/Bosses/manhandla.asm"
incsrc "Sprites/Bosses/manhandla_grotto.asm"
%log_end("manhandla", !LOG_SPRITES)

%log_start("business_scrub", !LOG_SPRITES)
incsrc "Sprites/Enemies/business_scrub.asm"
%log_end("business_scrub", !LOG_SPRITES)

%log_start("eon_scrub", !LOG_SPRITES)
incsrc "Sprites/Enemies/eon_scrub.asm"
%log_end("eon_scrub", !LOG_SPRITES)

%log_start("goriya", !LOG_SPRITES)
incsrc "Sprites/Enemies/goriya.asm"
%log_end("goriya", !LOG_SPRITES)

%log_start("darknut", !LOG_SPRITES)
if defined("WIND_TRIBE_WRAM_DEFINED")
  !CASTLE_DARKNUT_LAYOUT = 1
  !CAPTAIN_PHANTOM_DARKNUT_ART = 1
endif
incsrc "Sprites/Enemies/darknut.asm"
%log_end("darknut", !LOG_SPRITES)

%log_start("custom_guard", !LOG_SPRITES)
incsrc "Sprites/Enemies/custom_guard.asm"
%log_end("custom_guard", !LOG_SPRITES)

; Intro village Stalfos patrol: own org in bank $3A, no bank $30 bytes.
  incsrc "Sprites/Enemies/stalfos_patrol.asm"

; Ganondorf finale phase 1: own org in bank $2A, no bank $30 bytes.
  incsrc "Sprites/Bosses/ganondorf.asm"

%log_start("sea_urchin", !LOG_SPRITES)
incsrc "Sprites/Enemies/sea_urchin.asm"
%log_end("sea_urchin", !LOG_SPRITES)

; Fast Bank $6A WaterBug ($81 Hover, zero bytes in Banks $2B/$30-$32).
incsrc "Sprites/Enemies/water_bug.asm"

%log_start("korok", !LOG_SPRITES)
incsrc "Sprites/NPCs/korok.asm"
%log_end("korok", !LOG_SPRITES)

%log_start("vasu", !LOG_SPRITES)
incsrc "Sprites/NPCs/vasu.asm"
%log_end("vasu", !LOG_SPRITES)

; Bank $79 sprite overflow ($798000-$79F05F, freed by the wardrobe cut;
; scawful 2026-12-08). Whole modules reached through the long sprite table
; or JSL. Bank $79 does not mirror low WRAM, so each moved entry sets
; DBR = $00 and reads its own tables long. The slices chain in include order
; (Keese, Helmet ChuChu, Night Poe); $79F060+ belongs to d8_boss_storm.asm.
; Keese + Vampire Bat left bank $30 on 2026-12-08 (111 B free).
pushpc
org $798000 ; @manifest-org-bank=$79
Bank79SpriteOverflow_Start:
  %log_start("keese", !LOG_SPRITES)
  incsrc "Sprites/Enemies/keese.asm"
  %log_end("keese", !LOG_SPRITES)

  %log_start("vampire_bat", !LOG_SPRITES)
  incsrc "Sprites/Bosses/vampire_bat.asm"
  %log_end("vampire_bat", !LOG_SPRITES)

  %log_start("captain_phantom", !LOG_SPRITES)
  incsrc "Sprites/Bosses/captain_phantom.asm"
  %log_end("captain_phantom", !LOG_SPRITES)
Bank79SpriteOverflow_KeeseEnd:
  assert pc() <= $79F060, "Bank $79 sprite overflow reached the D8 storm tail at $79F060"
pullpc

%log_start("bottle_vendor", !LOG_SPRITES)
incsrc "Sprites/NPCs/bottle_vendor.asm"
%log_end("bottle_vendor", !LOG_SPRITES)

%log_start("leever", !LOG_SPRITES)
incsrc "Sprites/Enemies/leever.asm"
%log_end("leever", !LOG_SPRITES)

%log_start("pedestal", !LOG_SPRITES)
incsrc "Sprites/Objects/pedestal.asm"
%log_end("pedestal", !LOG_SPRITES)

DontTeleportWithoutFlippers:
{
  LDA.l $7EF356 : BNE +
    RTL
  +
  LDA.b #$2E : STA.b $11
  RTL
}

; SpriteDraw_Roller ($058EE6) hook for the spiked log Rollers ($5D-$60).
; Discord #036 / D-30: the vanilla defer only re-sorts when Link stands within
; 16 px of the log's left origin and sorts by ground Y ($20), so a Link
; jumping with Roc's Feather over the middle of a 64-128 px log, or still
; north of it mid-arc, saw the log drawn over him. When Link is airborne
; ($4D != 0 and $24 a positive height; $24 = $FFFF on the ground) on the log's
; floor and over this log's whole span, the log asks for the below-Link
; region through OamAlloc_DeferToPlayerFit: if region B (48 B) cannot fit it,
; it keeps its own slots, so two logs never share or spill OAM. Every other
; case keeps the vanilla defer.
; Entry/exit: M=8, X=8, X = sprite slot, DBR = caller's. Replays the
; overwritten LDA.w $0DC0,X : ASL A. Clobbers Y and $0C-$0F (the vanilla
; defer and allocator clobber $0C-$0F too); X and DBR are preserved.
PutRollerBeneathLink:
{
  LDA.w $0F20,X : CMP.b $EE : BNE .vanilla
  LDA.b $4D : BEQ .vanilla
  LDA.b $25 : BMI .vanilla
  ORA.b $24 : BEQ .vanilla
  JSR Roller_IsLinkOverLog : BCS .vanilla
    LDA.w $0E40,X : AND.b #$1F : INC A : ASL A : ASL A
    LDY.b #$00 ; region B
    JSL OamAlloc_DeferToPlayerFit
    BRA .draw
  .vanilla
  JSL Sprite_OAM_AllocateDeferToPlayer
  .draw
  LDA.w $0DC0,X
  ASL A
  RTL
}

; In: M=8 X=8, X = roller slot. Out: M=8, carry clear = Link is over this log.
; Along the log: within 16 px of either end (4 segments = 64 px, 8 = 128 px;
; $0D80 picks the count, $0DC0 bit 1 set = horizontal log). Across it: the
; vanilla defer window (ground Y+8 in -32..+39 px, or X in -16..+15 px).
; Clobbers A, Y, $0C-$0F.
Roller_IsLinkOverLog:
{
  LDA.w $0D30,X : XBA : LDA.w $0D10,X
  REP #$20
  EOR.w #$FFFF : SEC : ADC.b $22 : STA.b $0E ; dx = Link X - log X
  SEP #$20
  LDA.w $0D20,X : XBA : LDA.w $0D00,X
  REP #$20
  EOR.w #$FFFF : SEC : ADC.b $20
  CLC : ADC.w #$0008 : STA.b $0C             ; dy = Link Y + 8 - log Y
  SEP #$20
  LDA.w $0DC0,X : AND.b #$02 : BEQ .vertical
    REP #$20
    LDA.b $0C : CLC : ADC.w #$0020 : CMP.w #$0048 : BCS .exit
    LDA.b $0E
    BRA .along
  .vertical
    REP #$20
    LDA.b $0E : CLC : ADC.w #$0010 : CMP.w #$0020 : BCS .exit
    LDA.b $0C
  .along
  CLC : ADC.w #$0010                         ; -16 px margin before the origin
  LDY.w $0D80,X : BNE .eight_segments
    CMP.w #$0060 : BRA .exit                 ; 64 px + 16 px margin each end
  .eight_segments
    CMP.w #$00A0                             ; 128 px + 16 px margin each end
  .exit
  SEP #$20
  RTS
}

Graphics_Transfer:
{
  ; Hooked into UnderworldTransition_ScrollRoom ($02BE5E). Keep this hook
  ; transparent to the caller: preserve DB/X/Y/P and re-emit the original
  ; `LDA $11 : CMP #$02` flags for the caller's branch.
  PHP
  PHX
  PHY
  PHB : PHK : PLB

  ; Room $005B (D1 Giant Helmet ChuChu Miniboss arena, D1 v4; Light World only):
  ; DMA only Slots 2-3 ($5800-$5FFF = ManhandlaGraphics+$1000) so Slot 0-1
  ; dungeon enemies ($7E/$23/$24/$61) retain intact VRAM.
  ; Room $005A is owned by GrottoManhandla (manhandla_grotto.asm): no load here.
  LDA.l $7EF3CA : CMP.b #$40 : BEQ .post_d1_miniboss
  LDA.b $A1 : BNE .post_d1_miniboss
  LDA.b $A0 : CMP.b #$5B : BNE .post_d1_miniboss
    JSL ApplyGiantChuchuGraphics
    JSL ApplyManhandlaPalette
  .post_d1_miniboss

  JSL D8Boss_LoadGfx ; room $96 only (Sprites/Bosses/d8_boss.asm)
  JSL AbyssGbc_GraphicsTransfer ; Eon Abyss ($7EF3CA == #$40) mini-boss & GBC Manhandla

  PLB
  PLY
  PLX
  PLP

  LDA.b $11 : CMP.b #$02
  RTL
}

; Keep the complete unit and its short-call targets together. Bank $3A mirrors
; low WRAM like $30, so the sprite's PHK/PLB and absolute RAM accesses still work.
pushpc
org $3AA000
  %log_start("ice_block", !LOG_SPRITES)
  incsrc "Sprites/Objects/ice_block.asm"
  assert pc() <= $3AA800, "Ice block code reached the Boss Director allocation"
  %log_end("ice_block", !LOG_SPRITES)
pullpc

; swap_diamond moved to the end of bank $32 (2026-11-16): bank $30 had 24 B free.

if !ENABLE_D8_FARORE_GRAPHICS == 1
  ; Append within the existing sprite stream; retain the bank's hard boundary.
  incsrc "Sprites/NPCs/farore_d8_follow.asm"
endif

; Moved from bank $32 (2026-11-16): bank-neutral, see the bank $32 note.
%log_start("cloud_bridge", !LOG_SPRITES)
incsrc "Sprites/Objects/cloud_bridge.asm"
%log_end("cloud_bridge", !LOG_SPRITES)

; Deku Leaf subtypes 1+ (Root Nexus spore vents, sap currents, curtains, log).
%log_start("root_nexus_devices", !LOG_SPRITES)
incsrc "Sprites/Objects/root_nexus_devices.asm"
%log_end("root_nexus_devices", !LOG_SPRITES)

; Sprites/NPCs/ranch_milk.asm is included from Items/all_items.asm
; (bank $2B): bank $30 is full once the playtest features are on.

; Sprites/NPCs/lyra_talker.asm is included from Items/all_items.asm
; (bank $2B): banks $30 and $32 are full.

if defined("CASTLE_DARKNUT_LAYOUT")
  ; Sprite_Darknut_Draw tail dispatch. A miss replays the displaced six bytes.
  CastleDarknut_SelectLayout:
    JSL CastleDarknut_TryDraw : BCC .legacy
    CLC : RTS
  .legacy
    PHX
    LDX.w DarknutDrawTileCounts,Y
    LDY.b #$00
    JMP.w Sprite_Darknut_Draw_nextTile
endif
assert pc() <= $30FC80, "Bank $30 sprite code reached KydrogBoss tail at $30FC80"
assert pc() >= $308000, "Bank $30 sprite code left its bank (org without pushpc/pullpc?)"
print "Bank30 Free Space: ", dec($30FC80-pc()), " bytes"

%log_end("Bank 30", !LOG_SPRITES)

; =========================================================
; Bank $31
org    $318000
%log_start("Bank 31", !LOG_SPRITES)

incsrc Core/sprite_functions.asm
incsrc Core/oam_alloc_guard.asm

%log_start("kydrog_boss", !LOG_SPRITES)
incsrc "Sprites/Bosses/kydrog_boss.asm"
%log_end("kydrog_boss", !LOG_SPRITES)

%log_start("deku_scrub", !LOG_SPRITES)
incsrc "Sprites/NPCs/deku_scrub.asm"
%log_end("deku_scrub", !LOG_SPRITES)

; anti_kirby moved to Bank $32 (2026-11-21) for Bank $31 headroom.

; Helmet ChuChu left bank $31 on 2026-12-08 (70 B free): bank $79 sprite
; overflow, see the block at Bank79SpriteOverflow_Start.
pushpc
org Bank79SpriteOverflow_KeeseEnd ; @manifest-org-bank=$79
  %log_start("helmet_chuchu", !LOG_SPRITES)
  incsrc "Sprites/Enemies/helmet_chuchu.asm"
  %log_end("helmet_chuchu", !LOG_SPRITES)
Bank79SpriteOverflow_HelmetChuchuEnd:
  assert pc() <= $79F060, "Bank $79 sprite overflow reached the D8 storm tail at $79F060"
pullpc

; booki moved to the bank $35 tail (2026-11-16), see the block after wolfos.

%log_start("thunder_ghost", !LOG_SPRITES)
incsrc "Sprites/Enemies/thunder_ghost.asm"
%log_end("thunder_ghost", !LOG_SPRITES)

; Predeclare Wave 2 NMI upload flags so switch_track.asm / minecart.asm / village_animals.asm
; emit their JSL hooks even when included before minecart_4bpp.asm / cats_cuccos_4bpp.asm.
if not(defined("MINECART_4BPP_NMI_UPLOAD"))
  !MINECART_4BPP_NMI_UPLOAD = 1
endif
if not(defined("CATS_CUCCOS_4BPP_NMI_UPLOAD"))
  !CATS_CUCCOS_4BPP_NMI_UPLOAD = 1
endif

%log_start("switch_track", !LOG_SPRITES)
incsrc "Sprites/Objects/switch_track.asm"
%log_end("switch_track", !LOG_SPRITES)

%log_start("mineswitch", !LOG_SPRITES)
incsrc "Sprites/Objects/mineswitch.asm"
%log_end("mineswitch", !LOG_SPRITES)

%log_start("village_dog", !LOG_SPRITES)
incsrc "Sprites/NPCs/village_dog.asm"
%log_end("village_dog", !LOG_SPRITES)

%log_start("minecart", !LOG_SPRITES)
incsrc "Sprites/Objects/minecart.asm"
%log_end("minecart", !LOG_SPRITES)

%log_start("dark_link", !LOG_SPRITES)
incsrc "Sprites/Bosses/dark_link.asm"
%log_end("dark_link", !LOG_SPRITES)

; puffstool moved to Bank $32 (2026-11-21) for Bank $31 headroom.

%log_start("deku_leaf", !LOG_SPRITES)
; Also beach whirlpool
incsrc "Sprites/Objects/deku_leaf.asm"
%log_end("deku_leaf", !LOG_SPRITES)

%log_start("portal_sprite", !LOG_SPRITES)
incsrc "Sprites/Objects/portal_sprite.asm"
%log_end("portal_sprite", !LOG_SPRITES)

; impa lives in the Bank $2E far tail ($2EA800-$2EAFFF) for Bank $31 headroom.

%log_start("poltergeist", !LOG_SPRITES)
incsrc "Sprites/Enemies/poltergeist.asm"
%log_end("poltergeist", !LOG_SPRITES)

; pols_voice moved to the bank $35 tail (2026-11-16), see the block after wolfos.

%log_start("wolfos", !LOG_SPRITES)
incsrc "Sprites/Bosses/wolfos.asm"
%log_end("wolfos", !LOG_SPRITES)

; Booki and Pols Voice moved to the Deku Link bank tail (2026-11-16): bank $31
; had 83 B free (fail floor 64 B). Both are bank-neutral: the dispatcher reaches
; them through dl pointers, the _Long and _Prep entries do PHB/PHK/PLB, their
; tables are local, JSR targets stay inside this pair, and outward calls are
; JSL. Bank $35 mirrors low WRAM like $30. Masks/all_masks.asm asserts the Deku
; code stays below $35F800.
; Garo's bank-neutral entry gateways (Garo_Prep/DrawHook/Healing, 90 B) joined
; this tail on 2026-12-05: bank $31 had 33 B free under the beta flag profile
; (fail floor 64 B). Vanilla hooks reach them by JSL/JML, they set DBR with
; PHB/PHK/PLB, JSR stays inside the block and outward calls are JSL/JML. Its
; Bank $6B duel slice keeps its own org.
pushpc
org $35F800
Bank35SpriteTail_CodeStart:
  ; Slot-aware $B0 chr base shared by Booki ($CC) and ThunderGhost ($CD, bank $33 JSL).
  incsrc "Sprites/sprite_sheet_b0_slot.asm"

  %log_start("booki", !LOG_SPRITES)
  incsrc "Sprites/Enemies/booki.asm"
  %log_end("booki", !LOG_SPRITES)

  %log_start("pols_voice", !LOG_SPRITES)
  incsrc "Sprites/Enemies/pols_voice.asm"
  %log_end("pols_voice", !LOG_SPRITES)

  %log_start("garo", !LOG_SPRITES)
  incsrc "Sprites/NPCs/garo.asm"
  %log_end("garo", !LOG_SPRITES)
Bank35SpriteTail_CodeEnd:

  assert pc() <= $360000, "Bank $35 sprite tail (Booki/Pols Voice/Garo) crossed bank $35"
  assert pc() >= $35F800, "Booki/Pols Voice left their bank $35 slot (org without pushpc/pullpc?)"
  print "Bank35 sprite tail used: ", dec(pc()-$35F800), " bytes"
pullpc

; ice_block moved to the end of Bank $30 (2026-09-26): Bank $31 had 10 bytes
; free and Bank $30 had ~4.4 KB. Append new sprites to Bank $30 or $32 first.

; garo entry gateways live in the bank $35 tail (2026-12-05), see the block after wolfos.

; Moved from bank $32 (full after the Finale boss code, 2026-11-04). Both are
; bank-neutral: JSL entry; Garo sets DBR via PHK/PLB and reads WRAM only.
; Unconditional Darknut weapon publication; DBR remains bank $30.
incsrc "Sprites/Enemies/darknut_weapon_hitbox.asm"

; business_scrub_shield lives in the Bank $2E far tail ($2EA800-$2EAFFF) for Bank $31 headroom.

  ; Room $78 key-after-Lanmolas hook + helper macros used by lanmola.asm.
  incsrc "Sprites/Bosses/lanmola_room78.asm"
  ; Surface/stagger states live in Items/all_items.asm (bank $2B): banks
  ; $30/$31 are full when D8 Farore follow is also on.

; Defines the Goron88 shared-stop macros only (no bytes here). Bank $31 is
; full: the occupancy check is emitted in Items/all_items.asm (bank $2B).
incsrc "Sprites/Objects/minecart_shared_stop.asm"

; D7 Dread Galleon exterior approach (boarding camera + boat_obj restore).
incsrc "Overworld/d7_galleon_approach.asm"
; D7 docks ferryman foreshadow text $2F0 + its pointer install.
incsrc "Core/d7_galleon_dialogue.asm"

assert pc() <= $320000, "Bank $31 sprite region overflow"
assert pc() >= $318000, "Bank $31 sprite code left its bank (org without pushpc/pullpc?)"
print "Bank31 Free Space: ", dec($320000-pc()), " bytes"

%log_end("Bank 31", !LOG_SPRITES)

; =========================================================
; Bank $32
org $328000
%log_start("Bank 32", !LOG_SPRITES)

; Shared boss code (JSL only) comes first: its macros are used by the
; Kydreeok files below. Bank $31 has no room for it.
%log_start("boss_kit", !LOG_SPRITES)
incsrc "Sprites/Bosses/boss_kit.asm"
%log_end("boss_kit", !LOG_SPRITES)

; Boss pacing (its code is in bank $3A; only labels land here).
incsrc "Sprites/Bosses/boss_director.asm"

%log_start("twinrova", !LOG_SPRITES)
incsrc "Sprites/Bosses/twinrova.asm"
%log_end("twinrova", !LOG_SPRITES)

%log_start("kydreeok", !LOG_SPRITES)
incsrc "Sprites/Bosses/kydreeok.asm"
%log_end("kydreeok", !LOG_SPRITES)

%log_start("kydreeok_head", !LOG_SPRITES)
incsrc "Sprites/Bosses/kydreeok_head.asm"
%log_end("kydreeok_head", !LOG_SPRITES)

%log_start("bug_net_kid", !LOG_SPRITES)
incsrc "Sprites/NPCs/bug_net_kid.asm"
%log_end("bug_net_kid", !LOG_SPRITES)

%log_start("king_dodongo", !LOG_SPRITES)
incsrc "Sprites/Bosses/king_dodongo.asm"
%log_end("king_dodongo", !LOG_SPRITES)

%log_start("arrghus", !LOG_SPRITES)
incsrc "Sprites/Bosses/arrghus.asm"
%log_end("arrghus", !LOG_SPRITES)

%log_start("fortune_teller", !LOG_SPRITES)
incsrc "Sprites/NPCs/fortune_teller.asm"
%log_end("fortune_teller", !LOG_SPRITES)

%log_start("ranch_girl", !LOG_SPRITES)
incsrc "Sprites/NPCs/ranch_girl.asm"
incsrc "Sprites/NPCs/ranch_milk.asm"
%log_end("ranch_girl", !LOG_SPRITES)

%log_start("toadstool_inhabitants", !LOG_SPRITES)
incsrc "Sprites/NPCs/toadstool_inhabitants.asm"
incsrc "Sprites/NPCs/chest_hut_game.asm"
%log_end("toadstool_inhabitants", !LOG_SPRITES)

; cloud_bridge moved to the end of bank $30 (2026-11-16): the Kydreeok
; chamber plate code filled bank $32. It is bank-neutral (long entries with
; PHK/PLB, outward calls are JSL).

; Moved from bank $30 (2026-11-16) for bank headroom. Bank-neutral: the
; dispatcher reaches it through dl pointers, both entries do PHK/PLB, its
; tables are local, and outward calls are JSL.
%log_start("swap_diamond", !LOG_SPRITES)
incsrc "Sprites/Objects/swap_diamond.asm"
%log_end("swap_diamond", !LOG_SPRITES)

; Moved from bank $2C (2026-11-18). Bank-neutral, long entries/exits.
%log_start("follower_swim_draw", !LOG_SPRITES)
incsrc "Sprites/NPCs/follower_swim_draw.asm"
%log_end("follower_swim_draw", !LOG_SPRITES)

; Returned from Bank $2B (Items/all_items.asm) once boss raw graphics moved to Banks $54/$57.
%log_start("piratian", !LOG_SPRITES)
incsrc "Sprites/NPCs/piratian.asm"
%log_end("piratian", !LOG_SPRITES)

%log_start("hook_swap_brothers", !LOG_SPRITES)
incsrc "Sprites/NPCs/hook_swap_brothers.asm"
%log_end("hook_swap_brothers", !LOG_SPRITES)

%log_start("chain_chomp_opt", !LOG_SPRITES)
incsrc "Sprites/Enemies/chain_chomp_opt.asm"
%log_end("chain_chomp_opt", !LOG_SPRITES)

; Burnable doorway web ($B7): main code + tiles own fixed bank $36 slot
; $36F200-$36F7FF (pushpc/pullpc); Gust Jar helper emits into Bank $32.
!KD_ARENA_RUBBLE = $D6 ; dynamic C8 debris, outside the placed-subtype range
%log_start("dungeon_web", !LOG_SPRITES)
incsrc "Sprites/Objects/dungeon_web.asm"
%log_end("dungeon_web", !LOG_SPRITES)

; Rideable Gust Jar lily pad ($AD): bank-neutral in Bank $32; common OBJ tiles
; ($42/$43/$52/$53/$7C/$7D) uploaded via DungeonWeb_UploadCommonArt ($00E726).
%log_start("lily_pad", !LOG_SPRITES)
incsrc "Sprites/Objects/lily_pad.asm"
%log_end("lily_pad", !LOG_SPRITES)

; Lyra Sea ($A0-$BF) dock-map predicates for King of Red Lions mooring (MECH-04).
%log_start("korl_sea_dock", !LOG_SPRITES)
incsrc "Sprites/Objects/korl_sea_dock.asm"
%log_end("korl_sea_dock", !LOG_SPRITES)

; Workspace NPCs (Minish Cap Punching Goron $F2 sub2 -> native 3BPP $FA,
; GBC World Tingle $22 WORLDFLAG!=0 -> native 3BPP $FB, Custom Green Great
; Fairy $C8 -> native 3BPP $AC/spr39): Bank $32, 0 bytes Bank $2B, 0 custom NMI DMA.
%log_start("punching_goron_gfx", !LOG_SPRITES)
incsrc "Sprites/NPCs/punching_goron_gfx.asm"
%log_end("punching_goron_gfx", !LOG_SPRITES)

%log_start("gbc_tingle_gfx", !LOG_SPRITES)
incsrc "Sprites/NPCs/gbc_tingle_gfx.asm"
%log_end("gbc_tingle_gfx", !LOG_SPRITES)

%log_start("great_fairy", !LOG_SPRITES)
incsrc "Sprites/NPCs/great_fairy.asm"
%log_end("great_fairy", !LOG_SPRITES)

; Minish Cap Deku Baba ($86, sub 0=enemy in Kalyxo bush, sub 1=Deku Stick drop).
; Included before deku_flower_gfx.asm so !DEKU_BABA_NMI_UPLOAD is defined for the
; zero-Bank-$2B NMI tail-call from DekuLeaf_NmiUpload. Bank $32.
%log_start("deku_baba", !LOG_SPRITES)
incsrc "Sprites/Enemies/deku_baba.asm"
%log_end("deku_baba", !LOG_SPRITES)

; Majora's Mask-style ground Deku Flower VRAM streamer & 4BPP art ($77).
; Included before pig_moblin.asm so !DEKU_LEAF_NMI_UPLOAD is defined for the
; zero-Bank-$2B NMI tail-call from PigMoblin_NmiUpload. Bank $32.
%log_start("deku_flower_gfx", !LOG_SPRITES)
incsrc "Sprites/Objects/deku_flower_gfx.asm"
%log_end("deku_flower_gfx", !LOG_SPRITES)

; Endgame Pig Moblin (sub 0=Green Guard, sub 1=Blue Elite) ($9C, GameyFireBro art).
; Included before lyra_sea_enemies.asm so !PIG_MOBLIN_NMI_UPLOAD is defined for
; the zero-Bank-$2B NMI tail-call from LyraSea_NmiUpload. Bank $32.
%log_start("pig_moblin", !LOG_SPRITES)
incsrc "Sprites/Enemies/pig_moblin.asm"
%log_end("pig_moblin", !LOG_SPRITES)

; Lyra Sea Cheep-Cheep (sub 0) & Blooper (sub 1) ($AB, GameyFireBro art).
; Included before night_poe.asm so !LYRA_SEA_NMI_UPLOAD is defined for the
; zero-Bank-$2B NMI tail-call from NightPoe_NmiUpload. Bank $32.
%log_start("lyra_sea_enemies", !LOG_SPRITES)
incsrc "Sprites/Enemies/lyra_sea_enemies.asm"
%log_end("lyra_sea_enemies", !LOG_SPRITES)

; Nighttime Lantern Poe ($B4, GameyFireBro EoW art): zero-lag ghost enemy for
; nighttime Epona rides (Subtype 0) or always-on haunts (Subtype 1).
; Left bank $32 on 2026-12-08 (75 B free): bank $79 sprite overflow, see the
; block at Bank79SpriteOverflow_Start. The last slice prints the bank's room.
pushpc
org Bank79SpriteOverflow_HelmetChuchuEnd ; @manifest-org-bank=$79
  %log_start("night_poe", !LOG_SPRITES)
  incsrc "Sprites/Enemies/night_poe.asm"
  %log_end("night_poe", !LOG_SPRITES)
  %log_start("goron_d6_crew", !LOG_SPRITES)
  incsrc "Sprites/NPCs/goron_d6_crew.asm"
  %log_end("goron_d6_crew", !LOG_SPRITES)
  %log_start("d6_crew_systems", !LOG_SPRITES)
  incsrc "Dungeons/d6_crew_systems.asm"
  %log_end("d6_crew_systems", !LOG_SPRITES)
  %log_start("d6_form_switches", !LOG_SPRITES)
  incsrc "Dungeons/d6_form_switches.asm"
  %log_end("d6_form_switches", !LOG_SPRITES)
if !ENABLE_D8_FARORE_GRAPHICS == 1
  !SHRINE_POWER_DARKNUT_GFX = 1 ; both indoor load paths chain through this wrapper
  incsrc "Sprites/Enemies/shrine_power_darknut_gfx.asm"
endif
if defined("CASTLE_DARKNUT_LAYOUT")
  incsrc "Sprites/Enemies/castle_darknut.asm"
endif
if defined("SKY_D8_GATE_DEFINED")
  incsrc "Sprites/NPCs/farore_sky_follow.asm"
endif
Bank79SpriteOverflow_End:
  assert pc() <= $79F060, "Bank $79 sprite overflow reached the D8 storm tail at $79F060"
  print "Bank79 sprite overflow used: ", dec(Bank79SpriteOverflow_End-Bank79SpriteOverflow_Start), " bytes"
  print "Bank79 Free Space: ", dec($79F060-Bank79SpriteOverflow_End), " bytes"
pullpc

; In-place overworld consumable harvesting (Q-OOS-06 Option A: Banana, Seashell,
; Honeycomb, Deku Stick). Bank $32; 0 bytes in Bank $2B.
%log_start("consumable_harvest", !LOG_OVERWORLD)
incsrc "Overworld/consumable_harvest.asm"
%log_end("consumable_harvest", !LOG_OVERWORLD)

; Running Man ($74) Epona anti-loop & anti-cheese hooks. Bank $32; 0 bytes in Bank $2B.
%log_start("running_man_epona", !LOG_SPRITES)
incsrc "Sprites/NPCs/running_man_epona.asm"
%log_end("running_man_epona", !LOG_SPRITES)

; Relocated from Bank $31 (2026-11-21) to keep Bank $31 strictly under $320000.
%log_start("anti_kirby", !LOG_SPRITES)
incsrc "Sprites/Enemies/anti_kirby.asm"
%log_end("anti_kirby", !LOG_SPRITES)

%log_start("stretch_mushroom", !LOG_SPRITES)
incsrc "Sprites/Objects/stretch_mushroom.asm"
%log_end("stretch_mushroom", !LOG_SPRITES)

%log_start("puffstool", !LOG_SPRITES)
incsrc "Sprites/Enemies/puffstool.asm"
incsrc "Sprites/NPCs/syrup_hut.asm"
incsrc "Sprites/NPCs/blade_brothers.asm"
%log_end("puffstool", !LOG_SPRITES)

; Sky Islands NPCs: The Loomi ($2F, OOSG W2/3 $F7 Slot 1) & The Wind Tribe ($3E, OOSG W2/3 $F8 Slot 2).
; Bank $32; 0 bytes in Bank $2B; 0 custom NMI DMA / 0 custom palette DMA.
%log_start("sky_loomi", !LOG_SPRITES)
incsrc "Sprites/NPCs/sky_loomi.asm"
%log_end("sky_loomi", !LOG_SPRITES)

%log_start("sky_wind_tribe", !LOG_SPRITES)
incsrc "Sprites/NPCs/sky_wind_tribe.asm"
%log_end("sky_wind_tribe", !LOG_SPRITES)

; Shared vanilla NPC fast-exit guards ($05E1A7 / $1EF4F3) in Bank $66 ($668F00..$668FFF).
%log_start("npc_perf_guards", !LOG_SPRITES)
incsrc "Sprites/NPCs/npc_perf_guards.asm"
%log_end("npc_perf_guards", !LOG_SPRITES)

; Running Man ($74, LW OW $00 Slot 3): MC 4BPP linear sprite sheet + OAM override.
; Bank $67 (after SkyLoomi_Bank67End); 0 bytes in Bank $2B / Bank $32; 0 custom palette DMA.
%log_start("running_man_4bpp", !LOG_SPRITES)
incsrc "Sprites/NPCs/running_man_4bpp.asm"
%log_end("running_man_4bpp", !LOG_SPRITES)

; Minecarts ($A3) & SwitchTrack ($B0) 4BPP Slot 1 + SP-6: Bank $74 tail ($74D280+); 0 B in Bank $30-$32/$2B.
%log_start("minecart_4bpp", !LOG_SPRITES)
incsrc "Sprites/Objects/minecart_4bpp.asm"
%log_end("minecart_4bpp", !LOG_SPRITES)

; Village Cats ($28 Action 3) & Cuccos ($0B) 4BPP LW SP4: Bank $73 ($739E00+); 0 B in Bank $30-$32.
%log_start("cats_cuccos_4bpp", !LOG_SPRITES)
incsrc "Sprites/NPCs/cats_cuccos_4bpp.asm"
%log_end("cats_cuccos_4bpp", !LOG_SPRITES)

; Crescent Island Thieves ($BB on $B3) Authentic MC 4BPP Cast: Bank $73 ($73D000..$73DFFF); 0 B in Bank $30-$32.
%log_start("crescent_thieves_4bpp", !LOG_SPRITES)
incsrc "Sprites/NPCs/crescent_thieves_4bpp.asm"
%log_end("crescent_thieves_4bpp", !LOG_SPRITES)

; Light World Koume & Kotake ($2E): Bank $6D ($6DCB00+); 0 B in Bank $32/$2B.
%log_start("glacia_lw_witches", !LOG_SPRITES)
incsrc "Sprites/NPCs/glacia_lw_witches.asm"
%log_end("glacia_lw_witches", !LOG_SPRITES)

%log_start("lost_woods_squirrel", !LOG_SPRITES)
incsrc "Sprites/NPCs/lost_woods_squirrel.asm"
%log_end("lost_woods_squirrel", !LOG_SPRITES)

; Giant Helmet ChuChu Miniboss ($05 sub $01..$03) & Helmet ChuChu Gust/Slot helpers
; in the Bank $2B tail after Dream Entry FX ($2BF600-$2BFFFF). The code runs
; with DBR = its own bank (PHK : PLB), so the bank must stay < $40 to mirror
; low WRAM. It left Bank $2F so expanded messages own $2F8026-$2FFDFF alone.
pushpc
org $2BF600
GiantHelmetChuchu_CodeStart:
%log_start("giant_helmet_chuchu", !LOG_SPRITES)
incsrc "Sprites/Enemies/giant_helmet_chuchu.asm"
%log_end("giant_helmet_chuchu", !LOG_SPRITES)
GiantHelmetChuchu_CodeEnd:
assert pc() <= $2C0000, "Giant Helmet ChuChu exceeded Bank $2B slice ($2BF600-$2BFFFF)"
pullpc

; Relocated from tight Bank $31 into the Bank $2E far tail immediately after
; Manhandla_FarHelpersEnd ($2EA800-$2EAFFF, below D7 Farore at $2EB000).
; Both files are bank-neutral (JSL/RTL/JML only, low WRAM mirror, no JSR).
pushpc
org Manhandla_FarHelpersEnd ; @manifest-org-bank=$2E
Act1FarTail_Start:
%log_start("impa", !LOG_SPRITES)
incsrc "Sprites/NPCs/impa.asm"
%log_end("impa", !LOG_SPRITES)
incsrc "Sprites/Enemies/business_scrub_shield.asm"
Act1FarTail_End:
assert pc() <= $2EB000, "Bank $2E far tail exceeded $2EA800-$2EAFFF (D7 Farore owns $2EB000)"
pullpc

; The mantle branches on Z with an 8-bit accumulator. Keep the full room
; comparison here at the bank tail, leaving existing sprite addresses stable.
GlaciaLibrary_CheckMantleLamp:
  REP #$20
  LDA.b $A0 : CMP.w #$00BD
  SEP #$20
  BNE .other_room
  LDA.b #$01
  RTL
.other_room
  LDA.l $7EF34A
  RTL

incsrc "Sprites/Bosses/twinrova_prism_death.asm"
incsrc "Sprites/Bosses/twinrova_heart_drop.asm"

; A file that orgs into a vanilla bank must pushpc/pullpc, or the next incsrc
; lands on vanilla code (fortune_teller.asm put ranch_girl/cloud_bridge on the
; vanilla fortune teller at $0DC92E until 2026-09-26).
assert pc() >= $328000, "Bank $32 sprite code left its bank (org without pushpc/pullpc?)"
assert pc() <= $330000, "Bank $32 sprite region overflow"
print "Bank32 Free Space: ", dec($330000-pc()), " bytes"

%log_end("Bank 32", !LOG_SPRITES)

; =========================================================
; Bank $2C
; Note: These sprites are located in the Dungeon bank

%log_start("lanmola", !LOG_DUNGEON)
incsrc "Sprites/Bosses/lanmola.asm"
%log_end("lanmola", !LOG_DUNGEON)

%log_start("lanmola_expanded", !LOG_DUNGEON)
incsrc "Sprites/Bosses/lanmola_expanded.asm"
%log_end("lanmola_expanded", !LOG_DUNGEON)

%log_start("followers", !LOG_DUNGEON)
incsrc "Sprites/NPCs/followers.asm"
%log_end("followers", !LOG_DUNGEON)

%log_start("octorok", !LOG_DUNGEON)
incsrc "Sprites/Enemies/octorok.asm"
%log_end("octorok", !LOG_DUNGEON)

; Piratian moved to Bank $32 and business_scrub_shield moved to Bank $31 above.

%log_start("collectible", !LOG_DUNGEON)
incsrc "Sprites/Objects/collectible.asm"
%log_end("collectible", !LOG_DUNGEON)

; Relocated from Bank $2C to LoROM Bank $37 tail ($37F200-$37FFFF, after
; Masks/bunny_hood.asm $37F062) for Bank $2C sprite headroom. Both files
; establish DBR via PHK/PLB (mirroring low WRAM $0000-$1FFF) and use JSL
; for all cross-bank calls.
pushpc
org $37F200
Bank37NpcTail_CodeStart:
%log_start("eon_owl", !LOG_DUNGEON)
incsrc "Sprites/NPCs/eon_owl.asm"
%log_end("eon_owl", !LOG_DUNGEON)

%log_start("tingle", !LOG_DUNGEON)
incsrc "Sprites/NPCs/tingle.asm"
%log_end("tingle", !LOG_DUNGEON)
if defined("EON_JABU_QUEST")
  incsrc "Sprites/NPCs/eon_jabu_quest.asm"
endif
Bank37NpcTail_CodeEnd:
assert pc() <= $380000, "Bank $37 NPC tail overflowed $37F200-$37FFFF"
pullpc

%log_start("zora_princess", !LOG_DUNGEON)
incsrc "Sprites/NPCs/eon_zora.asm"
incsrc "Sprites/NPCs/eon_zora_elder.asm"
incsrc "Sprites/NPCs/zora.asm"
incsrc "Sprites/NPCs/zora_princess.asm"
%log_end("zora_princess", !LOG_DUNGEON)

%log_start("goron", !LOG_DUNGEON)
incsrc "Sprites/NPCs/goron.asm"
%log_end("goron", !LOG_DUNGEON)

incsrc "Sprites/Bosses/d4_pressure_warden.asm"
incsrc "Sprites/NPCs/lyra_temple_zora.asm"

; The D8 include owns a fixed bank $2E code slot and restores this cursor.
%log_start("d8_boss", !LOG_DUNGEON)
incsrc "Sprites/Bosses/d8_boss.asm"
%log_end("d8_boss", !LOG_DUNGEON)

if !ENABLE_HORSE_FORM == 1
  %log_start("horse_npc", !LOG_OVERWORLD)
  incsrc "Sprites/NPCs/horse.asm"
  %log_end("horse_npc", !LOG_OVERWORLD)
endif

  %Goron78_EmitTargetHighHelper()

; Complete the shared-stop scan within the existing bank2C tail.
%Goron88_EmitSharedStopScan()

; Append the Goron Mines door handlers after the existing bank $2C sprites.
incsrc "Dungeons/d6_hub_gate.asm"

print "Bank2C Free Space: ", dec($2CF700-pc()), " bytes"
assert pc() <= $2CF700, "Bank $2C sprite stream overlaps Somaria internal landing"

if !ENABLE_MINECART_CART_SHUTTERS
  assert pc() <= $2CFA00, "Bank $2C sprite stream overlaps localized cart drag"
endif
assert pc() <= $2CF800, "Bank $2C sprite stream overlaps thin ice slot"

; =========================================================

; Default-off D8 Farore room graphics support.
incsrc "Sprites/NPCs/farore_d8_graphics.asm"

; Eon Abyss GBC mini-bosses & boss skins: strictly Bank $71/$72 ($718000..$72FFFF).
; Zero bytes consumed in Bank $2B/$2C/$30-$32.
AbyssGbcMiniBoss_PC_Before = pc()
pushpc
org $718000 ; @manifest-org-bank=$71
  %log_start("abyss_gbc_minibosses", !LOG_SPRITES)
  incsrc "Sprites/Bosses/abyss_big_tektite.asm"
  incsrc "Sprites/Bosses/abyss_gbc_minibosses.asm"
  assert pc() <= $720000, "Abyss GBC mini-boss code exceeded Bank $71"
  %log_end("abyss_gbc_minibosses", !LOG_SPRITES)
pullpc
AbyssGbcMiniBoss_PC_After = pc()
assert AbyssGbcMiniBoss_PC_After == AbyssGbcMiniBoss_PC_Before, "abyss_gbc_minibosses consumed Bank $2C cursor bytes"

; Lane 7 Eon Abyss GBC enemy skins + variants (Bank $6F/$70 only; 0 B in $2B/$2C/$32).
incsrc "Sprites/Enemies/abyss_gbc_enemies.asm"

; Goron Mines King Dodongo ($92, Bank $70 tail) & Captain Kydrog ($7B/$CB, Bank $71).
; Zero bytes consumed in Bank $2B/$2C/$30-$32.
%log_start("king_dodongo_4bpp", !LOG_SPRITES)
incsrc "Sprites/Bosses/king_dodongo_4bpp.asm"
%log_end("king_dodongo_4bpp", !LOG_SPRITES)

%log_start("kydrog_4bpp", !LOG_SPRITES)
incsrc "Sprites/Bosses/kydrog_4bpp.asm"
%log_end("kydrog_4bpp", !LOG_SPRITES)
