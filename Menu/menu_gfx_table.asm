; =========================================================
; Item Graphics
; Lack of an item will be handled by the "NothingGFX" data
; Everything else will be used as follows:
;   top left, top right, bottom left, bottom right
; =========================================================

NothingGFX:
	dw $20F5, $20F5, $20F5, $20F5

BowsGFX:
	dw $28BA, $28E9, $28E8, $28CB ; Empty bow
	dw $28BA, $28BB, $28CA, $28CB ; Bow and arrows
	dw $28BA, $28E9, $28E8, $28CB ; Empty silvers bow
	dw $28BA, $28BB, $24CA, $28CB ; Silver bow and arrows

; Conn's Slingshot menu icon (HUD/Menu Pal 2 wood+white on unused Sheet $69 level-digit tiles $125-$128)
SlingshotMenuGFX:
	dw $2925, $2926, $2927, $2928 ; Slingshot (empty ammo)
	dw $2925, $2926, $2927, $2928 ; Slingshot (+pebbles)

BoomsGFX:
	dw $2CB8, $2CB9, $2CC9, $ACB9 ; Blue boomerang
	dw $24B8, $24B9, $24C9, $A4B9 ; Red boomerang

HookGFX:
	dw $2CF5, $2CF6, $24C0, $2CF5 ; Hookshot (steel-blue claw + red handle)
  dw $2C17, $3531, $2D40, $3541 ; Ball & Chain

BombsGFX:
	dw $2CB2, $2CB3, $2CC2, $6CC2 ; Bombs

PowderGFX:
	dw $2444, $2445, $2446, $2447 ; Mushroom
	dw $283B, $283C, $283D, $283E ; Powder

Fire_rodGFX:
	dw $24B0, $24B1, $24C0, $24C1 ; Fire Rod

Ice_rodGFX:
	dw $2CB0, $2CBE, $2CC0, $2CC1 ; Ice Rod

; formerly Quake
DekuMaskGFX:
  dw $2066, $6066, $2076, $6076

; formerly Ether
BunnyHoodGFX:
  dw $3469, $7469, $3479, $7479

LampGFX:
	dw $24BC, $24BD, $24CC, $64CC

HammerGFX:
	dw $24B6, $24B7, $20C6, $24C7

ShovelGFX:
	dw $30D0, $20D1, $30E0, $30E1

OcarinaGFX:
  ; The instrument stays blue; only the song notes use individual colors.
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Healing selected
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Storms selected
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Soaring selected
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Time selected
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Secrets selected
  dw $2CD4, $2CD5, $2CE4, $2CE5 ; Stone selected
  dw $30D4, $30D5, $30E4, $30E5 ; Grey (value7): no song learned

BigKeyGFX:
  dw $34D6, $74D6, $34E6, $34E7

BigChestKeyGFX:
  ; Chest key (the compass bit opens big chests, Dungeons/keyblock.asm): the
  ; treasure chest's lid (TreasureChestGFX top tiles $14B/$14C) in the key
  ; gold, on the big key's shaft ($E6/$E7). The old top ($BF) looked like the
  ; big key. Existing tiles only.
  dw $354B, $354C, $34E6, $34E7

MapGFX:
  dw $2936, $2937, $2946, $2947

TreasureChestGFX:
  dw $294B, $294C, $294D, $294E

; Roc's Feather (L1) / Roc's Cape (L2)
JumpFeatherGFX:
  dw $2840, $2841, $3C42, $3C43
  dw $2C40, $2C41, $2C42, $2C43

BookGFX:
	dw $3CA5, $3CA6, $3CD8, $3CD9

BottlesGFX:
  dw $2044, $2045, $2046, $2047 ; Mushroom
	dw $2837, $2838, $2CC3, $2CD3 ; Empty bottle
	dw $24D2, $64D2, $24E2, $24E3 ; Red potion
	dw $3CD2, $7CD2, $3CE2, $3CE3 ; Green potion
	dw $2CD2, $6CD2, $2CE2, $2CE3 ; Blue potion
	dw $2855, $6855, $2C57, $2C5A ; Fairy
	dw $2837, $2838, $2839, $283A ; Bee
	dw $2837, $2838, $2839, $283A ; Good bee
  dw $2837, $2838, $3CF7, $3CF8 ; Magic Bean
  dw $2837, $2838, $3CFB, $3CFC ; Milk Bottle

SomariaGFX:
	dw $24DC, $24DD, $24EC, $24ED

ByrnaGFX:
	dw $2CDC, $2CDD, $2CEC, $2CED

FishingRodGFX:
  dw $2082, $2883, $208B, $288C ; Fishing Rod (F2 brown wood + tan tip/white line)

PortalRodGFX:
  dw $2CF0, $24F1, $30EC, $2539

; formerly Magic Cape
StoneMaskGFX:
  dw $30B4, $30B5, $30C4, $30C5

WolfMaskGFX:
  dw $3086, $7086, $3087, $7087
  dw $3086, $7086, $3087, $7087
  dw $3086, $7086, $3087, $7087
  dw $3086, $7086, $3087, $7087

; Formerly Bombos
ZoraMaskGFX:
  dw $2C88, $6C88, $2C89, $6C89

MirrorGFX:
	dw $2C72, $2C73, $2C62, $2C63 ; Mirror
  dw $2C62, $2C63, $2C72, $2C73 ; Mirror


; =========================================================
;  Collectibles

; vhopppcc cccccccc

QuarterNoteGFX:
  dw $30AA, $306B, $307A, $306A ; Grey: not learned
  dw $2CAA, $2C6B, $2C7A, $2C6A ; Healing: blue
  dw $3CAA, $3C6B, $3C7A, $3C6A ; Storms: green
  dw $24AA, $246B, $247A, $246A ; Soaring: red
  dw $28AA, $286B, $287A, $286A ; Time: ivory/tan, matching the fourth ring
  dw $34AA, $346B, $347A, $346A ; Secrets: gold
  dw $20AA, $206B, $207A, $206A ; Stone: bronze

BananaGFX:
  dw $341E, $341F, $342E, $342F ; Banana

RingGFX:
  dw $3049, $304A, $B049, $B04A ; Gray Ring (unowned)
  dw $249C, $244A, $A449, $A44A ; Power Ring     (Red band + Sword TL $09C)
  dw $2CBF, $2C4A, $AC49, $AC4A ; Armor Ring     (Blue band + Shield TL $0BF)
  dw $24CF, $3C4A, $BC49, $BC4A ; Heart Ring     (Green band + Red Heart TL $0CF)
  dw $28D7, $284A, $A849, $A84A ; Light Ring     (Gold band + Star TL $0D7)
  dw $3529, $344A, $B449, $B44A ; Blast Ring     (Orange/Gold band + Bomb TL $129)
  dw $212A, $204A, $A049, $A04A ; Steadfast Ring (Black/Bronze band + Anchor TL $12A)

PineappleGFX:
  dw $3D7C, $3D7D, $356C, $756C ; Pineapple

RockMeatGFX:
  dw $20D0, $20D1, $20E0, $20E1 ; Rock Meat

SeashellGFX:
  dw $2D06, $2D07, $2D16, $2D17 ; Seashell

HoneycombGFX:
  dw $28F9, $68F9, $28FB, $28FC ; Honeycomb

DekuStickGFX:
  dw $2067, $20F5, $2077, $20F5 ; Deku Stick

; =========================================================
; Equipped Items

PegasusBootsGFX:
  dw $2429, $242A, $242B, $242C ; Pegasus Boots

PowerGloveGFX:
  dw $30DA, $30DB, $30EA, $30EB ; Worn-Out Glove
  dw $28DA, $28DB, $28EA, $28EB ; Power Glove

FlippersGFX:
  dw $2C9A, $2C9B, $2C9D, $2C9E

MoonPearlGFX:
  dw $2433, $2434, $2435, $2436

SwordGFX:
  dw $2C64, $2CCE, $2C75, $EC64 ; level one
  dw $2C64, $2C65, $2C74, $EC8A ; level two (clean crossguard tip, no level digit)
  dw $248A, $2465, $3C74, $EC8A ; level three (clean crossguard tip, no level digit)
  dw $2C8A, $2C65, $2C74, $EC8A ; level four (Master Sword blue, clean crossguard tip)

ShieldGFX:
  dw $2CFD, $6CFD, $2CFE, $6CFE ; baby shield
  dw $2CFF, $6CFF, $2C9F, $6C9F ; island shield
  dw $2C80, $2C81, $2C8D, $2C8E ; mirror shield

TunicGFX:
  dw $3C68, $7C68, $3C78, $7C78 ; green tunic
  dw $2C68, $6C68, $2C78, $6C78 ; blue tunic
  dw $2468, $6468, $2478, $6478 ; red tunic

; Static Text on the Menu

; Page titles fill the 12-cell title handle (row 6, cols 10-21) centred.
SelectItemTXT:                       ; "   ITEMS    "
  dw $2417, $2417, $2417, $2558
  dw $2563, $2554, $255C, $2562
  dw $2417, $2417, $2417, $2417

QuestStatusTXT:                      ; "   QUEST    "
  dw $2417, $2417, $2417, $2560
  dw $2564, $2554, $2562, $2563
  dw $2417, $2417, $2417, $2417

AreaNameTXT:
  dw $243F, $2550, $2561, $2554
  dw $2550, $2417, $255D, $2550
  dw $255C, $2554, $241C, $2430
  dw $2430, $2430, $2430, $2430
  dw $2430, $2430, $2430, $2430

; Items page Row 9 button prompt: "A.Y:Y  X:X  B:EXIT" (18 tiles)
ButtonPromptTXT:
  dw $2550, $256A, $2568, $256B  ; A.Y:
  dw $2568, $2417, $2417, $2567  ; Y  X
  dw $256B, $2567, $2417, $2417  ; :X  
  dw $2551, $256B, $2554, $2567  ; B:EX
  dw $2558, $2563                 ; IT

; Ring box prompts: "A:EQUIP  Y:BACK " (Ring Box state $09 only)
if !MENU_DROP_RING_BOX == 0
RingBoxPromptTXT:
  dw $2550, $256B, $2554, $2560  ; A:EQ
  dw $2564, $2558, $255F, $2417  ; UIP (space)
  dw $2568, $256B, $2551, $2550  ; Y:BA
  dw $2552, $255A, $2417, $2417  ; CK  (spaces)
endif

; New prototype icons use only the audited spare 2bpp tiles; $07F stays blank.
BombchuGFX:
  dw $2C7B,$2C8F,$2CAC,$2CAF
GustJarGFX:
SwitchHookGFX:
  dw $28F2,$2930,$357E,$357F
GaroMaskGFX:
  dw $340D,$340E,$340F,$3425
