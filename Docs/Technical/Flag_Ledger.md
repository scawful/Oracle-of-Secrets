# Flag Ledger

**Purpose:** Single source of truth for story/system flags, their addresses, and evidence.

**Last Verified:** 2026-10-12 for flag defaults (re-read from Util/macros.asm); code audit 2026-01-24 (Core/sram.asm + targeted call sites)
**Primary Sources:** Core/sram.asm (bit/value definitions), sprite scripts (setters), water_collision.asm (water gate bits)
**Confidence:** Partial (runtime snapshot captured, semantics still unverified)

**Runtime Snapshot:** not in repo
**Runtime Notes:** Mesen2 socket connected; screenshot captured successfully.

## Source Tiering (for evidence column)

1) ROM + disassembly (authoritative)
2) Runtime memory observation (watch/screenshot/state)
3) Docs/Technical/Sheets
4) Notes/assumptions

## Ledger Schema

| Flag Name | Address | Bit/Value | Set By | Cleared By | Story/System Event | Evidence | Last Verified | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |

## Flag Ledger

| Flag Name | Address | Bit/Value | Set By | Cleared By | Story/System Event | Evidence | Last Verified | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GameState_Start | $7EF3C5 | $00 | HouseTag_WakeUpPlayer (custom_tag.asm) | TBD | Intro start | Dungeons/custom_tag.asm | 2026-01-23 (code) | Value 0 set in house intro |
| GameState_LoomBeach | $7EF3C5 | $01 | TBD | TBD | Intro sequence begun | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Richard_Asked | $7EF3C4 | $01 | RichardLady_Talk (Overworld/richard_quest.asm) | never | Talked to the pacing Wayward Village lady | Core/sram.asm | 2026-11-15 (code) | Proposed allocation; !ENABLE_RICHARD_QUEST, default off |
| Richard_Found | $7EF3C4 | $02 | RichardDog_Main subtype 2 (night field dog) | never | Found Richard at night; he goes home | Core/sram.asm | 2026-11-15 (code) | Spawn site is the RichardFieldSpawn table (placeholder) |
| Richard_Delivered | $7EF3C4 | $04 | RichardLady_Talk (delivery line) | never | Lady runs into the storage shed (entrance $4A) | Core/sram.asm | 2026-11-15 (code) | Outdoor lady and home dog despawn after this |
| Richard_Rewarded | $7EF3C4 | $08 | RichardLady_Indoor (room $107) | never | Indoor reward taken once | Core/sram.asm | 2026-11-15 (code) | Reward item is !RichardRewardItem |
| GameState_KydrogComplete | $7EF3C5 | $02 | FaroreFollowPlayer (Sprite_Farore); Meadow_main hook | TBD | Sent to Eon Abyss | Sprites/NPCs/farore.asm; Meadow_main.asm | 2026-01-23 (code) | Runtime snapshot shows GameState=2 |
| GameState_FaroreRescued | $7EF3C5 | $03 | KydrogBoss_ApplyFaroreRescueProgression (feature-gated) | TBD | D7 complete, endgame | Core/sram.asm; Sprites/Bosses/kydrog_boss.asm | 2026-02-13 (code) | Guarded by !ENABLE_D7_FARORE_RESCUE_SEQUENCE; staged in Kydrog death via SprMiscF (message first, commit second) |
| Story_IntroComplete | $7EF3D6 | $01 | TBD | TBD | Met Maku Tree (per sram.asm) | Core/sram.asm | 2026-01-23 (code) | Setter not located; Maku Tree sets bit 1, not bit 0 |
| Story_HallOfSecrets | $7EF3D6 | $02 | MakuTree_MeetLink (Sprite_MakuTree) | TBD | Hall of Secrets unlocked | Sprites/NPCs/maku_tree.asm | 2026-01-23 (code) | Bit 1 |
| Story_PendantQuest | $7EF3D6 | $04 | Impa_SetSpawnPointFlag | TBD | Intro progress / sanctuary | Sprites/NPCs/impa.asm | 2026-01-23 (code) | Bit 2 |
| Story_VillageElderMet | $7EF3D6 | $10 | Sprite_VillageElder_Main | TBD | Elder met flag | Sprites/NPCs/village_elder.asm | 2026-12-14 (code) | Bit 4 |
| Story_MasterSword | $7EF3D6 | $20 | Farore_Beat25Pedestal_Main_Long | never | Beat 25 Master Sword pedestal handoff | Sprites/NPCs/farore.asm | 2026-12-14 (code) | Bit 5 (separated from bit 4 VillageElderMet) |
| Story_FortressComplete | $7EF3D6 | $80 | TBD | TBD | Final dungeon done | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Story2_ImpaIntro | $7EF3C6 | $01 | TBD | TBD | Impa intro complete | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Story2_SanctuaryVisit | $7EF3C6 | $02 | TBD | TBD | Sanctuary post-kidnap | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Story2_KydrogEncounter | $7EF3C6 | $04 | WarpPlayerAway (Sprite_KydrogNPC) | TBD | Kydrog encounter done | Sprites/Bosses/kydrog.asm | 2026-01-23 (code) | Bit 2 |
| Story2_ImpaLeftHouse | $7EF3C6 | $08 | TBD | TBD | Impa left house | Core/sram.asm | 2026-01-23 (code) | Setter not located; check intro scripts |
| Story2_LegacyHouseFlag | $7EF3C6 | $10 | HouseTag_WakeUpPlayer (custom_tag.asm) | TBD | Legacy vanilla house flag (no uncle NPC; room has only Link) | Dungeons/custom_tag.asm | 2026-01-23 (code) | Runtime snapshot shows OOSPROG2=0x10 |
| Story2_BookOfSecrets | $7EF3C6 | $20 | TBD | TBD | Book obtained | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Story2_FortuneTellerFlip | $7EF3C6 | $40 | TBD | TBD | Fortune set toggle | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Story2_Part0Storm | $7EF3C6 | $80 | HouseTag_WakeUpPlayer (Dungeons/custom_tag.asm:94) | Part0Storm_EndIfBackOnKalyxo (Overworld/storm.asm), run by every storm reader: bit set + Story2_KydrogEncounter + SavedWorld $7EF3CA = $00 (back on Kalyxo after the Abyss) | Part 0 storm: rain overlay, rain sound, dim world map; light world ($8A bit 6 = 0) only | Core/sram.asm; Overworld/storm.asm; Overworld/ZSCustomOverworld.asm:1566,2324 | 2026-09-26 (Mesen2 watch: clear at $34F64F after $02B23C set $7EF3CA = $00; Roms/TestBuilds/storm-owl-oneshot-2026-09-26/evidence.txt) | Only read/written when !ENABLE_PART0_STORM = 1 (default 1; Util/macros.asm:65). Unused by vanilla and by Oracle before 2026-09-25. Read with AND mask, never as a whole byte. Until 2026-09-26 cleared at the Farore beat (FaroreFollowPlayer) |
| Crystal_D6_GoronMines | $7EF37A | $01 | Dungeon completion (vanilla $08CC3B: ORA RoomTagPrizeChecks[$040C/2]; D6 = dungeon $0E, Mire slot) | TBD | Dungeon complete (D6) | Core/sram.asm; usdasm bank_08.asm:15044-15050, bank_02.asm:6617 | 2026-09-26 (ROM bytes) | Was listed as $02 (swapped with D1) until 2026-09-26. Entrance $27 -> dungeon $0E in ROM table $02D48B; runtime $040C = $0E in D6 (rc_status_and_test_session_2026-09-24.md:103) |
| Crystal_D1_MushroomGrotto | $7EF37A | $02 | Dungeon completion (vanilla $08CC3B; D1 = dungeon $0C, PoD slot) | TBD | Dungeon complete (D1) | Core/sram.asm; usdasm bank_08.asm:15044-15050, bank_02.asm:6616 | 2026-09-26 (ROM bytes) | Was listed as $01 (swapped with D6) until 2026-09-26. Entrance $26 -> dungeon $0C in ROM table $02D48B. Not yet confirmed by clearing D1 at runtime |
| Crystal_D5_GlaciaEstate | $7EF37A | $04 | Dungeon completion (vanilla) | TBD | Dungeon complete (D5) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Crystal_D7_DragonShip | $7EF37A | $08 | KydrogBoss_ApplyFaroreRescueProgression (feature-gated); Dungeon completion (vanilla path TBD) | TBD | Dungeon complete (D7) | Core/sram.asm; Sprites/Bosses/kydrog_boss.asm | 2026-02-13 (code) | Feature-gated staged death path sets bit once after one-shot dialogue; final maiden flow still pending |
| Crystal_D2_TailPalace | $7EF37A | $10 | Dungeon completion (vanilla) | TBD | Dungeon complete (D2) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Crystal_D4_ZoraTemple | $7EF37A | $20 | Dungeon completion (vanilla) | TBD | Dungeon complete (D4) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Crystal_D3_KalyxoCastle | $7EF37A | $40 | Dungeon completion (vanilla) | TBD | Dungeon complete (D3) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Pendant_Wisdom | $7EF374 | $01 | Shrine completion (vanilla) | TBD | Pendant obtained (Wisdom) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Pendant_Power | $7EF374 | $02 | Shrine completion (vanilla) | TBD | Pendant obtained (Power) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| Pendant_Courage | $7EF374 | $04 | Shrine completion (vanilla) | TBD | Pendant obtained (Courage) | Core/sram.asm | 2026-01-23 (code) | Routine not traced in repo |
| SideQuest_MetMaskSalesman | $7EF3D7 | $01 | NoOcarina (Sprite_MaskSalesman) | TBD | Met Mask Salesman | Sprites/NPCs/mask_salesman.asm | 2026-01-23 (code) | Bit 0 |
| SideQuest_CursedCucco | $7EF3D7 | $02 | TBD | TBD | Ranch quest started | Core/sram.asm; Menu/menu_journal.asm; Sprites/NPCs/ranch_girl.asm | 2026-01-23 (code) | No setter found; journal expects bit 1; Ranch Girl uses Ocarina ($7EF34C) instead; check cucco/chicken trigger |
| SideQuest_DekuScrubFound | $7EF3D7 | $04 | EstadoInactivo (DekuScrub) | TBD | Main quest: withered Deku Scrub found | Sprites/NPCs/deku_scrub.asm | 2026-01-24 (design) | Bit 2; Tail Pond (OW 0x2D); between D1 and D2; magic powder from witches east of castle |
| SideQuest_GotMushroom | $7EF3D7 | $08 | TBD | TBD | Toadstool Woods | Core/sram.asm; Menu/menu_journal.asm | 2026-01-23 (code) | No setter found; journal expects bit 3; Mushroom tracked via MagicPowder ($7EF344) instead |
| SideQuest_OldManMountain | $7EF3D7 | $10 | TBD | TBD | Old man mountain quest | Core/sram.asm; Menu/menu_journal.asm; Sprites/NPCs/followers.asm | 2026-01-23 (code) | No setter found; only journal entry uses bit 4; Old Man uses follower system ($7EF3CC) |
| SideQuest_GoronQuest | $7EF3D7 | $20 | TBD | TBD | Rock Meat collecting | Core/sram.asm; Sprites/NPCs/goron.asm; Sprites/Objects/collectible.asm | 2026-01-23 (code) | No setter found; Goron quest uses RockMeat counter ($7EF38F) |
| SideQuest2_RanchGirl | $7EF3D8 | $01 | RanchGirl_Message | TBD | Ranch Girl transformed back | Sprites/NPCs/ranch_girl.asm | 2026-01-23 (code) | Bit 0 |
| SideQuest2_SongOfHealing | $7EF3D8 | $04 | TeachLinkSong (Sprite_MaskSalesman) | TBD | Song of Healing taught | Sprites/NPCs/mask_salesman.asm | 2026-01-23 (code) | Bit 2 |
| SideQuest2_FortuneTeller | $7EF3D8 | $08 | TBD | TBD | Any fortune shown | Core/sram.asm; Sprites/NPCs/fortune_teller.asm | 2026-01-23 (code) | No setter found; fortune_teller.asm has no SideQuestProg2 writes |
| SideQuest2_DekuSoulFreed | $7EF3D8 | $10 | QuiereCuracion (DekuScrub) | TBD | Main quest: Deku Scrub soul freed | Sprites/NPCs/deku_scrub.asm | 2026-01-24 (design) | Bit 4; Tail Pond (OW 0x2D); between D1 and D2; Song of Healing required |
| SideQuest2_TingleMet | $7EF3D8 | $20 | Sprite_Tingle_TrackPlayer; Tingle_MapSales; Tingle_FortressSale | never | Met Tingle / any map purchased | Core/sram.asm; Sprites/NPCs/tingle.asm; Menu/menu_journal.asm | 2026-12-14 (code) | Bit 5; latched on first intro talk ($018D) and on LW/Abyss map purchases; drives Journal .q_tingle discovery hook |
| SideQuest2_BeanstalkGrown | $7EF3D8 | $40 | MagicBean_MarkBeanstalkGrown (Sprite_BeanVendor_Prep / MagicBean_RanchFlower / MagicBean_Finished) | never | Final bean stage | Core/sram.asm; Sprites/NPCs/bean_vendor.asm; Menu/menu_journal.asm | 2026-11-18 (code + Mesen2) | Set once any bean spot reaches grown state ($3F/$7F); Spots 0-3 tracked in $7EF39B and $7EF3C0-$7EF3C2 |
| Dream_Wisdom | $7EF410 | $01 | TBD | TBD | Dream progress (Wisdom) | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Dream_Power | $7EF410 | $02 | TBD | TBD | Dream progress (Power) | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| Dream_Courage | $7EF410 | $04 | TBD | TBD | Dream progress (Courage) | Core/sram.asm | 2026-01-23 (code) | Setter not located |
| WaterGateStates_Room27 | $7EF411 | $01 | WaterGate_SetPersistenceFlag | TBD | Zora Temple water gate room | Dungeons/Collision/water_collision.asm | 2026-01-23 (code) | Bit 0 (room 0x27) |
| WaterGateStates_Room25 | $7EF411 | $02 | WaterGate_SetPersistenceFlag | TBD | Zora Temple water grate room | Dungeons/Collision/water_collision.asm | 2026-01-23 (code) | Bit 1 (room 0x25) |
| WaterGateStates_High | $7EF411 | $04 | D4Water hub | TBD | Dam high reservoir | Dungeons/d4_water_control.asm | 2026-12-09 (doc) | Bit 2 |
| WaterGateStates_Latch | $7EF411 | $08 | D4Water hub | TBD | Dam latch | Dungeons/d4_water_control.asm | 2026-12-09 (doc) | Bit 3 |
| WaterGateStates_Inlet | $7EF411 | $10 | D4Water hub | TBD | Spillway inlet `$037` | Dungeons/d4_water_control.asm | 2026-12-09 (doc) | Bit 4 — do not reuse |
| WaterGateStates_Plug36 | $7EF411 | $20 | D4LivingWater | TBD | `$036` drained / `$12B` valve | Dungeons/d4_living_water.asm | 2026-12-09 (doc) | Bit 5 |
| WaterGateStates_Raft36 | $7EF411 | $40 | D4LivingWater | TBD | `$036` raft weighted | Dungeons/d4_living_water.asm | 2026-12-09 (code) | Bit 6 — remapped off `$10` (was colliding with Inlet) |
| WaterGateStates_CurrentCalmed | $7EF411 | $80 | D4LivingWater | TBD | `$038` sluice calm | Dungeons/d4_living_water.asm | 2026-12-09 (doc) | Bit 7 |
| IntroState | $7EF39E | Value | TBD | TBD | Link's House intro sequence | Core/sram.asm | 2026-01-23 (code) | Value semantics TBD |
| JournalState | $7EF39C | Value | TBD | TBD | Journal / story state | Core/sram.asm | 2026-01-23 (code) | Value semantics TBD |
| ElderGuideStage | $7EF304 | Value | TBD | TBD | Village Elder map guidance stage | Core/sram.asm | 2026-01-24 (code) | Bits 0-3 stage; bit 6 pyramid icon |
| ZoraWaterfallHint | $7EF305 | $01 | OcarinaEffect_SummonStorms | TBD | Zora waterfall hint shown | Core/sram.asm; Items/ocarina.asm | 2026-02-06 (code) | 1 = hint shown |
| CastleAmbushFlags | $7EF306 | $03 | Oracle_CaptureAndWarp | TBD | D3 prison capture state | Core/sram.asm; Sprites/Enemies/custom_guard.asm | 2026-02-06 (code) | Bit 0 captured; bit 1 escaped |
| ImpaGuideStage | TBD | Value | TBD | TBD | Impa guidance stage / Hall of Secrets indicator | Design notes | 2026-01-24 (design) | Planned; previously noted at $7EF305 |
| FOUNDRINGS | $7EF3A1 | ..pa hlbs | MagicRing_GrantUnfound (flag 1; legacy random write only when !ENABLE_TRUTHFUL_CONTROLS = 0) | cleared by Vasu after appraisal (flag 1) | Rings found, not yet appraised | Items/magic_rings.asm; Core/sram.asm (RingSaveBlock); Sprites/NPCs/eon_zora.asm; Sprites/NPCs/vasu.asm | 2026-09-25 (Mesen2 watch, ring-sram-overlap) | Only with !ENABLE_RING_SRAM_RELOCATE = 1 (default 1). Flag 0 = legacy $7EF3D7 (aliases SideQuestProgress; Eon Zora overwrites the whole side-quest byte). Bits follow the ring menu: $20 Power, $10 Armor, $08 Heart, $04 Light, $02 Blast, $01 Steadfast (the old magic_rings.asm comment said ..pa slbh) |
| MAGICRINGS | $7EF3A2 | ..pa hlbs | Vasu_AppraiseRing (ORA FOUNDRINGS) | Not cleared | Rings owned; Ring Box unlock (Menu_CheckRingsUnlocked, bits 0-5) | Items/magic_rings.asm; Sprites/NPCs/vasu.asm; Menu/menu.asm; Menu/menu_draw.asm; Menu/menu_text.asm | 2026-09-25 (Mesen2, ring-sram-overlap) | Only with !ENABLE_RING_SRAM_RELOCATE = 1 (default 1). Flag 0 = legacy $7EF3D8 (aliases SideQuestProgress2: side-quest bits read as owned rings) |
| RingSlot1-3 | $7EF3A3-3A5 | Value 0, 2-7 (2 Power, 3 Armor, 4 Heart, 5 Light, 6 Blast, 7 Steadfast) | RingMenu_StoreRingToSlotStack (Menu/menu.asm) | Not cleared (stack shifts) | Equipped rings (ring menu index + 2) | Items/magic_rings.asm; Menu/menu.asm; Menu/menu_draw.asm | 2026-09-25 (Mesen2 watch: writes at $2DB8BE/$2DB8C4) | Only with !ENABLE_RING_SRAM_RELOCATE = 1 (default 1). Flag 0 = legacy $7EF38C/$7EF38D/$7EF38E ($7EF38D = Pineapples). With !ENABLE_ONE_RING = 1 (M2, 2026-09-28) only RingSlot1 is worn and read: Menu_Page3_ToggleRing / RingMenu_StoreRingToSlotStack write slot 1; OneRing_MigrateSlots (file load, SearchForEquippedItem_Override) moves an old slot 2/3 ring into an empty slot 1 and zeroes $7EF3A4-3A5 (Mesen2 2026-09-28: save 00 03 05 -> 03 00 00) |
| PortalRodOwned | $7EF3A6 | Value 0/1 | Menu_PortalRod_SyncOwned (menu open: 1 when CustomRods $7EF351 >= 2) | Not cleared | Portal Rod Items cell owned ($0202 = $19, Menu_AddressLong) | Core/sram.asm; Menu/menu_page3.asm; Menu/menu_select_item.asm; Menu/menu_draw.asm | 2026-09-28 (Mesen2: 00 at load, 01 after menu open) | Only with !ENABLE_PORTAL_ROD_CELL = 1 (default 1). Was RingSlotsNum (relocated ring slot count): never read or written in the repo, its git history or usdasm, retired by the one-ring rule. Zero on console saves checked 2026-09-26. The legacy RingSlotsNum alias (flag 0) stays $7EF38F (= RockMeatCount) |
| EonOwlFlags (EonOwl_SwordTalked) | $7EF3A7 | $02 | EonOwl_IntroDialogue (Sprites/NPCs/eon_owl.asm), map $50 Owl, message $E6 | Not cleared | Second Abyss Owl appearance done: the map $50 Owl does not respawn (Sprite_EonOwl_Prep) | Core/sram.asm; Sprites/NPCs/eon_owl.asm | 2026-09-26 (Mesen2 watch: write $02 at $2CD19B; Roms/TestBuilds/storm-owl-oneshot-2026-09-26/evidence.txt) | Only with !ENABLE_EON_OWL_ONE_SHOT = 1 (default 1; Util/macros.asm:76). Byte allocated from FreeBlock_Large (now $7EF3A8-3C4). Zero on console saves checked 2026-09-26 |
| EonOwlFlags (EonOwl_ArrivalTalked) | $7EF3A7 | $01 | EonOwl_IntroDialogue (Sprites/NPCs/eon_owl.asm), map $40 Owl, message $1FA | Not cleared | First Abyss Owl appearance done (arrival map $40, before the Pearl); Sprite_EonOwl_Prep despawns it when set or when the Pearl is owned | Core/sram.asm; Sprites/NPCs/eon_owl.asm | 2026-09-26 (code, patch storm_owl_round2.diff) | Only with !ENABLE_EON_OWL_ONE_SHOT = 1 (default 1). Needs the base-ROM Owl placement on map $40 |
| EonOwlFlags (EonOwl_KaeporaTalked) | $7EF3A7 | $04 | KaeporaGaebora_Respond (Sprites/NPCs/eon_owl.asm) | Not cleared | Kaepora (church crypt, map $0E) taught the Song of Soaring: Sprite_EonOwl_Long despawns the Kaepora form | Core/sram.asm; Sprites/NPCs/eon_owl.asm | 2026-11-28 (code) | Kaepora shows once Link owns the Ocarina (Flute != 0), no dungeon gate (scawful 2026-11-28). Bits 4-7 free |
| EonOwlFlags (EonOwl_AbyssSoaringTaught) | $7EF3A7 | $08 | EonOwl_IntroDialogue windmill branch (AreaIndex $63, Soaring learned) | Not cleared | Windmill Eon Owl taught flying to Eon Abyss spots; Song of Soaring in $40-$7F fails until set | Core/sram.asm; Sprites/NPCs/eon_owl.asm; Items/ocarina.asm | 2026-11-28 (code) | No song grant (Kaepora gives the song). Message $0146 is a PLACEHOLDER until scawful writes the owl text. Needs an Owl placed on the windmill area |

| WolfDig_RanchCache | $7EF3A0 | $01 | WolfDig_SpawnPrize at Ranch world $00, area $00, dig target ($0130,$0090) | New-file initialization only | One-time 20-rupee Wolf cache collected; bits 1-7 reserved | Core/sram.asm; Masks/wolf_mask.asm | 2026-11-05 (native Ranch pickup, no-repeat, Save/Quit and distinct-process SRAM reload verified on qualified beta source) | Ordinary digs elsewhere retain DigGame_SpawnPrize; existing save block size unchanged |
| WaywardQuest_AnjuDone | $7EF43B | $01 | WaywardSub_Anju_Main (Sprites/NPCs/wayward_villager.asm) | New-file initialization only | Anju's Cucco Roundup (3 Cuccos brought to East Yard) complete (+50r) | Core/sram.asm; Sprites/NPCs/wayward_villager.asm | 2026-11-20 (LakeSnes 65816 compiled) | Allocated from FreeBlock_Dreams ($7EF43B); bits 6-7 reserved for Wave 3 |
| WaywardQuest_PostStart | $7EF43B | $02 | WaywardSub_Postman_Main (Sprites/NPCs/wayward_villager.asm) | New-file initialization only | Postman Ranch<->Village delivery parcel accepted | Core/sram.asm; Sprites/NPCs/wayward_villager.asm | 2026-11-20 (LakeSnes 65816 compiled) | Talk to Malon ($3C or $30 sub $01) to set PostDeliv |
| WaywardQuest_PostDeliv | $7EF43B | $04 | WaywardQuest_OnTalkMalon (wayward_villager.asm; ranch_girl.asm) | New-file initialization only | Parcel delivered to Malon at Loom Ranch or Wayward Market | Core/sram.asm; Sprites/NPCs/wayward_villager.asm; Sprites/NPCs/ranch_girl.asm | 2026-11-20 (LakeSnes 65816 compiled) | Return to Postman to collect +50r reward |
| WaywardQuest_PostDone | $7EF43B | $08 | WaywardSub_Postman_Main (Sprites/NPCs/wayward_villager.asm) | New-file initialization only | Postman Ranch<->Village express delivery reward collected (+50r) | Core/sram.asm; Sprites/NPCs/wayward_villager.asm | 2026-11-20 (LakeSnes 65816 compiled) | One-shot completion flag |
| WaywardQuest_CarpDone | $7EF43B | $10 | WaywardSub_Carpenter_Main (Sprites/NPCs/wayward_villager.asm) | New-file initialization only | Master Carpenter Magic Hammer bridge inspection complete (+50r) | Core/sram.asm; Sprites/NPCs/wayward_villager.asm | 2026-11-20 (LakeSnes 65816 compiled) | Requires Hammer ($7EF34B != 0) |
| WaywardQuest_PeddlerMet | $7EF43B | $20 | WaywardSub_Peddler_Main (Sprites/NPCs/wayward_villager.asm) | New-file initialization only | Pack Peddler first mountain/Shrine of Power hint seen | Core/sram.asm; Sprites/NPCs/wayward_villager.asm | 2026-11-20 (LakeSnes 65816 compiled) | Unlocks repeat 30r Bombs+Arrows trail supply trade |

## D6 room-state composition (2026-11-05 source proposal)

These are existing native room-save words in the unchanged save block. They do not allocate a new SRAM byte.

| State | Native saved word | Mask | Setter / guard | Reset | Evidence boundary |
| --- | --- | --- | --- | --- | --- |
| D7 Chu condition | $7EF1AE | $1000 | D7Chu_Earn in Dungeons/d6_cart_circuit.asm; matching same-room Bombchu receipt and actor conditions | New-file room-state initialization | Released private full-circuit save recorded D7 $900F; physical D7 door 0 uses $8000 independently |
| D8 boss door | $7EF1B0 | $4000 | Native Big Key opening, gated by earned D7 $1000; D6BossDoor_LoadFlag clears an old opening while D7 is unearned | Native room-state initialization / guarded load | Released private save recorded D8 $600F; Big Key alone does not earn the D7 condition |
| D9 Chu nook | $7EF1B2 | $1000 | D9KeyGate_Main in Dungeons/d9_key_gate.asm | New-file room-state initialization | Separate from the native Small Key chest bit $0010; released manual save proof recorded D9 $101F and corrected the old $1100 chest assertion |

The released private manual gameplay, native save and cold-reopen receipts remain qualified as manual closure. The cold-reopen current-dungeon key counter is $FF in the overworld house; the saved dungeon key count was $00. These observations do not claim a new automatic PASS or qualification of a later composed ROM.

## Finale room-state (QUEUE205, 2026-11-18)

Existing native room-save word; no new SRAM byte.

| State | Native saved word | Mask | Setter / guard | Reset | Evidence boundary |
| --- | --- | --- | --- | --- | --- |
| Kydreeok killed (Kydrog freed) | $7EF004 (room $02) | $0800 (live: $0403 bit 7) | Kydreeok_SaveKill from Kydreeok_Gone (Sprites/Bosses/kydreeok.asm); Sprite_Kydreeok_Prep reads $0403 and leaves Kydreeok_Remnant | New-file room-state initialization | Rebased onto post-0bbbb8f9/ab0e6258 master; prior native proof in handoffs/gemini_kydreeok_flag_2026-11-16/REPORT.md (29/29 patched routes) |

## Update Workflow

1) Identify flag usage in disassembly (primary).
2) Verify with runtime watch or save-state evidence.
3) Update this ledger with evidence + date.
4) Link related story events in the story progression notes.

## Special-overworld Soaring learning state (2026-11-11)

Root-selected `SkySoaringLearned = $7EF3B2`, exact `$A5` learned; every other value is locked. The engine reads only. The future approved garrison teaching actor owns the setter; no implicit grant, migration or dialogue is included. Vanilla new-file init `$0CC321` clears it, `$00897B` saves both copies, and `$00899C` checksums it. Six retained private test batteries have `$00`; the current user-earned battery is not qualified here. A pre-existing `$A5` would read learned; all other old data remains locked and unchanged. T3 review and learned/locked Save/Quit/cold-load proof are required before adoption.

## Minish World Content & Interactions flags (2026-12-08)

Allocated from `FreeBlock_Dreams` (`$7EF48F..$7EF490`, 2 bytes) inside the vanilla five-page checksummed save block (`$7EF000..$7EF4FF`), zeroed on new-file init (`$0CC321`). Gated behind `!ENABLE_MINISH_WORLD_CONTENT` (default `0`).

| Symbol | Address | Mask | Setter / guard | Reset | Meaning | Files | Status / Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| MinishWorld_FirstShrinkSeen | $7EF48F | $01 | MinishWorld_Interact (Sprites/NPCs/minish_world_npcs.asm) | New-file init ($0CC321) | First ground Minish NPC greeting seen while Minish or in Tiny Room | Core/sram.asm; Sprites/NPCs/minish_world_npcs.asm | Allocated in FreeBlock_Dreams; gated by !ENABLE_MINISH_WORLD_CONTENT |
| MinishWorld_MetElder | $7EF48F | $02 | MinishWorld_Interact (Sprites/NPCs/minish_world_npcs.asm) | New-file init ($0CC321) | Met ground Minish Elder (Sprite_Loomi subtype $0C) | Core/sram.asm; Sprites/NPCs/minish_world_npcs.asm | Switches Elder from intro ($02B4) to progression guidance ($02B5) |
| MinishWorld_CanopyHouseFound | $7EF48F | $04 | MinishWorld_Interact (Sprites/NPCs/minish_world_npcs.asm) | New-file init ($0CC321) | Visited Forest of Dreams Canopy Minish House ($014D) | Core/sram.asm; Sprites/NPCs/minish_world_npcs.asm | Set on Minish NPC talk inside OOSR v2 room $014D |
| MinishWorld_MillVaultSolved | $7EF48F | $08 | Reserved (Minish World vault handler) | New-file init ($0CC321) | Solved Yesterwind Mill Minish vault ($014B) | Core/sram.asm | Reserved bit for $014B vault completion |
| MinishWorld_KalyxoCraftDone | $7EF48F | $10 | Reserved (Craft Minish quest handler) | New-file init ($0CC321) | Completed Kalyxo Craft Minish request (subtype $0B) | Core/sram.asm; Sprites/NPCs/minish_world_npcs.asm | Read by subtype $0B to select post-craft line ($02B3) |
| MinishWorld_AbyssPicoriHelped | $7EF48F | $20 | MinishWorld_Interact (Sprites/NPCs/minish_world_npcs.asm) | New-file init ($0CC321) | Helped/met Eon Abyss GBC Picori (subtype $0D, WORLDFLAG=$40) | Core/sram.asm; Sprites/NPCs/minish_world_npcs.asm | Set on talk with Abyss GBC Picori ($7EF3CA == $40) |
| MinishWorld_SecretCache1 | $7EF48F | $40 | Reserved | New-file init ($0CC321) | Discovered Minish secret cache 1 | Core/sram.asm | Reserved bit for future Minish cache |
| MinishWorld_SecretCache2 | $7EF48F | $80 | Reserved | New-file init ($0CC321) | Discovered Minish secret cache 2 | Core/sram.asm | Reserved bit for future Minish cache |
| MinishWorldFlags2 | $7EF490 | $FF | Reserved | New-file init ($0CC321) | Reserved second byte for future Minish World quests/caches | Core/sram.asm | Leaves $7EF491..$7EF49E (14 B) free in FreeBlock_Dreams |

## D6 Goron Mines crew flags (2026-12-14)

`D6CrewFlags` (`$7EF448`, `Core/sram.asm`) sits in the checksummed save block (`$7EF000..$7EF4FF`) that new-file init (`$0CC321`) zeroes. Bits 5-7 are free.

| Symbol | Address | Mask | Setter / guard | Cleared by | Meaning | Files | Status / Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D6Crew_CollapseSeen | $7EF448 | $01 | Foreman (Goron crew subtype 0) in $98, after his solicited line | never | Foreman told Link the crew is trapped | Sprites/NPCs/goron_d6_crew.asm | Set every time the line is heard |
| D6Crew_F1Rescued | $7EF448 | $02 | Trapped crewman in $87 (Quarry Brakeman, pit island) on his rescue line; chime once | never | Brakeman freed; returns to $98 on next room load | Sprites/NPCs/goron_d6_crew.asm; Dungeons/d6_crew_systems.asm | Unlocks the $87 express lever (bit4) |
| D6Crew_B1Rescued | $7EF448 | $04 | Trapped crewman in $B8 (Lift Engineer) on his rescue line | never | Lift Engineer freed | Sprites/NPCs/goron_d6_crew.asm | Not placed in any room yet (2026-12-14); payoff undesigned |
| D6Crew_B2Rescued | $7EF448 | $08 | Trapped crewman in $D7/$D9 (Blast Veteran) on his rescue line | never | Veteran freed | Sprites/NPCs/goron_d6_crew.asm | Placed in $D7 (12,17); payoff planned (B2 recall posts) |
| D6Crew_ExpressOn | $7EF448 | $10 | D6CrewSystems_ExpressLeverOn: a sword, hammer or Goron punch on the $87 express lever (Mineswitch $AF subtype $1E), only when bit1 is set; else error buzz and no change | D6CrewSystems_ExpressLeverOff (second hit) | Track 3 cart runs 6 px/frame (2x) in $87/$88 while bits $02 and $10 are both set | Dungeons/d6_crew_systems.asm; Sprites/Objects/mineswitch.asm; Masks/goron_mask.asm; Sprites/Objects/minecart.asm | Compiled CPU test Tests/test_d6_express_payoff.py; a stale bit4 without bit1 does nothing |
