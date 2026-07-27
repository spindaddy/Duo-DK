; Duo DK — simultaneous co-op
; Cave reclaim (stock HS name entry restored at $1486–$1614):
;   $09D6–$0A36  unused 2P start modes 2–4
;   $0BDA–$0C90  how-high intro (mode 8 → $0732 skip)
;   $1344–$1395  unused 2P GO (mode $0F) + former mode-$10 slot
;   $1396–$13C9  spawn + mode $10 bridge (always → mode $14)
;   $1E57–$1E8B  end-of-level (Y finish + rivet SCR_OWNER)
;   $3715–$371B  duo_climb_lim (ex-"PUSH" message; task NOP'd)
;   $0752–$075B  mode-$0D P2 spin tick (attract table modes 5–7)
;   $21D1–$2207  lose-life / go / lose-promo / P2 move / attract dwell
; Cave2 $3F38–$3FA0  elev/conveyor $3F24–$3F37  $3FBA–$3FBF cyan  Cave3 $3FC8–$4000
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

; After level-draw checksum (#2441): one-shot how-high arm.
; Level draw already wrote stage BGM into $6089; stock $608B=$03 is burned
; by NMIs before the sound CPU latches $02, then BGM replaces it (silence).
; Arm once here with $608B=$80 — long enough to start the tune during the
; mode-$0B dwell, short enough that $6089 BGM resumes before a restart.
; Do NOT re-arm every frame (that caused triple play). Mode $0B stays #123C.
; Free hole after PRESS START ($3CF0–$3CFD); logo starts $3D08.
        org     $3CFE
duo_hh_arm:
        call    $2441
        ld      hl,$8002
        ld      ($608A),hl
        ret

; ---------- how-high reclaim: P2 pass (JR targets stay local) ----------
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
        ld      (P2_DIED),a
        ld      hl,(IN_BAK)
        ld      (InputState),hl

        ld      a,(MarioAlive)
        or      a
        jr      nz,duo_p2_ok
        inc     a
        ld      (P2_DIED),a
duo_p2_ok:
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
        call    duo_cyan_mario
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
        call    duo_lose_life
        jr      duo_back
duo_do_promote:
        call    duo_promote
        jr      duo_back

duo_surv_die:
        call    duo_lose_life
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
        ; P2 sprite color $09 (stock bank). One attribute picks all
        ; four pens — cannot recolor overalls alone without PROM edits.
        ld      a,$09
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

; A = SCR_OWNER. Face Pauline, hide P2, enter mode $16.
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

; ---------- former 1UP body — stage P2 sprite into cutscene ----------
        org     $0A56
duo_eol_p2_win:
        ld      hl,P2_SPR_BAK
        ld      de,MarioSprite
        call    duo_copy4
        jp      duo_eol_p2_a

; ---------- how-high tail — 4-byte copy ----------
        org     $0C8A
duo_copy4:
        ld      bc,$0004
        ldir
        ret

; ---------- cave8 free — face Pauline ----------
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

; Pie-factory climb-limit tail (called from #1D76). Reclaims unused
; "PUSH" message at $3715 (task #030C NOP'd at $08C1).
        org     $3715
duo_climb_lim:
        sub     $13
        ld      hl,$6205
        cp      (hl)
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
        push    bc
        ld      a,($6342)
        rrca
        jr      c,duo_score_go
        and     $03
        jr      z,duo_score_go
        ld      a,(HAM_OWNER)
        ld      (SCR_OWNER),a
duo_score_go:
        ld      a,e
        call    $051C
        pop     bc
        ret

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
duo_ham_hit:
        ld      ($6350),a
        ret

; ---------- end-of-level ($1E57–$1E8B; climb lim moved off) ----------
; Non-rivet: living P2 Y first (last-frame), then Mario. Rivets: finisher is
; who cleared the last rivet — latched in SCR_OWNER by duo_arm_score at #1AAC.
; EOL runs on the P1 pass ($19B9) before P2 ($19C2), so when P2 took the last
; rivet, SCR_OWNER stays 1 into the next frame's check; stage P2_SPR_BAK.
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

; ---------- unused NOPs after pie-factory ladder patch ----------
        org     $3FBA
duo_cyan_mario:
        ld      a,$09
        ld      (Mario+8),a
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
        call    duo_cyan_mario
        call    $1DA6
        ld      a,$01
        ld      (P2_PRIMARY),a
        ld      a,$03
        ld      ($6088),a
        jr      duo_p2_corpse_anim

duo_p2_start_death:
        call    duo_lose_life           ; last life: also zeros MarioAlive → both die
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

; ---------- cave 3 ----------
        org     $3FC8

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
        jp      duo_set_halo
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
; Last life from promote: abort swap, still start P2 corpse (both animate).
; Mode $0D ticks P2 spin via duo_death_tick ($0752).
duo_park_score:
        ld      hl,$6340
        ld      a,(hl)
        ld      (SCR_BAK),a
        ld      (hl),$00
        ret

duo_lose_life:
        ld      hl,Lives
        dec     (hl)
        jr      z,duo_go
        jp      duo_lives_draw

; Last life: Lives already 0 from DEC; force Mario dead for mode $0D.
duo_go:
        xor     a
        ld      (MarioAlive),a
        ret

; Promote only: on last life POP body, start P2 corpse, RET to grandparent.
duo_lose_promo:
        call    duo_lose_life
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
