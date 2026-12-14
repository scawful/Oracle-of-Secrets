; =========================================================
; Oracle of Secrets - SRAM Definitions
; =========================================================
; Standardized naming convention: PascalCase for all variables
; Bit constants use !Prefix_Name format
;
; Organization:
;   1. Flag Management Macros
;   2. Bit Constants (for bitfields)
;   3. Story Progression ($7EF300-30F, $7EF3C5-D8)
;   4. Items ($7EF340-35F)
;   5. Player Stats ($7EF360-37B)
;   6. Dungeon Data ($7EF37C-389, $7EF364-369)
;   7. Collectibles ($7EF38A-39F)
;   8. Save File Metadata ($7EF3C8-E2, $7EF3E3-4FF)
;   9. Follower System ($7EF3CC-D3)
;  10. Free Blocks Reference (327 bytes available)
; =========================================================

; =========================================================
; 1. FLAG MANAGEMENT MACROS
; =========================================================
; SRAM-specific macros using long addressing and bit masks.
; For sprite/WRAM flags, use macros in sprite_macros.asm instead.
;
; Key difference from sprite_macros.asm:
;   - These use BIT MASKS ($01, $02, $04...) not bit positions (0, 1, 2...)
;   - These use LONG addressing (LDA.l) for SRAM access
;   - sprite_macros.asm uses short addressing for WRAM
;
; Usage examples:
;   %SRAMSetFlag(SideQuestProgress, !SideQuest_MetMaskSalesman)
;   %SRAMCheckFlag(StoryProgress, !Story_IntroComplete) : BNE .has_flag

; Set a bit in an SRAM progress flag (long addressing, bit mask)
macro SRAMSetFlag(address, bit)
    LDA.l <address> : ORA #<bit> : STA.l <address>
endmacro

; Clear a bit in an SRAM progress flag (long addressing, bit mask)
macro SRAMClearFlag(address, bit)
    LDA.l <address> : AND.b #<bit>^$FF : STA.l <address>
endmacro

; Check if bit is set in SRAM (Z=0 if set, Z=1 if not set)
macro SRAMCheckFlag(address, bit)
    LDA.l <address> : AND #<bit>
endmacro

; Check if bit is NOT set in SRAM (Z=1 if set, Z=0 if not set)
macro SRAMCheckFlagClear(address, bit)
    LDA.l <address> : AND #<bit> : EOR #<bit>
endmacro

; Set a full byte value in SRAM
macro SRAMSetValue(address, value)
    LDA #<value> : STA.l <address>
endmacro

; Increment a byte value in SRAM
macro SRAMIncValue(address)
    LDA.l <address> : INC : STA.l <address>
endmacro

; =========================================================
; 2. BIT CONSTANTS
; =========================================================

; ---------------------------------------------------------
; GameState Values ($7EF3C5)
; ---------------------------------------------------------
!GameState_Start           = $00  ; Cannot save yet
!GameState_LoomBeach       = $01  ; Intro sequence begun
!GameState_KydrogComplete  = $02  ; Sent to Eon Abyss
!GameState_FaroreRescued   = $03  ; D7 complete, endgame

; ---------------------------------------------------------
; StoryProgress Bits (OOSPROG @ $7EF3D6)
; ---------------------------------------------------------
; Bitfield: .fmp h.i.
!Story_IntroComplete       = $01  ; bit 0 - Met Maku Tree
!Story_HallOfSecrets       = $02  ; bit 1 - Hall of Secrets flag
!Story_PendantQuest        = $04  ; bit 2 - Shrine access
!Story_VillageElderMet     = $10  ; bit 4 - Elder met (no reader)
!Story_MasterSword         = $10  ; bit 4 - alias; not a Master Sword gate
!Story_FortressComplete    = $80  ; bit 7 - Final dungeon done

; ---------------------------------------------------------
; StoryProgress2 Bits (OOSPROG2 @ $7EF3C6)
; ---------------------------------------------------------
; Bitfield: sfbh .zsu (repurposed from ALTTP)
!Story2_ImpaIntro          = $01  ; bit 0 - Impa intro complete
!Story2_SanctuaryVisit     = $02  ; bit 1 - Sanctuary post-kidnap
!Story2_KydrogEncounter    = $04  ; bit 2 - Kydrog encounter done
!Story2_ImpaLeftHouse      = $08  ; bit 3 - Impa left Link's house
!Story2_LegacyHouseFlag    = $10  ; bit 4 - Legacy vanilla flag reused for intro house state
!Story2_BookOfSecrets      = $20  ; bit 5 - Book obtained
!Story2_FortuneTellerFlip  = $40  ; bit 6 - Fortune set toggle
; bit 7 - Part 0 storm active (rain overlay, rain sound, dim world map).
;   Unused by vanilla and by Oracle before 2026-09-25. Only read/written
;   when !ENABLE_PART0_STORM = 1 (Overworld/storm.asm).
;   Set: HouseTag_WakeUpPlayer (Dungeons/custom_tag.asm), same frame as
;        Story2_LegacyHouseFlag, so CustomTag's "$7EF3C6 != 0" check is unchanged.
;   Clear: Part0Storm_EndIfBackOnKalyxo (Overworld/storm.asm): back on Kalyxo
;          after the Abyss (Story2_KydrogEncounter set and SavedWorld = $00).
;   Do not read StoryProgress2 as a whole value; use AND with a bit mask.
!Story2_Part0Storm         = $80  ; bit 7 - Part 0 storm active

; ---------------------------------------------------------
; Crystals Bits - Dungeon Completion ($7EF37A)
; ---------------------------------------------------------
; Uses ALTTP bit positions for compatibility. The bit comes from the dungeon
; ID: crystal award $08CC3B ORs RoomTagPrizeChecks[$040C/2] ($02A1A4).
; D1 = dungeon $0C (PoD slot, bit 1); D6 = dungeon $0E (Mire slot, bit 0).
; Fixed 2026-09-26: D1 and D6 were swapped here
; (Docs/Debugging/Issues/world_map_icons_2026-09-26.md section 5.0).
!Crystal_D6_GoronMines     = $01  ; bit 0 - Misery Mire slot
!Crystal_D1_MushroomGrotto = $02  ; bit 1 - Palace of Darkness slot
!Crystal_D5_GlaciaEstate   = $04  ; bit 2 - Ice Palace slot
!Crystal_D7_DragonShip     = $08  ; bit 3 - Turtle Rock slot
!Crystal_D2_TailPalace     = $10  ; bit 4 - Swamp Palace slot
!Crystal_D4_ZoraTemple     = $20  ; bit 5 - Thieves' Town slot
!Crystal_D3_KalyxoCastle   = $40  ; bit 6 - Skull Woods slot
; bit 7 - D8 Sky essence. No RoomTagPrizeChecks entry (IDs $00-$18) is $80;
;   ID $1A reads past the table ($02A1B1 = $AD, includes $80), so it needs a
;   real entry before any crystal award there. Legacy readers mask it out (#$7F) or test
;   single bits, except Sprites/NPCs/eon_owl.asm, which compares the whole byte
;   (CMP.b #$77); migrate it before enabling any D8 award. GetCrystalCount
;   counts bits 0-6 only. Count all eight with GetEssenceCount (Core/progression.asm).
!Crystal_D8_Sky            = $80  ; bit 7 - no vanilla slot

; ---------------------------------------------------------
; SideQuestProgress Bits ($7EF3D7)
; ---------------------------------------------------------
; Bitfield: .sgo mwcn
!SideQuest_MetMaskSalesman = $01  ; bit 0 - Shown "need Ocarina"
!SideQuest_CursedCucco     = $02  ; bit 1 - Ranch quest started
!SideQuest_DekuScrubFound  = $04  ; bit 2 - Withering Deku found
!SideQuest_GotMushroom     = $08  ; bit 3 - Toadstool Woods
!SideQuest_OldManMountain  = $10  ; bit 4 - Old Man Mountain quest started/completed (followers.asm)
!SideQuest_GoronQuest      = $20  ; bit 5 - Rock Meat collecting
!SideQuest_SwapDiamond     = $40  ; bit 6 - Abyss $56 Swap-Diamond Trial cleared

; ---------------------------------------------------------
; SideQuestProgress2 Bits ($7EF3D8)
; ---------------------------------------------------------
; Bitfield: rbts fser (bit 7 = $80 used by Masks/horse_minigame.asm !SideQuest2_RanchArchery)
!SideQuest2_RanchGirl      = $01  ; bit 0 - Revealed by powder, Ocarina given
!SideQuest2_EponaSong      = $02  ; bit 1 - Ranch Girl taught Epona's Song (song 6)
!SideQuest2_SongOfHealing  = $04  ; bit 2 - Mask Salesman taught
!SideQuest2_FortuneTeller  = $08  ; bit 3 - Any fortune shown
!SideQuest2_DekuSoulFreed  = $10  ; bit 4 - Before mask given
!SideQuest2_TingleMet      = $20  ; bit 5 - Any map purchased
!SideQuest2_BeanstalkGrown = $40  ; bit 6 - Final bean stage

; ---------------------------------------------------------
; Pendants Bits ($7EF374)
; ---------------------------------------------------------
!Pendant_Wisdom            = $01  ; bit 0 - Red pendant
!Pendant_Power             = $02  ; bit 1 - Blue pendant
!Pendant_Courage           = $04  ; bit 2 - Green pendant

; ---------------------------------------------------------
; Dreams Bits ($7EF410)
; ---------------------------------------------------------
!Dream_Wisdom              = $01  ; bit 0 - Dream 1 "The Sealing War"
!Dream_Power               = $02  ; bit 1 - Dream 2 "The Oracle's Choice"
!Dream_Courage             = $04  ; bit 2 - Dream 3 "The Healing Revelation"

; ---------------------------------------------------------
; MagicBeanProgress Bits ($7EF39B)
; ---------------------------------------------------------
!Bean_Planted              = $01  ; bit 0
!Bean_Pollinated           = $02  ; bit 1 - bee at the ranch flower (bean_vendor.asm)
!Bean_Watered              = $04  ; bit 2 - Song of Storms (Items/ocarina.asm)
!Bean_Day1                 = $08  ; bit 3
!Bean_Day2                 = $10  ; bit 4
!Bean_Day3                 = $20  ; bit 5
!Bean_Complete             = $40  ; bit 6

; ---------------------------------------------------------
; Scroll Bits ($7EF398 / $7EF3BF) - Dungeon Scrolls Found & Translated
; ---------------------------------------------------------
!Scroll_D1_MushroomGrotto  = $01  ; bit 0
!Scroll_D2_TailPalace      = $02  ; bit 1
!Scroll_D3_KalyxoCastle    = $04  ; bit 2
!Scroll_D4_ZoraTemple      = $08  ; bit 3
!Scroll_D5_GlaciaEstate    = $10  ; bit 4
!Scroll_D6_GoronMines      = $20  ; bit 5
!Scroll_D7_DragonShip      = $40  ; bit 6
!Scroll_D8_SkyTower        = $80  ; bit 7

; ---------------------------------------------------------
; MapIcon Values ($7EF3C7) - Dungeon Guidance
; ---------------------------------------------------------
!MapIcon_MakuTree          = $00
!MapIcon_D1_MushroomGrotto = $01
!MapIcon_D2_TailPalace     = $02
!MapIcon_D3_KalyxoCastle   = $03
!MapIcon_D4_ZoraTemple     = $04
!MapIcon_D5_GlaciaEstate   = $05
!MapIcon_D6_GoronMines     = $06
!MapIcon_D7_DragonShip     = $07
!MapIcon_Fortress          = $08
!MapIcon_TailPond          = $09  ; Tail Pond guidance marker

; ---------------------------------------------------------
; SpawnPoint Values ($7EF3C8)
; ---------------------------------------------------------
!Spawn_LinksHouse          = $00
!Spawn_Sanctuary           = $01
!Spawn_Prison              = $02
!Spawn_Uncle               = $03
!Spawn_Throne              = $04
!Spawn_OldManCave          = $05
!Spawn_OldManHome          = $06
!Spawn_GoronCheckpoint     = $07  ; Pending factory start; consumed to House before native tables

; =========================================================
; 3. STORY PROGRESSION FLAGS
; =========================================================

; ---------------------------------------------------------
; Oracle of Secrets Flags ($7EF300-30F)
; ---------------------------------------------------------
; Added for Oracle of Secrets (not in vanilla ALTTP).

; Kydrog/Farore removed from Maku Tree intro area
;   Set by: kydrog.asm | Read by: farore.asm, kydrog.asm
KydrogFaroreRemoved     = $7EF300

; Deku Mask quest complete (separate from inventory slot)
;   Set by: deku_scrub.asm
DekuMaskQuestDone       = $7EF301

; Zora Mask quest complete (separate from inventory slot)
;   Set by: zora_princess.asm
ZoraMaskQuestDone       = $7EF302

; In cutscene flag (controls player movement)
;   Also defined in patches.asm as InCutScene
InCutSceneFlag          = $7EF303

; Village Elder guidance stage (map marker progression)
;   Low nibble used for post-D1 guidance to Tail Pond
ElderGuideStage         = $7EF304

; Zora waterfall hint shown flag (first-time hint at waterfall dismiss)
;   Set by: ocarina.asm OcarinaEffect_SummonStorms
ZoraWaterfallHint       = $7EF305

; Castle Ambush System ($7EF306) - D3 prison capture sequence
;   Set/read by: Dungeons/d3_prison_state.asm
CastleAmbushFlags       = $7EF306
!CastleAmbush_HasBeenCaptured = $01  ; bit 0 - Player captured (one-shot)
!CastleAmbush_HasEscaped      = $02  ; bit 1 - Player escaped prison
!CastleAmbush_AmbushPending   = $04  ; bit 2 - Blade receipt; hall arrest pending
!CastleAmbush_BladeReclaimed  = $08  ; bit 3 - Silent room54 table retrieval
!CastleAmbush_SwordMask       = $70  ; bits 4-6 - Confiscated sword level (1-4)
; Bit 7 is preserved by D3 state transactions. No additional save byte.

; $7EF307 = HarborGuardFlags (Act I harbor close). $7EF308-30E reserved for future use

; ---------------------------------------------------------
; Main Story State ($7EF3C5)
; ---------------------------------------------------------
; Use !GameState_* constants for values
GameState               = $7EF3C5

; ---------------------------------------------------------
; Story Progress Bitfields
; ---------------------------------------------------------
; Primary story flags - use !Story_* bit constants
StoryProgress           = $7EF3D6

; Secondary story flags - use !Story2_* bit constants
StoryProgress2          = $7EF3C6

; Maku Tree quest flags
;   bit 0: Has met Link (0=no, 1=yes)
;   bit 1: Has the Maku Seed (granted once at 8 essences; opens the
;          Fortress of Secrets, see Overworld/overlays.asm)
;   bit 2: Game cleared / post-game peacetime unlocked (set by credits save
;          at $0EBCD9; drives File Select clear badge and LW peacetime reopen)
;   bit 3: Kalyxo/Wayward Moblin siege active (!MakuTree_SiegeActive)
;   bit 4: Old Maku Tree fallen in SW $80 (!MakuTree_OldMakuDead; triggers
;          Impa=Zelda reveal and dying-breath 8-Essence Maku Seed handoff)
;   bit 5: Impa revealed as Princess Zelda (!MakuTree_ZeldaRevealed)
MakuTreeQuest           = $7EF3D4
!MakuTree_Met           = $01
!MakuTree_HasSeed       = $02
!MakuTree_GameCleared   = $04
!MakuTree_SiegeActive   = $08
!MakuTree_OldMakuDead   = $10
!MakuTree_ZeldaRevealed = $20

; Reserved for future story flags
ReservedStory           = $7EF3D5

; Ganondorf Keep ($012C) boss defeated: room $012C SRAM high byte, bit 3
; ($0403 $80 >> 4). Set by Ganondorf_Dead (Sprites/Bosses/ganondorf.asm,
; !Ganondorf_KeepBossSramHi). Read by the Keep entrance and D9 gates
; (Overworld/finale_breach_portal.asm) and the Old Maku crisis arming.
GanondorfKeepBossSram   = $7EF259
!GanondorfKeep_Won      = $08

; ---------------------------------------------------------
; Map Guidance ($7EF3C7)
; ---------------------------------------------------------
; Use !MapIcon_* constants for values
; Set by: maku_tree.asm, deku_scrub.asm
MapIcon                 = $7EF3C7

; ---------------------------------------------------------
; Side Quest Progress ($7EF3D7-D8)
; ---------------------------------------------------------
; Use !SideQuest_* and !SideQuest2_* bit constants
; Legacy bug: with !ENABLE_RING_SRAM_RELOCATE = 0, FOUNDRINGS/MAGICRINGS
; (Items/magic_rings.asm) alias these two bytes. See RingSaveBlock.
SideQuestProgress       = $7EF3D7
SideQuestProgress2      = $7EF3D8

; =========================================================
; 4. ITEMS ($7EF340-35F)
; =========================================================

; ---------------------------------------------------------
; Y-Button Items ($7EF340-350)
; ---------------------------------------------------------
; 0x00 = Nothing, other values indicate level/type

Bow                     = $7EF340   ; 1=Bow, 2=+Arrows, 3=Silver, 4=Silver+Arrows
Boomerang               = $7EF341   ; 1=Blue, 2=Red
Hookshot                = $7EF342   ; legacy 1=Hookshot, 2=both; split flag: 0/1 Hookshot only
Bombs                   = $7EF343   ; Count
MagicPowder             = $7EF344   ; 1=Mushroom, 2=Powder
FireRod                 = $7EF345   ; 1=Have
IceRod                  = $7EF346   ; 1=Have
ZoraMask                = $7EF347   ; 1=Have (inventory slot)
BunnyHood               = $7EF348   ; 1=Have
DekuMask                = $7EF349   ; 1=Have (inventory slot)
Lamp                    = $7EF34A   ; 1=Have
Hammer                  = $7EF34B   ; 1=Have
Flute                   = $7EF34C   ; 0=none, 1=ocarina, 2..7=Healing..Stone count
RocsFeather             = $7EF34D   ; 1=Have
Book                    = $7EF34E   ; 1=Have (Book of Secrets)
BottleIndex             = $7EF34F   ; Currently selected bottle (1-4)
Somaria                 = $7EF350   ; 1=Have
CustomRods              = $7EF351   ; 0=none, 1=Fishing Rod (Portal Rod is PortalRodOwned $7EF3A6)
StoneMask               = $7EF352   ; 1=Have
Mirror                  = $7EF353   ; 1=Letter, 2=Mirror

; ---------------------------------------------------------
; Equipment ($7EF354-35B)
; ---------------------------------------------------------
Gloves                  = $7EF354   ; 0=None, 1=Power Glove, 2=Titan's Mitt
Boots                   = $7EF355   ; 1=Pegasus Shoes (also needs Ability bit)
Flippers                = $7EF356   ; 1=Have
MoonPearl               = $7EF357   ; 1=Have
WolfMask                = $7EF358   ; 1=Have
Sword                   = $7EF359   ; 1=Fighter, 2=Meadow, 3=Greatblade/Tempered, 4=Master
Shield                  = $7EF35A   ; 1=Fighter, 2=Fire, 3=Mirror
Armor                   = $7EF35B   ; 0=Green, 1=Blue, 2=Red

; ---------------------------------------------------------
; Bottles ($7EF35C-35F)
; ---------------------------------------------------------
; 0=Empty slot, 2=Empty bottle, 3-10=Contents
Bottle1                 = $7EF35C
Bottle2                 = $7EF35D
Bottle3                 = $7EF35E
Bottle4                 = $7EF35F

; =========================================================
; 5. PLAYER STATS ($7EF360-37B)
; =========================================================

; ---------------------------------------------------------
; Currency
; ---------------------------------------------------------
Rupees                  = $7EF360   ; Actual count
RupeesGoal              = $7EF361   ; Target (for drain/fill animation)
RupeesDisplay           = $7EF362   ; HUD display value

; ---------------------------------------------------------
; Health & Magic
; ---------------------------------------------------------
MaxHealth               = $7EF36C   ; Max HP (8 per heart container)
CurrentHealth           = $7EF36D   ; Current HP (0 = death)
MagicPower              = $7EF36E   ; Current magic (max 128)
MagicUsage              = $7EF37B   ; 0=Normal, 1=Half, 2=Quarter
HeartRefill             = $7EF372   ; Pending HP refill (multiples of 8)
MagicRefill             = $7EF373   ; Pending magic refill

; ---------------------------------------------------------
; Ammo & Capacity
; ---------------------------------------------------------
Arrows                  = $7EF377   ; Arrow count
BombCapacity            = $7EF370   ; Bomb capacity upgrades
ArrowCapacity           = $7EF371   ; Arrow capacity upgrades
BombRefill              = $7EF375   ; Pending bomb refill
ArrowRefill             = $7EF376   ; Pending arrow refill

; ---------------------------------------------------------
; Progress Collectibles
; ---------------------------------------------------------
HeartPieces             = $7EF36B   ; Pieces toward next container (0-3)
Pendants                = $7EF374   ; Use !Pendant_* bits
Crystals                = $7EF37A   ; Use !Crystal_* bits
WishRupees              = $7EF36A   ; Rupees donated to fairies

; ---------------------------------------------------------
; Ability Display ($7EF379)
; ---------------------------------------------------------
; Bitfield: lrtu pbsh
;   h=Pray, s=Swim, b=Run, p=Pull, t=Talk, r=Read, l=Lift
AbilityFlags            = $7EF379

; ---------------------------------------------------------
; Dreams ($7EF410)
; ---------------------------------------------------------
; Use !Dream_* bits
Dreams                  = $7EF410

; =========================================================
; 6. DUNGEON DATA
; =========================================================

; ---------------------------------------------------------
; Current Dungeon Keys ($7EF36F)
; ---------------------------------------------------------
CurrentKeys             = $7EF36F

; ---------------------------------------------------------
; Keys Per Dungeon ($7EF37C-389)
; ---------------------------------------------------------
KeysSewer               = $7EF37C
KeysHyruleCastle        = $7EF37D
KeysEastern             = $7EF37E
KeysDesert              = $7EF37F
KeysAgahnim             = $7EF380
KeysSwamp               = $7EF381
KeysPalaceOfDarkness    = $7EF382
KeysMiseryMire          = $7EF383
KeysSkullWoods          = $7EF384
KeysIcePalace           = $7EF385
KeysTowerOfHera         = $7EF386
KeysThievesTown         = $7EF387
KeysTurtleRock          = $7EF388
KeysGanonsTower         = $7EF389

; ---------------------------------------------------------
; Dungeon Item Ownership ($7EF364-369)
; ---------------------------------------------------------
; Bitfields - see vanilla ALTTP documentation for bit mapping
CompassSet1             = $7EF364
CompassSet2             = $7EF365
BigKeySet1              = $7EF366
BigKeySet2              = $7EF367
DungeonMapSet1          = $7EF368
DungeonMapSet2          = $7EF369

; =========================================================
; 7. COLLECTIBLES ($7EF38A-39F)
; =========================================================

; ---------------------------------------------------------
; Trade Items / Resources
; ---------------------------------------------------------
FishingRod              = $7EF38A
Bananas                 = $7EF38B
; $7EF38C/$7EF38E: legacy RingSlot1/RingSlot3 (flag off); keep unallocated.
Pineapples              = $7EF38D   ; Pineapple count (legacy RingSlot2 alias, flag off)
RockMeatCount           = $7EF38F   ; For Goron quest (legacy RingSlotsNum alias, flag off)
Seashells               = $7EF391
Honeycomb               = $7EF393
DekuSticks              = $7EF395
DekuStickWear           = $7EF39F   ; Stored burn ticks of stowed worn stick (1-75, 0=none)

; ---------------------------------------------------------
; Tingle Maps ($7EF396-397)
; ---------------------------------------------------------
TingleMaps              = $7EF396   ; Bitfield of purchased maps
TingleId                = $7EF397   ; Next map index (0-7)

; ---------------------------------------------------------
; Dungeon Scrolls ($7EF398-39A)
; ---------------------------------------------------------
; Use !Scroll_* bit constants
; Found-scroll bits live in ScrollsFound ($7EF3BF, FreeBlock_Large).
DungeonScrolls          = $7EF398
PreviousScroll          = $7EF39A   ; For re-reading hints

; ---------------------------------------------------------
; Magic Bean Progress ($7EF39B, $7EF3C0-$7EF3C2)
; ---------------------------------------------------------
; Spot 0 (OW $00/$01 Ranch) uses MagicBeanProgress ($7EF39B).
; Spots 1-3 (OW $2D, $15, $33) use MagicBeanSpot1..3 ($7EF3C0-$7EF3C2).
; Use !Bean_* bit constants
MagicBeanProgress       = $7EF39B

; ---------------------------------------------------------
; Journal & Story State ($7EF39C-39E)
; ---------------------------------------------------------
JournalState            = $7EF39C
; Reserved              = $7EF39D
IntroState              = $7EF39E   ; Link's House intro sequence

; ---------------------------------------------------------
; Part00 flags ($7EF30F)
; ---------------------------------------------------------
; Allocated 2026-09-27 from FreeBlock_Story (its last byte). Read/written only
; when !ENABLE_PART00_ARRIVAL_LINES or !ENABLE_PART00_CHECKPOINT = 1
; (Core/part00.asm), and only while GameState = 0. Vanilla unused; zero on
; new files. Read with AND masks.
Part00Flags             = $7EF30F
!Part00_VillagerB          = $01  ; villager line B ($202) shown (first wake)
!Part00_Checkpoint         = $02  ; Link went down the village hole (route checkpoint)
!Part00_DeathPending       = $04  ; respawned in the house after a death: say B2 ($203)
!Part00_Revisit            = $08  ; house entered again after B: talking gives B2
!Part00_ImpaJoined         = $10  ; Impa joined on Loom Beach ($7EF3CC == #$01)
!Part00_BoatExited         = $20  ; left boat cabin $00E9 onto OW $30: Part 0 rain -> overcast outdoors (storm bit kept)
!Part00_CaveExited         = $40  ; exited village cave $00FD onto OW $30: Part 0 storm -> light rain (GameState < 2)
!Part00_HoronReached       = $80  ; reached Horon / Maku Glade ($2A/$80) post-boat: Part 0 overcast -> clear

; ---------------------------------------------------------
; Magic Ring Save Block ($7EF3A1-3A6)
; ---------------------------------------------------------
; Reserved 2026-09-25 (ring-sram-overlap). Vanilla unused block, inside the
; saved and checksummed range. Read/written only when
; !ENABLE_RING_SRAM_RELOCATE = 1; symbols live in Items/magic_rings.asm:
;   +0 $7EF3A1 FOUNDRINGS   rings found, not appraised (..pa hlbs)
;   +1 $7EF3A2 MAGICRINGS   rings owned (..pa hlbs, bit order of the ring menu)
;   +2 $7EF3A3 RingSlot1    equipped ring ID (0 = empty; 2 Power, 3 Armor,
;                            4 Heart, 5 Light, 6 Blast, 7 Steadfast)
;   +3 $7EF3A4 RingSlot2    (file load clears it; only RingSlot1 is worn)
;   +4 $7EF3A5 RingSlot3    (file load clears it; only RingSlot1 is worn)
;   +5 $7EF3A6 PortalRodOwned (below). Was RingSlotsNum, a ring slot count
;                            that nothing read or wrote; the one-ring rule
;                            (decisions.org 2026-09-28) retired it.
; With the flag at 0 the ring symbols use the legacy addresses $7EF3D7/D8
; (= SideQuestProgress/2) and $7EF38C-38F (RingSlot2 = Pineapples,
; RingSlotsNum = RockMeatCount). Do not allocate $7EF38C or $7EF38E:
; saves made with the flag at 0 can hold ring IDs there.
RingSaveBlock           = $7EF3A1   ; 6 bytes ($7EF3A1-3A6)

; ---------------------------------------------------------
; Portal Rod ownership ($7EF3A6)
; ---------------------------------------------------------
; Allocated 2026-09-28 (M2 pause menu). Read/written only when
; !ENABLE_PORTAL_ROD_CELL = 1: it is the Items-grid ownership byte of the
; Portal Rod cell ($0202 = $19, Menu_AddressLong). Menu open migrates legacy
; saves with CustomRods $7EF351 >= 2 to PortalRodOwned = 1 and $7EF351 = 1. Free before: no reader or writer in the repo, its git history or
; usdasm; not indexed by any $7EF3xx,X write; zero on the SNES Classic saves
; checked 2026-09-26 (Docs/oracle.org). Inside the saved, checksummed range.
PortalRodOwned          = $7EF3A6   ; 0 = no, 1 = owned

; ---------------------------------------------------------
; Eon Owl appearances ($7EF3A7)
; ---------------------------------------------------------
; Allocated 2026-09-26 from FreeBlock_Large. Read/written only when
; !ENABLE_EON_OWL_ONE_SHOT = 1 (Sprites/NPCs/eon_owl.asm). The Owl appears
; twice in the Abyss (decisions.org "Abyss segment: fix direction"); each
; appearance happens once, then that Owl does not respawn.
;   bit 0: arrival Owl talked (map $40, message $1FA, before the Pearl;
;          needs the base-ROM placement, see Sprites/NPCs/eon_owl.asm)
;   bit 1: sword Owl talked (map $50, message $E6, after the Pearl)
;   bit 2: Kaepora Gaebora talked (OW $0E church crypt, message $146,
;          teaches Song of Soaring once Link owns the Ocarina, Flute != 0;
;          no dungeon/essence gate, decisions.org 2026-11-28, a0e246038).
;   bit 3: windmill Eon Owl taught Abyss flying (Abyss area $63, message
;          $0288, once Song of Soaring is learned; does not grant the song;
;          Items/ocarina.asm blocks Soaring in $40-$7F until set).
; Vanilla unused; zero on the SNES Classic saves checked 2026-09-26. Read
; with AND masks. Bits 2-3 added 2026-11-23; bits 4-7 free.
EonOwlFlags             = $7EF3A7
!EonOwl_ArrivalTalked      = $01  ; bit 0 - first Abyss appearance done
!EonOwl_SwordTalked        = $02  ; bit 1 - second Abyss appearance ($E6) done
!EonOwl_KaeporaTalked      = $04  ; bit 2 - Kaepora ($0E) talk done
!EonOwl_AbyssSoaringTaught = $08  ; bit 3 - windmill Owl ($63) taught Abyss Soaring

; ---------------------------------------------------------
; Water Gate States ($7EF411)
; ---------------------------------------------------------
; 01/02: legacy gates27/25. Private D4:04 reservoirHigh,08 serviceReleased
; (same meaning as prototype220/221),10 inletReleased; no automatic migration.
WaterGateStates         = $7EF411

; =========================================================
; 8. SAVE FILE METADATA
; =========================================================

; ---------------------------------------------------------
; Spawn & World State ($7EF3C8-CA)
; ---------------------------------------------------------
; Use !Spawn_* constants for SpawnPoint
SpawnPoint              = $7EF3C8

; Miscellaneous progress (mostly vanilla ALTTP)
; Bitfield: t.dp s.bh
MiscProgress            = $7EF3C9

; World flag: bit 6 = Dark World
SavedWorld              = $7EF3CA

; Reserved
ReservedSave            = $7EF3CB

; ---------------------------------------------------------
; Player Name ($7EF3D9-3E4) - US 6 characters, 16-bit each
; MQ-09 audit: keep these exact offsets; file-menu + save copy
; assume the vanilla US 12-byte name block ending at $7EF3E4.
; ---------------------------------------------------------
PlayerName1L            = $7EF3D9
PlayerName1H            = $7EF3DA
PlayerName2L            = $7EF3DB
PlayerName2H            = $7EF3DC
PlayerName3L            = $7EF3DD
PlayerName3H            = $7EF3DE
PlayerName4L            = $7EF3DF
PlayerName4H            = $7EF3E0
PlayerName5L            = $7EF3E1
PlayerName5H            = $7EF3E2
PlayerName6L            = $7EF3E3
PlayerName6H            = $7EF3E4
assert PlayerName1L == $7EF3D9 && PlayerName6H == $7EF3E4, "PlayerName block drifted"

; ---------------------------------------------------------
; Valid Save Marker ($7EF3E5-3E6) - fixed $55AA signature
; (Actual inverse checksum lives at $7EF4FE-4FF = SaveInverseChecksum*)
; SaveChecksum* is a legacy alias for the $55AA marker, NOT the word sum.
; ---------------------------------------------------------
SaveValidMarkerL        = $7EF3E5
SaveValidMarkerH        = $7EF3E6
SaveChecksumL           = SaveValidMarkerL
SaveChecksumH           = SaveValidMarkerH
assert SaveValidMarkerL == $7EF3E5 && SaveValidMarkerH == $7EF3E6, "SaveValidMarker drifted"

; ---------------------------------------------------------
; Games Played Per Dungeon ($7EF3E7-3FF, indexed by $040C)
; ---------------------------------------------------------
GamesSewer              = $7EF3E7
GamesHyruleCastle       = $7EF3E9
GamesEastern            = $7EF3EB
GamesDesert             = $7EF3ED
GamesAgahnim            = $7EF3EF
GamesSwamp              = $7EF3F1
GamesPalaceOfDarkness   = $7EF3F3
GamesMiseryMire         = $7EF3F5
GamesSkullWoods         = $7EF3F7
GamesIcePalace          = $7EF3F9
GamesTowerOfHera        = $7EF3FB
GamesThievesTown        = $7EF3FD
GamesTurtleRock         = $7EF3FF

; ---------------------------------------------------------
; Total / Current Segment / Death Total ($7EF401-406)
; (Note: vanilla $040C=$1A Ganon's Tower shares offset $7EF401)
; ---------------------------------------------------------
GamesGanonsTower        = $7EF401
TotalGamesPlayed        = $7EF401
GamesCurrentSegment     = $7EF403
DeathsMaxed             = $7EF405
DeathCountTotal         = $7EF405

; Inverse checksum (word sum target $5A5A; not the $55AA marker)
SaveInverseChecksumL    = $7EF4FE
SaveInverseChecksumH    = $7EF4FF
assert SaveInverseChecksumL == $7EF4FE, "SaveInverseChecksum drifted"

; =========================================================
; 9. FOLLOWER SYSTEM ($7EF3CC-D3)
; =========================================================

; Current follower ID (0 = none)
FollowerId              = $7EF3CC

; Follower position cache
FollowerCoordYL         = $7EF3CD
FollowerCoordYH         = $7EF3CE
FollowerCoordXL         = $7EF3CF
FollowerCoordXH         = $7EF3D0

; Follower state
FollowerIndoors         = $7EF3D1   ; Copies INDOORS
SavedFollowerLayer      = $7EF3D2   ; Copies LAYER (SRAM cache)
FollowerActive          = $7EF3D3   ; 0x00=Following, 0x80=Not following

; =========================================================
; LEGACY ALIASES (for backward compatibility)
; =========================================================
; These aliases maintain compatibility with existing code.
; New code should use the standardized names above.

OOSPROG                 = StoryProgress
OOSPROG2                = StoryProgress2
CURHP                   = CurrentHealth
MAXHP                   = MaxHealth
KEYS                    = CurrentKeys
RUPEEDISP               = RupeesDisplay
HEARTPC                 = HeartPieces
ZAPME                   = MagicRefill
BOMBME                  = BombRefill
SHOOTME                 = ArrowRefill
BOMBCAP                 = BombCapacity
ARROWCAP                = ArrowCapacity
WISHRUP                 = WishRupees
COMPASS1                = CompassSet1
COMPASS2                = CompassSet2
BIGKEY1                 = BigKeySet1
BIGKEY2                 = BigKeySet2
DNGMAP1                 = DungeonMapSet1
DNGMAP2                 = DungeonMapSet2
KEYSSEWER               = KeysSewer
KEYSHYRULE              = KeysHyruleCastle
KEYSEAST                = KeysEastern
KEYSDESERT              = KeysDesert
KEYSAGA                 = KeysAgahnim
KEYSSWAMP               = KeysSwamp
KEYSPOD                 = KeysPalaceOfDarkness
KEYSMIRE                = KeysMiseryMire
KEYSWOODS               = KeysSkullWoods
KEYSICE                 = KeysIcePalace
KEYSHERA                = KeysTowerOfHera
KEYSTHIEF               = KeysThievesTown
KEYSTROCK               = KeysTurtleRock
KEYSGANON               = KeysGanonsTower
PROGLITE2               = MiscProgress
SAVEWORLD               = SavedWorld
FOLLOWER                = FollowerId
FOLLOWCYL               = FollowerCoordYL
FOLLOWCYH               = FollowerCoordYH
FOLLOWCXL               = FollowerCoordXL
FOLLOWCXH               = FollowerCoordXH
FOLLOWERINOUT           = FollowerIndoors
FOLLOWERCLAYER          = SavedFollowerLayer
FOLLOWERING             = FollowerActive
GPSEWER                 = GamesSewer
GPHYRULE                = GamesHyruleCastle
GPEAST                  = GamesEastern
GPDESERT                = GamesDesert
GPAGA                   = GamesAgahnim
GPSWAMP                 = GamesSwamp
GPPOD                   = GamesPalaceOfDarkness
GPMIRE                  = GamesMiseryMire
GPWOODS                 = GamesSkullWoods
GPICE                   = GamesIcePalace
GPHERA                  = GamesTowerOfHera
GPTHIEF                 = GamesThievesTown
GPTROCK                 = GamesTurtleRock
GPGANON                 = GamesGanonsTower
GPNOW                   = GamesCurrentSegment
GAMESPLAYED             = TotalGamesPlayed
SCHKSML                 = SaveChecksumL
SCHKSMH                 = SaveChecksumH
SAVEVALIDL              = SaveValidMarkerL
SAVEVALIDH              = SaveValidMarkerH
SAVEICKSML              = SaveInverseChecksumL
SAVEICKSMH              = SaveInverseChecksumH
NAME1L                  = PlayerName1L
NAME1H                  = PlayerName1H
NAME2L                  = PlayerName2L
NAME2H                  = PlayerName2H
NAME3L                  = PlayerName3L
NAME3H                  = PlayerName3H
NAME4L                  = PlayerName4L
NAME4H                  = PlayerName4H
NAME5L                  = PlayerName5L
NAME5H                  = PlayerName5H
NAME6L                  = PlayerName6L
NAME6H                  = PlayerName6H
RockMeat                = RockMeatCount
Scrolls                 = DungeonScrolls
PrevScroll              = PreviousScroll
MagicBeanProg           = MagicBeanProgress
StoryState              = IntroState
Pearl                   = MoonPearl
Ability                 = AbilityFlags
Byrna                   = CustomRods        ; Note: Address conflict with CustomRods
SideQuestProg           = SideQuestProgress
SideQuestProg2          = SideQuestProgress2

; =========================================================
; 10. FREE SRAM BLOCKS (Available for Future Use)
; =========================================================
; This section documents all unused SRAM addresses.
; When adding new features, allocate from these blocks.
;
; IMPORTANT: Update this section when claiming addresses!
;
; ---------------------------------------------------------
; Story Extension Block ($7EF307-30F) - 9 bytes
; ---------------------------------------------------------
; Purpose: Reserved for additional story/quest flags
; Suggested uses:
;   - Additional NPC encounter flags
;   - Extended side quest progress
;   - World event triggers
; Allocated: $7EF304 = ElderGuideStage
;            $7EF305 = ZoraWaterfallHint
;            $7EF306 = CastleAmbushFlags
;            $7EF30F = Part00Flags (2026-09-27)
;
; Act I harbor close (2026-11-30): Docks guard gate-open line shown once.
HarborGuardFlags   = $7EF307
!HarborGuard_GateOpenSeen = $01  ; bit 0 - guard said G3 after D3, then stepped aside

FreeBlock_Story    = $7EF308  ; 7 bytes ($7EF308-30E)

; ---------------------------------------------------------
; Item Extension Block ($7EF310-33F) - 48 bytes
; ---------------------------------------------------------
; Purpose: Reserved for new items or item metadata
; Suggested uses:
;   - New Y-button items
;   - Item upgrade levels
;   - Quest item tracking
;
FreeBlock_Items    = $7EF310  ; 48 bytes ($7EF310-33F)

; ---------------------------------------------------------
; Collectibles Extension ($7EF3A0) - 1 byte
; ---------------------------------------------------------
; Purpose: Reserved for additional collectible tracking
; Bit 0: Ranch one-time Wolf dig cache; bits 1-7 reserved.
; Allocated: $7EF39F = DekuStickWear (2026-10-30, remaining burn ticks)
;
WolfDigFlags = $7EF3A0
!WolfDig_RanchCache = $01
assert WolfDigFlags == $7EF3A0

; ---------------------------------------------------------
; Reserved Block ($7EF3AB-3C4) - 26 bytes
; ---------------------------------------------------------
; Purpose: Large block for complex features
; Suggested uses:
;   - Achievement system
;   - Extended map data
;   - NPC relationship tracking
; Allocated: $7EF3A1-3A6 = RingSaveBlock (magic rings)
;            $7EF3A7     = EonOwlFlags (Eon Owl appearances)
;            $7EF3A8     = BoundMask (independent R binding)
;            $7EF3A9-AA  = Goldstar ownership / migration version
;
; Independent mask selection, saved with the vanilla $500-byte save block.
; Proposed allocation for integrator: $7EF3A8; 0 none, 1-4 forms, 5 Stone.
; Validate range AND ownership before use; old saves may contain garbage.
BoundMask = $7EF3A8
; Proposed allocations: reconcile with integrator before applying.
GoldstarOwned = $7EF3A9       ; 0/1, independent of Hookshot $7EF342
GoldstarInventoryVersion = $7EF3AA ; $A5 = legacy upgrade migrated

; Saved Ocarina song ($7EF3AB). Allocated 2026-09-29 by the RC integrator.
; Read/written only when !ENABLE_EQUIPMENT_MENU = 1 (Items/ocarina.asm
; UpdateFluteSong_Long, Menu/menu_equipment.asm). 0 = unset, 1-6 = song (Healing, Storms, Soaring, Time, Secrets, Stone).
; CurrentSong ($030F) is volatile WRAM; this byte keeps the Equipment
; choice across save/reload. Validated against learned songs ($7EF34C) on
; every use; out-of-range or garbage values become song 1.
; Free before: no reader/writer in the full candidate chain or main; no
; indexed $7EF3xx,X write reaches it (only bottles $7EF35C,X); none of the
; 76 item-receipt destinations ($0984E8) is in $7EF3A0-3C4; vanilla new-file
; init clears it ($0CC315-$0CC325); 00 in every stored save checked.
SavedOcarinaSong   = $7EF3AB
; Independent Cane of Byrna ownership. $7EF351 is Fishing Rod only (PortalRodOwned=$7EF3A6).
; Allocated 2026-10-18 from FreeBlock_Large: unused in Oracle/usdasm, absent
; from all 76 receipt destinations, zero in 12 initialized retained save slots.
; New-file initialization clears this saved/checksummed byte. Only 1 is owned;
; no migration or grant is inferred from rods. Acquisition placement is pending.
ByrnaOwned        = $7EF3AC   ; 0 = no, 1 = owned
; Prototype ownership: exact 1 only; independently saved/checksummed.
BombchuOwned      = $7EF3AD
SwitchHookOwned   = $7EF3AE
GaroMaskOwned     = $7EF3AF
; Separate collectible supply; owning the tool does not imply ammunition.
; Saved/checksummed with the vanilla block and zeroed for new files. Values
; above the cap are invalid old-save data and become zero, never a refill.
BombchuAmmo       = $7EF3B0   ; 0..20; independent of Bombs ($7EF343)
!BOMBCHU_AMMO_MAX  = 20
; AC..B0 contain the published Items ownership/ammo fields above.
; Per-song Ocarina bitfield ($7EF3B1, reserved slot between BombchuAmmo and
; SkySoaringLearned; preserves checkpoint fences). Covered by vanilla five-page
; SaveGameFile copy/checksum and cleared on new-file init ($0CC321).
; Bit 7 (!SongBit_Active) marks SongBits authoritative; when 0, legacy saves
; fall back to Flute ($7EF34C) + SideQuestProg2 (!SideQuest2_EponaSong) until
; the first song grant migrates them cleanly without losing progress.
!SONG_BITS_DEFINED = 1
SongBits          = $7EF3B1
!SongBit_Healing  = $01 ; Song 1: Song of Healing
!SongBit_Storms   = $02 ; Song 2: Song of Storms
!SongBit_Soaring  = $04 ; Song 3: Song of Soaring
!SongBit_Time     = $08 ; Song 4: Song of Time
!SongBit_Secrets  = $10 ; Song 5: Song of Secrets
!SongBit_Epona    = $20 ; Song 6: Epona's Song (mirrors !SideQuest2_EponaSong)
!SongBit_Active   = $80 ; Bit 7 set once SongBits is authoritative
; Two separate unassigned ranges remain around the granted checkpoint state.
; The Soaring engine reads this token. An explicitly bound approved watch-log
; conversation grants it only after its terminator and normal window close.
; That binding and special Soaring remain off by default; no implicit migration.
; Vanilla new-file init clears this byte, SaveGameFile copies/checksums it.
; Exact A5 is learned; every other old-save value is locked, without rewriting it.
SkySoaringLearned = $7EF3B2
!SKY_SOARING_LEARNED = $A5
FreeBlock_LargePrefix = $7EF3B3 ; 1 byte [B3,B4); not an allocation grant

; Central checkpoint reservation: root CURRENT_RESOURCE_GRANTS, 2026-10-28.
; Separate from native SpawnPoint, scripted overrides and dungeon entrances.
; Schema/epoch identify last ACTIVATED key only, never pending Home intent.
RegionalCheckpointSchema = $7EF3B4
RegionalCheckpointEpoch  = $7EF3B5
RegionalCheckpointKey    = $7EF3B6 ; word, ends before $7EF3B8
RegionalCheckpointResumeIntent = $7EF3B8 ; byte: 0 Home, 1 last regional key
; 2-item HUD bindings: schema is written last ($7EF3B9 = 1). Old-save
; migration (ItemBindings_Load) retains any owned Y selection; X starts empty.
ItemBindingSavedVersion = $7EF3B9
ItemBindingSavedY       = $7EF3BA
ItemBindingSavedX       = $7EF3BB
; Two-slot swords (scawful "Yes, two slots", 2026-11-16). Sword ($7EF359)
; stays the EQUIPPED combat/graphics level; these keep story-blade and heavy
; ownership apart. Free before: no reader/writer in Oracle/usdasm, not a
; receipt destination, vanilla new-file clear, five-page save + checksum.
; Bit7 clear = old save: Menu/menu_equipment.asm SwordSlots_Sync migrates it
; (story := Sword if 1..4), never granting the heavy sword.
SwordStoryBlade    = $7EF3BC  ; 0 none, 1 Fighter, 2-3 Meadow, 4 Master
SwordSlotFlags     = $7EF3BD  ; bit0 heavy owned, bit1 heavy equipped,
                              ; bit2 heavy reforged (clear = broken), bits3-5
                              ; worn tunic (0 follow Armor, 1-3 green/blue/red;
                              ; Menu/menu_tunic.asm), bit6 free, bit7 init
!SwordSlot_HeavyOwned    = $01
!SwordSlot_HeavyEquipped = $02
!SwordSlot_HeavyReforged = $04
!SwordSlot_TunicMask     = $38
!SwordSlot_Initialized   = $80
;
; Eon Goron camp quests (Roll Call + Meat Feast). Granted by root 2026-11-16
; from FreeBlock_Large; inside the vanilla saved/checksummed block and cleared
; by new-file init. The Lupo cook sets bit 7 when the feast is held.
;   bit 0-4: sentries C, D, E, G, H checked (Roll Call)
;   bit 5:   Roll Call Heart Piece paid
;   bit 6:   reserved (Sentry Duty, Loop C)
;   bit 7:   Meat Feast done
EonGoronQuest      = $7EF3BE
; Secret scrolls found in dungeon chests ($33), D1..D8 (bits 0-7; D8 = $80).
; Separate from DungeonMapSet1/2 ($7EF368-$7EF369) and TingleMaps ($7EF396),
; which Tingle owns. Vanilla new-file clear ($0CC321) zeros it; five-page
; save/checksum ($00897B/$00899C) preserves it. Free before: FreeBlock_Large,
; unused in Oracle/usdasm, no indexed $7EF3xx,X write or receipt target.
ScrollsFound       = $7EF3BF
; Multi-spot Magic Bean growth states ($7EF3C0-3C2) for Spots 1-3 (Spot 0
; remains on MagicBeanProgress $7EF39B). Bitfield matches !Bean_*.
; Allocated 2026-11-18 from FreeBlock_Large: unused in Oracle/usdasm, no
; item-receipt destinations or indexed $7EF3xx,X writes, covered by the vanilla
; five-page save/checksum/new-file clear block ($7EF000-$7EF4FF).
MagicBeanSpot1     = $7EF3C0  ; OW $2D Tail Pond
MagicBeanSpot2     = $7EF3C1  ; OW $15 Mountainside
MagicBeanSpot3     = $7EF3C2  ; OW $33 Loom Beach
; Conn's Slingshot -> Full Bow progression bitfield ($7EF3C3, last FreeBlock_Large byte).
; Covered by vanilla five-page save/checksum ($00897B/$00899C) and new-file clear ($0CC321).
; Old saves with $7EF340 != 0 and $7EF3C3 == 0 lazy-migrate as Full Bow for compatibility.
SlingshotBowFlags  = $7EF3C3
!SLINGSHOT_BOW_FLAGS_DEFINED = 1
!Slingshot_Owned   = $01 ; D1 Mushroom Grotto Slingshot ($4E) collected
!FullBow_Owned     = $02 ; D3 Kalyxo Castle Full Bow & Arrow ($0B) or Silver ($3B)
!SlingshotBow_Init = $80 ; Initialized sentinel (0 + Bow!=0 => legacy Full Bow)
FreeBlock_Large    = $7EF3C4  ; 0 bytes [C4,C4); exhausted by SlingshotBowFlags
; Richard quest (Wayward Village lady + night dog), PROPOSED 2026-11-15 by the
; richard-quest lane: last byte of the Large remainder, so the menu-gear
; lane's B9-BB reservation and the B9 block start stay untouched. Vanilla
; new-file init clears it; 00 in every stored save checked (20 .srm files);
; no item-receipt destination reaches $7EF3A0-3C4. Bits are masks below.
; Only Overworld/richard_quest.asm reads or writes it (!ENABLE_RICHARD_QUEST).
RichardQuestFlags  = $7EF3C4
!Richard_Asked     = $01 ; talked to the pacing lady
!Richard_Found     = $02 ; met Richard at night; he went home
!Richard_Delivered = $04 ; lady ran inside with Richard
!Richard_Rewarded  = $08 ; indoor reward given (never twice)

; ---------------------------------------------------------
; Dreams extension and current tail-event reservation ($7EF412-4FD)
; ---------------------------------------------------------
; Purpose: Large block after dreams/water gates
; Note: $7EF4FE-4FF are checksum (do not use)
;
; Soaring: one bit per bird destination (bit i = LoadTransport entry i),
; set on first entry to that area.
TravelSpotsVisited = $7EF412 ; one byte
; Room-state bit (Dungeons/room_state.asm): one bit per room $000-$127,
; byte = room >> 3, mask = 1 << (room & 7). Used only when !ENABLE_ROOM_STATE_BITS.
RoomSolvedBits     = $7EF413 ; 37 bytes [F413,F438)
; Special Overworld ($80-$BF) Soaring visited regions (bits 0..6 = Korok Cove,
; Royal Garrison, Zora Quay, Goron Coast, Crescent Island, Courage Island,
; Frost Glacier; bit 7 reserved — Sky $8C is gated on SkySoaringLearned == $A5).
; Inside the native five-page checksummed SRAM block ($7EF000-$7EF4FF).
SpecialTravelSpotsVisited = $7EF438 ; one byte
; $7EF439 reserved for KORL_Unlocked (defined in Masks/korl_mount.asm)
AbyssTravelSpotsVisited = $7EF43A ; one byte (Eon Abyss $40-$7F Soaring visited bits)
; Wayward Village <-> Loom Ranch NPC Side Quests ($7EF43B).
; Allocated 2026-11-20 from FreeBlock_Dreams: inside the vanilla five-page
; save/checksum/new-file clear block ($7EF000-$7EF4FF), zero on new files.
; Read/written by Sprites/NPCs/wayward_villager.asm ($30) and ranch_girl.asm ($3C).
WaywardQuestFlags         = $7EF43B
!WaywardQuest_AnjuDone    = $01 ; bit 0 - Anju's Cucco Roundup (3 Cuccos) complete
!WaywardQuest_PostStart   = $02 ; bit 1 - Postman Ranch<->Village parcel accepted
!WaywardQuest_PostDeliv   = $04 ; bit 2 - Parcel delivered to Malon ($3C or $30 sub $01)
!WaywardQuest_PostDone    = $08 ; bit 3 - Postman delivery reward collected
!WaywardQuest_CarpDone    = $10 ; bit 4 - Master Carpenter Hammer inspection complete
!WaywardQuest_PeddlerMet  = $20 ; bit 5 - Pack Peddler first mountain/Shrine hint seen
; bits 6-7 ($40, $80) reserved for Wayward Wave 3 NPC quests
; Korok Cove 5-Korok Hide-and-Seek Quest ($7EF43C).
; Allocated 2026-11-21 from FreeBlock_Dreams: bits 0..4 ($01..$10) track the
; 5 SW $81 Koroks ($01F0..$01F4); bit 5 ($20) marks 5/5 completion reward.
KorokCoveQuestFlags       = $7EF43C
!KorokCove_FoundMask      = $1F
!KorokCove_RewardClaimed  = $20
; Yoshi Doll Trading Quest Chain ($7EF43D).
; Allocated 2026-11-21 from FreeBlock_Dreams: inside the vanilla five-page
; save/checksum/new-file clear block ($7EF000-$7EF4FF, checksummed to $7EF4FD).
; New files and pre-existing Beta 1 saves hold $00 (not started).
; Valid range: $00..!TradeStep_Max ($0A). Out-of-range values clamp to $00.
TradingQuestStep          = $7EF43D
!TradeStep_None           = $00
!TradeStep_YoshiDoll      = $01
!TradeStep_VelvetCloak    = $02
!TradeStep_PocketWatch    = $03
!TradeStep_GhostShroom    = $04
!TradeStep_ChateauBrew    = $05
!TradeStep_SecretDiary    = $06
!TradeStep_LostMelody     = $07
!TradeStep_OwlQuill       = $08
!TradeStep_MothLantern    = $09
!TradeStep_SecretsSeal    = $0A
!TradeStep_Complete       = $0A
!TradeStep_Max            = $0A
; Room $011A chest 1, stored by Underworld_SaveRoomData from live $0403 bit 0.
ChurchRoomFlags           = $7EF234
!Church_SealRedeemed      = $10
assert TradingQuestStep == $7EF43D
FreeBlock_Dreams   = $7EF43E  ; 97 bytes [F43E,F49F)
; $7EF49F-4BF: special-event marker $7EF49F and areas 80-9F flags
; $7EF4A0-4BF (SPECIAL_EVENT_NAMESPACE_PROPOSAL01). Contiguous with
; LyraCurrentTailFlags ($7EF4C0-4DF) for $80-$BF dispatch in lyra_tail_events.asm.
SpecialEventVersion    = $7EF49F ; one byte migration marker
SpecialEventFlags      = $7EF4A0 ; 32 bytes [F4A0,F4C0) for areas $80-$9F
; Root-owned current-build A0-BF event flags and migration marker. The native
; five-page save/checksum/new-file loops already cover both fields.
LyraCurrentTailFlags   = $7EF4C0 ; 32 bytes [F4C0,F4E0)
LyraCurrentTailVersion = $7EF4E0 ; one byte
FreeBlock_DreamsTail   = $7EF4E1 ; 29 bytes [F4E1,F4FE)
; D7 Kydrog escape, cove -> Lyra Ship (Dungeons/d7_cove_ship.asm): bit 0 met
; the King of Red Lions at the ship, bit 1 Farore waits at the Lyra Ship.
; Covered by the native five-page save/checksum/new-file clear.
D7Cove_Flags           = $7EF4E1
assert D7Cove_Flags == FreeBlock_DreamsTail

; ---------------------------------------------------------
; FREE BLOCK SUMMARY
; ---------------------------------------------------------
; | Start    | End      | Size  | Purpose            |
; |----------|----------|-------|--------------------|
; | $7EF307  | $7EF307  | 1     | HarborGuardFlags   |
; | $7EF308  | $7EF30E  | 7     | Story extension    |
; | $7EF310  | $7EF33F  | 48    | Item extension     |
; | $7EF3A0  | $7EF3A0  | bits  | Wolf dig: bit 0 used |
; | $7EF3B3  | $7EF3B3  | 1     | Large prefix       |
; | $7EF3C3  | $7EF3C3  | 1     | Large remainder    |
; | $7EF43E  | $7EF49E  | 97    | Dreams prefix      |
; | $7EF4E4  | $7EF4FD  | 26    | Dreams remainder (F4E1 D7Cove_Flags, F4E2-3 room flags $14F) |
; |----------|----------|-------|--------------------|
; | Free-list comments describe candidates, not allocation grants.     |
; ---------------------------------------------------------

; =========================================================
; POST-BETA-1 QUEST CUSTODY & DUEL LATCHES ($7EF440..$7EF447)
; Exclusive 8-byte block inside FreeBlock_Dreams ($7EF43D..$7EF49E),
; leaving $7EF43D..$7EF43F untouched. Covered by SaveGameFile checksum.
; =========================================================
assert FreeBlock_Dreams <= $7EF440, "Dreams reservation overlapped $7EF440"

; Garo "Last Watchman" persistent state ($7EF440)
;   Bits 0-1 ($03): blink count on OW $36 (0..2)
;   Bit 2    ($04): talked after 2 blinks
;   Bit 3    ($08): 3-hit melee duel won (awaiting Song of Healing)
;   Bit 4    ($10): persistent completion latch (set alongside GaroMaskOwned)
GaroQuestFlags            = $7EF440
  !GaroQuest_BlinkMask    = $03
  !GaroQuest_Talked       = $04
  !GaroQuest_DuelWon      = $08
  !GaroQuest_Complete     = $10

; Crescent Island Thieves Gear Custody ($7EF441..$7EF447)
; Decided return order: Trade -> Shield, Camp Game -> Roc's Feather, Fist Duel -> Sword.
CrescentGearFlags         = $7EF441
  !Crescent_StolenActive    = $01
  !Crescent_ShieldReturned  = $02
  !Crescent_FeatherReturned = $04
  !Crescent_SwordReturned   = $08
  !Crescent_QuestComplete   = $10
  !Crescent_BoatStashFound  = $20 ; Option A Minish overturned rowboat hull stash ($B3 16,40)

CrescentStashedSword      = $7EF442 ; exact $7EF359 level
CrescentStashedStoryBlade = $7EF443 ; exact SwordStoryBlade ($7EF3BC)
CrescentStashedSwordFlags = $7EF444 ; exact SwordSlotFlags ($7EF3BD)
CrescentStashedShield     = $7EF445 ; exact $7EF35A level
CrescentStashedFeather    = $7EF446 ; exact $7EF34D level
CrescentCustodyGuard      = $7EF447 ; $C7 = active custody, $CE = cleanly settled
  !Crescent_GuardActive     = $C7
  !Crescent_GuardDone       = $CE

; D6 Goron Mines 3-Goron rescue (decisions.org 2026-11-24 item 5, beat 20).
; Inside FreeBlock_Dreams and the five-page checksummed save; zero on new files.
; Old saves read 0: every crewman starts trapped, today's route is unchanged.
D6CrewFlags               = $7EF448
  !D6Crew_CollapseSeen    = $01 ; Foreman in $98 told Link the crew is trapped
  !D6Crew_F1Rescued       = $02 ; Quarry Brakeman freed in $87 -> hub lever ch3
  !D6Crew_B1Rescued       = $04 ; Lift Engineer freed in $B9
  !D6Crew_B2Rescued       = $08 ; Blast Veteran freed in $D7
  !D6Crew_ExpressOn       = $10 ; $87 express lever engaged (needs bit1): Track 3 runs fast
!D6ExpressLever_Subtype   = $1E ; Mineswitch subtype for that lever (not a SwitchRam channel; low bits 7 = overlord)
; Red Rock region quests ($7EF449), decisions.org 2026-12-05 "Garo Outpost ... Biggoron".
; Inside FreeBlock_Dreams and the five-page checksummed save; zero on new files.
RedRockQuestFlags         = $7EF449
  !RedRock_MetBiggoron    = $01 ; spoke to Biggoron while wearing the Goron Mask
  !RedRock_SummitOre      = $02 ; Biggoron gave the Summit Ore (smith reforge needs it)
  !RedRock_ScoutA         = $04 ; Garo valley scout A defeated
  !RedRock_ScoutB         = $08 ; Garo valley scout B defeated
  !RedRock_WatchmanShown  = $10 ; Watchman revealed in the valley
  !RedRock_ContractRead   = $20 ; Garrison contract plaque read
assert RedRockQuestFlags == $7EF449 && RedRockQuestFlags < $7EF44C, "RedRockQuestFlags overlapped ShipC3PlateFlags"

; Kydrog's Ship D7 ($C3) Persistent Somaria Boss-Key Plate ($7EF44C..$7EF44F)
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum ($7EF000-$7EF4FF).
ShipC3PlateFlags          = $7EF44C
  !ShipC3_PlateSolved     = $01
; D7 exterior / crow-nest one-shots share the reserved ShipC3 dword.
D7GalleonFlags            = $7EF44D
                                 ; bits 0-1 free
  !D7Gal_CrowsNest        = $04
  !D7Gal_FerryTold        = $08  ; docks foreshadow $2F0 shown once (words OK scawful 2026-12-14)
  !D7Gal_TourDone         = $10  ; Soaring hull camera tour finished

; Stage A Dungeon IDs $1C and $1E small-key and death-count slots ($7EF450..$7EF455)
; Inside FreeBlock_Dreams ($7EF43E..$7EF49E), covered by $7EF000..$7EF4FF checksum.
KeysDungeon1C             = $7EF450 ; 1 byte (replaces OOB $7EF38A FishingRod)
KeysDungeon1E             = $7EF451 ; 1 byte (replaces OOB $7EF38B Bananas)
GamesDungeon1C            = $7EF452 ; 2 bytes (replaces OOB $7EF403 running death counter)
GamesDungeon1E            = $7EF454 ; 2 bytes (replaces OOB $7EF405)

; Deku Village (SW $A8/$A9) Royal Reception & Butler Canopy Glide Trial ($7EF456)
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum ($7EF000-$7EF4FF),
; after beta2-converged KeysDungeon1C/1E & GamesDungeon1C/1E ($7EF450..$7EF455).
; Read/written by Sprites/NPCs/mm_deku_cast.asm (Bank $65).
!DEKU_VILLAGE_SRAM_DEFINED  = 1
DekuVillageQuestFlags       = $7EF456
  !DekuVillage_MetKingDeku  = $01 ; bit 0 - Greeted MM Deku King in Deku Mask form
  !DekuVillage_TrialActive  = $02 ; bit 1 - Accepted Village Deku Butler Canopy Glide Trial
  !DekuVillage_TrialWon     = $04 ; bit 2 - Reached Canopy Perch Goal Steward in Deku Mask form
  !DekuVillage_KingBlessed  = $08 ; bit 3 - Claimed Deku King's Royal Blessing (+50 Rupees + full restore)
  !DekuVillage_Cursed       = $20 ; Tail Pond curse active until Song of Healing is played
  !DekuVillage_MerchantGift = $10 ; bit 4 - Claimed Friendly Merchant Scrub's Deku-kin supply gift

; World-aware Overworld Maple Event ($7EF457..$7EF458)
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum ($7EF000-$7EF4FF).
!MAPLE_EVENT_SRAM_DEFINED   = 1
MapleKillCount              = $7EF457 ; 1B: outdoor enemy kills toward next Maple encounter (threshold 30)
MapleMeetings               = $7EF458 ; 1B: completed Maple encounters (>=3 unlocks Abyss UFO tier)
assert MapleMeetings < $7EF49F, "Maple Event SRAM escaped FreeBlock_Dreams"

; Link's House Back-Room Wardrobe selected Human Link outfit ($7EF459).
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum
; ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321).
;   $00      = Default Minish Cap Link (Bank $10, vanilla SP-7 palettes)
;   $01..$05 = Custom Wardrobe outfits in Banks $75, $77, $78, $7A and FastROM $FF
; Out-of-range values (>= 6) clamp safely to $00. Read/written by Menu/menu_wardrobe.asm.
!WARDROBE_SRAM_DEFINED      = 1
WardrobeOutfitID            = $7EF459
assert WardrobeOutfitID == $7EF459

; Col 21 Main Items ownership ($7EF45A..$7EF45D; $7EF45E..$7EF465 reserved/unused).
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum
; ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321).
; Exact $01 = owned (guards old-save garbage just like Byrna/Bombchu/GustJar).
!COL21_ITEMS_SRAM_DEFINED   = 1
ClockworkBeetleOwned        = $7EF45A ; 1 byte (logical ID $1F)
SwitchHookCol21Owned        = $7EF45B ; 1 byte (logical ID $20 — Switch Hook)
ThunderRodOwned             = $7EF45B ; legacy alias for test/tool compatibility
LensOfTruthOwned            = $7EF45C ; 1 byte (logical ID $21)
TempestHarpOwned            = $7EF45D ; 1 byte (logical ID $22 — Tempest Harp)
FaroresWindOwned            = $7EF45D ; legacy alias for test/tool compatibility
; Legacy Farore's Wind SRAM reservation ($7EF45E..$7EF465, 8 bytes kept clear before $7EF466):
FaroresWindAnchor           = $7EF45E ; 8 bytes ($7EF45E..$7EF465)
FaroresWindAnchorRoomLo     = $7EF45E
FaroresWindAnchorRoomHi     = $7EF45F
FaroresWindAnchorDungeon    = $7EF460
FaroresWindAnchorXLo        = $7EF461
FaroresWindAnchorXHi        = $7EF462
FaroresWindAnchorYLo        = $7EF463
FaroresWindAnchorYHi        = $7EF464
FaroresWindAnchorFlags      = $7EF465
  !FaroresWind_FlagValid    = $01
  !FaroresWind_LayerMask    = $06
assert ClockworkBeetleOwned == $7EF45A
assert FaroresWindAnchorFlags+1 <= $7EF49F, "Col 21 items SRAM overlapped $7EF49F"

; Equipment 3x3 Extra Masks (#7 Goron, #8 Frog, #9 Fierce Deity) &
; Extra Magic Rings (#7 Mana, #8 Charge, #9 Whisp) ($7EF466..$7EF46A).
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum
; ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321).
; Strictly after Col 21 Main Items ($7EF45A..$7EF465).
!EQUIP_EXTRA_SRAM_DEFINED   = 1
GoronMaskOwned              = $7EF466 ; exact $01 = owned (BoundMask=$07, CurrentMask=$0B)
FrogMaskOwned               = $7EF467 ; exact $01 = owned (BoundMask=$08, CurrentMask=$0C)
FierceDeityMaskOwned        = $7EF468 ; exact $01 = owned (BoundMask=$09, CurrentMask=$0D)
FOUNDRINGS_EX               = $7EF469 ; bitfield: $01=Mana, $02=Charge, $04=Whisp (found)
MAGICRINGS_EX               = $7EF46A ; bitfield: $01=Mana, $02=Charge, $04=Whisp (appraised/owned)
!RingEx_Mana                = $01
!RingEx_Charge              = $02
!RingEx_Whisp               = $04
!RingEx_AllMask             = $07
assert GoronMaskOwned == $7EF466 && MAGICRINGS_EX == $7EF46A

; OOSD Expanded Dungeon IDs ($20..$3E, 16 additional even IDs = 32 dungeons total).
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum
; ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321).
; Keeps KeysDungeon1C/1E ($7EF450..$7EF451) and GamesDungeon1C/1E ($7EF452..$7EF455)
; 100% save-compatible. Leaves $7EF481..$7EF49E (30 bytes) free.
!OOSD_SRAM_DEFINED          = 1
ExtendedDungeonKeys         = $7EF46B ; 16 bytes ($7EF46B..$7EF47A): Small Keys for even IDs $20..$3E
ExtendedDungeonCompass      = $7EF47B ; 2 bytes  ($7EF47B..$7EF47C): Chest Key / Compass bitmask ($20=$8000..$3E=$0001)
ExtendedDungeonBigKey       = $7EF47D ; 2 bytes  ($7EF47D..$7EF47E): Boss Key / Big Key bitmask ($20=$8000..$3E=$0001)
ExtendedDungeonMap          = $7EF47F ; 2 bytes  ($7EF47F..$7EF480): Dungeon Map bitmask ($20=$8000..$3E=$0001)
assert ExtendedDungeonKeys == $7EF46B && ExtendedDungeonMap+2 <= $7EF49F, "OOSD expanded dungeon SRAM overlapped $7EF49F"

; Light World Koume & Kotake Non-Repeating Encounters ($7EF483).
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save checksum
; ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321). Leaves $7EF481-$7EF482 for EonJabuQuest/JabuWaterLevel and $7EF484..$7EF49E free.
!GLACIA_WITCHES_SRAM_DEFINED  = 1
GlaciaWitchesFlags            = $7EF483
  !GlaciaWitches_CourtyardDone = $01 ; bit 0 - OW $06 Glacia Estate courtyard ambush seen
  !GlaciaWitches_MountainDone  = $02 ; bit 1 - OW $07 Snow Mountain path ambush seen
assert GlaciaWitchesFlags+1 <= $7EF49F, "GlaciaWitches SRAM overlapped $7EF49F"

!SKY_QUEST_SRAM_DEFINED       = 1
SkyQuestFlags                 = $7EF484
  !SkyQuest_Rescued4F         = $01 ; bit 0 - 4F $013F Loomi rescued -> return vent unlocked + moved to $0129
  !SkyQuest_HarpGifted        = $02 ; bit 1 - $0129 Loomi Temple ceremony granted Tempest Harp ($7EF45D=1)
  !SkyQuest_D8GateOpen        = $04 ; bit 2 - OW $87 Ent 0x29 Wind-Bell seal shattered by Tempest Harp
  !SkyQuest_BossBlowoutDone   = $08 ; bit 3 - D8 $0096 Twin Cloud Mantas intro blowout completed
assert SkyQuestFlags+1 <= $7EF49F, "SkyQuest SRAM overlapped $7EF49F"
; Toto Ranch Cucco Roundup ($7EF485), Sprites/NPCs/ranch_cucco_roundup.asm.
; Allocated 2026-11-28 from FreeBlock_Dreams inside the vanilla five-page save
; checksum ($7EF000-$7EF4FF), cleared to $00 on new-file init ($0CC321).
; decisions.org named $7EF310 (FreeBlock_Items), but $7EF300-$7EF33F is also
; the vanilla OW event-flag row for special areas $80-$BF ($7EF280,X), and only
; $A0-$BF is remapped (Overworld/lyra_tail_events.asm): Lyra Sea map $90 would
; share $7EF310. $7EF484 is claimed by SkyQuestFlags on agy/sky-arc-* branches.
!CUCCO_ROUNDUP_SRAM_DEFINED = 1
TotoCuccoRoundupFlags         = $7EF485
  !CuccoRoundup_EastPen      = $01 ; bit 0 - East Coop Pen Cucco is home
  !CuccoRoundup_WestPaddock  = $02 ; bit 1 - West Crop Paddock Cucco is home
  !CuccoRoundup_SouthCorner  = $04 ; bit 2 - SE Crop Corner Cucco is home
  !CuccoRoundup_All          = $07
  !CuccoRoundup_RunnerRematch = $08 ; bit 3 - Running Man ($74) Bunny Hood rematch prize claimed
assert TotoCuccoRoundupFlags+1 <= $7EF49F, "TotoCuccoRoundupFlags overlapped $7EF49F"

; Act I segment E: Maple's broom ambush (Sprites/NPCs/maple_event.asm) and
; Dream 0, the Zelda memory that teaches Song of Time (Sprites/NPCs/maple.asm).
; $7EF486 is inside FreeBlock_Dreams ($7EF43E..$7EF49E), inside the checksum
; page ($7EF000..$7EF4FF), and cleared on new-file init. Proof it is free:
; no other .asm, Core/sram.asm symbol, or Docs/ reference uses $7EF486 or
; $F486 (grep 2026-11-30). $7EF484 (SkyQuestFlags, other branch) and $7EF485
; (TotoCuccoRoundupFlags) stay untouched.
DreamMemoryFlags              = $7EF486
  !DreamMemory_Done           = $01 ; bit 0 - Dream 0 finished: Song of Time granted (set by Zelda's grant)
  !DreamMemory_AmbushSeen     = $02 ; bit 1 - broom ambush spawned once (set at spawn, never cleared)
  !DreamMemory_AmbushActive   = $04 ; bit 2 - this spawn is the ambush (gates 0x250/0x251); cleared at cleanup
assert DreamMemoryFlags+1 <= $7EF49F, "DreamMemoryFlags overlapped $7EF49F"

; =========================================================
; GBC Dungeon Mechanics persistent state ($7EF487..$7EF48C, 6 bytes)
; Allocated exclusively in FreeBlock_Dreams inside vanilla five-page save
; checksum ($7EF000-$7EF4FF), zeroed on new-file init ($0CC321).
;   - GbcDungeonBridgeFlags ($7EF487, 1B): bitmask of materialized switch-bridges
;       bit 0 ($01) = Jabu $0131 Sluice Canal bridge (x=28..35, y=34..37)
;       bit 1 ($02) = Jabu $0132 Siphon Vault bridge (x=38..45, y=34..37)
;       bits 2..7   = reserved for future GBC chambers
;   - GbcExpandedSolvedBits ($7EF488..$7EF48C, 5B = 40 bits):
;       1 bit per OOSR v1+v2 expanded room ($0128..$014F):
;       byte = (room - $0128) >> 3, mask = 1 << ((room - $0128) & 7).
!GBC_DUNGEON_MECH_SRAM_DEFINED = 1
GbcDungeonBridgeFlags         = $7EF487 ; 1 byte
  !GbcBridge_Jabu131          = $01
  !GbcBridge_Jabu132          = $02
GbcExpandedSolvedBits         = $7EF488 ; 5 bytes ($7EF488..$7EF48C) for rooms $0128..$014F
assert GbcDungeonBridgeFlags == $7EF487 && GbcExpandedSolvedBits+5 <= $7EF49F, "GBC dungeon mechanics SRAM overlapped $7EF49F"

; Lyra Sea Four-Isle Quests persistent flags ($7EF48D..$7EF48E, 2 bytes)
; Inside FreeBlock_Dreams ($7EF43E..$7EF49E), checksummed $7EF000-$7EF4FF,
; strictly after GbcExpandedSolvedBits ($7EF488..$7EF48C).
!LYRA_SEA_QUESTS_SRAM_DEFINED = 1
LyraSeaQuestFlags             = $7EF48D ; 1 byte (Q1 Stele/Dives/Capstone, Q2 Spring/FrogMask, Q3 WreckOpened)
LyraSeaQuestFlags2            = $7EF48E ; 1 byte (Q4 RegattaWon/Gold, Q3 WreckMelted)
assert LyraSeaQuestFlags == $7EF48D && LyraSeaQuestFlags2+1 <= $7EF49F, "LyraSeaQuestFlags SRAM overlapped $7EF49F"

; Minish World Content & Interactions persistent flags ($7EF48F..$7EF490, 2 bytes)
; Inside FreeBlock_Dreams ($7EF43E..$7EF49E), checksummed $7EF000-$7EF4FF,
; zeroed on new-file init ($0CC321), strictly after LyraSeaQuestFlags2 ($7EF48E).
; Leaves $7EF491..$7EF49E (14 bytes) free in FreeBlock_Dreams.
!MINISH_WORLD_SRAM_DEFINED     = 1
MinishWorldFlags               = $7EF48F ; 1 byte: Minish NPC & world progression bits
  !MinishWorld_FirstShrinkSeen   = $01 ; bit 0 - First Minish greeting/interaction seen
  !MinishWorld_MetElder          = $02 ; bit 1 - Met Minish Elder (subtype $0C)
  !MinishWorld_CanopyHouseFound  = $04 ; bit 2 - Visited Forest of Dreams Canopy Minish House ($014D)
  !MinishWorld_MillVaultSolved   = $08 ; bit 3 - Solved Yesterwind Mill Minish vault ($014B)
  !MinishWorld_KalyxoCraftDone   = $10 ; bit 4 - Completed Kalyxo Craft Minish request
  !MinishWorld_AbyssPicoriHelped = $20 ; bit 5 - Helped Eon Abyss GBC Picori (subtype $0D)
  !MinishWorld_SecretCache1      = $40 ; bit 6 - Discovered Minish secret cache 1
  !MinishWorld_SecretCache2      = $80 ; bit 7 - Discovered Minish secret cache 2
MinishWorldFlags2              = $7EF490 ; 1 byte: reserved for future Minish World quests/caches
assert MinishWorldFlags == $7EF48F && MinishWorldFlags2+1 <= $7EF49F, "MinishWorldFlags SRAM overlapped $7EF49F"

; =========================================================
; Jabu offering route & OOA water level state.
; Exact signatures keep unrelated old-save values inert.
; Allocated in FreeBlock_Dreams right after OOSD ($7EF46B..$7EF480).
EonJabuQuest            = $7EF481
JabuWaterLevel          = $7EF482 ; 0=Drained, 1=B1 Flooded, 2=1F & B1 Flooded
assert EonJabuQuest == $7EF481 && JabuWaterLevel+1 <= $7EF49F, "EonJabu SRAM overlapped OOSD or $7EF49F"
if defined("DISABLE_SPRITES") && defined("DISABLE_PATCHES")
  if !DISABLE_SPRITES == 0 && !DISABLE_PATCHES == 0
    !EON_JABU_QUEST = 1
  endif
endif
!JabuHeard   = $A1
!JabuErrand  = $A2
!JabuPearl   = $A3
!JabuMawOpen = $A4
!JabuEntrance = $9E

; =========================================================
; OOSR v2 Expanded Dungeon Room Flags ($0140..$014F, 16 x 2 = 32 bytes)
; Strictly inside the native five-page checksum & new-file clear block
; ($7EF000-$7EF4FF). Strictly avoids $7EF33F (indexed by vanilla $0DDEB3
; and Menu/menu_hud.asm via `LDA.l $7EF33F,X` when selected item index X=0).
;   - $0140..$014E (30 B): $7EF320..$7EF33D (FreeBlock_Items $7EF310..$7EF33E)
;   - $014F         ( 2 B): $7EF4E2..$7EF4E3 (FreeBlock_DreamsTail $7EF4E1..$7EF4FE)
!OOSR2_DEFINED          = 1
ExtendedRoomFlags_140   = $7EF320
ExtendedRoomFlags_14F   = $7EF4E2
assert ExtendedRoomFlags_140 >= FreeBlock_Items && ExtendedRoomFlags_140+30 < $7EF33F, "ExtendedRoomFlags_140 approached $7EF33F"
assert ExtendedRoomFlags_14F >= FreeBlock_DreamsTail && ExtendedRoomFlags_14F+2 <= $7EF4FE, "ExtendedRoomFlags_14F escaped FreeBlock_DreamsTail"

; END OF SRAM DEFINITIONS
; =========================================================
