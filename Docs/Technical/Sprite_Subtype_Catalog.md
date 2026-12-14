# Oracle of Secrets — Custom Sprite & Subtype Catalog

> **Auto-generated from `Sprites/registry.csv`. Do not edit by hand.**  
> Regenerate all outputs: `python3 Scripts/Generate/generate_sprite_registry.py --emit-all`  
> Validate strictly: `python3 Scripts/Validate/validate_sprite_registry.py --strict`

## Summary

| Metric | Count |
|---|---:|
| Tracked Custom / Hooked Sprite IDs | 73 |
| Total Tracked Sprite + Subtype / World Entries | 229 |
| Multi-Variant / Multi-World / Parameterized IDs | 47 |
| Parameterized Encounter-Index Sprites (`subtype=*`) | 3 |
| Named ASM Subtype Constants (`!Sub_*`) | 179 |

## Multi-Variant & Subtype Families (Quick Lookup)

Every sprite ID with multiple subtypes, Light World / Eon Abyss splits, room overrides, or parameterized subtype indices:

| ID (Hex / Dec) | Yaze Label | Dispatch Axes | Variants & Subtypes |
|---|---|---|---|
| `$03` (3) | Portal (Auto / Orange / Blue) | `subtype` | `$00` Portal (Auto) (`!Sub_Portal_Auto`)<br>`$01` Portal (Orange) (`!Sub_Portal_Orange`)<br>`$02` Portal (Blue) (`!Sub_Portal_Blue`) |
| `$07` (7) | Bean Vendor & Soil Spot / Village Elder / House Villager (Link's House) | `subtype`, `world`, `room_or_area` | `$00` Bean Vendor & Soil Spot (`!Sub_BeanVendor_Default`)<br>`$01` Village Elder (`!Sub_BeanVendor_VillageElder`)<br>`$02` House Villager (Link's House) [UW / Room $0104] (`!Sub_BeanVendor_HouseVillager`) |
| `$08` (8) | Octorok (Kalyxo Land / Eon 8-bit Land / Kalyxo Water / Eon 8-bit Water) | `subtype`, `world` | `$00` Octorok (Kalyxo Land) [LW] (`!Sub_Octorok_Land`)<br>`$00` Octorok (Eon 8-bit Land) [Eon] (`!Sub_Octorok_Land`)<br>`$01` Octorok (Kalyxo Water) [LW] (`!Sub_Octorok_Water`)<br>`$01` Octorok (Eon 8-bit Water) [Eon] (`!Sub_Octorok_Water`) |
| `$0A` (10) | Eon Owl / Kaepora Gaebora (Hall of Secrets) | `subtype`, `world`, `room_or_area` | `$00` Eon Owl (`!Sub_EonOwl_Default`)<br>`$01` Kaepora Gaebora (Hall of Secrets) [LW / OW $0E] (`!Sub_EonOwl_KaeporaGaebora`) |
| `$11` (17) | Keese (Ice) / Keese (Fire) / Vampire Bat (Miniboss) / D4 Pressure Warden (Room $0046) | `subtype`, `world`, `room_or_area` | `$00` Keese (Ice) (`!Sub_Keese_Ice`)<br>`$01` Keese (Fire) (`!Sub_Keese_Fire`)<br>`$02` Vampire Bat (Miniboss) (`!Sub_Keese_VampireBat`)<br>`$03` D4 Pressure Warden (Room $0046) [UW / Room $0046] (`!Sub_Keese_D4PressureWarden`) |
| `$14` (20) | Business Scrub (Kalyxo) / Eon Scrub (8-bit Abyss) / Business Scrub Pea Shot | `subtype`, `world` | `$00` Business Scrub (Kalyxo) [LW] (`!Sub_BusinessScrub_Default`)<br>`$00` Eon Scrub (8-bit Abyss) [Eon] (`!Sub_BusinessScrub_Default`)<br>`$01` Business Scrub Pea Shot (`!Sub_BusinessScrub_PeaShot`) |
| `$22` (34) | Tingle (Kalyxo Light World / Eon Abyss GBC) | `world` | `$00` Tingle (Kalyxo Light World) [LW]<br>`$00` Tingle (Eon Abyss GBC) [Eon] |
| `$25` (37) | Village Dog (Stray) / Eon Dog (Abyss) / Village Dog (Richard's Dog) | `subtype`, `world` | `$00` Village Dog (Stray) [LW] (`!Sub_VillageDog_Stray`)<br>`$00` Eon Dog (Abyss) [Eon] (`!Sub_VillageDog_Stray`)<br>`$01` Village Dog (Richard's Dog) [LW] (`!Sub_VillageDog_Richard`) |
| `$2C` (44) | Goriya (Auto Palette) / Goriya Boomerang (Projectile) / Goriya (Red) (+4 more) | `subtype` | `$00` Goriya (Auto Palette) (`!Sub_Goriya_Auto`)<br>`$01` Goriya Boomerang (Projectile) (`!Sub_Goriya_Boomerang`)<br>`$02` Goriya (Red) (`!Sub_Goriya_Red`)<br>`$03` Goriya (Blue / Teal) (`!Sub_Goriya_Blue`)<br>`$04` Goriya (Green) (`!Sub_Goriya_Green`)<br>`$05` Goriya (Sand) (`!Sub_Goriya_Sand`)<br>`$06` Goriya (Gold) (`!Sub_Goriya_Gold`) |
| `$2D` (45) | Horse NPC (Epona) / Fishing Rod Floater | `world`, `spr_misc_a`, `room_or_area` | `$00` Horse NPC (Epona) [LW / OW $00 / Parked]<br>`$00` Fishing Rod Floater [Runtime (SprMiscA=$F1)] |
| `$2E` (46) | Glacia Witches (Courtyard / Mountain) | `subtype`, `room_or_area` | `$00` Glacia Witches (Courtyard) [LW / OW $06 (Glacia Courtyard)] (`!Sub_GlaciaWitches_Courtyard`)<br>`$01` Glacia Witches (Mountain) [LW / OW $07 (Snow Mountain)] (`!Sub_GlaciaWitches_Mountain`) |
| `$2F` (47) | Loomi Villager (Sky-Blue) / Loomi Villager (Dawn-Pink) / Loomi Villager (Sun-Gold) (+6 more) | `subtype`, `room_or_area` | `$00` Loomi Villager (Sky-Blue) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Blue`)<br>`$01` Loomi Villager (Dawn-Pink) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Pink`)<br>`$02` Loomi Villager (Sun-Gold) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Gold`)<br>`$03` Loomi Villager (Meadow-Green) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Green`)<br>`$04` Loomi Cloud-Rider (Sky-Blue) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_LakituBlue`)<br>`$05` Loomi Cloud-Rider (Dawn-Pink) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_LakituPink`)<br>`$06` Loomi Cloud-Rider (Sun-Gold) [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_LakituGold`)<br>`$07` Loomi Elder Gentari [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Elder`)<br>`$08` Loomi Feather-Carrier [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_Loomi_Feather`) |
| `$30` (48) | Horse & Lon Lon Milk Cart / Malon (Wayward Milk Stand) / Pack Peddler (Curio Merchant) (+7 more) | `subtype`, `world`, `room_or_area` | `$00` Horse & Lon Lon Milk Cart [LW / OW $00/$11/$23] (`!Sub_Wayward_MilkCart`)<br>`$01` Malon (Wayward Milk Stand) [LW / OW $11/$23] (`!Sub_Wayward_MalonMarket`)<br>`$02` Pack Peddler (Curio Merchant) [LW / OW $0A/$12/$23] (`!Sub_Wayward_PackPeddler`)<br>`$03` Postman (Express Courier) [LW / OW $11/$1A/$23] (`!Sub_Wayward_Postman`)<br>`$04` Master Carpenter (Bridge Builder) [LW / OW $12/$2A/$23] (`!Sub_Wayward_Carpenter`)<br>`$06` Anju (Cucco Keeper) [LW / OW $23] (`!Sub_Wayward_Anju`)<br>`$0B` Sweet Granny (Village Elder) [LW / OW $23] (`!Sub_Wayward_SweetGranny`)<br>`$0F` Wise Staff Elder [Any / Room $119] (`!Sub_Wayward_WiseElder`)<br>`$10` Talon (MC Ranch Owner) [LW / OW $00/$23] (`!Sub_Wayward_Talon`)<br>`$11` MC Elder (Village Elder) [LW / OW $23] (`!Sub_Wayward_McElder`) |
| `$34` (52) | River Zora (6 variants: Coral-Teal Walk / Coral-Teal Swim / Swamp Jade Walk / ...) | `subtype` | `$00` River Zora (Coral-Teal Walk) (`!Sub_RiverZora_Walk`)<br>`$01` River Zora (Coral-Teal Swim) (`!Sub_RiverZora_Swim`)<br>`$02` River Zora (Swamp Jade Walk) (`!Sub_RiverZora_JadeWalk`)<br>`$03` River Zora (Swamp Jade Swim) (`!Sub_RiverZora_JadeSwim`)<br>`$04` River Zora (Cobalt Walk) (`!Sub_RiverZora_CobaltWalk`)<br>`$05` River Zora (Cobalt Swim) (`!Sub_RiverZora_CobaltSwim`) |
| `$3E` (62) | Wind Tribe Elder Gregal / Wind Tribe Maiden Hailey / Wind Tribe Matriarch Siroc / Wind Tribe Sky Scholar | `subtype`, `room_or_area` | `$00` Wind Tribe Elder Gregal [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_WindTribe_Gregal`)<br>`$01` Wind Tribe Maiden Hailey [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_WindTribe_Hailey`)<br>`$02` Wind Tribe Matriarch Siroc [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_WindTribe_Siroc`)<br>`$03` Wind Tribe Sky Scholar [Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D] (`!Sub_WindTribe_Scholar`) |
| `$46` (70) | Ganon Ball (Energy Volley / Fire Bat) | `subtype`, `room_or_area` | `$00` Ganon Ball (Energy Volley) [UW / Room $0000] (`!Sub_GanonBall_Orb`)<br>`$01` Ganon Ball (Fire Bat) [UW / Room $0000] (`!Sub_GanonBall_Bat`) |
| `$47` (71) | Torch Slug (Eon Abyss) / Freeze Slug (Eon Abyss) / Torch Slug Fire Hazard / Freeze Slug Ice Crystal | `subtype` | `$00` Torch Slug (Eon Abyss) [Eon] (`!Sub_TorchFreezeSlug_Torch`)<br>`$01` Freeze Slug (Eon Abyss) [Eon] (`!Sub_TorchFreezeSlug_Freeze`)<br>`$02` Torch Slug Fire Hazard [Eon] (`!Sub_TorchFreezeSlug_FireTrail`)<br>`$03` Freeze Slug Ice Crystal [Eon] (`!Sub_TorchFreezeSlug_IceCrystal`) |
| `$49` (73) | Caromadillo (Red / Orange) | `subtype` | `$00` Caromadillo (Red) [Eon] (`!Sub_Caromadillo_Red`)<br>`$01` Caromadillo (Orange) [Eon] (`!Sub_Caromadillo_Orange`) |
| `$52` (82) | Collectible (Pineapple & Seashell / Meadow Blade / Rock Meat / Early Gust Jar) | `world`, `room_or_area` | `$00` Collectible (Pineapple & Seashell)<br>`$00` Collectible (Meadow Blade) [Eon / OW $58]<br>`$00` Collectible (Rock Meat) [OW $5E]<br>`$00` Collectible (Early Gust Jar) [SW $A4] |
| `$66` (102) | Stretch-Mushroom (10 variants: Red 4-Way / Blue 4-Way / Red Up / ...) | `subtype` | `$00` Stretch-Mushroom (Red 4-Way) (`!Sub_StretchMushroom_Red`)<br>`$01` Stretch-Mushroom (Blue 4-Way) (`!Sub_StretchMushroom_Blue`)<br>`$02` Stretch-Mushroom (Red Up) (`!Sub_StretchMushroom_RedUp`)<br>`$03` Stretch-Mushroom (Blue Up) (`!Sub_StretchMushroom_BlueUp`)<br>`$04` Stretch-Mushroom (Red Left) (`!Sub_StretchMushroom_RedLeft`)<br>`$05` Stretch-Mushroom (Blue Left) (`!Sub_StretchMushroom_BlueLeft`)<br>`$06` Stretch-Mushroom (Red Right) (`!Sub_StretchMushroom_RedRight`)<br>`$08` Stretch-Mushroom (Blue Right) (`!Sub_StretchMushroom_BlueRight`)<br>`$09` Stretch-Mushroom (Red Down) (`!Sub_StretchMushroom_RedDown`)<br>`$0A` Stretch-Mushroom (Blue Down) (`!Sub_StretchMushroom_BlueDown`) |
| `$73` (115) | Farore (Oracle of Secrets) / Hyrule Dream Actors (By Room) / Dream Actor (Wisdom Captain) (+6 more) | `subtype`, `world`, `room_or_area` | `$00` Farore (Oracle of Secrets) [LW / Overworld] (`!Sub_Farore_Default`)<br>`$00` Hyrule Dream Actors (By Room) [Indoors]<br>`$D1` Dream Actor (Wisdom Captain) [UW / Room $0051] (`!Sub_Farore_DreamWisdomCaptain`)<br>`$D2` Dream Actor (Wisdom Farore Director) [UW / Room $0051] (`!Sub_Farore_DreamWisdomFarore`)<br>`$D3` Dream Actor (Power King) [UW / Room $0000] (`!Sub_Farore_DreamPowerKing`)<br>`$D4` Dream Actor (Power Farore Director) [UW / Rooms $0000/$0051] (`!Sub_Farore_DreamPowerFarore`)<br>`$D5` Dream Actor (Wisdom Fall Soldier 0-2) [UW / Room $0051] (`!Sub_Farore_DreamWisdomMan0`)<br>`$D8` Dream Actor (Kydrog Silhouette) [UW / Room $0051] (`!Sub_Farore_DreamWisdomSilhouette`)<br>`$D8` Farore (D8 Companion) [UW / D8 Rooms $0090-$00A6] (`!Sub_Farore_D8Companion`) |
| `$77` (119) | Deku Flower / Beach Whirlpool (OW $3D) | `world`, `room_or_area` | `$00` Deku Flower<br>`$00` Beach Whirlpool (OW $3D) [LW / OW $3D] |
| `$7B` (123) | Kydrog (Cutscene NPC) / Kydrog Glade Ambush Stalfos / Kydrog Glade Patrol Stalfos | `subtype`, `world`, `room_or_area` | `$00` Kydrog (Cutscene NPC) (`!Sub_KydrogNPC_Default`)<br>`$01` Kydrog Glade Ambush Stalfos [SpecialOW / OW $80] (`!Sub_KydrogNPC_GladeStalfos`)<br>`$02` Kydrog Glade Patrol Stalfos [SpecialOW / OW $80] (`!Sub_KydrogNPC_GladePatrol`) |
| `$86` (134) | Deku Baba (Kalyxo Bush) / Deku Stick Drop | `subtype` | `$00` Deku Baba (Kalyxo Bush) (`!Sub_DekuBaba_Enemy`)<br>`$01` Deku Stick Drop (`!Sub_DekuBaba_StickDrop`) |
| `$87` (135) | Swiftblade / Waveblade | `subtype`, `world`, `room_or_area` | `$00` Swiftblade [LW / OW $23] (`!Sub_Blade_Swift`)<br>`$01` Waveblade [SpecialOW / OW $A0] (`!Sub_Blade_Wave`) |
| `$9C` (156) | Pig Moblin (Green Fortress Guard / Blue Elite Captain) | `subtype` | `$00` Pig Moblin (Green Fortress Guard) (`!Sub_PigMoblin_Green`)<br>`$01` Pig Moblin (Blue Elite Captain) (`!Sub_PigMoblin_Blue`) |
| `$A0` (160) | Deku Scrub (Withering) / Deku Butler / Deku Princess (+6 more) | `subtype` | `$00` Deku Scrub (Withering) (`!Sub_DekuScrub_Withering`)<br>`$01` Deku Butler (`!Sub_DekuScrub_Butler`)<br>`$02` Deku Princess (`!Sub_DekuScrub_Princess`)<br>`$03` Deku King (MM Royal) (`!Sub_DekuScrub_King`)<br>`$04` Deku Butler (Village) (`!Sub_DekuScrub_VillageButler`)<br>`$05` Deku Princess (Village) (`!Sub_DekuScrub_VillagePrincess`)<br>`$06` Deku Citizen (Village) (`!Sub_DekuScrub_Citizen`)<br>`$07` Deku Merchant (Village) (`!Sub_DekuScrub_Merchant`)<br>`$08` Deku Scout (Village) (`!Sub_DekuScrub_Scout`) |
| `$A3` (163) | Minecart / Ore Wagon (Track 19) | `subtype_parameter` | `*` Minecart / Ore Wagon (Track 19) [UW] |
| `$A9` (169) | Wolfos (Auto-Detect) / Wolfos (Ice Roving) / Wolfos (Alpha Ice Mini-Boss) (+3 more) | `subtype` | `$00` Wolfos (Auto-Detect) (`!Sub_Wolfos_Auto`)<br>`$01` Wolfos (Ice Roving) (`!Sub_Wolfos_IceRoving`)<br>`$02` Wolfos (Alpha Ice Mini-Boss) (`!Sub_Wolfos_IceAlpha`)<br>`$03` Wolfos (Standard Blue) (`!Sub_Wolfos_StdBlue`)<br>`$04` Wolfos (Quest Grey) (`!Sub_Wolfos_QuestGrey`)<br>`$80` Wolfos Frost Shard (Projectile) (`!Sub_Wolfos_IceShard`) |
| `$AB` (171) | Cheep-Cheep (Lyra Sea) / Blooper (Lyra Sea) | `subtype`, `room_or_area` | `$00` Cheep-Cheep (Lyra Sea) [Lyra Sea / D4 Water] (`!Sub_LyraSea_CheepCheep`)<br>`$01` Blooper (Lyra Sea) [Lyra Sea / D4 Water] (`!Sub_LyraSea_Blooper`) |
| `$AE` (174) | Sea Urchin (Kalyxo / Eon Abyss) | `world` | `$00` Sea Urchin (Kalyxo) [LW]<br>`$00` Sea Urchin (Eon Abyss) [Eon] |
| `$AF` (175) | Mineswitch (Channel Index) | `subtype_parameter` | `*` Mineswitch (Channel Index) [UW] |
| `$B0` (176) | Switch Track (Channel Index) | `subtype_parameter` | `*` Switch Track (Channel Index) [UW] |
| `$B1` (177) | Puffstool / Puffstool Spore (Projectile) | `subtype` | `$00` Puffstool (`!Sub_Puffstool_Default`)<br>`$01` Puffstool Spore (Projectile) (`!Sub_Puffstool_Spore`) |
| `$B4` (180) | Night Poe (Nighttime OW) / Night Poe (Always Active) / Sharp (Abyss Poe Composer) (+4 more) | `subtype`, `world` | `$00` Night Poe (Nighttime OW) (`!Sub_NightPoe_NightOW`)<br>`$01` Night Poe (Always Active) (`!Sub_NightPoe_Always`)<br>`$02` Sharp (Abyss Poe Composer) [Eon] (`!Sub_NightPoe_Sharp`)<br>`$03` Flat (Abyss Poe Composer) [Eon] (`!Sub_NightPoe_Flat`)<br>`$04` Poe Blue Flame Orb [Eon] (`!Sub_NightPoe_BlueOrb`)<br>`$05` Poe Crimson Flame Orb [Eon] (`!Sub_NightPoe_CrimsonOrb`)<br>`$06` Poe Emerald Flame Orb [Eon] (`!Sub_NightPoe_EmeraldOrb`) |
| `$B7` (183) | Dungeon Web (Horizontal 32x16) / Dungeon Web (Vertical 16x32) / Dungeon Web (Sky 32x16) (+4 more) | `subtype`, `world`, `room_or_area` | `$00` Dungeon Web (Horizontal 32x16) [UW] (`!Sub_DungeonWeb_Horiz`)<br>`$01` Dungeon Web (Vertical 16x32) [UW] (`!Sub_DungeonWeb_Vert`)<br>`$02` Dungeon Web (Sky 32x16) (`!Sub_DungeonWeb_Sky`)<br>`$03` Loose Rubble (Legacy Sprite) [UW] (`!Sub_GoronRubble`)<br>`$04` Ore Wagon Wedge [UW / Room $099] (`!Sub_OreWagonRubble`)<br>`$05` Minecart Gate (East-West Rail) [UW] (`!Sub_MinecartGateEW`)<br>`$06` Minecart Gate (North-South Rail) [UW] (`!Sub_MinecartGateNS`) |
| `$B8` (184) | Zora Princess (Legacy Room $0105) / Sea Zora (Kalyxo / Lyra) / Eon Zora (Abyss) (+6 more) | `subtype`, `world`, `room_or_area` | `$00` Zora Princess (Legacy Room $0105) [LW / Room $0105]<br>`$00` Sea Zora (Kalyxo / Lyra) [LW] (`!Sub_Zora_Sea`)<br>`$00` Eon Zora (Abyss) [Eon] (`!Sub_Zora_Sea`)<br>`$01` Eon Zora Elder [LW] (`!Sub_Zora_EonElder`)<br>`$02` D4 Zora Protector (Room $0046) [UW / Room $0046] (`!Sub_Zora_D4Protector`)<br>`$03` D4 Living Zora Princess (Room $0046) [UW / Room $0046] (`!Sub_Zora_D4LivingPrincess`)<br>`$04` D4 Refuge River Witness [UW / Room $0105] (`!Sub_Zora_RefugeRiverWitness`)<br>`$05` D4 Refuge Sea Caretaker [UW / Room $0105] (`!Sub_Zora_RefugeCaretaker`)<br>`$06` D4 Refuge Sea Water Keeper [UW / Room $0105] (`!Sub_Zora_RefugeWaterKeeper`) |
| `$BE` (190) | Big Tektite (Abyss Mini-Boss) / GBC Dodongo (Abyss Mini-Boss) / GBC Kholdstare (Abyss Mini-Boss) / GBC Gleeok (Abyss Mini-Boss) | `subtype`, `room_or_area` | `$00` Big Tektite (Abyss Mini-Boss) [Eon / Abyss rooms ($7EF3CA == #$40)] (`!Sub_AbyssBoss_BigTektite`)<br>`$01` GBC Dodongo (Abyss Mini-Boss) [Eon / Abyss rooms ($7EF3CA == #$40)] (`!Sub_AbyssBoss_GbcDodongo`)<br>`$02` GBC Kholdstare (Abyss Mini-Boss) [Eon / Abyss rooms ($7EF3CA == #$40)] (`!Sub_AbyssBoss_GbcKholdstare`)<br>`$03` GBC Gleeok (Abyss Mini-Boss) [Eon / Abyss rooms ($7EF3CA == #$40)] (`!Sub_AbyssBoss_Gleeok`) |
| `$C1` (193) | Dark Link (Boss / Sword Hitbox Child / Ganon Shadow Phase) | `subtype` | `$00` Dark Link (Boss) [UW] (`!Sub_DarkLink_Boss`)<br>`$01` Dark Link (Sword Hitbox Child) [UW] (`!Sub_DarkLink_SwordChild`)<br>`$05` Dark Link (Ganon Shadow Phase) [UW] (`!Sub_DarkLink_GanonShadow`) |
| `$C8` (200) | Green Great Fairy (Vanilla Fountain / Blessing / Custom Event) | `subtype`, `room_or_area` | `$00` Green Great Fairy (Vanilla Fountain) [Rooms $008/$02C/$114-$116/$72] (`!Sub_GreatFairy_VanillaFountain`)<br>`$01` Green Great Fairy (Blessing) (`!Sub_GreatFairy_Blessing`)<br>`$02` Green Great Fairy (Custom Event) (`!Sub_GreatFairy_CustomEvent`) |
| `$CD` (205) | Thunder Ghost / Thunder Ghost Bolt (Left) / Thunder Ghost Bolt (Right) | `subtype` | `$00` Thunder Ghost (`!Sub_ThunderGhost_Default`)<br>`$03` Thunder Ghost Bolt (Left) (`!Sub_ThunderGhost_BoltLeft`)<br>`$04` Thunder Ghost Bolt (Right) (`!Sub_ThunderGhost_BoltRight`) |
| `$CF` (207) | Kydreeok Head (Left / Right) | `subtype`, `room_or_area` | `$00` Kydreeok Head (Left) [UW / Room $00A4] (`!Sub_KydreeokHead_Left`)<br>`$01` Kydreeok Head (Right) [UW / Room $00A4] (`!Sub_KydreeokHead_Right`) |
| `$D7` (215) | Vasu (Ring Appraiser) / Error (Easter Egg NPC) | `subtype` | `$00` Vasu (Ring Appraiser) (`!Sub_Vasu_Appraiser`)<br>`$01` Error (Easter Egg NPC) (`!Sub_Vasu_Error`) |
| `$EF` (239) | Poltergeist (18 variants: Chair / Lantern / Pot / ...) | `subtype` | `$00` Poltergeist (Chair) [UW] (`!Sub_Poltergeist_Chair`)<br>`$01` Poltergeist (Lantern) [UW] (`!Sub_Poltergeist_Lantern`)<br>`$03` Poltergeist (Pot) [UW] (`!Sub_Poltergeist_Pot`)<br>`$04` Poltergeist (Alt Chair 1) [UW] (`!Sub_Poltergeist_AltChair1`)<br>`$05` Poltergeist (Alt Chair 2) [UW] (`!Sub_Poltergeist_AltChair2`)<br>`$06` Poltergeist (Plate) [UW] (`!Sub_Poltergeist_Plate`)<br>`$08` Poltergeist (Block) [UW] (`!Sub_Poltergeist_Block`)<br>`$09` Poltergeist (Pillar) [UW] (`!Sub_Poltergeist_Pillar`)<br>`$0A` Poltergeist (Barrel) [UW] (`!Sub_Poltergeist_Barrel`)<br>`$0B` Poltergeist (Small Vase) [UW] (`!Sub_Poltergeist_Vase`)<br>`$0C` Poltergeist (Right Wall Window) [UW] (`!Sub_Poltergeist_WindowRight`)<br>`$0D` Poltergeist (Left Wall Window) [UW] (`!Sub_Poltergeist_WindowLeft`)<br>`$10` Poltergeist (Picture Frame) [UW] (`!Sub_Poltergeist_PictureFrame`)<br>`$11` Poltergeist (Axe) [UW] (`!Sub_Poltergeist_Axe`)<br>`$12` Poltergeist (Knife) [UW] (`!Sub_Poltergeist_Knife`)<br>`$13` Poltergeist (Fork) [UW] (`!Sub_Poltergeist_Fork`)<br>`$14` Poltergeist (Bed) [UW] (`!Sub_Poltergeist_Bed`)<br>`$15` Poltergeist (Shutter Door) [UW] (`!Sub_Poltergeist_ShutterDoor`) |
| `$F0` (240) | Mermaid / Maple / Librarian | `subtype` | `$00` Mermaid (`!Sub_Mermaid_Default`)<br>`$01` Maple (`!Sub_Mermaid_Maple`)<br>`$02` Librarian (`!Sub_Mermaid_Librarian`) |
| `$F1` (241) | Korok (Makar / Hollo / Rown) | `subtype` | `$00` Korok (Makar) (`!Sub_Korok_Makar`)<br>`$01` Korok (Hollo) (`!Sub_Korok_Hollo`)<br>`$02` Korok (Rown) (`!Sub_Korok_Rown`) |
| `$F2` (242) | Goron (9 variants: Kalyxo Foreman / Eon Abyss / D6/D7 Stationary / ...) | `subtype`, `world`, `room_or_area` | `$00` Goron (Kalyxo Foreman) [LW] (`!Sub_Goron_Guard`)<br>`$00` Goron (Eon Abyss) [Eon] (`!Sub_Goron_Guard`)<br>`$00` Goron (D6/D7 Stationary) [UW / Rooms $0D7/$0D9] (`!Sub_Goron_Guard`)<br>`$02` Goron (MC Punching) (`!Sub_Goron_Punching`)<br>`$03` Goron (Village Elder) (`!Sub_Goron_Elder`)<br>`$04` Goron (MM Kalyxo Villager) (`!Sub_Goron_MmKalyxo`)<br>`$05` Goron (Weathered Veteran) (`!Sub_Goron_Darmani`)<br>`$06` Goron (Young Goron) (`!Sub_Goron_Son`)<br>`$07` Goron (Curled Boulder) (`!Sub_Goron_Boulder`) |

## Complete Custom Sprite & Subtype Registry (`$03`–`$F2`)

| ID | Dec | ASM Symbol | Subtype | Subtype Constant | World | Room / Area Scope | Display Label | Placement & Graphics Notes |
|---|---:|---|---|---|---|---|---|---|
| `$03` | 3 | `Sprite_Portal` | `$00` | `!Sub_Portal_Auto` | `Any` | Any | Portal (Auto) | Spawned by Items/portal_rod.asm; assigns Orange ($01) or Blue ($02) on land |
| `$03` | 3 | `Sprite_Portal` | `$01` | `!Sub_Portal_Orange` | `Any` | Any | Portal (Orange) | Runtime subtype assigned by StateHandler; pairs with Blue ($02) |
| `$03` | 3 | `Sprite_Portal` | `$02` | `!Sub_Portal_Blue` | `Any` | Any | Portal (Blue) | Runtime subtype assigned by StateHandler; pairs with Orange ($01) |
| `$05` | 5 | `Sprite_HelmetChuchu` | `$00` | — | `UW` | Any | Helmet Chuchu | Hookshot removes protective helmet |
| `$07` | 7 | `Sprite_BeanVendor` | `$00` | `!Sub_BeanVendor_Default` | `Any` | Any | Bean Vendor & Soil Spot | Sells Magic Beans (10r); on bean-spot coords turns into Magic Bean sprout/flower |
| `$07` | 7 | `Sprite_VillageElder` | `$01` | `!Sub_BeanVendor_VillageElder` | `Any` | Default | Village Elder | Tutorial NPC; sets OOSPROG bit 4; Note: Room $0119 Mayor Ruul uses sub 2 and falls through here |
| `$07` | 7 | `Sprite_BeanVendor` | `$02` | `!Sub_BeanVendor_HouseVillager` | `UW` | Room $0104 | House Villager (Link's House) | Strictly gated to Room $0104 so Mayor Ruul in Room $0119 (sub 2) is unaffected |
| `$08` | 8 | `Sprite_Octorok` | `$00` | `!Sub_Octorok_Land` | `LW` | Any | Octorok (Kalyxo Land) | 2 HP; auto-converts to Water Octorok on water tiletypes $08/$09 |
| `$08` | 8 | `Sprite_Octorok` | `$00` | `!Sub_Octorok_Land` | `Eon` | Any | Octorok (Eon 8-bit Land) | Auto-selected when WORLDFLAG != 0; 8-bit Abyss draw & palette |
| `$08` | 8 | `Sprite_Octorok` | `$01` | `!Sub_Octorok_Water` | `LW` | Any | Octorok (Kalyxo Water) | 2 HP; draws Sprite_DrawWaterRipple; place in water |
| `$08` | 8 | `Sprite_Octorok` | `$01` | `!Sub_Octorok_Water` | `Eon` | Any | Octorok (Eon 8-bit Water) | Auto-selected when WORLDFLAG != 0; place in water |
| `$0A` | 10 | `Sprite_EonOwl` | `$00` | `!Sub_EonOwl_Default` | `Any` | Default | Eon Owl | OW $40 arrival swaps Slot 0 sheet $16 -> $42 via EonOwl_ArrivalSheet |
| `$0A` | 10 | `Sprite_KaeporaGaebora` | `$01` | `!Sub_EonOwl_KaeporaGaebora` | `LW` | OW $0E | Kaepora Gaebora (Hall of Secrets) | OW $0E (church crypt) once Ocarina owned (Flute $7EF34C != 0) and before Song of Soaring (no essence gate) |
| `$0E` | 14 | `Sprite_Piratian` | `$00` | — | `Any` | Any | Piratian | Bank $32; scales HP with Sword tier ($08/$0A/$0C/$0F) |
| `$11` | 17 | `Sprite_Keese` | `$00` | `!Sub_Keese_Ice` | `Any` | Any | Keese (Ice) | 1 HP flying bat enemy; Prize pack $03 |
| `$11` | 17 | `Sprite_Keese` | `$01` | `!Sub_Keese_Fire` | `Any` | Any | Keese (Fire) | 1 HP flame bat enemy; Prize pack $03 |
| `$11` | 17 | `Sprite_VampireBat` | `$02` | `!Sub_Keese_VampireBat` | `Any` | Any | Vampire Bat (Miniboss) | 32 HP miniboss; spawns Fire Keese ($01) helpers |
| `$11` | 17 | `Sprite_Keese` | `$03` | `!Sub_Keese_D4PressureWarden` | `UW` | Room $0046 | D4 Pressure Warden (Room $0046) | Room $0046 only; uses custom D4 sheets $DF-$E2; opens Room $46 shutter on death |
| `$14` | 20 | `Sprite_BusinessScrub` | `$00` | `!Sub_BusinessScrub_Default` | `LW` | Any | Business Scrub (Kalyxo) | Kalyxo OW Slot 2 sheet $B8; deflect/barrier mechanic; liftable when subdued |
| `$14` | 20 | `Sprite_BusinessScrub` | `$00` | `!Sub_BusinessScrub_Default` | `Eon` | Any | Eon Scrub (8-bit Abyss) | Auto-selected when WORLDFLAG != 0; requires Slot 0 sheet $89 |
| `$14` | 20 | `Sprite_BusinessScrub` | `$01` | `!Sub_BusinessScrub_PeaShot` | `Any` | Any | Business Scrub Pea Shot | Dynamically spawned projectile child; do not hand-place |
| `$1D` | 29 | `Sprite_Darknut` | `$00` | — | `UW` | Any | Darknut | Uses darknut_weapon_hitbox.asm; alerted on damage |
| `$22` | 34 | `Sprite_Tingle` | `$00` | — | `LW` | Any | Tingle (Kalyxo Light World) | Sells 7 dungeon maps (TingleId/TingleMaps); LW sheet $C9 |
| `$22` | 34 | `Sprite_Tingle` | `$00` | — | `Eon` | Any | Tingle (Eon Abyss GBC) | Auto-selected when WORLDFLAG != 0; native 3BPP gFB ($88) via vanilla $00E772/$00DFB8/$00DEFF (0 custom NMI DMA); OBJ5 aux3[$03] ($2B/$6B) + SP1 heart balloon ($23) |
| `$25` | 37 | `Sprite_VillageDog` | `$00` | `!Sub_VillageDog_Stray` | `LW` | Any | Village Dog (Stray) | Slot 0 sheet $9E; Minish/Wolf interactions; curls up at night outdoors |
| `$25` | 37 | `Sprite_VillageDog` | `$00` | `!Sub_VillageDog_Stray` | `Eon` | Any | Eon Dog (Abyss) | Auto-selected when WORLDFLAG != 0; requires Slot 3 sheet $8C |
| `$25` | 37 | `Sprite_VillageDog` | `$01` | `!Sub_VillageDog_Richard` | `LW` | Any | Village Dog (Richard's Dog) | Nonzero subtype stays awake at night and delivers Richard Wolf-form hint |
| `$2C` | 44 | `Sprite_Goriya` | `$00` | `!Sub_Goriya_Auto` | `Any` | Any | Goriya (Auto Palette) | Alternates Red (Pal 3)/Blue (Pal 4) by slot parity; Sand (Pal 6)/Red on OW $36 |
| `$2C` | 44 | `Sprite_Goriya` | `$01` | `!Sub_Goriya_Boomerang` | `Any` | Any | Goriya Boomerang (Projectile) | Dynamically spawned boomerang child; parent slot in SprMiscA; do not hand-place |
| `$2C` | 44 | `Sprite_Goriya` | `$02` | `!Sub_Goriya_Red` | `Any` | Any | Goriya (Red) | Explicit OAM Pal 3 ($06) |
| `$2C` | 44 | `Sprite_Goriya` | `$03` | `!Sub_Goriya_Blue` | `Any` | Any | Goriya (Blue / Teal) | Explicit OAM Pal 4 ($08; Teal in Eon Abyss) |
| `$2C` | 44 | `Sprite_Goriya` | `$04` | `!Sub_Goriya_Green` | `Any` | Any | Goriya (Green) | Explicit OAM Pal 5 ($0A) |
| `$2C` | 44 | `Sprite_Goriya` | `$05` | `!Sub_Goriya_Sand` | `Any` | Any | Goriya (Sand) | Explicit OAM Pal 6 ($0C) |
| `$2C` | 44 | `Sprite_Goriya` | `$06` | `!Sub_Goriya_Gold` | `Any` | Any | Goriya (Gold) | Explicit OAM Pal 1 ($02) |
| `$2D` | 45 | `Sprite_HorseNPC` | `$00` | — | `LW` | OW $00 / Parked | Horse NPC (Epona) | Bank $53; SP-3; mounts Horse Form (#$09) after curing Ranch Girl; SprMiscA != $F1 |
| `$2D` | 45 | `Sprite_FishingFloater` | `$00` | — | `Any` | Runtime (SprMiscA=$F1) | Fishing Rod Floater | Dynamically spawned by Items/fishing_rod.asm with SprMiscA=$F1; do not hand-place |
| `$2E` | 46 | `Sprite_GlaciaWitches` | `$00` | `!Sub_GlaciaWitches_Courtyard` | `LW` | OW $06 (Glacia Courtyard) | Glacia Witches (Courtyard) | Replaces vanilla FluteKid ($2E; 0 OW/0 UW); spawns Koume (SP3) + Kotake (SP4) on approach until D5 Crystal $04 cleared or GlaciaWitchesFlags bit 0 set |
| `$2E` | 46 | `Sprite_GlaciaWitches` | `$01` | `!Sub_GlaciaWitches_Mountain` | `LW` | OW $07 (Snow Mountain) | Glacia Witches (Mountain) | Selected automatically on OW $07 when Old Man/Goldstar/Courtyard flag active until D5 Crystal $04 cleared or GlaciaWitchesFlags bit 1 set |
| `$2F` | 47 | `Sprite_Loomi` | `$00` | `!Sub_Loomi_Blue` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Villager (Sky-Blue) | Slot 1 sheet $F7 (spr $84); OW SS $3E/$3F & UW SS $7B/$7C; OW SprPal $01; Prep resolves subtype by area/coords when 0 |
| `$2F` | 47 | `Sprite_Loomi` | `$01` | `!Sub_Loomi_Pink` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Villager (Dawn-Pink) | Slot 1 sheet $F7 (spr $84); universal LW SP3 ($06); Prep assigns on OW $86 (19/20) |
| `$2F` | 47 | `Sprite_Loomi` | `$02` | `!Sub_Loomi_Gold` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Villager (Sun-Gold) | Slot 1 sheet $F7 (spr $84); SprPal $01 SP6 ($0C); Prep assigns on OW $86 (11/19) |
| `$2F` | 47 | `Sprite_Loomi` | `$03` | `!Sub_Loomi_Green` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Villager (Meadow-Green) | Slot 1 sheet $F7 (spr $84); SprPal $01 SP5 ($0A; shares Farore palette); Prep assigns on OW $86 (15/18) |
| `$2F` | 47 | `Sprite_Loomi` | `$04` | `!Sub_Loomi_LakituBlue` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Cloud-Rider (Sky-Blue) | Slot 1 sheet $F7 (spr $84); bobbing +/-3px cumulus cloud (SP2 $04); no ground shadow/collision; OW $86 (29/15) & $8D (10/8) |
| `$2F` | 47 | `Sprite_Loomi` | `$05` | `!Sub_Loomi_LakituPink` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Cloud-Rider (Dawn-Pink) | Slot 1 sheet $F7 (spr $84); bobbing +/-3px cumulus cloud (SP2 $04); no ground shadow/collision; OW $86 (3/21) |
| `$2F` | 47 | `Sprite_Loomi` | `$06` | `!Sub_Loomi_LakituGold` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Cloud-Rider (Sun-Gold) | Slot 1 sheet $F7 (spr $84); bobbing +/-3px cumulus cloud (SP2 $04); no ground shadow/collision; OW $8E (23/5) |
| `$2F` | 47 | `Sprite_Loomi` | `$07` | `!Sub_Loomi_Elder` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Elder Gentari | Slot 1 sheet $F7 (spr $84); universal LW SP4 ($08); 2-frame wave cadence; OW $86 (9/11) |
| `$2F` | 47 | `Sprite_Loomi` | `$08` | `!Sub_Loomi_Feather` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Loomi Feather-Carrier | Slot 1 sheet $F7 (spr $84); SP4 body + SP2 giant feather (4 OAM tiles + shadow); OW $86 (20/11) |
| `$30` | 48 | `Sprite_WaywardVillager` | `$00` | `!Sub_Wayward_MilkCart` | `LW` | OW $00/$11/$23 | Horse & Lon Lon Milk Cart | Spawned by WaywardTravel_Tick on $00 (AM/Night/pre-cure) / $23 (Midday) / $11 (Dusk); LW SP4 ($29/$69); 0 CGRAM writes; NMI Slot 1 $40-$6A |
| `$30` | 48 | `Sprite_WaywardVillager` | `$01` | `!Sub_Wayward_MalonMarket` | `LW` | OW $11/$23 | Malon (Wayward Milk Stand) | Spawned beside Milk Cart once Ranch Girl is cured; reuses RanchGirl_SellMilk_Long (30r milk); LW SP4 ($29/$69); NMI Slot 1 Pack 0 $48-$4E/$6C-$7F |
| `$30` | 48 | `Sprite_WaywardVillager` | `$02` | `!Sub_Wayward_PackPeddler` | `LW` | OW $0A/$12/$23 | Pack Peddler (Curio Merchant) | Travels $23 (AM) -> $12 (Midday) -> $0A (Dusk/Night); Goron/Shrine progress hint + 30r Bombs/Arrows trail refill; LW SP4 ($29/$69); Pack 1 $40/$42/$60/$62 |
| `$30` | 48 | `Sprite_WaywardVillager` | `$03` | `!Sub_Wayward_Postman` | `LW` | OW $11/$1A/$23 | Postman (Express Courier) | Travels $23 (AM/Night) -> $11 (10-14) -> $1A (15-19); delivers parcel to Malon ($3C/$30 sub $01) for +50r; LW SP4 ($29/$69); Pack 1 $44/$46/$64/$74 |
| `$30` | 48 | `Sprite_WaywardVillager` | `$04` | `!Sub_Wayward_Carpenter` | `LW` | OW $12/$2A/$23 | Master Carpenter (Bridge Builder) | Travels $12 (AM) -> $2A (Midday) -> $23 SE (Dusk/Night); Hammer ($7EF34B) inspection pays +50r; LW SP4 ($29/$69); Pack 1 $48/$4A/$66/$76 |
| `$30` | 48 | `Sprite_WaywardVillager` | `$06` | `!Sub_Wayward_Anju` | `LW` | OW $23 | Anju (Cucco Keeper) | Wayward East Cucco Yard (AM/Dusk/Night); counts 3 unique $0B Cuccos brought within 48px for +50r; LW SP4 ($29/$69); Pack 2 $4C/$4E/$68/$69 |
| `$30` | 48 | `Sprite_WaywardVillager` | `$0B` | `!Sub_Wayward_SweetGranny` | `LW` | OW $23 | Sweet Granny (Village Elder) | Wayward SE (AM) & SW Plaza (Dusk/Night); restores +2 hearts once per area visit if damaged; LW SP4 ($29/$69); Pack 2 $6A/$78/$79 |
| `$30` | 48 | `Sprite_WaywardVillager` | `$0F` | `!Sub_Wayward_WiseElder` | `Any` | Any / Room $119 | Wise Staff Elder | Placeable anywhere as $30 sub $0F and direct visual upgrade for $07 sub $01 Village Elder in Room $119; LW SP4 ($29/$69); Pack 1 $6C/$6E/$7E |
| `$30` | 48 | `Sprite_WaywardVillager` | `$10` | `!Sub_Wayward_Talon` | `LW` | OW $00/$23 | Talon (MC Ranch Owner) | Spawned by WaywardTravel_Tick on $23 (17..9) & $00 (10..19 cured); 24x32 literal MC crop in Pack 2 ($6BC000); TradingQuest step 1; LW SP4 ($29/$69) |
| `$30` | 48 | `Sprite_WaywardVillager` | `$11` | `!Sub_Wayward_McElder` | `LW` | OW $23 | MC Elder (Village Elder) | Spawned by WaywardTravel_Tick on $23 (17..9); 16x24 literal MC crop in Pack 2 ($6BC000); TradingQuest step 2; LW SP4 ($29/$69) |
| `$34` | 52 | `Sprite_RiverZora` | `$00` | `!Sub_RiverZora_Walk` | `Any` | Any | River Zora (Coral-Teal Walk) | Standalone ID $34 (0 OW/0 UW vanilla); Bank $65; Slot 1 $5400-$57FF; Coral-Teal unified SP-6 (Deku King compatible); Special OW SW $A8/$A9 village scope (OW $2E/$2F untouched) |
| `$34` | 52 | `Sprite_RiverZora` | `$01` | `!Sub_RiverZora_Swim` | `Any` | Any | River Zora (Coral-Teal Swim) | Standalone ID $34; Bank $65; Slot 1 $5400-$57FF; emerging water bob + ripple ($6A/$7A) + mouth-open talk ($4E) |
| `$34` | 52 | `Sprite_RiverZora` | `$02` | `!Sub_RiverZora_JadeWalk` | `Any` | Any | River Zora (Swamp Jade Walk) | Standalone ID $34; Bank $65; Slot 1 $5400-$57FF; Swamp Jade & Ruby SP-6 Preset 1 |
| `$34` | 52 | `Sprite_RiverZora` | `$03` | `!Sub_RiverZora_JadeSwim` | `Any` | Any | River Zora (Swamp Jade Swim) | Standalone ID $34; Bank $65; Slot 1 $5400-$57FF; Swamp Jade & Ruby SP-6 Preset 1 |
| `$34` | 52 | `Sprite_RiverZora` | `$04` | `!Sub_RiverZora_CobaltWalk` | `Any` | Any | River Zora (Cobalt Walk) | Standalone ID $34; Bank $65; Slot 1 $5400-$57FF; Deep Cobalt & Copper-Amber SP-6 Preset 2 |
| `$34` | 52 | `Sprite_RiverZora` | `$05` | `!Sub_RiverZora_CobaltSwim` | `Any` | Any | River Zora (Cobalt Swim) | Standalone ID $34; Bank $65; Slot 1 $5400-$57FF; Deep Cobalt & Copper-Amber SP-6 Preset 2 |
| `$39` | 57 | `Sprite_ZoraBaby` | `$00` | — | `Any` | Any | Zora Baby | Vanilla $39 hook; pulls D4 switches and becomes follower $09 |
| `$3E` | 62 | `Sprite_WindTribe` | `$00` | `!Sub_WindTribe_Gregal` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Wind Tribe Elder Gregal | Slot 2 sheet $F8 (spr $85); OW SS $3F/$3E & UW SS $7B (Room $00F7); 4-dir face Link; OW $84 (15/10) & $85 (22/13) & Room $00F7 (7/6) |
| `$3E` | 62 | `Sprite_WindTribe` | `$01` | `!Sub_WindTribe_Hailey` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Wind Tribe Maiden Hailey | Slot 2 sheet $F8 (spr $85); 4-dir face Link; OW $84 (19/16) & $85 (15/13) & Room $00F7 (5/18) |
| `$3E` | 62 | `Sprite_WindTribe` | `$02` | `!Sub_WindTribe_Siroc` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Wind Tribe Matriarch Siroc | Slot 2 sheet $F8 (spr $85); 5 OAM tiles (robe/head/bun/staff) + shadow; OW $85 (16/20) & Room $00F7 (9/7) |
| `$3E` | 62 | `Sprite_WindTribe` | `$03` | `!Sub_WindTribe_Scholar` | `Any` | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D | Wind Tribe Sky Scholar | Slot 2 sheet $F8 (spr $85); 3 OAM tiles D / 2 OAM tiles U + shadow; OW $84 (12/13) & Room $00F7 (10/18 & 10/24) |
| `$46` | 70 | `Sprite_GanonBall` | `$00` | `!Sub_GanonBall_Orb` | `UW` | Room $0000 | Ganon Ball (Energy Volley) | Volley orb spawned by Ganondorf; SprMiscA tracks rally count |
| `$46` | 70 | `Sprite_GanonBall` | `$01` | `!Sub_GanonBall_Bat` | `UW` | Room $0000 | Ganon Ball (Fire Bat) | Spawned by ganondorf_magic.asm; do not hand-place |
| `$47` | 71 | `Sprite_TorchFreezeSlug` | `$00` | `!Sub_TorchFreezeSlug_Torch` | `Eon` | Any | Torch Slug (Eon Abyss) | 6 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F Slot 1 Owner 8; DW SP1; drops sub $02 Fire Trail |
| `$47` | 71 | `Sprite_TorchFreezeSlug` | `$01` | `!Sub_TorchFreezeSlug_Freeze` | `Eon` | Any | Freeze Slug (Eon Abyss) | 6 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F Slot 1 Owner 8; DW SP2; drops sub $03 Ice Crystal |
| `$47` | 71 | `Sprite_TorchFreezeSlug` | `$02` | `!Sub_TorchFreezeSlug_FireTrail` | `Eon` | Any | Torch Slug Fire Hazard | Spawned child hazard ($48/$4A DW SP1); impervious to sword; expires after 96 frames |
| `$47` | 71 | `Sprite_TorchFreezeSlug` | `$03` | `!Sub_TorchFreezeSlug_IceCrystal` | `Eon` | Any | Freeze Slug Ice Crystal | Spawned child hazard ($4C DW SP2); impervious to sword; expires after 128 frames |
| `$49` | 73 | `Sprite_Caromadillo` | `$00` | `!Sub_Caromadillo_Red` | `Eon` | Any | Caromadillo (Red) | 8 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F Slot 1 Owner 8; DW SP1; wall bounce increments speed boost +6/bounce |
| `$49` | 73 | `Sprite_Caromadillo` | `$01` | `!Sub_Caromadillo_Orange` | `Eon` | Any | Caromadillo (Orange) | 8 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F Slot 1 Owner 8; DW SP3; wall-ricochet roll boost |
| `$4D` | 77 | `Sprite_TheyGhost` | `$00` | — | `Eon` | Any | They / Ghost (Eon Abyss) | 8 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F Slot 1 Owner 8; DW SP2 5-OAM floating wraith |
| `$52` | 82 | `Sprite_Collectible` | `$00` | — | `Any` | Default | Collectible (Pineapple & Seashell) | AreaIndex-routed pickup; default areas spawn Pineapple/Seashell |
| `$52` | 82 | `Sprite_Collectible` | `$00` | — | `Eon` | OW $58 | Collectible (Meadow Blade) | OW $58 only; despawns once Sword ($7EF359) != 0; triggers SwordWarp_Spin |
| `$52` | 82 | `Sprite_Collectible` | `$00` | — | `Any` | OW $5E | Collectible (Rock Meat) | Lupo Mountain day and night; requires the Power Glove for the Eon Goron Feast |
| `$52` | 82 | `Sprite_Collectible` | `$00` | — | `Any` | SW $A4 | Collectible (Early Gust Jar) | Auto-selected on SW $A4; despawns once GustJarOwned ($7EF3AE) != 0; grants SwitchHookReceipt_Id ($4D) |
| `$57` | 87 | `Sprite_DesertGaro` | `$00` | — | `LW` | OW $36 | Desert Garo NPC | OW $36 only; Song of Healing grants Garo Mask (GaroMaskOwned); vanilla $57 elsewhere |
| `$66` | 102 | `Sprite_StretchMushroom` | `$00` | `!Sub_StretchMushroom_Red` | `Any` | Any | Stretch-Mushroom (Red 4-Way) | Slot 2 4BPP ($5800-$5BFF; Bank $68; 0 B CGRAM on LW SP4; 0 OW Slot-1); stretches toward Link from any side and launches across 3-4 tile pits/water |
| `$66` | 102 | `Sprite_StretchMushroom` | `$01` | `!Sub_StretchMushroom_Blue` | `Any` | Any | Stretch-Mushroom (Blue 4-Way) | Slot 2 4BPP ($5800-$5BFF; Bank $68; 0 B CGRAM on LW SP2); heavy Gust Jar 3-stage stretch for 5-6 tile chasms and Bomb/Puffstool flinging |
| `$66` | 102 | `Sprite_StretchMushroom` | `$02` | `!Sub_StretchMushroom_RedUp` | `Any` | Any | Stretch-Mushroom (Red Up) | Direction-locked Up pull / South launch; LW SP4 Red/Orange tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$03` | `!Sub_StretchMushroom_BlueUp` | `Any` | Any | Stretch-Mushroom (Blue Up) | Direction-locked Up pull / South launch; LW SP2 Blue/Gold heavy tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$04` | `!Sub_StretchMushroom_RedLeft` | `Any` | Any | Stretch-Mushroom (Red Left) | Direction-locked Left pull / East launch; LW SP4 Red/Orange tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$05` | `!Sub_StretchMushroom_BlueLeft` | `Any` | Any | Stretch-Mushroom (Blue Left) | Direction-locked Left pull / East launch; LW SP2 Blue/Gold heavy tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$06` | `!Sub_StretchMushroom_RedRight` | `Any` | Any | Stretch-Mushroom (Red Right) | Direction-locked Right pull / West launch; LW SP4 Red/Orange tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$08` | `!Sub_StretchMushroom_BlueRight` | `Any` | Any | Stretch-Mushroom (Blue Right) | Direction-locked Right pull / West launch; LW SP2 Blue/Gold heavy tier (skips $07 Overlord hazard) |
| `$66` | 102 | `Sprite_StretchMushroom` | `$09` | `!Sub_StretchMushroom_RedDown` | `Any` | Any | Stretch-Mushroom (Red Down) | Direction-locked Down pull / North launch; LW SP4 Red/Orange tier |
| `$66` | 102 | `Sprite_StretchMushroom` | `$0A` | `!Sub_StretchMushroom_BlueDown` | `Any` | Any | Stretch-Mushroom (Blue Down) | Direction-locked Down pull / North launch; LW SP2 Blue/Gold heavy tier |
| `$73` | 115 | `Sprite_Farore` | `$00` | `!Sub_Farore_Default` | `LW` | Overworld | Farore (Oracle of Secrets) | Outdoors intro/Hall of Secrets; Slot 2 $C8; despawns when $7EF300 != 0 |
| `$73` | 115 | `Sprite_Farore` | `$00` | — | `Any` | Indoors | Hyrule Dream Actors (By Room) | Indoors $1B != 0 routes by ROOM ($51=King; $60=Soldier; else Zelda) |
| `$73` | 115 | `Sprite_Farore` | `$D1` | `!Sub_Farore_DreamWisdomCaptain` | `UW` | Room $0051 | Dream Actor (Wisdom Captain) | Staged by DreamWisdom_Stage in Room $0051; do not hand-place |
| `$73` | 115 | `Sprite_Farore` | `$D2` | `!Sub_Farore_DreamWisdomFarore` | `UW` | Room $0051 | Dream Actor (Wisdom Farore Director) | Staged by DreamWisdom_Stage in Room $0051; drives Wisdom dream script |
| `$73` | 115 | `Sprite_Farore` | `$D3` | `!Sub_Farore_DreamPowerKing` | `UW` | Room $0000 | Dream Actor (Power King) | Staged by DreamPower_Stage in Room $0000; swaps sheet $35 into Slot 2 |
| `$73` | 115 | `Sprite_Farore` | `$D4` | `!Sub_Farore_DreamPowerFarore` | `UW` | Rooms $0000/$0051 | Dream Actor (Power Farore Director) | Staged by DreamPower_Stage; also runs Wisdom Fall shots 3-5 in Room $0051 |
| `$73` | 115 | `Sprite_Farore` | `$D5` | `!Sub_Farore_DreamWisdomMan0` | `UW` | Room $0051 | Dream Actor (Wisdom Fall Soldier 0-2) | Subtypes $D5/$D6/$D7 are Captain's 3 men spawned by !DP_OpSpawnMen |
| `$73` | 115 | `Sprite_Farore` | `$D8` | `!Sub_Farore_DreamWisdomSilhouette` | `UW` | Room $0051 | Dream Actor (Kydrog Silhouette) | Room $0051 only; note subtype $D8 is also D8Farore_Subtype in D8 rooms $90-$A6 |
| `$73` | 115 | `Sprite_Farore` | `$D8` | `!Sub_Farore_D8Companion` | `UW` | D8 Rooms $0090-$00A6 | Farore (D8 Companion) | Staged by D8Farore_Stage when !ENABLE_D8_FARORE_GRAPHICS=1; checked before INDOORS |
| `$76` | 118 | `Sprite_Impa` | `$00` | — | `Any` | Any | Impa (Sheikah Guide) | ROM hooks on vanilla $76 Zelda; intro follower cleared by Kydrog |
| `$77` | 119 | `Sprite_DekuLeaf` | `$00` | — | `Any` | Default | Deku Flower | NMI VRAM streamed ($80/$82/$A0/$A2); burrow/launch in Deku Mask form |
| `$77` | 119 | `Sprite_DekuLeaf` | `$00` | — | `LW` | OW $3D | Beach Whirlpool (OW $3D) | Auto-selected when outdoors ($1B=0) on Area $3D; uses Whirlpool tiles ($C4/$C6/$E4/$E6) |
| `$7A` | 122 | `Sprite_Kydreeok` | `$00` | — | `UW` | Room $00A4 | Kydreeok (Body) | Spawns Left ($00) and Right ($01) $CF KydreeokHead children |
| `$7B` | 123 | `Sprite_KydrogNPC` | `$00` | `!Sub_KydrogNPC_Default` | `Any` | Any | Kydrog (Cutscene NPC) | Slot 3 $B5; despawns when $7EF300 != 0 |
| `$7B` | 123 | `Sprite_KydrogNPC` | `$01` | `!Sub_KydrogNPC_GladeStalfos` | `SpecialOW` | OW $80 | Kydrog Glade Ambush Stalfos | Code-spawned by Kydrog in Forest Glade ($80) |
| `$7B` | 123 | `Sprite_KydrogNPC` | `$02` | `!Sub_KydrogNPC_GladePatrol` | `SpecialOW` | OW $80 | Kydrog Glade Patrol Stalfos | Code-spawned patrol Stalfos in Forest Glade ($80) |
| `$86` | 134 | `Sprite_DekuBaba` | `$00` | `!Sub_DekuBaba_Enemy` | `Any` | Any | Deku Baba (Kalyxo Bush) | 6 HP; Gust Jar pullable; universal SP1 bush + SP4 head; NMI SP2 $84-$8E/$AA-$BB; 0 CGRAM writes |
| `$86` | 134 | `Sprite_DekuStickDrop` | `$01` | `!Sub_DekuBaba_StickDrop` | `Any` | Any | Deku Stick Drop | Harmless bouncing pickup; Page-0 resident tile $1A (0 VRAM); adds +1 to $7EF395 (cap 10) |
| `$87` | 135 | `Sprite_BladeBrother` | `$00` | `!Sub_Blade_Swift` | `LW` | OW $23 | Swiftblade | Map selects the trainer; single spin |
| `$87` | 135 | `Sprite_BladeBrother` | `$01` | `!Sub_Blade_Wave` | `SpecialOW` | OW $A0 | Waveblade | Map selects the trainer; moving second spin |
| `$88` | 136 | `Sprite_Manhandla` | `$00` | — | `UW` | Room $005A | Manhandla (D1 Boss) | Room $005A streams its Manhandla OBJ atlas via VBlank; place only subtype $00 |
| `$8E` | 142 | `Sprite_SwapDiamond` | `$00` | — | `Any` | Any | Swap Diamond | Fixed Switch Hook swap target; solid and indestructible |
| `$9C` | 156 | `Sprite_PigMoblin` | `$00` | `!Sub_PigMoblin_Green` | `Any` | Any | Pig Moblin (Green Fortress Guard) | 12 HP; half-heart bump; universal Pal 4; NMI SP3 $C0-$CE/$EA/$EC; invariant LW/UW/Eon |
| `$9C` | 156 | `Sprite_BlueMoblin` | `$01` | `!Sub_PigMoblin_Blue` | `Any` | Any | Pig Moblin (Blue Elite Captain) | 20 HP; full-heart bump; brisker lunge; universal Pal 2; NMI SP3 $C0-$CE/$EA/$EC |
| `$9E` | 158 | `Sprite_MakuTree` | `$00` | — | `LW` | Any | Maku Tree | Slot 2 $C8; Hall of Secrets quest hub |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$00` | `!Sub_DekuScrub_Withering` | `Any` | Any | Deku Scrub (Withering) | Slot 0 $A6/$BE/$B0; OW $2E overrides to Butler peacetime and OW $2F to Princess peacetime |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$01` | `!Sub_DekuScrub_Butler` | `Any` | Any | Deku Butler | Tail Palace servant; despawns after D2 crystal ($7EF37A & $10) |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$02` | `!Sub_DekuScrub_Princess` | `Any` | Any | Deku Princess | Tail Palace royalty; despawns after D2 crystal ($7EF37A & $10) |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$03` | `!Sub_DekuScrub_King` | `Any` | Any | Deku King (MM Royal) | Slot 1 Pack mm_deku_cast ($5400-$57FF); 24x32 SP-6 monarch; auto-assigned on SW $A8/$A9 royal throne dais |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$04` | `!Sub_DekuScrub_VillageButler` | `Any` | Any | Deku Butler (Village) | Slot 0 Sheet $A6 SP-5; SW $A8/$A9 Royal Court Butler hosting Deku Mask Canopy Glide Trial |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$05` | `!Sub_DekuScrub_VillagePrincess` | `Any` | Any | Deku Princess (Village) | Slot 0 Sheet $A6 SP-5; SW $A8/$A9 Royal Court Noble reacting warmly to Deku Link |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$06` | `!Sub_DekuScrub_Citizen` | `Any` | Any | Deku Citizen (Village) | Slot 2 Sheet $B8 ($84-$BF) SP-5; zero clash w/ Deku Flower ($80-$83/$A0-$A3); shy burrow when Human approaches |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$07` | `!Sub_DekuScrub_Merchant` | `Any` | Any | Deku Merchant (Village) | Slot 2 Sheet $B8 ($84-$BF) Universal SP-1; golden-bloom vendor granting Deku-kin supply gift ($7EF456 bit 4) |
| `$A0` | 160 | `Sprite_DekuScrubNPCs` | `$08` | `!Sub_DekuScrub_Scout` | `Any` | Any | Deku Scout (Village) | Slot 2 Sheet $B8 ($84-$BF) Universal SP-3; crimson-blossom scout; Canopy Perch (tx>=36 & ty<=11) latches TrialWon ($7EF456 bit 2) |
| `$A2` | 162 | `Sprite_Octoboss` | `$00` | — | `Any` | Any | Octoboss | Overrides vanilla $A2; drops Quake Medallion if defeated without $7EF349 |
| `$A3` | 163 | `Sprite_Minecart` | `*` | — | `UW` | Any | Minecart / Ore Wagon (Track 19) | Room $099 track 19 is the loaded ore wagon. Parameterized subtype = MinecartTrackData route index (NOT character subtype); persists via !MinecartTrackCache |
| `$A4` | 164 | `Sprite_PolsVoice` | `$00` | — | `UW` | Any | Pols Voice | Relocated to Bank $35 tail |
| `$A8` | 168 | `Sprite_AntiKirby` | `$00` | — | `Eon` | Any | Anti Kirby | Sucks Link in and steals shield level in SprSubtype at runtime |
| `$A9` | 169 | `Sprite_Wolfos` | `$00` | `!Sub_Wolfos_Auto` | `Any` | Any | Wolfos (Auto-Detect) | OW $03-$07=Ice; OW $0B/$1A-$1C=Quest Grey; Room $0120=Alpha Ice; else Standard Blue |
| `$A9` | 169 | `Sprite_Wolfos` | `$01` | `!Sub_Wolfos_IceRoving` | `Any` | Any | Wolfos (Ice Roving) | 36 HP; OAM Pal 6; weak to Fire Rod/Lamp/Bombos; immune to Ice Rod |
| `$A9` | 169 | `Sprite_Wolfos` | `$02` | `!Sub_Wolfos_IceAlpha` | `Any` | Any | Wolfos (Alpha Ice Mini-Boss) | 48 HP; frost enrage at <=24 HP; opens Room $0120 shutter |
| `$A9` | 169 | `Sprite_Wolfos` | `$03` | `!Sub_Wolfos_StdBlue` | `Any` | Any | Wolfos (Standard Blue) | 30 HP; OAM Pal 5; never despawns on Wolf Mask |
| `$A9` | 169 | `Sprite_Wolfos` | `$04` | `!Sub_Wolfos_QuestGrey` | `Any` | Any | Wolfos (Quest Grey) | Subdues for Song of Healing -> Wolf Mask ($7EF358); despawns once owned |
| `$A9` | 169 | `Sprite_Wolfos` | `$80` | `!Sub_Wolfos_IceShard` | `Any` | Any | Wolfos Frost Shard (Projectile) | Dynamically spawned projectile (SprSubtype bit 7 set); do not hand-place |
| `$AB` | 171 | `Sprite_CheepCheep` | `$00` | `!Sub_LyraSea_CheepCheep` | `Any` | Lyra Sea / D4 Water | Cheep-Cheep (Lyra Sea) | 4 HP; parabolic water leap; universal Pal 1; NMI SP3 $E8/$EA; place in water |
| `$AB` | 171 | `Sprite_Blooper` | `$01` | `!Sub_LyraSea_Blooper` | `Any` | Lyra Sea / D4 Water | Blooper (Lyra Sea) | 4 HP; diagonal jet-dash squid; universal Pal 2; NMI SP3 $C8/$CA; place in water |
| `$AD` | 173 | `Sprite_LilyPad` | `$00` | — | `Any` | D4 / Lyra Sea ($90-$BF) | Lily Pad (Gust Jar Rideable) | Common OBJ tiles $42/$43/$52/$53/$7C/$7D uploaded in UW ($0AA4=$0A) and Lyra Sea ($90-$BF) |
| `$AE` | 174 | `Sprite_SeaUrchin` | `$00` | — | `LW` | Any | Sea Urchin (Kalyxo) | Place on coastal/shallow water; warns on dry land in check_sprite_sheet_compat |
| `$AE` | 174 | `Sprite_SeaUrchin` | `$00` | — | `Eon` | Any | Sea Urchin (Eon Abyss) | Auto-selected via WORLDFLAG != 0; place on coastal/shallow water |
| `$AF` | 175 | `Sprite_Mineswitch` | `*` | — | `UW` | Any | Mineswitch (Channel Index) | Parameterized subtype = SwitchRam channel 0..N; Rooms $0D7/$0D9 run stationary Bombchu switch mode; $08-$0E = Hammer stake (ch sub&7); $10-$16 = Goron roll bumper (ch sub&7); $1E = $87 express lever |
| `$B0` | 176 | `Sprite_SwitchTrack` | `*` | — | `UW` | Any | Switch Track (Channel Index) | Parameterized subtype = SwitchRam channel paired with $AF Mineswitch; place directly on tiles $D0-$D3 |
| `$B1` | 177 | `Sprite_Puffstool` | `$00` | `!Sub_Puffstool_Default` | `Any` | Any | Puffstool | Spawns spore cloud children (sub $01) when disturbed |
| `$B1` | 177 | `Sprite_Puffstool` | `$01` | `!Sub_Puffstool_Spore` | `Any` | Any | Puffstool Spore (Projectile) | Dynamically spawned spore child; do not hand-place |
| `$B2` | 178 | `Sprite_WindmillGuy` | `$00` | — | `UW` | Room $00C9 | Windmill Guy | Room $00C9 header spriteset $22 keeps Slot 3 sheet $AB |
| `$B3` | 179 | `Sprite_Pedestal` | `$00` | — | `OW` | OW $1E/$36/$4B | Magic Pedestal Plaque | Song of Zora / Book interaction on Zora Temple ($1E); Goron Desert ($36); Fortress ($4B) |
| `$B4` | 180 | `Sprite_NightPoe` | `$00` | `!Sub_NightPoe_NightOW` | `Any` | Any | Night Poe (Nighttime OW) | 6 HP; Gust Jar pullable; universal Pal 4; NMI SP3 $EC/$EE; despawns 06:00-17:59 on LW/SW OW |
| `$B4` | 180 | `Sprite_NightPoe` | `$01` | `!Sub_NightPoe_Always` | `Any` | Any | Night Poe (Always Active) | 6 HP; ignores time of day; universal Pal 4; NMI SP3 $EC/$EE |
| `$B4` | 180 | `Sprite_NightPoe` | `$02` | `!Sub_NightPoe_Sharp` | `Eon` | Any | Sharp (Abyss Poe Composer) | 12 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F; NMI $E4-$EE; launches Crimson Flame Orb ($05) |
| `$B4` | 180 | `Sprite_NightPoe` | `$03` | `!Sub_NightPoe_Flat` | `Eon` | Any | Flat (Abyss Poe Composer) | 12 HP; Eon Abyss ($7EF3CA==$40) only; Bank $6F; NMI $E4-$EE; launches Emerald Flame Orb ($06) |
| `$B4` | 180 | `Sprite_NightPoe` | `$04` | `!Sub_NightPoe_BlueOrb` | `Eon` | Any | Poe Blue Flame Orb | Spawned by Abyss Poe; 140f animated $E6/$EE orb; DW SP2 |
| `$B4` | 180 | `Sprite_NightPoe` | `$05` | `!Sub_NightPoe_CrimsonOrb` | `Eon` | Any | Poe Crimson Flame Orb | Spawned by Sharp Poe; 140f animated $E6/$EE orb; DW SP1 |
| `$B4` | 180 | `Sprite_NightPoe` | `$06` | `!Sub_NightPoe_EmeraldOrb` | `Eon` | Any | Poe Emerald Flame Orb | Spawned by Flat Poe; 140f animated $E6/$EE orb; DW SP4 |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$00` | `!Sub_DungeonWeb_Horiz` | `UW` | Any | Dungeon Web (Horizontal 32x16) | Burnable (Lit Stick/Fire Rod/Lamp) and Gust Jar shreddable; OBJ Pal 1; persists in $7ECA00 |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$01` | `!Sub_DungeonWeb_Vert` | `UW` | Any | Dungeon Web (Vertical 16x32) | Two stacked 16x16 solid cells; burnable and Gust Jar shreddable |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$02` | `!Sub_DungeonWeb_Sky` | `Any` | Any | Dungeon Web (Sky 32x16) | Overworld persistence indexed by area $8A; burnable and Gust Jar shreddable |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$03` | `!Sub_GoronRubble` | `UW` | Any | Loose Rubble (Legacy Sprite) | Use dungeon object $6E size 2 for new loose piles; retained for earlier rooms |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$04` | `!Sub_OreWagonRubble` | `UW` | Room $099 | Ore Wagon Wedge | Punch to release the track 19 wagon; permanently clear after riding |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$05` | `!Sub_MinecartGateEW` | `UW` | Any | Minecart Gate (East-West Rail) | Place centered on a straight track in a narrow opening; requires Spr $0F in dynamic slot 1 |
| `$B7` | 183 | `Sprite_DungeonWeb` | `$06` | `!Sub_MinecartGateNS` | `UW` | Any | Minecart Gate (North-South Rail) | Place centered on a straight track in a narrow opening; requires Spr $0F in dynamic slot 1 |
| `$B8` | 184 | `Sprite_ZoraPrincess` | `$00` | — | `LW` | Room $0105 | Zora Princess (Legacy Room $0105) | Room $0105 only; Slot 3 $C9/$E7; hidden when !ENABLE_D4_ZORA_REDESIGN=1 |
| `$B8` | 184 | `Sprite_SeaZora` | `$00` | `!Sub_Zora_Sea` | `LW` | Default | Sea Zora (Kalyxo / Lyra) | Slot 3 $C9/$E7; OW $90 uses LyraTempleZora ($E7); Room $009A keeper gifts Flippers |
| `$B8` | 184 | `Sprite_SeaZora` | `$00` | `!Sub_Zora_Sea` | `Eon` | Default | Eon Zora (Abyss) | Auto-selected when WORLDFLAG != 0 (except Room $009A); requires Slot 1 sheet $CA |
| `$B8` | 184 | `Sprite_SeaZora` | `$01` | `!Sub_Zora_EonElder` | `LW` | Default | Eon Zora Elder | Note: zora.asm checks WORLDFLAG before SprSubtype so sub $01 only runs when WORLDFLAG==0 or Room $9A |
| `$B8` | 184 | `Sprite_SeaZora` | `$02` | `!Sub_Zora_D4Protector` | `UW` | Room $0046 | D4 Zora Protector (Room $0046) | Room $0046 only; Slot 3 custom sheet $E2; despawns once Zora Mask owned |
| `$B8` | 184 | `Sprite_SeaZora` | `$03` | `!Sub_Zora_D4LivingPrincess` | `UW` | Room $0046 | D4 Living Zora Princess (Room $0046) | Room $0046 only; active rescue counterpart to Protector ($02) |
| `$B8` | 184 | `Sprite_SeaZora` | `$04` | `!Sub_Zora_RefugeRiverWitness` | `UW` | Room $0105 | D4 Refuge River Witness | Room $0105 only; draws River Zora from custom sheet $E7; msgs $211-$213 |
| `$B8` | 184 | `Sprite_SeaZora` | `$05` | `!Sub_Zora_RefugeCaretaker` | `UW` | Room $0105 | D4 Refuge Sea Caretaker | Room $0105 only; Sea Zora draw; msgs $214-$216 |
| `$B8` | 184 | `Sprite_SeaZora` | `$06` | `!Sub_Zora_RefugeWaterKeeper` | `UW` | Room $0105 | D4 Refuge Sea Water Keeper | Room $0105 only; Sea Zora draw; msgs $217-$219 |
| `$BE` | 190 | `Sprite_BigTektite` | `$00` | `!Sub_AbyssBoss_BigTektite` | `Eon` | Abyss rooms ($7EF3CA == #$40) | Big Tektite (Abyss Mini-Boss) | VRAM Slots 2-3 ($5800-$5FFF); SP-6 ($7EC6C0); Banks $71/$72 only |
| `$BE` | 190 | `Sprite_BigTektite` | `$01` | `!Sub_AbyssBoss_GbcDodongo` | `Eon` | Abyss rooms ($7EF3CA == #$40) | GBC Dodongo (Abyss Mini-Boss) | VRAM Slots 2-3 ($5800-$5BFF); SP-6 ($7EC6C0); Banks $71/$72 only |
| `$BE` | 190 | `Sprite_BigTektite` | `$02` | `!Sub_AbyssBoss_GbcKholdstare` | `Eon` | Abyss rooms ($7EF3CA == #$40) | GBC Kholdstare (Abyss Mini-Boss) | VRAM Slots 2-3 ($5800-$5FFF); SP-6 ($7EC6C0); Banks $71/$72 only |
| `$BE` | 190 | `Sprite_BigTektite` | `$03` | `!Sub_AbyssBoss_Gleeok` | `Eon` | Abyss rooms ($7EF3CA == #$40) | GBC Gleeok (Abyss Mini-Boss) | VRAM Slots 2-3 ($5800-$5BFF); SP-6 ($7EC6C0); Banks $71/$72 only |
| `$C1` | 193 | `Sprite_DarkLink` | `$00` | `!Sub_DarkLink_Boss` | `UW` | Any | Dark Link (Boss) | Custom boss; spawns Sword hitbox ($01) and Ganon shadow controller ($05) |
| `$C1` | 193 | `Sprite_DarkLink` | `$01` | `!Sub_DarkLink_SwordChild` | `UW` | Any | Dark Link (Sword Hitbox Child) | Dynamically spawned sword child; do not hand-place |
| `$C1` | 193 | `Sprite_DarkLink` | `$05` | `!Sub_DarkLink_GanonShadow` | `UW` | Any | Dark Link (Ganon Shadow Phase) | Dynamically spawned Ganon controller child; do not hand-place |
| `$C3` | 195 | `Sprite_D8SkyBoss` | `$00` | — | `UW` | Room $0096 | Twin Cloud Mantas (Room $0096) | Room $0096; Bank $2E ($2EB800); Intro blowout + Gust Jar armor strip + Mirror Shield stun + Rocs Cape punish -> 8th Essence & Lyra Sea KORL catch |
| `$C8` | 200 | `Sprite_GreatFairy` | `$00` | `!Sub_GreatFairy_VanillaFountain` | `Any` | Rooms $008/$02C/$114-$116/$72 | Green Great Fairy (Vanilla Fountain) | Preserves 100% vanilla healing & Wishing Pond with native 3BPP emerald 29x48 art (spr39/$AC cols 10-15: $8A-$8E/$AA-$AE; 0 NMI DMA); syncs OBJ5 C1-C7 |
| `$C8` | 200 | `Sprite_GreatFairy` | `$01` | `!Sub_GreatFairy_Blessing` | `Any` | Any | Green Great Fairy (Blessing) | Place in any room/OW; solicited dialogue (GreatFairy_CustomMsgTable default $015A) + full HP/Magic + chime |
| `$C8` | 200 | `Sprite_GreatFairy` | `$02` | `!Sub_GreatFairy_CustomEvent` | `Any` | Any | Green Great Fairy (Custom Event) | Extensible story/reward slot; sets SprMiscB=1 on talk + full HP/Magic restore |
| `$CB` | 203 | `Sprite_KydrogBoss` | `$00` | — | `UW` | Room $00A4 | Kydrog (D7 Boss) | Dragon Ship Boss Chamber; dynamically spawns Stalfos offspring ($A7/$85) |
| `$CC` | 204 | `Sprite_Booki` | `$00` | — | `OW` | Any | Booki | Night-only spawn on Overworld; relocated to Bank $35 tail |
| `$CD` | 205 | `Sprite_ThunderGhost` | `$00` | `!Sub_ThunderGhost_Default` | `Any` | Any | Thunder Ghost | 16-bit Kalyxo ghost; spawns left ($03) and right ($04) lightning bolts |
| `$CD` | 205 | `Sprite_ThunderGhost` | `$03` | `!Sub_ThunderGhost_BoltLeft` | `Any` | Any | Thunder Ghost Bolt (Left) | Dynamically spawned by SpawnLightningAttack; do not hand-place |
| `$CD` | 205 | `Sprite_ThunderGhost` | `$04` | `!Sub_ThunderGhost_BoltRight` | `Any` | Any | Thunder Ghost Bolt (Right) | Dynamically spawned by SpawnLightningAttack; do not hand-place |
| `$CE` | 206 | `Sprite_Twinrova` | `$00` | — | `UW` | Room $00AC | Twinrova (D5 Boss) | Glacia Estate Boss Chamber |
| `$CF` | 207 | `Sprite_KydreeokHead` | `$00` | `!Sub_KydreeokHead_Left` | `UW` | Room $00A4 | Kydreeok Head (Left) | Spawned by Kydreeok_SpawnHead; left shoulder anchor (dx=-20 dy=-28) |
| `$CF` | 207 | `Sprite_KydreeokHead` | `$01` | `!Sub_KydreeokHead_Right` | `UW` | Room $00A4 | Kydreeok Head (Right) | Spawned by Kydreeok_SpawnHead; right shoulder anchor (dx=+20 dy=-28) |
| `$D2` | 210 | `Sprite_CloudBridge` | `$00` | — | `Any` | Any | Cloud Bridge | Bank $30 tail; bank-neutral moving platform |
| `$D3` | 211 | `Sprite_Ganondorf` | `$00` | — | `UW` | Room $0000 | Ganondorf (Finale Phase 1) | Code-spawned in Room $0000; retires vanilla terrain Stal secret at $06:8203 |
| `$D5` | 213 | `Sprite_IceBlock` | `$00` | — | `UW` | Any | Ice Block | Relocated to Bank $3A ($3AA000); direction-locked sliding puzzle block |
| `$D7` | 215 | `Sprite_Vasu` | `$00` | `!Sub_Vasu_Appraiser` | `Any` | Any | Vasu (Ring Appraiser) | Appraises Magic Rings in Ring Shop |
| `$D7` | 215 | `Sprite_Vasu` | `$01` | `!Sub_Vasu_Error` | `Any` | Any | Error (Easter Egg NPC) | Any nonzero subtype draws Sprite_Error_Draw and enters Error_Idle |
| `$E8` | 232 | `Sprite_MaskSalesman` | `$00` | — | `LW` | Any | Happy Mask Salesman | Tail Pond / Happy Mask Shop Room $011F; teaches Song of Healing and sells masks |
| `$EA` | 234 | `Sprite_MapleEvent` | `$00` | — | `Any` | LW/Abyss Overworld | Maple (Overworld Event) | Dynamically spawned after 30 outdoor kills; Slot 1 Owner 7 SP-6 Bank $74; MC LW (Silverbolt) vs GBC Abyss + UFO at >=3 meetings (Mister Mike) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$00` | `!Sub_Poltergeist_Chair` | `UW` | Any | Poltergeist (Chair) | Haunted dungeon furniture; NEVER use subtypes $07 or $0F (Overlord encoding hazard) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$01` | `!Sub_Poltergeist_Lantern` | `UW` | Any | Poltergeist (Lantern) | Haunted dungeon furniture; avoids $07/$0F Overlord hazard |
| `$EF` | 239 | `Sprite_Poltergeist` | `$03` | `!Sub_Poltergeist_Pot` | `UW` | Any | Poltergeist (Pot) | Haunted dungeon furniture (note $02 peg switch has bad colors) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$04` | `!Sub_Poltergeist_AltChair1` | `UW` | Any | Poltergeist (Alt Chair 1) | Haunted dungeon furniture |
| `$EF` | 239 | `Sprite_Poltergeist` | `$05` | `!Sub_Poltergeist_AltChair2` | `UW` | Any | Poltergeist (Alt Chair 2) | Haunted dungeon furniture |
| `$EF` | 239 | `Sprite_Poltergeist` | `$06` | `!Sub_Poltergeist_Plate` | `UW` | Any | Poltergeist (Plate) | Haunted dungeon furniture |
| `$EF` | 239 | `Sprite_Poltergeist` | `$08` | `!Sub_Poltergeist_Block` | `UW` | Any | Poltergeist (Block) | Haunted dungeon furniture (2nd set) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$09` | `!Sub_Poltergeist_Pillar` | `UW` | Any | Poltergeist (Pillar) | Haunted dungeon furniture (2nd set) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$0A` | `!Sub_Poltergeist_Barrel` | `UW` | Any | Poltergeist (Barrel) | Haunted dungeon furniture (2nd set) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$0B` | `!Sub_Poltergeist_Vase` | `UW` | Any | Poltergeist (Small Vase) | Haunted dungeon furniture (2nd set) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$0C` | `!Sub_Poltergeist_WindowRight` | `UW` | Any | Poltergeist (Right Wall Window) | Haunted dungeon furniture (2nd set) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$0D` | `!Sub_Poltergeist_WindowLeft` | `UW` | Any | Poltergeist (Left Wall Window) | Haunted dungeon furniture (2nd set; $0E unused; $0F Overlord hazard) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$10` | `!Sub_Poltergeist_PictureFrame` | `UW` | Any | Poltergeist (Picture Frame) | Wall-mounted picture frame (triggers within 80 px) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$11` | `!Sub_Poltergeist_Axe` | `UW` | Any | Poltergeist (Axe) | Flying haunted axe (8 OAM slots) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$12` | `!Sub_Poltergeist_Knife` | `UW` | Any | Poltergeist (Knife) | Flying haunted knife |
| `$EF` | 239 | `Sprite_Poltergeist` | `$13` | `!Sub_Poltergeist_Fork` | `UW` | Any | Poltergeist (Fork) | Flying haunted fork |
| `$EF` | 239 | `Sprite_Poltergeist` | `$14` | `!Sub_Poltergeist_Bed` | `UW` | Any | Poltergeist (Bed) | Haunted bed (10 OAM slots) |
| `$EF` | 239 | `Sprite_Poltergeist` | `$15` | `!Sub_Poltergeist_ShutterDoor` | `UW` | Any | Poltergeist (Shutter Door) | Haunted shutter door (8 OAM slots; shifted +8X/-12Y) |
| `$F0` | 240 | `Sprite_Mermaid` | `$00` | `!Sub_Mermaid_Default` | `Any` | Any | Mermaid | Fallback for unknown $F0 subtypes; Yaze SpriteCatalog v1 family oracle.mermaid_family |
| `$F0` | 240 | `Sprite_Maple` | `$01` | `!Sub_Mermaid_Maple` | `Any` | Any | Maple | Maple Dream Hut NPC (Room $000F); uses oracle_maple_v1 draw driver in Yaze |
| `$F0` | 240 | `Sprite_Librarian` | `$02` | `!Sub_Mermaid_Librarian` | `Any` | Any | Librarian | Village Library NPC (Room $0107); scroll translation system |
| `$F1` | 241 | `Sprite_Korok` | `$00` | `!Sub_Korok_Makar` | `Any` | Any | Korok (Makar) | Slots 0-2 ($5000-$5BFF loaded via ApplyKorokSpriteSheets); Prep assigns ((X+Y)>>5)&3 (3->1) |
| `$F1` | 241 | `Sprite_Korok` | `$01` | `!Sub_Korok_Hollo` | `Any` | Any | Korok (Hollo) | Slots 0-2 ($5000-$5BFF loaded via ApplyKorokSpriteSheets); Prep overwrites SprSubtype from placement coords |
| `$F1` | 241 | `Sprite_Korok` | `$02` | `!Sub_Korok_Rown` | `Any` | Any | Korok (Rown) | Slots 0-2 ($5000-$5BFF loaded via ApplyKorokSpriteSheets); Prep overwrites SprSubtype from placement coords |
| `$F2` | 242 | `Sprite_Goron` | `$00` | `!Sub_Goron_Guard` | `LW` | Default | Goron (Kalyxo Foreman) | OW $36 beside the open mine entrance; Slot 2 Kalyxo Goron sheet |
| `$F2` | 242 | `Sprite_Goron` | `$00` | `!Sub_Goron_Guard` | `Eon` | Default | Goron (Eon Abyss) | Auto-selected when WORLDFLAG != 0; OW $55 sings ($01B2); Lupo $5E north peak always runs Greatblade hook; random idle/punch elsewhere ($01B0/$01B1) |
| `$F2` | 242 | `Sprite_Goron` | `$00` | `!Sub_Goron_Guard` | `UW` | Rooms $0D7/$0D9 | Goron (D6/D7 Stationary) | Stationary mode via D6ChuActor_IsRoom in Rooms $0D7/$0D9 (note sub $01 currently falls through to default) |
| `$F2` | 242 | `Sprite_Goron` | `$02` | `!Sub_Goron_Punching` | `Any` | Any | Goron (MC Punching) | Place on SW $B0/D6 (avoid OW $36 Goriya Slot 3); native 3BPP gFA ($87) via vanilla $00E772/$00DFB8/$00DEFF (0 custom NMI DMA); 7/7 lossless OBJ5 Low ($2B) leaving PALB_SPR5B untouched |
| `$F2` | 242 | `Sprite_Goron` | `$03` | `!Sub_Goron_Elder` | `Any` | Any | Goron (Village Elder) | Bank $64 Slot 1 4BPP linear ($40-$7F) + 15-color Day/Night SP-6; OW $36/$B0 selector assigns Role 1 (Mines-open aware) |
| `$F2` | 242 | `Sprite_Goron` | `$04` | `!Sub_Goron_MmKalyxo` | `Any` | Any | Goron (MM Kalyxo Villager) | Bank $64 Slot 1 4BPP linear + SP-6; OW $36/$B0 selector assigns DesertGuide/ScoutCliffs/ScoutShrine roles |
| `$F2` | 242 | `Sprite_Goron` | `$05` | `!Sub_Goron_Darmani` | `Any` | Any | Goron (Weathered Veteran) | Bank $64 Slot 1 4BPP linear + SP-6; OW $36 tile 26x44 assigns Role 7 Garo-Rumor watcher reacting to GaroMaskOwned |
| `$F2` | 242 | `Sprite_Goron` | `$06` | `!Sub_Goron_Son` | `Any` | Any | Goron (Young Goron) | Bank $64 Slot 1 4BPP linear + SP-6; OW $36/$B0 selector assigns Role 3 bouncy hop near Link & RockMeat reaction |
| `$F2` | 242 | `Sprite_Goron` | `$07` | `!Sub_Goron_Boulder` | `Any` | Any | Goron (Curled Boulder) | Curls into 24x24 boulder until Link approaches (<40px) or presses A; shakes + emits $4E rock dust + uncurls into MM Kalyxo Goron; recurls when Link leaves (>=84px) |

## ASM Subtype Constant Index (`!Sub_*`)

Defined automatically in `Sprites/sprite_registry_ids.asm` (included at the top of `Sprites/all_sprites.asm`).

| Constant | Value | Sprite ID | Display Label | Scope |
|---|---|---|---|---|
| `!Sub_Portal_Auto` | `$00` | `$03` (`Sprite_Portal`) | Portal (Auto) | Any |
| `!Sub_Portal_Orange` | `$01` | `$03` (`Sprite_Portal`) | Portal (Orange) | Any |
| `!Sub_Portal_Blue` | `$02` | `$03` (`Sprite_Portal`) | Portal (Blue) | Any |
| `!Sub_BeanVendor_Default` | `$00` | `$07` (`Sprite_BeanVendor`) | Bean Vendor & Soil Spot | Any |
| `!Sub_BeanVendor_VillageElder` | `$01` | `$07` (`Sprite_VillageElder`) | Village Elder | Any |
| `!Sub_BeanVendor_HouseVillager` | `$02` | `$07` (`Sprite_BeanVendor`) | House Villager (Link's House) | UW / Room $0104 |
| `!Sub_Octorok_Land` | `$00` | `$08` (`Sprite_Octorok`) | Octorok (Kalyxo Land) | LW |
| `!Sub_Octorok_Water` | `$01` | `$08` (`Sprite_Octorok`) | Octorok (Kalyxo Water) | LW |
| `!Sub_EonOwl_Default` | `$00` | `$0A` (`Sprite_EonOwl`) | Eon Owl | Any |
| `!Sub_EonOwl_KaeporaGaebora` | `$01` | `$0A` (`Sprite_KaeporaGaebora`) | Kaepora Gaebora (Hall of Secrets) | LW / OW $0E |
| `!Sub_Keese_Ice` | `$00` | `$11` (`Sprite_Keese`) | Keese (Ice) | Any |
| `!Sub_Keese_Fire` | `$01` | `$11` (`Sprite_Keese`) | Keese (Fire) | Any |
| `!Sub_Keese_VampireBat` | `$02` | `$11` (`Sprite_VampireBat`) | Vampire Bat (Miniboss) | Any |
| `!Sub_Keese_D4PressureWarden` | `$03` | `$11` (`Sprite_Keese`) | D4 Pressure Warden (Room $0046) | UW / Room $0046 |
| `!Sub_BusinessScrub_Default` | `$00` | `$14` (`Sprite_BusinessScrub`) | Business Scrub (Kalyxo) | LW |
| `!Sub_BusinessScrub_PeaShot` | `$01` | `$14` (`Sprite_BusinessScrub`) | Business Scrub Pea Shot | Any |
| `!Sub_VillageDog_Stray` | `$00` | `$25` (`Sprite_VillageDog`) | Village Dog (Stray) | LW |
| `!Sub_VillageDog_Richard` | `$01` | `$25` (`Sprite_VillageDog`) | Village Dog (Richard's Dog) | LW |
| `!Sub_Goriya_Auto` | `$00` | `$2C` (`Sprite_Goriya`) | Goriya (Auto Palette) | Any |
| `!Sub_Goriya_Boomerang` | `$01` | `$2C` (`Sprite_Goriya`) | Goriya Boomerang (Projectile) | Any |
| `!Sub_Goriya_Red` | `$02` | `$2C` (`Sprite_Goriya`) | Goriya (Red) | Any |
| `!Sub_Goriya_Blue` | `$03` | `$2C` (`Sprite_Goriya`) | Goriya (Blue / Teal) | Any |
| `!Sub_Goriya_Green` | `$04` | `$2C` (`Sprite_Goriya`) | Goriya (Green) | Any |
| `!Sub_Goriya_Sand` | `$05` | `$2C` (`Sprite_Goriya`) | Goriya (Sand) | Any |
| `!Sub_Goriya_Gold` | `$06` | `$2C` (`Sprite_Goriya`) | Goriya (Gold) | Any |
| `!Sub_GlaciaWitches_Courtyard` | `$00` | `$2E` (`Sprite_GlaciaWitches`) | Glacia Witches (Courtyard) | LW / OW $06 (Glacia Courtyard) |
| `!Sub_GlaciaWitches_Mountain` | `$01` | `$2E` (`Sprite_GlaciaWitches`) | Glacia Witches (Mountain) | LW / OW $07 (Snow Mountain) |
| `!Sub_Loomi_Blue` | `$00` | `$2F` (`Sprite_Loomi`) | Loomi Villager (Sky-Blue) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_Pink` | `$01` | `$2F` (`Sprite_Loomi`) | Loomi Villager (Dawn-Pink) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_Gold` | `$02` | `$2F` (`Sprite_Loomi`) | Loomi Villager (Sun-Gold) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_Green` | `$03` | `$2F` (`Sprite_Loomi`) | Loomi Villager (Meadow-Green) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_LakituBlue` | `$04` | `$2F` (`Sprite_Loomi`) | Loomi Cloud-Rider (Sky-Blue) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_LakituPink` | `$05` | `$2F` (`Sprite_Loomi`) | Loomi Cloud-Rider (Dawn-Pink) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_LakituGold` | `$06` | `$2F` (`Sprite_Loomi`) | Loomi Cloud-Rider (Sun-Gold) | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_Elder` | `$07` | `$2F` (`Sprite_Loomi`) | Loomi Elder Gentari | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Loomi_Feather` | `$08` | `$2F` (`Sprite_Loomi`) | Loomi Feather-Carrier | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_Wayward_MilkCart` | `$00` | `$30` (`Sprite_WaywardVillager`) | Horse & Lon Lon Milk Cart | LW / OW $00/$11/$23 |
| `!Sub_Wayward_MalonMarket` | `$01` | `$30` (`Sprite_WaywardVillager`) | Malon (Wayward Milk Stand) | LW / OW $11/$23 |
| `!Sub_Wayward_PackPeddler` | `$02` | `$30` (`Sprite_WaywardVillager`) | Pack Peddler (Curio Merchant) | LW / OW $0A/$12/$23 |
| `!Sub_Wayward_Postman` | `$03` | `$30` (`Sprite_WaywardVillager`) | Postman (Express Courier) | LW / OW $11/$1A/$23 |
| `!Sub_Wayward_Carpenter` | `$04` | `$30` (`Sprite_WaywardVillager`) | Master Carpenter (Bridge Builder) | LW / OW $12/$2A/$23 |
| `!Sub_Wayward_Anju` | `$06` | `$30` (`Sprite_WaywardVillager`) | Anju (Cucco Keeper) | LW / OW $23 |
| `!Sub_Wayward_SweetGranny` | `$0B` | `$30` (`Sprite_WaywardVillager`) | Sweet Granny (Village Elder) | LW / OW $23 |
| `!Sub_Wayward_WiseElder` | `$0F` | `$30` (`Sprite_WaywardVillager`) | Wise Staff Elder | Any / Room $119 |
| `!Sub_Wayward_Talon` | `$10` | `$30` (`Sprite_WaywardVillager`) | Talon (MC Ranch Owner) | LW / OW $00/$23 |
| `!Sub_Wayward_McElder` | `$11` | `$30` (`Sprite_WaywardVillager`) | MC Elder (Village Elder) | LW / OW $23 |
| `!Sub_RiverZora_Walk` | `$00` | `$34` (`Sprite_RiverZora`) | River Zora (Coral-Teal Walk) | Any |
| `!Sub_RiverZora_Swim` | `$01` | `$34` (`Sprite_RiverZora`) | River Zora (Coral-Teal Swim) | Any |
| `!Sub_RiverZora_JadeWalk` | `$02` | `$34` (`Sprite_RiverZora`) | River Zora (Swamp Jade Walk) | Any |
| `!Sub_RiverZora_JadeSwim` | `$03` | `$34` (`Sprite_RiverZora`) | River Zora (Swamp Jade Swim) | Any |
| `!Sub_RiverZora_CobaltWalk` | `$04` | `$34` (`Sprite_RiverZora`) | River Zora (Cobalt Walk) | Any |
| `!Sub_RiverZora_CobaltSwim` | `$05` | `$34` (`Sprite_RiverZora`) | River Zora (Cobalt Swim) | Any |
| `!Sub_WindTribe_Gregal` | `$00` | `$3E` (`Sprite_WindTribe`) | Wind Tribe Elder Gregal | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_WindTribe_Hailey` | `$01` | `$3E` (`Sprite_WindTribe`) | Wind Tribe Maiden Hailey | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_WindTribe_Siroc` | `$02` | `$3E` (`Sprite_WindTribe`) | Wind Tribe Matriarch Siroc | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_WindTribe_Scholar` | `$03` | `$3E` (`Sprite_WindTribe`) | Wind Tribe Sky Scholar | Sky OW $84-$87/$8C-$8F / Rooms $00F7/$0065/$0129-$012D |
| `!Sub_GanonBall_Orb` | `$00` | `$46` (`Sprite_GanonBall`) | Ganon Ball (Energy Volley) | UW / Room $0000 |
| `!Sub_GanonBall_Bat` | `$01` | `$46` (`Sprite_GanonBall`) | Ganon Ball (Fire Bat) | UW / Room $0000 |
| `!Sub_TorchFreezeSlug_Torch` | `$00` | `$47` (`Sprite_TorchFreezeSlug`) | Torch Slug (Eon Abyss) | Eon |
| `!Sub_TorchFreezeSlug_Freeze` | `$01` | `$47` (`Sprite_TorchFreezeSlug`) | Freeze Slug (Eon Abyss) | Eon |
| `!Sub_TorchFreezeSlug_FireTrail` | `$02` | `$47` (`Sprite_TorchFreezeSlug`) | Torch Slug Fire Hazard | Eon |
| `!Sub_TorchFreezeSlug_IceCrystal` | `$03` | `$47` (`Sprite_TorchFreezeSlug`) | Freeze Slug Ice Crystal | Eon |
| `!Sub_Caromadillo_Red` | `$00` | `$49` (`Sprite_Caromadillo`) | Caromadillo (Red) | Eon |
| `!Sub_Caromadillo_Orange` | `$01` | `$49` (`Sprite_Caromadillo`) | Caromadillo (Orange) | Eon |
| `!Sub_StretchMushroom_Red` | `$00` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Red 4-Way) | Any |
| `!Sub_StretchMushroom_Blue` | `$01` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Blue 4-Way) | Any |
| `!Sub_StretchMushroom_RedUp` | `$02` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Red Up) | Any |
| `!Sub_StretchMushroom_BlueUp` | `$03` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Blue Up) | Any |
| `!Sub_StretchMushroom_RedLeft` | `$04` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Red Left) | Any |
| `!Sub_StretchMushroom_BlueLeft` | `$05` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Blue Left) | Any |
| `!Sub_StretchMushroom_RedRight` | `$06` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Red Right) | Any |
| `!Sub_StretchMushroom_BlueRight` | `$08` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Blue Right) | Any |
| `!Sub_StretchMushroom_RedDown` | `$09` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Red Down) | Any |
| `!Sub_StretchMushroom_BlueDown` | `$0A` | `$66` (`Sprite_StretchMushroom`) | Stretch-Mushroom (Blue Down) | Any |
| `!Sub_Farore_Default` | `$00` | `$73` (`Sprite_Farore`) | Farore (Oracle of Secrets) | LW / Overworld |
| `!Sub_Farore_DreamWisdomCaptain` | `$D1` | `$73` (`Sprite_Farore`) | Dream Actor (Wisdom Captain) | UW / Room $0051 |
| `!Sub_Farore_DreamWisdomFarore` | `$D2` | `$73` (`Sprite_Farore`) | Dream Actor (Wisdom Farore Director) | UW / Room $0051 |
| `!Sub_Farore_DreamPowerKing` | `$D3` | `$73` (`Sprite_Farore`) | Dream Actor (Power King) | UW / Room $0000 |
| `!Sub_Farore_DreamPowerFarore` | `$D4` | `$73` (`Sprite_Farore`) | Dream Actor (Power Farore Director) | UW / Rooms $0000/$0051 |
| `!Sub_Farore_DreamWisdomMan0` | `$D5` | `$73` (`Sprite_Farore`) | Dream Actor (Wisdom Fall Soldier 0-2) | UW / Room $0051 |
| `!Sub_Farore_D8Companion` | `$D8` | `$73` (`Sprite_Farore`) | Farore (D8 Companion) | UW / D8 Rooms $0090-$00A6 |
| `!Sub_Farore_DreamWisdomSilhouette` | `$D8` | `$73` (`Sprite_Farore`) | Dream Actor (Kydrog Silhouette) | UW / Room $0051 |
| `!Sub_KydrogNPC_Default` | `$00` | `$7B` (`Sprite_KydrogNPC`) | Kydrog (Cutscene NPC) | Any |
| `!Sub_KydrogNPC_GladeStalfos` | `$01` | `$7B` (`Sprite_KydrogNPC`) | Kydrog Glade Ambush Stalfos | SpecialOW / OW $80 |
| `!Sub_KydrogNPC_GladePatrol` | `$02` | `$7B` (`Sprite_KydrogNPC`) | Kydrog Glade Patrol Stalfos | SpecialOW / OW $80 |
| `!Sub_DekuBaba_Enemy` | `$00` | `$86` (`Sprite_DekuBaba`) | Deku Baba (Kalyxo Bush) | Any |
| `!Sub_DekuBaba_StickDrop` | `$01` | `$86` (`Sprite_DekuStickDrop`) | Deku Stick Drop | Any |
| `!Sub_Blade_Swift` | `$00` | `$87` (`Sprite_BladeBrother`) | Swiftblade | LW / OW $23 |
| `!Sub_Blade_Wave` | `$01` | `$87` (`Sprite_BladeBrother`) | Waveblade | SpecialOW / OW $A0 |
| `!Sub_PigMoblin_Green` | `$00` | `$9C` (`Sprite_PigMoblin`) | Pig Moblin (Green Fortress Guard) | Any |
| `!Sub_PigMoblin_Blue` | `$01` | `$9C` (`Sprite_BlueMoblin`) | Pig Moblin (Blue Elite Captain) | Any |
| `!Sub_DekuScrub_Withering` | `$00` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Scrub (Withering) | Any |
| `!Sub_DekuScrub_Butler` | `$01` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Butler | Any |
| `!Sub_DekuScrub_Princess` | `$02` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Princess | Any |
| `!Sub_DekuScrub_King` | `$03` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku King (MM Royal) | Any |
| `!Sub_DekuScrub_VillageButler` | `$04` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Butler (Village) | Any |
| `!Sub_DekuScrub_VillagePrincess` | `$05` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Princess (Village) | Any |
| `!Sub_DekuScrub_Citizen` | `$06` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Citizen (Village) | Any |
| `!Sub_DekuScrub_Merchant` | `$07` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Merchant (Village) | Any |
| `!Sub_DekuScrub_Scout` | `$08` | `$A0` (`Sprite_DekuScrubNPCs`) | Deku Scout (Village) | Any |
| `!Sub_Wolfos_Auto` | `$00` | `$A9` (`Sprite_Wolfos`) | Wolfos (Auto-Detect) | Any |
| `!Sub_Wolfos_IceRoving` | `$01` | `$A9` (`Sprite_Wolfos`) | Wolfos (Ice Roving) | Any |
| `!Sub_Wolfos_IceAlpha` | `$02` | `$A9` (`Sprite_Wolfos`) | Wolfos (Alpha Ice Mini-Boss) | Any |
| `!Sub_Wolfos_StdBlue` | `$03` | `$A9` (`Sprite_Wolfos`) | Wolfos (Standard Blue) | Any |
| `!Sub_Wolfos_QuestGrey` | `$04` | `$A9` (`Sprite_Wolfos`) | Wolfos (Quest Grey) | Any |
| `!Sub_Wolfos_IceShard` | `$80` | `$A9` (`Sprite_Wolfos`) | Wolfos Frost Shard (Projectile) | Any |
| `!Sub_LyraSea_CheepCheep` | `$00` | `$AB` (`Sprite_CheepCheep`) | Cheep-Cheep (Lyra Sea) | Lyra Sea / D4 Water |
| `!Sub_LyraSea_Blooper` | `$01` | `$AB` (`Sprite_Blooper`) | Blooper (Lyra Sea) | Lyra Sea / D4 Water |
| `!Sub_Puffstool_Default` | `$00` | `$B1` (`Sprite_Puffstool`) | Puffstool | Any |
| `!Sub_Puffstool_Spore` | `$01` | `$B1` (`Sprite_Puffstool`) | Puffstool Spore (Projectile) | Any |
| `!Sub_NightPoe_NightOW` | `$00` | `$B4` (`Sprite_NightPoe`) | Night Poe (Nighttime OW) | Any |
| `!Sub_NightPoe_Always` | `$01` | `$B4` (`Sprite_NightPoe`) | Night Poe (Always Active) | Any |
| `!Sub_NightPoe_Sharp` | `$02` | `$B4` (`Sprite_NightPoe`) | Sharp (Abyss Poe Composer) | Eon |
| `!Sub_NightPoe_Flat` | `$03` | `$B4` (`Sprite_NightPoe`) | Flat (Abyss Poe Composer) | Eon |
| `!Sub_NightPoe_BlueOrb` | `$04` | `$B4` (`Sprite_NightPoe`) | Poe Blue Flame Orb | Eon |
| `!Sub_NightPoe_CrimsonOrb` | `$05` | `$B4` (`Sprite_NightPoe`) | Poe Crimson Flame Orb | Eon |
| `!Sub_NightPoe_EmeraldOrb` | `$06` | `$B4` (`Sprite_NightPoe`) | Poe Emerald Flame Orb | Eon |
| `!Sub_DungeonWeb_Horiz` | `$00` | `$B7` (`Sprite_DungeonWeb`) | Dungeon Web (Horizontal 32x16) | UW |
| `!Sub_DungeonWeb_Vert` | `$01` | `$B7` (`Sprite_DungeonWeb`) | Dungeon Web (Vertical 16x32) | UW |
| `!Sub_DungeonWeb_Sky` | `$02` | `$B7` (`Sprite_DungeonWeb`) | Dungeon Web (Sky 32x16) | Any |
| `!Sub_GoronRubble` | `$03` | `$B7` (`Sprite_DungeonWeb`) | Loose Rubble (Legacy Sprite) | UW |
| `!Sub_OreWagonRubble` | `$04` | `$B7` (`Sprite_DungeonWeb`) | Ore Wagon Wedge | UW / Room $099 |
| `!Sub_MinecartGateEW` | `$05` | `$B7` (`Sprite_DungeonWeb`) | Minecart Gate (East-West Rail) | UW |
| `!Sub_MinecartGateNS` | `$06` | `$B7` (`Sprite_DungeonWeb`) | Minecart Gate (North-South Rail) | UW |
| `!Sub_Zora_Sea` | `$00` | `$B8` (`Sprite_SeaZora`) | Sea Zora (Kalyxo / Lyra) | LW |
| `!Sub_Zora_EonElder` | `$01` | `$B8` (`Sprite_SeaZora`) | Eon Zora Elder | LW |
| `!Sub_Zora_D4Protector` | `$02` | `$B8` (`Sprite_SeaZora`) | D4 Zora Protector (Room $0046) | UW / Room $0046 |
| `!Sub_Zora_D4LivingPrincess` | `$03` | `$B8` (`Sprite_SeaZora`) | D4 Living Zora Princess (Room $0046) | UW / Room $0046 |
| `!Sub_Zora_RefugeRiverWitness` | `$04` | `$B8` (`Sprite_SeaZora`) | D4 Refuge River Witness | UW / Room $0105 |
| `!Sub_Zora_RefugeCaretaker` | `$05` | `$B8` (`Sprite_SeaZora`) | D4 Refuge Sea Caretaker | UW / Room $0105 |
| `!Sub_Zora_RefugeWaterKeeper` | `$06` | `$B8` (`Sprite_SeaZora`) | D4 Refuge Sea Water Keeper | UW / Room $0105 |
| `!Sub_AbyssBoss_BigTektite` | `$00` | `$BE` (`Sprite_BigTektite`) | Big Tektite (Abyss Mini-Boss) | Eon / Abyss rooms ($7EF3CA == #$40) |
| `!Sub_AbyssBoss_GbcDodongo` | `$01` | `$BE` (`Sprite_BigTektite`) | GBC Dodongo (Abyss Mini-Boss) | Eon / Abyss rooms ($7EF3CA == #$40) |
| `!Sub_AbyssBoss_GbcKholdstare` | `$02` | `$BE` (`Sprite_BigTektite`) | GBC Kholdstare (Abyss Mini-Boss) | Eon / Abyss rooms ($7EF3CA == #$40) |
| `!Sub_AbyssBoss_Gleeok` | `$03` | `$BE` (`Sprite_BigTektite`) | GBC Gleeok (Abyss Mini-Boss) | Eon / Abyss rooms ($7EF3CA == #$40) |
| `!Sub_DarkLink_Boss` | `$00` | `$C1` (`Sprite_DarkLink`) | Dark Link (Boss) | UW |
| `!Sub_DarkLink_SwordChild` | `$01` | `$C1` (`Sprite_DarkLink`) | Dark Link (Sword Hitbox Child) | UW |
| `!Sub_DarkLink_GanonShadow` | `$05` | `$C1` (`Sprite_DarkLink`) | Dark Link (Ganon Shadow Phase) | UW |
| `!Sub_GreatFairy_VanillaFountain` | `$00` | `$C8` (`Sprite_GreatFairy`) | Green Great Fairy (Vanilla Fountain) | Rooms $008/$02C/$114-$116/$72 |
| `!Sub_GreatFairy_Blessing` | `$01` | `$C8` (`Sprite_GreatFairy`) | Green Great Fairy (Blessing) | Any |
| `!Sub_GreatFairy_CustomEvent` | `$02` | `$C8` (`Sprite_GreatFairy`) | Green Great Fairy (Custom Event) | Any |
| `!Sub_ThunderGhost_Default` | `$00` | `$CD` (`Sprite_ThunderGhost`) | Thunder Ghost | Any |
| `!Sub_ThunderGhost_BoltLeft` | `$03` | `$CD` (`Sprite_ThunderGhost`) | Thunder Ghost Bolt (Left) | Any |
| `!Sub_ThunderGhost_BoltRight` | `$04` | `$CD` (`Sprite_ThunderGhost`) | Thunder Ghost Bolt (Right) | Any |
| `!Sub_KydreeokHead_Left` | `$00` | `$CF` (`Sprite_KydreeokHead`) | Kydreeok Head (Left) | UW / Room $00A4 |
| `!Sub_KydreeokHead_Right` | `$01` | `$CF` (`Sprite_KydreeokHead`) | Kydreeok Head (Right) | UW / Room $00A4 |
| `!Sub_Vasu_Appraiser` | `$00` | `$D7` (`Sprite_Vasu`) | Vasu (Ring Appraiser) | Any |
| `!Sub_Vasu_Error` | `$01` | `$D7` (`Sprite_Vasu`) | Error (Easter Egg NPC) | Any |
| `!Sub_Poltergeist_Chair` | `$00` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Chair) | UW |
| `!Sub_Poltergeist_Lantern` | `$01` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Lantern) | UW |
| `!Sub_Poltergeist_Pot` | `$03` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Pot) | UW |
| `!Sub_Poltergeist_AltChair1` | `$04` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Alt Chair 1) | UW |
| `!Sub_Poltergeist_AltChair2` | `$05` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Alt Chair 2) | UW |
| `!Sub_Poltergeist_Plate` | `$06` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Plate) | UW |
| `!Sub_Poltergeist_Block` | `$08` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Block) | UW |
| `!Sub_Poltergeist_Pillar` | `$09` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Pillar) | UW |
| `!Sub_Poltergeist_Barrel` | `$0A` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Barrel) | UW |
| `!Sub_Poltergeist_Vase` | `$0B` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Small Vase) | UW |
| `!Sub_Poltergeist_WindowRight` | `$0C` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Right Wall Window) | UW |
| `!Sub_Poltergeist_WindowLeft` | `$0D` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Left Wall Window) | UW |
| `!Sub_Poltergeist_PictureFrame` | `$10` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Picture Frame) | UW |
| `!Sub_Poltergeist_Axe` | `$11` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Axe) | UW |
| `!Sub_Poltergeist_Knife` | `$12` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Knife) | UW |
| `!Sub_Poltergeist_Fork` | `$13` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Fork) | UW |
| `!Sub_Poltergeist_Bed` | `$14` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Bed) | UW |
| `!Sub_Poltergeist_ShutterDoor` | `$15` | `$EF` (`Sprite_Poltergeist`) | Poltergeist (Shutter Door) | UW |
| `!Sub_Mermaid_Default` | `$00` | `$F0` (`Sprite_Mermaid`) | Mermaid | Any |
| `!Sub_Mermaid_Maple` | `$01` | `$F0` (`Sprite_Maple`) | Maple | Any |
| `!Sub_Mermaid_Librarian` | `$02` | `$F0` (`Sprite_Librarian`) | Librarian | Any |
| `!Sub_Korok_Makar` | `$00` | `$F1` (`Sprite_Korok`) | Korok (Makar) | Any |
| `!Sub_Korok_Hollo` | `$01` | `$F1` (`Sprite_Korok`) | Korok (Hollo) | Any |
| `!Sub_Korok_Rown` | `$02` | `$F1` (`Sprite_Korok`) | Korok (Rown) | Any |
| `!Sub_Goron_Guard` | `$00` | `$F2` (`Sprite_Goron`) | Goron (Kalyxo Foreman) | LW |
| `!Sub_Goron_Punching` | `$02` | `$F2` (`Sprite_Goron`) | Goron (MC Punching) | Any |
| `!Sub_Goron_Elder` | `$03` | `$F2` (`Sprite_Goron`) | Goron (Village Elder) | Any |
| `!Sub_Goron_MmKalyxo` | `$04` | `$F2` (`Sprite_Goron`) | Goron (MM Kalyxo Villager) | Any |
| `!Sub_Goron_Darmani` | `$05` | `$F2` (`Sprite_Goron`) | Goron (Weathered Veteran) | Any |
| `!Sub_Goron_Son` | `$06` | `$F2` (`Sprite_Goron`) | Goron (Young Goron) | Any |
| `!Sub_Goron_Boulder` | `$07` | `$F2` (`Sprite_Goron`) | Goron (Curled Boulder) | Any |

## Yaze & Tooling Integration

- **Single Source of Truth:** `Sprites/registry.csv` (12 columns; first 6 columns preserve 100% compatibility with Yaze's `ResourceLabelProvider::ImportOracleSpriteRegistry` and existing test suites).
- **ASM Equates:** `Sprites/sprite_registry_ids.asm` emits base `Sprite_* = $XX` IDs and `!Sub_* = $XX` subtype constants.
- **Machine Catalog:** `Data/sprite_catalog.json` provides structured ID/subtype/world/room metadata plus `yaze_labels_sprite` (decimal keys for `project.yaze` `[labels_sprite]`) and `oracle_resource_labels_sprite` (`0xXX` keys for `Docs/Dev/Planning/oracle_resource_labels.json`).
- **Read-Only Yaze Label Preview / Diff:**
  ```bash
  python3 Scripts/Generate/generate_sprite_registry.py --emit-yaze-labels
  python3 Scripts/Generate/generate_sprite_registry.py --emit-yaze-labels --yaze-project /path/to/Oracle-of-Secrets.yazeproj/project.yaze
  ```
