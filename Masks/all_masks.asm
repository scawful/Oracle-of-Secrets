; =========================================================
;  Oracle of Secrets - Mask Library
; =========================================================

; 00 = Human
; 01 = Deku
; 02 = Zora
; 03 = Wolf
; 04 = Bunny Hood
; 05 = Minish Form
; 06 = GBC Form
; 07 = Moosh Form
; 08 = Garo Master
; 09 = Horse Form
; 0A = Playable Farore Form (Bank $61)
; 0B = Goron Mask (Bank $7B)
; 0C = Frog Mask (Bank $7C)
; 0D = Fierce Deity Mask (Bank $7D)
; 0E = Mermaid Link Form (Eon Abyss underwater, Bank $71)
!CurrentMask  = $02B2

; Indexed by the bank number
!LinkGraphics = $BC

; If set, player is diving with Zora Mask
!ZoraDiving = $0AAB

; If set, deku is hovering and can drop bombs
DekuFloating   = $70

; If set, on deku platform and can hover
; Unset, will shoot deku bubble instead
DekuHover      = $71

; Volatile portal state after the cart arrays/cache and its 16-bit slot word.
; Boot clears this pair at $0087CE. LinkMain_FrameHook (mask_routines.asm)
; calls MinishPortal_Maintain; collision $64 refreshes contact in Tick.
; ResetTrackVars must not clear it. All portal accesses remain 8-bit absolute.
MinishPortalTimer = $7E07EC ; 0 = armed; $80 = contact, $81-$83 = missing samples
MinishPortalFrame = $7E07ED ; $1A of the last frame the portal was handled
assert MinishPortalFrame == MinishPortalTimer+1
assert MinishPortalTimer >= $7E0718
assert MinishPortalFrame < $7E0800 ; OAM buffer begins here
if !DISABLE_SPRITES == 0
  assert MinishPortalTimer >= $7E0000+!MinecartTrackRoom+$40
  assert MinishPortalTimer >= $7E0000+!MinecartTrackX+$40
  assert MinishPortalTimer >= $7E0000+!MinecartTrackY+$40
  assert MinishPortalTimer > $7E0000+!MinecartTrackCache
  assert MinishPortalTimer > $7E0000+!MinecartDirectionCache
  ; Mount/release/transition paths access MinecartCurrent with M=16.
  assert MinishPortalTimer >= $7E0000+!MinecartCurrent+$02
endif

AddTransformationCloud = $09912C
Link_CheckNewY_ButtonPress = $07B073
LinkItem_EvaluateMagicCost = $07B0AB
Player_DoSfx2 = $078028

; Prototype state follows the Minish portal pair and ends before OAM at $0800.
; StartupMasks clears the shared prototype range $07EE-$07FF.
GaroGuardTimer = $07EE
GaroCounterTimer = $07EF
GaroCooldown = $07F0
GaroLungeTimer = $07FF ; the last byte; $07F1-$07FE belong to Items/
assert GaroGuardTimer == $07EE
assert GaroCooldown < $0800
assert GaroLungeTimer == $07FF

!KORL_MOUNT_DEFINED = 1
!EXTRA_MASKS_DEFINED = 1
!GORON_MASK_DEFINED = 1
!MERMAID_FORM_DEFINED = 1
!FORM_ABILITIES_DEFINED = 1
!MINISH_WARPS_DEFINED = 1

incsrc "Masks/mask_routines.asm"

; Start of free space in bank 07
org $07F89D : pushpc

org $378000
  incbin gfx/bunny_link.4bpp
  incsrc "Masks/bunny_hood.asm"
  print  "End of Masks/bunny_hood.asm       ", pc

org $398000
  incbin gfx/minish_link.4bpp
  print  "End of Minish Form GFX            ", pc
  incsrc "Masks/minish_form.asm"

org $358000
  incbin gfx/deku_link.bin
  incsrc "Masks/deku_mask.asm"
  ; Bank $35 from $35F800 holds Booki and Pols Voice (Sprites/all_sprites.asm);
  ; Deku's bank $35 bound is asserted inside Masks/deku_mask.asm before org $07A64B.

org $368000
  incbin gfx/zora_link.4bpp
  incsrc "Masks/zora_mask.asm"

org $388000
  incbin gfx/wolf_link.4bpp
  incsrc "Masks/wolf_mask.asm"

org $3B8000
GbcLinkGraphics:
  incbin gfx/gbc_link.4bpp
  incsrc "Masks/gbc_form.asm"
assert pc() <= $3BF400, "GBC form reached the $3BF400 Bank $3B boundary"

org $338000
  incbin gfx/moosh.4bpp
  incsrc "Masks/moosh.asm"

; First complete bank after the two world maps ($40/$41). The player sheet
; uses the existing $BC bank-select loader; no source/base-ROM data is replaced.
org $428000
GaroMasterGraphics:
  incbin "gfx/garo_master.4bpp"
assert pc() == $42F000, "Garo Master must use the complete $7000-byte Link sheet"
  incsrc "Masks/garo_mask.asm"
assert pc() <= $430000, "Garo Master exceeded its graphics/behavior bank"

; Dedicated bank $53 avoids bank $51 special-overworld semantic code and bank $52 prison ($528000-$529FFF).
if !ENABLE_HORSE_FORM == 1
org $538000
HorseGraphics:
  incbin "gfx/horse_sparse.4bpp"
HorseGraphics_End:
HorseItemRestore:
  incbin "gfx/horse_item_restore.4bpp"
assert pc()-HorseItemRestore == 384, "Native item restoration must contain twelve Tile8s"
HorseRanchRestore:
  incbin "gfx/horse_ranch_restore.4bpp"
assert pc()-HorseRanchRestore == 1024, "Ranch C2 restoration must contain first32 Tile8s"
  incsrc "Masks/gfx/horse_sparse_tables.asm"
assert HorseGraphics_End-HorseGraphics == !Horse_DictionaryBytes, "Sparse dictionary size mismatch"
HorsePalette:
  incbin "gfx/horse_palette.bin"
assert pc()-HorsePalette == 14, "Horse palette must be 14 bytes (7 BGR555 colors for SP-3[9..15])"
HorseNpcTail:
  incbin "gfx/horse_npc_rows.4bpp"
assert pc()-HorseNpcTail == 512, "NPC tail rows must preserve its final four sparse pieces"
  incsrc "Masks/horse_form.asm"
assert pc() <= $53D000, "Horse Form behavior overlapped Sprite_HorseNPC slot in bank $53"
endif

; King of Red Lions Water Mount in dedicated free bank $60 ($608000-$60FFFF, PC 0x300000-0x307FFF;
; zero ZScream / Special Overworld overlap; >= 16 KiB headroom remaining).
org $608000
KORL_Graphics:
  incbin "Data/graphics/mounts/korl_sparse.4bpp"
KORL_Graphics_End:
assert (KORL_Graphics>>16) == ((KORL_Graphics_End-1)>>16), "KORL sparse graphics crossed bank $60"
KORL_Palette:
  incbin "Data/graphics/mounts/korl_palette.bin"
assert pc()-KORL_Palette == 14, "KORL palette must be 14 bytes (7 BGR555 colors for SP-3[9..15])"
  incsrc "Data/graphics/mounts/korl_sparse_tables.asm"
assert KORL_Graphics_End-KORL_Graphics == !KORL_DictionaryBytes, "KORL sparse dictionary size mismatch"
  incsrc "Masks/korl_mount.asm"
assert pc() <= $60C000, "King of Red Lions exceeded its bounded Bank $60 slice ($608000-$60BFFF)"
print "End of Masks/korl_mount.asm       ", pc

; Temporary Beta 1 in-game unlock/activation rules in Bank $60 slice ($60C000-$60C3FF) ; [BETA1_TEMP_REMOVE_FOR_1_0]
if !ENABLE_BETA1_TEMP_UNLOCKS == 1 ; [BETA1_TEMP_REMOVE_FOR_1_0]
org $60C000 ; [BETA1_TEMP_REMOVE_FOR_1_0]
  incsrc "Core/beta1_temp_unlocks.asm" ; [BETA1_TEMP_REMOVE_FOR_1_0]
assert pc() <= $60C400, "Core/beta1_temp_unlocks.asm ran into the wall-kit streams at $60C400 (gen_wall_profiles STREAM_BANK_RANGES)" ; [BETA1_TEMP_REMOVE_FOR_1_0]
print "End of Core/beta1_temp_unlocks.asm ", pc ; [BETA1_TEMP_REMOVE_FOR_1_0]
endif ; [BETA1_TEMP_REMOVE_FOR_1_0]
; Act I beta Red Rock gate: same Bank $60 slice, after the beta unlocks when they are on ; [ACT1_REDROCK_GATE_REMOVE]
if !ENABLE_ACT1_REDROCK_GATE == 1 ; [ACT1_REDROCK_GATE_REMOVE]
if !ENABLE_BETA1_TEMP_UNLOCKS == 0 ; [ACT1_REDROCK_GATE_REMOVE]
org $60C000 ; [ACT1_REDROCK_GATE_REMOVE]
endif ; [ACT1_REDROCK_GATE_REMOVE]
  incsrc "Overworld/act1_redrock_gate.asm" ; [ACT1_REDROCK_GATE_REMOVE]
assert pc() <= $60C400, "Act I Red Rock gate ran into the wall-kit streams at $60C400" ; [ACT1_REDROCK_GATE_REMOVE]
print "End of Overworld/act1_redrock_gate.asm ", pc ; [ACT1_REDROCK_GATE_REMOVE]
endif ; [ACT1_REDROCK_GATE_REMOVE]

; Playable Farore Form in dedicated empty bank $61 ($618000-$61FFFF, PC 0x308000-0x30FFFF;
; outside $51-$5F special-overworld atlas/resource span and ZScream regions).
; Uses the existing $BC bank-select loader (!CurrentMask = #$0A -> $BC = #$61); zero base-ROM overwrite.
org $618000
FaroreLinkGraphics:
  incbin "gfx/farore_link.4bpp"
assert pc() == $61F000, "Farore Playable must use the complete $7000-byte Link sheet"
  incsrc "Masks/farore_form.asm"
assert pc() <= $620000, "Farore Form exceeded Bank $61"
print "End of Masks/farore_form.asm      ", pc

pushpc
; Shrine of Origins ($05 <-> $F7) & Unified Minish Portal Engine: Bank $62 low half ($628000..$6297FF).
org $628000 ; @manifest-org-bank=$62
  incsrc "Masks/minish_portal_engine.asm"
  incsrc "Masks/minish_stump_areas.asm"
  incsrc "Masks/shrine_origins.asm"
  incsrc "Sprites/NPCs/shrine_caretaker.asm"
assert pc() <= $629800, "Shrine of Origins overlaps the side-door art slot ($629800-$62A7FF)"
print "End of Shrine of Origins (Bank $62)", pc
pullpc

; Minish Door / Crevice Warps own $62A800..$62BFBF (strictly below OOSR2_CustomCollisionPtrs at $62BFC0).
incsrc "Masks/minish_warps.asm"

; Extra 3x3 Equipment Masks (#7 Goron $7B, #8 Frog $7C, #9 Fierce Deity $7D)
; and Extra Rings (#7 Mana, #8 Charge, #9 Whisp) runtime in Bank $6C:D000..$6C:FFFF.
incsrc "Core/Generated/extra_mask_sheets.asm"
incsrc "Masks/goron_mask.asm"
incsrc "Masks/extra_masks.asm"
incsrc "Core/Generated/mermaid_link_data.asm"
incsrc "Masks/mermaid_form.asm"
incsrc "Masks/form_abilities.asm"
