; Duo DK — simultaneous co-op
; Cave reclaim (stock HS name entry restored at $1486–$1614):
;   $09D6–$0A36  unused 2P start modes 2–4
;   $0BDA–$0C8E  how-high intro (mode 8 → $0732 skip) + who-died entries
;   $1344–$1395  unused 2P GO (mode $0F) + former mode-$10 slot
;   $1396–$13C9  spawn + mode $10 bridge (always → mode $14)
;   $1E57–$1E8B  end-of-level (Y finish + rivet SCR_OWNER)
;   $0315–$034F  duo_climb_gate (ex 1UP/2UP flasher; call at $02C7 NOP'd)
;   $3715–$371B  duo_climb_lim (ex-"PUSH" message; task NOP'd)
;   $0752–$075B  mode-$0D P2 spin tick (attract table modes 5–7)
;   $0763–$0778  nearest living player (ex attract mode-1 demo)
;   $0918–$0937  duo_pick ($0916 is JR $0938; old 2P start)
;   $1278–$127A  abs, falls into the RET at $127B
;   $21D1–$2207  lose-life / go / lose-promo / P2 move / attract dwell
;   $37E1–$3805  duo_drop_hammer (ex pricing line; task at $0787 NOP'd)
; Cave2 $3F38–$3FA0  elev/conveyor $3F24–$3F37  $3FBA rivet-win copy  Cave3 $3FC9–$4000
;
; Bak RAM is outside the high-score table ($6100–$61A9) and HS scratch
; ($61AA–$61CA). Stock percolate uses $61CA as temp — keep clear.
; Elev ride flag is $6223 (stock used #6398; patched — swapped with mario block).

P2_STATE        equ     $61D0
P1_BAK          equ     $6231
P2_SPR_BAK      equ     $6258
P1_SPR_BAK      equ     $625C
P2_INIT         equ     $6260
P2_DIED         equ     $6261
P2_RAW          equ     $6262
IN_BAK          equ     $6263
P2_PRIMARY      equ     $6265
P2_DEATH        equ     $6266
P2_DTH_CNT      equ     $6267
P2_RIVET_IND    equ     $6268
P1_RIV_BAK      equ     $6269
SCR_BAK         equ     $626A           ; parked #6340 during P2 pass
SCR_OWNER       equ     $626B           ; who earns jump/prize/rivet/bonus
HAM_OWNER       equ     $626C           ; who earns hammer smash (latched at hit)
HAM_SLOT0       equ     $626D           ; PlayerTurnA when hammer 0 grabbed
HAM_SLOT1       equ     $626E           ; PlayerTurnA when hammer 1 grabbed

P2_SPRITE       equ     $6A70
IN0             equ     $7C00
IN1             equ     $7C80
PlayerTurnA     equ     $600D
GameMode2       equ     $600A
InputState      equ     $6010
FrameCounter    equ     $601A
Mario           equ     $6200
MarioAlive      equ     $6200
MarioSprite     equ     $694C
RivetColInd     equ     $6291
Lives           equ     $6228
P2NumLives      equ     $6048
STATE_LEN       equ     $27

; ---------- unused play-table padding (stock zeros) ----------
; Skip how-high SCREEN only (no music). Must set WaitTimerMSB=$A0
; before mode $0A or level-draw ($0C91) can hang.
        org     $0732
duo_skip_howhigh:
        ld      hl,$6009
        ld      (hl),$A0
        inc     l
        ld      (hl),$0A
        ret

; Attract jump-table modes 5–7 unused (cycle is 0–4 only).
; Reclaim for mode-$0D: keep P2 corpse spinning while Mario does #127C.
        org     $0752
duo_death_tick:
        ld      a,(P2_DEATH)
        or      a
        call    nz,duo_p2_spin
        jp      $127C

; Nearest living player by screen X. Dead P2 (state 0) uses the Mario
; block, which is P2 after promote. Tie goes to P2. Barrel ladder
; "walking toward me" still reads P1's stick — no room for P2 input.
        org     $0763
duo_aim_y:
        call    duo_aim_x
        inc     hl
        inc     hl              ; X addr + 2 = Y
        ld      a,(hl)
        ret
duo_aim_x:
        db      $DD,$46,$03     ; ld b,(ix+3) enemy X
        call    duo_pick
        ld      a,(hl)
        ret
duo_spawn_x:
        ld      b,$80           ; oil can / screen center
        call    duo_pick
        ld      a,(hl)
        ret

; B = reference X. HL = chosen player's X address. Preserves C, D, E.
; |dx|==255 while P2 is dead would pick the corpse; screen X never spans that.
        org     $0918
duo_pick:
        push    bc
        ld      c,$FF
        ld      a,(P2_STATE)
        or      a
        jr      z,duo_pick_p1
        ld      a,(P2_STATE+3)
        sub     b
        call    duo_abs
        ld      c,a
duo_pick_p1:
        ld      hl,Mario+3
        ld      a,b
        sub     (hl)
        call    duo_abs
        cp      c
        pop     bc
        ret     c               ; P1 strictly closer
        ld      hl,P2_STATE+3
        ret

; |A|. RET NC falls through the NEG into the stock RET at $127B.
        org     $1278
duo_abs:
        ret     nc
        neg

; How-high tune only. Screen is skipped. Checksum #2441, then $608A=$02
; with $608B=$80 so the tune starts during the mode-$0B dwell and stage
; music takes over after. Do not re-arm every frame.
        org     $3CFE
duo_hh_arm:
        call    $2441
        ld      hl,$8002
        ld      ($608A),hl
        ret

; ---------- how-high screen reclaimed: P2 pass (JR targets stay local) ----------
        org     $0BDA

duo_p1_alive:
        ld      a,(P2_PRIMARY)
        or      a
        jp      nz,duo_back
        ld      a,(P2_DEATH)
        or      a
        jp      nz,duo_back
        ld      a,(P2_STATE)
        or      a
        jp      z,duo_back

        ld      hl,Mario
        ld      de,P1_BAK
        ld      bc,STATE_LEN
        ldir
        ld      hl,MarioSprite
        ld      de,P1_SPR_BAK
        ld      c,$04
        ldir

        ld      hl,P2_STATE
        ld      de,Mario
        ld      c,STATE_LEN
        ldir
        ld      hl,P2_SPR_BAK
        ld      de,MarioSprite
        ld      c,$04
        ldir

        ld      hl,(InputState)
        ld      (IN_BAK),hl
        ld      a,$01
        ld      (PlayerTurnA),a
        call    duo_read_in1
        call    duo_p2_move
        call    $2ED4                   ; expire hammer / restore jump
        call    duo_rivets
        call    $19DA
        call    $1DBD
        ld      hl,$6340
        ld      a,(hl)
        or      a
        call    z,duo_unpark            ; restore P1 pending + SCR_OWNER
duo_keep_sc:
        call    $2808
        xor     a
        ld      (PlayerTurnA),a         ; always P1 after P2 pass
        ld      hl,(IN_BAK)
        ld      (InputState),hl
        ; MarioAlive is only 0 or 1. This block is still P2, so a
        ; cleared alive flag means P2 just died.
        ld      a,(MarioAlive)
        xor     $01
        ld      (P2_DIED),a
        ld      hl,Mario
        ld      de,P2_STATE
        ld      bc,STATE_LEN
        ldir
        ld      hl,MarioSprite
        ld      de,P2_SPR_BAK
        ld      c,$04
        ldir
        call    duo_paint_p2

        ld      hl,P1_BAK
        ld      de,Mario
        ld      c,STATE_LEN
        ldir
        ld      hl,P1_SPR_BAK
        ld      de,MarioSprite
        ld      c,$04
        ldir

        ld      a,(P2_DIED)
        or      a
        jp      duo_p2_finish

; Who-died entries (were $3FBA). A = 0 for P1, 1 for P2.
duo_lose_p1:
        xor     a
        jp      duo_lose_life
duo_lose_p2:
        ld      a,$01
        jp      duo_lose_life

; ---------- unused 2P start modes 2–4 ----------
        org     $09D6

duo_frame:
        ld      a,(GameMode2)
        cp      $0C
        jp      nz,duo_back

        ld      a,(P2_DEATH)
        or      a
        call    nz,duo_p2_spin

        ld      a,(P2_PRIMARY)
        or      a
        jr      z,duo_not_prim
        ld      (PlayerTurnA),a
        call    duo_green_mario
        jr      duo_check_dead
duo_not_prim:
        ld      a,(P2_INIT)
        or      a
        call    z,duo_spawn_p2

duo_check_dead:
        ld      a,(MarioAlive)
        or      a
        jp      nz,duo_p1_alive

        ld      a,(P2_PRIMARY)
        or      a
        jr      nz,duo_surv_die
        ld      a,(P2_STATE)
        or      a
        jr      nz,duo_do_promote
        call    duo_lose_life           ; A is 0: P1 died, P2 already dead
        jr      duo_back
duo_do_promote:
        call    duo_promote
        jr      duo_back

duo_surv_die:
        call    duo_lose_life           ; A is P2_PRIMARY (1)
        xor     a
        ld      (P2_SPRITE),a
duo_back:
        jp      $19C5

duo_init:
        ld      de,$0601
        call    $309F
        xor     a
        ld      (PlayerTurnA),a
        ld      (SCR_OWNER),a
        ld      (P2_PRIMARY),a
        ld      (P2_DEATH),a
        jp      duo_spawn_p2

; ---------- unused 2P GO handoff ($0F) ----------
        org     $1344

; A = P2_DIED, flags from OR A
duo_p2_finish:
        jp      z,duo_back
        ld      a,$03
        ld      ($6088),a
        call    duo_p2_start_death
        jp      duo_back

duo_read_in1:
        ld      a,(IN1)
        ld      b,a
        and     $0F
        ld      c,a
        ld      a,(P2_RAW)
        cpl
        and     b
        and     $10
        rla
        rla
        rla
        or      c
        ld      h,b
        ld      l,a
        ld      (InputState),hl
        ld      a,b
        ld      (P2_RAW),a
        ret

duo_paint_p2:
        ; P2 sprite color $0D — PROM bank clones Mario ($02) with green
        ; clothes (c-2j=$0E, c-2k=$0B; donkeykonghacks.net hacking5).
        ; Not $00–$06: those v-5e codes paint girders/background.
        ; Not $0F: stock black covers above Kong's ladder (#0FB5).
        ld      a,$0D
        ld      (P2_SPR_BAK+2),a
        ld      (P2_STATE+8),a
duo_paint_raw:
        ; Death/halo/spin: keep bak color (P1 corpse stays red).
        ld      hl,P2_SPR_BAK
        ld      de,P2_SPRITE
        ld      c,$04
        ldir
        ret

duo_in_primary:
        ; Only remap to IN1 during active play. After GO / name entry,
        ; P2_PRIMARY may still be set; IN1 bit6 soft-resets the game.
        ld      a,(GameMode2)
        cp      $0C
        ld      a,(IN0)
        ret     nz
        ld      a,(P2_PRIMARY)
        dec     a
        ld      a,(IN0)
        ret     nz
        ld      a,(IN1)
        ret

; ---------- unused 2P GO modes $11–$13 ----------
; Former mode-$10 slot ($138F–$1395) absorbed into GO1 for paint color lock.
        org     $1396

duo_spawn_p2:
        ld      hl,Mario
        ld      de,P2_STATE
        ld      bc,STATE_LEN
        ldir
        ; Same start tile as P1 (no X offset — elevators kill a shifted spawn).
        ld      a,$01
        ld      (P2_STATE),a
        ld      (P2_INIT),a
        ld      hl,MarioSprite
        ld      de,P2_SPR_BAK
        ld      c,$04
        ldir
        jr      duo_paint_p2

; Mode $10: always → mode $14 (team HS check). Jump table patched to here.
duo_mode10:
        rst     $18
        ld      a,$14
        ld      (GameMode2),a
        ret

; A = SCR_OWNER. Snap Mario's tile, hide P2, enter mode $16.
; Rivets face Pauline later, from the ending at $180F.
duo_eol_own:
        jp      duo_eol_own_ex
duo_eol_go:
        xor     a
        ld      (P2_SPRITE),a
        ld      a,$16
        ld      (GameMode2),a
        pop     hl
        ret

; ---------- dead attract coin digits — 1UP + 2UP + press-start HUD ----------
; Starts at $07A3 (stock coin-digit tail). Fits draw + duo_ps_clear exactly to $07C3.
        org     $07A3
duo_draw_1up2up:
        ld      hl,$7740
        ld      a,$01
        call    duo_plot_up
        ld      hl,$74E0
        ld      a,$02
duo_plot_up:
        ld      (hl),a
        ld      a,l
        sub     $20
        ld      l,a
        ld      (hl),$25
        sub     $20              ; A still holds L after ld (hl),n
        ld      l,a
        ld      (hl),$20
        ret

; Press-start: clear then HUD (tail-call so $0798 RET returns to $08BD)
duo_ps_clear:
        call    $0874
        jp      $0798

; 1UP entry is JP at $0A4D; $0A50–$0A55 holds green (was pad NOPs + old JP).
        org     $0A50
duo_green_mario:
        ld      a,$0D
        ld      (Mario+8),a
        ret

; ---------- former 1UP body — stage P2 sprite into cutscene ----------
; duo_copy4 skips the copy when P2 already lives in the Mario block.
        org     $0A56
duo_eol_p2_win:
        ld      hl,P2_SPR_BAK
        ld      de,MarioSprite
        call    duo_copy4
        jp      duo_eol_p2_a

; ---------- cave8 — Mario faces center when a board is cleared ----------
        org     $3704
duo_eol_p2_a:
        ld      a,$01
duo_eol_own_ex:
        ld      (SCR_OWNER),a
        ld      a,(MarioSprite)
        cpl
        and     $80
        ld      (MarioSprite+1),a
        jp      duo_eol_go

; Rivet clear only. $180F jumps here; A is not live. $6203 is the winner's
; X (duo_copy4 already stored P2). Bit 7 set = right half. Head $10/$90,
; ending pose $13/$93, then back to the stock timer at $1814.
; #34CF AND #06 only reads spawn offsets 0,2,4,6.
        org     $3ACC
duo_face_win2:
        ld      a,(Mario+3)
        cpl
        and     $80
        jr      duo_face_win3

        org     $3ADC
duo_face_win3:
        or      $10
        ld      ($6901),a
        jp      duo_face_body

; Broken-ladder ceiling compare. A = ladder top ($621C). Carry if Mario
; is still below the top. "PUSH" message ($3715); task NOP'd at $08C1.
        org     $3715
duo_climb_lim:
        sub     $13
        ld      hl,$6205
        cp      (hl)
        ret

; Pie-factory retractable ladders ($6280 / $6288). All the way up (status 0)
; climbs the whole ladder. Any other position uses the broken-ladder ceiling
; ($621C-$13), about halfway from the bottom. 1UP/2UP flasher reclaimed.
; Carry set = do not climb. Carry clear = caller falls into #1D8A.
        org     $0315
duo_climb_gate:
        ld      a,($6227)
        cp      $02
        jr      nz,duo_cg_stock
        ld      a,($6203)
        or      $03
        res     2,a
        cp      $23
        jr      z,duo_cg_left
        cp      $DB
        jr      nz,duo_cg_stock
        ld      a,($6288)
        jr      duo_cg_st
duo_cg_left:
        ld      a,($6280)
duo_cg_st:
        or      a
        jr      nz,duo_cg_clamp
duo_cg_allow:
        and     a
        ret
duo_cg_stock:
        ld      a,($621A)
        and     a
        jr      z,duo_cg_allow
duo_cg_clamp:
        ld      a,($621C)
        call    duo_climb_lim
        jr      c,duo_cg_allow
duo_cg_block:
        scf
        ret

; Freed by the climb-gate fall-throughs. Body tile, then the stock
; rivet-ending timer at $1814.
        org     $0348
duo_face_body:
        xor     $03
        ld      ($6905),a
        jp      $1814

; Rivets: Pauline faces the living player closer to the top (smaller Y).
; Tie goes to P2. Replaces stock $04BE–$0513 (help writer at $0514 stays).
; C is the girl timer, DE is $20. Bit 6 of C clear skips the HELP text.
        org     $04BE
duo_rivet_face:
        ld      a,$10
        ld      hl,$7623
        call    $0514
        ld      hl,$7583
        call    $0514
        call    duo_pauline_x
        cp      $80
        sbc     a,a
        and     $80
        ld      b,a
        bit     6,c
        jr      z,duo_face_spr
        ld      hl,$7583
        ld      a,$EF
        bit     7,b
        jr      z,duo_face_help
        ld      hl,$7623
        ld      a,$DF
duo_face_help:
        call    $0514
duo_face_spr:
        ld      hl,$6901
        ld      a,(hl)
        and     $7F
        or      b
        ld      (hl),a
        ld      l,$05
        ld      a,(hl)
        and     $7F
        or      b
        ld      (hl),a
        jp      $04AC

; A = X of the player closer to the top. Preserves BC, DE.
duo_pauline_x:
        ld      a,(P2_STATE)
        or      a
        jr      z,duo_px_p1
        ld      hl,P2_STATE+5
        ld      a,(Mario+5)
        cp      (hl)
        jr      c,duo_px_p1
        dec     l
        dec     l
        ld      a,(hl)
        ret
duo_px_p1:
        ld      a,(Mario+3)
        ret

; ---------- full DUO KONG logo $3D08–$3D6B; stock init table $3D9C ----------
; Title helpers fit $3D6C–$3D9B only (48 bytes).
        org     $3D6C

duo_team_draw:
        ld      hl,$60BB
        db      $DD,$21,$61,$76
        ld      de,$FFE0
        ld      b,$04
        jp      $058B

duo_arm_score:
        ld      ($6340),a
        push    af
        ld      a,(PlayerTurnA)
        ld      (SCR_OWNER),a
        pop     af
        ret

duo_unpark:
        ld      a,(SCR_BAK)
        ld      (hl),a
        or      a
        ret     z
        xor     a
        ld      (SCR_OWNER),a
        ret

duo_eol_y:
        bit     7,b
        jr      nz,duo_eol_ge
        cp      $51
        ret
duo_eol_ge:
        cp      $31
        ret

; ---------- how-high / button msgs (skipped) — score + hammer ----------
        org     $36CC

duo_score_now:
        ld      a,($6342)
        rrca
        jr      c,duo_score_go
        and     $03
        jr      z,duo_score_go
        ld      a,(HAM_OWNER)
        ld      (SCR_OWNER),a
duo_score_go:
        jp      duo_score_finish

; Tag owner at grab. Use PlayerTurnA|P2_PRIMARY so solo-P2 still
; credits P2 even if PlayerTurnA was left at 0. Hit must NOT use B —
; #286F clobbers B before $2840, so bit0,B picked the wrong slot.
duo_ham_grab0:
        db      $DD,$36,$01,$01
        ld      hl,HAM_SLOT0
        jr      duo_ham_tag
duo_ham_grab1:
        db      $DD,$36,$11,$01
        ld      hl,HAM_SLOT1
duo_ham_tag:
        ld      a,(P2_PRIMARY)
        ld      b,a
        ld      a,(PlayerTurnA)
        or      b
        ld      (hl),a
        ld      (HAM_OWNER),a
        ret

; Conveyor stub relocated from $3FC0. Must end before $3704 —
; duo_eol_p2_a lives there, and an overlap turns the rivet win into a RET.
duo_ladder_spr:
        ld      hl,MarioSprite+1
        ld      (hl),$03
        inc     l
        inc     l
        ret

; ---------- end-of-level ($1E57–$1E8B; climb lim moved off) ----------
; Non-rivet: living P2 Y first (last-frame), then Mario. Rivets: finisher is
; who cleared the last rivet — latched in SCR_OWNER by duo_arm_score at #1AAC.
; EOL runs on the P1 pass ($19B9) before P2 ($19C2), so when P2 took the last
; rivet, SCR_OWNER stays 1 into the next frame's check. duo_copy4 stages
; P2_SPR_BAK, unless P2_PRIMARY is set — then that bak is P1's corpse and
; the live Mario block is already the winner.
        org     $1E57
duo_eol:
        ld      a,($6227)
        bit     2,a
        jr      nz,duo_eol_rivets
        rrca
        ld      b,a
        ld      a,(P2_STATE)
        or      a
        jr      z,duo_eol_mario
        ld      a,(P2_STATE+5)
        call    duo_eol_y
        jp      c,duo_eol_p2_win
duo_eol_mario:
        ld      a,($6205)
        call    duo_eol_y
        ret     nc
        jr      duo_eol_as_pri
duo_eol_rivets:
        ld      a,($6290)
        or      a
        ret     nz
        ld      a,(SCR_OWNER)
        or      a
        jp      nz,duo_eol_p2_win
duo_eol_as_pri:
        ld      a,(P2_PRIMARY)
        jp      duo_eol_own

; ---------- unused TM stub — P2 elev + conveyor ride ----------
        org     $3F24
duo_p2_move_tail:
        call    $1F46
        ld      a,($6227)
        cp      $03
        jr      nz,duo_p2_conv
        ld      a,(FrameCounter)
        rrca
        call    nc,$2745
duo_p2_conv:
        jp      $2AD3

; ---------- pricing line $37E1–$3805 (task $0787 NOP'd) ----------
; A = player who just died (0 = P1, 1 = P2). A resting hammer has +01 clear
; even when its slot byte is still 0, so owner match alone must not hide it.
        org     $37E1
duo_drop_hammer:
        ld      c,a
        ld      hl,HAM_SLOT0
        ld      de,$6681
        call    duo_drop_one
        inc     hl
        ld      de,$6691
duo_drop_one:
        ld      a,(hl)
        cp      c
        ret     nz
        ld      a,(de)
        or      a
        ret     z
        xor     a
        ld      (de),a
        dec     e
        ld      (de),a
        ld      a,e
        and     $10
        rrca
        rrca
        add     a,$18
        ld      e,a
        ld      d,$6A
        xor     a
        ld      (de),a
        ret

; #051C returns with B = 1..3 (high-score compare). The points sprite
; at #1E3B stores B as its tile, so a bare jump there draws a Mario.
        org     $3806
duo_score_finish:
        push    bc
        ld      a,e
        call    $051C
        pop     bc
        ret

; ---------- $3FBA: stage the rivet winner (lose entries live in the HH cave) ----------
; HL = source sprite, DE = MarioSprite. P2 primary: bak is P1's corpse and
; the Mario block is already green P2, so leave both alone. Otherwise copy
; P2's sprite (color survives #18EE) and P2's X into $6203 (which side
; they meet Pauline on).
        org     $3FBA
duo_copy4:
        ld      a,(P2_PRIMARY)
        or      a
        ret     nz
        ld      a,(hl)
        ld      (Mario+3),a
        ld      bc,$0004
        ldir
        ret

; ---------- cave 2 (after elev/conveyor tail) ----------
        org     $3F38

duo_promote:
        call    duo_lose_promo          ; last life: skip swap, start P2 corpse
        ld      hl,MarioSprite
        ld      de,P2_SPR_BAK
        ld      bc,$0004
        ldir
        ld      hl,P2_STATE
        ld      de,Mario
        ld      bc,STATE_LEN
        ldir
        call    duo_green_mario
        call    $1DA6
        ld      a,$01
        ld      (P2_PRIMARY),a
        ld      a,$03
        ld      ($6088),a
        jr      duo_p2_corpse_anim

duo_p2_start_death:
        call    duo_lose_p2             ; mario block is P1 again; dead player is P2
duo_p2_corpse_anim:
        ld      hl,P2_SPR_BAK+1
        ld      a,$F0
        rl      (hl)
        rra
        ld      (hl),a
        ld      hl,P2_DEATH
        ld      (hl),$01
        inc     l
        ld      (hl),$0D
        xor     a
        ld      (P2_STATE),a
        jp      duo_paint_raw

duo_set_halo:
        ld      hl,P2_SPR_BAK+1
        ld      a,$F4
        rl      (hl)
        rra
        ld      (hl),a
        jp      duo_paint_raw

duo_rivets:
        ld      de,P2_RIVET_IND
        ld      hl,RivetColInd
        ld      a,(hl)
        push    af
        ld      a,(de)
        ld      (hl),a
        call    $1A33
        ld      hl,RivetColInd
        ld      a,(hl)
        ld      (de),a
        pop     af
        ld      (hl),a
        ret

; ---------- cave 3 ($3FC9; $3FC8 belongs to duo_copy4) ----------
        org     $3FC9

duo_lives_draw:
        ld      de,$0601
        jp      $309F

duo_p2_spin:
        ld      a,(FrameCounter)
        and     $07
        ret     nz
        ld      hl,P2_DTH_CNT
        dec     (hl)
        jr      nz,duo_spin_anim
        ld      hl,P2_DEATH
        ld      a,(hl)
        cp      $02
        jr      z,duo_spin_vanish
        ld      (hl),$02
        inc     l
        ld      (hl),$18
        jr      duo_set_halo
duo_spin_vanish:
        xor     a
        ld      (hl),a
        ld      (P2_SPRITE),a
        ret
duo_spin_anim:
        ld      a,(P2_DEATH)
        cp      $02
        ret     z
        ld      hl,P2_SPR_BAK+1
        ld      a,(hl)
        xor     $01
        ld      (hl),a
        jp      duo_paint_raw

; ---------- cave 4 ----------
        org     $21D1

; Shared lives: DEC; on 0 force MarioAlive clear so #19C5 → mode $0D → #12F2 GO.
; A on entry is who died (0 P1, 1 P2). Both-dead and P2-primary already
; have that in A. Promote and the P2 pass do not — they use duo_lose_p1/p2.
; Last life from promote: abort swap, still start P2 corpse (both animate).
; Mode $0D ticks P2 spin via duo_death_tick ($0752).
duo_park_score:
        ld      hl,$6340
        ld      a,(hl)
        ld      (SCR_BAK),a
        ld      (hl),$00
        ret

duo_lose_life:
        call    duo_drop_hammer
        ld      hl,Lives
        dec     (hl)
        jp      nz,duo_lives_draw
        xor     a
        ld      (MarioAlive),a
        ret

; Promote only: on last life POP body, start P2 corpse, RET to grandparent.
duo_lose_promo:
        call    duo_lose_p1             ; A was P2_STATE (nonzero); P1 is who died
        ld      a,(Lives)
        or      a
        ret     nz
        pop     hl
        jp      duo_p2_corpse_anim

duo_p2_move:
        call    duo_park_score
        call    $1AC3
        call    $2A85
        jp      duo_p2_move_tail

; Attract HS dwell (was $0758; room taken by duo_death_tick).
duo_attract_wait:
        rst     $18
        jp      $07C6
