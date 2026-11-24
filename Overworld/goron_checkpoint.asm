; File-load routing shares the native Module05 entry: M8/X8, DB/DP unchanged.
; Prepared Goron File2 selector07 is one-shot: Save & Quit persists House00.
; The original factory SRAM repeats the outside start until that first save.
!GoronCheckpoint_CacheRoom = $0151 ; Native cached-exit room; no entrance owns it

LoadCheckpointOrWorld:
{
  JSL Boat_ResetSession
  JSL ItemBindings_AdapterReset         ; volatile latch/cursor; preserves A/P
  JSL ItemBindings_RestoreY             ; saved Y back in $0202; preserves A/P
  if !SPECIAL_OVERWORLD_NATIVE == 1
    JSL Lyra_TailEvent_MigrateSave
  endif
  ; Finale state is WRAM only: a new file load starts the Kydreeok/Ganondorf fight clean.
  ; STZ leaves A/N/Z alone (Module05 branches on them).
  STZ.w GanondorfFight
  STZ.w BossReinject
  STZ.w FinaleBeat
if !ENABLE_D3_PRISON_SEQUENCE == 1
  if defined("D3_PRISON_ASM_LINKED")
    if !DISABLE_DUNGEON == 0
      JSL D3Prison_ShouldResumeCell : BCC .not_captured
        ; Preserve the outdoor return cache and bypass the house/mountain chooser.
        ; The common entrance-loader hook supplies the full cell profile before
        ; any room drawing. Do not use saved Spawn_Prison, which points at room80.
        LDA.b #$01 : STA.w $010A
        LDA.b #$32 : STA.w $010E
        STZ.w $010F
        STZ.w $04AA
        STZ.w $04AB
        JML $028208 ; LoadUnderworldRoomRebuildHUD -> Module06 loader
      .not_captured
      JSL D3Prison_ShouldResumeHall : BCC .not_pending
        ; A death/load with the blade but before arrest resumes in the hall.
        ; Entrance28 is room56's normal south entrance; retain the blade/pending
        ; flag so the same hall scene runs, never silently confiscate on load.
        LDA.b #$01 : STA.w $010A
        LDA.b #$28 : STA.w $010E
        STZ.w $010F : STZ.w $04AA : STZ.w $04AB
        JML $028208
      .not_pending
    endif
  endif
  ; Spawn_Prison is a saved selector, not an entrance number. Its vanilla
  ; record still names room80. Only an unfinished capture owns entrance32.
  ; Legacy/escaped selector02 saves migrate to the same normal checkpoint
  ; used by PrisonEscape_CheckAndComplete; do not replay their capture.
  LDA.l SpawnPoint : CMP.b #!Spawn_Prison : BNE .not_prison
  LDA.l CastleAmbushFlags
  AND.b #(!CastleAmbush_HasBeenCaptured|!CastleAmbush_HasEscaped)
  CMP.b #!CastleAmbush_HasBeenCaptured : BEQ .captured_prison
    LDA.b #!Spawn_Sanctuary : STA.l SpawnPoint
    BRA .not_prison
  .captured_prison
    LDA.b #$32 : STA.w $010E
    STZ.w $010F
    LDA.b #$01 : STA.w $010A ; Skip recaching a nonexistent overworld exit
    STZ.w $04AA : STZ.w $04AB ; Select EntranceData, not SpawnPointData
    ; Reuse the native HUD and Module06 loader. The hook is a JML, so the
    ; existing Module05 long return stays on the stack unchanged.
    JML $028208 ; LoadUnderworldRoomRebuildHUD
  .not_prison
endif
  LDA.l SpawnPoint : CMP.b #!Spawn_GoronCheckpoint : BNE .legacy
    ; Consume even a malformed marker before the seven-record spawn arrays.
    LDA.b #!Spawn_LinksHouse : STA.l SpawnPoint
    LDA.l GameState : CMP.b #$02 : BNE .legacy
    LDA.l SavedWorld : BNE .legacy
    LDA.l FollowerId : BNE .legacy ; No follower can be relocated by this checkpoint
    BRA .checkpoint
  .legacy
    ; Preserve the original policy's A/N/Z for Module05's BEQ at028196.
    JSL LoadDarkWorldIntro
    JML AbyssSpawnMenu_Check

  .checkpoint
    ; Same HUD calls as native Module05's outdoor branch at02819C.
    JSL $0DE395 ; SearchForEquippedItem_long
    JSL $0DFA6C ; RebuildHUD_long2
    JSL $0DDD32 ; UpdateEquippedItem_long

    ; The normal Module08 loader consumes the full native exit cache. Keep
    ; position, scroll, tilemap origin and camera triggers in one record.
    PHP
    REP #$20
    LDX.b #$30
    .copy
      LDA.l GoronCheckpoint_Cache, X : STA.l $7EC140, X
    DEX #2 : BPL .copy
    STZ.w $0696
    STZ.w $0698
    LDA.w #!GoronCheckpoint_CacheRoom : STA.b $A0
    PLP

    STZ.w $010A
    STZ.w $04AA
    LDA.b #$80 : STA.b $13
    STZ.b $9B
    STZ.b $11
    STZ.b $B0
    LDA.b #$08 : STA.b $10
    ; JML added no return frame: return directly to Module05's long caller.
    RTL
}

; Native cached-exit image, consumed by $02E5D4. Public-side floor east of
; the Goron on large area36; keep the ordinary room98 exit unchanged.
; Scroll = position -120/-80; triggers = position +7/+31. Bounds come from
; area's Pool tables and are recomputed by NewOverworld_SetCameraBounds.
; AA1/AA2=20/62; AA3 is overwritten from7EFCC0,36 by02AB0D before GFX use.
; Zero modifiers initialize fresh camera-stripe progress, like SwordWarp_Cache.
GoronCheckpoint_Cache:
  dw $0036, $0016               ; Area, main/subscreen
  dw $0DD8, $0CA8               ; Scroll Y/X
  dw $0E28, $0D20               ; Link Y/X
  dw $0036, $0E94               ; Area, tilemap origin
  dw $0E47, $0D27               ; Camera triggers Y/X
  dw $0C00, $0F1E, $0C00, $0F00 ; Camera bounds0600-0606
  dw $0B20, $1000, $0B00, $1000 ; Camera bounds0610-0616
  dw $2000, $0062               ; Graphics bytes0AA0-0AA3
  dw $0000                      ; Unused cache word
  dw $0000, $0000, $0000, $0000 ; Fresh scroll modifiers
assert pc()-GoronCheckpoint_Cache == $32
