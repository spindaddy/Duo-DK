; Duo DK — simultaneous co-op
; Cave1 $1486–$1615  Cave2 $3F30–$3FA0  Cave3 $3FC8–$4000
; Cave4 $21D1–$2207 (former attract demo input)
;
; Bak RAM is outside the high-score table ($6100–$61A9) and HS scratch.

        org     $1486

; Persistent P2 mario block (survives level clear; past HS scratch $61C9)
P2_STATE        equ     $61CA
; Per-frame P1 save + flags (unused hole before object RAM $6280)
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
SCR_BAK         equ     $626A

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

STATE_LEN       equ     $27

duo_init:
        ld      de,$0601
        call    $309F
        xor     a
        ld      (PlayerTurnA),a
        ld      (P2_PRIMARY),a
        ld      (P2_DEATH),a
        jp      duo_spawn_p2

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
        ld      a,$0D
        ld      (MarioSprite+2),a
        jr      duo_check_dead
duo_not_prim:
        ld      a,(P2_INIT)
        or      a
        call    z,duo_spawn_p2

duo_check_dead:
        ld      a,(MarioAlive)
        or      a
        jr      nz,duo_p1_alive

        ld      a,(P2_PRIMARY)
        or      a
        jr      nz,duo_surv_die
        ld      a,(P2_STATE)
        or      a
        jr      nz,duo_do_promote
        call    duo_both_dead
        jp      duo_back
duo_do_promote:
        call    duo_promote
        jp      duo_back

duo_surv_die:
        call    duo_both_dead
        xor     a
        ld      (P2_SPRITE),a
        jp      duo_back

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
        ld      bc,STATE_LEN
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
        call    duo_rivets
        call    $19DA
        call    $1DBD
        ld      hl,$6340
        xor     a
        cp      (hl)
        jr      nz,duo_keep_sc
        ld      a,(SCR_BAK)
        ld      (hl),a
duo_keep_sc:
        call    $2808
        xor     a
        ld      (PlayerTurnA),a
        ld      (P2_DIED),a
        ld      hl,(IN_BAK)
        ld      (InputState),hl

        ld      a,(MarioAlive)
        or      a
        jr      nz,duo_p2_ok
        ld      a,$01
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
        ld      a,$0D
        ld      (P2_SPR_BAK+2),a
        call    duo_paint_p2

        ld      hl,P1_BAK
        ld      de,Mario
        ld      bc,STATE_LEN
        ldir
        ld      hl,P1_SPR_BAK
        ld      de,MarioSprite
        ld      c,$04
        ldir

        ld      a,(P2_DIED)
        or      a
        jr      z,duo_back
        ld      a,$03
        ld      ($6088),a
        call    duo_p2_start_death

duo_back:
        jp      $19C5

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
        ld      hl,P2_SPR_BAK
        ld      de,P2_SPRITE
        ld      c,$04
        ldir
        ret

duo_in_primary:
        ld      a,(P2_PRIMARY)
        dec     a
        ld      a,(IN0)
        ret     nz
        ld      a,(IN1)
        ret

duo_spawn_p2:
        ld      hl,Mario
        ld      de,P2_STATE
        ld      bc,STATE_LEN
        ldir
        ld      a,(P2_STATE+3)
        add     a,$18
        ld      (P2_STATE+3),a
        ld      a,$01
        ld      (P2_STATE),a
        ld      (P2_INIT),a
        ld      hl,MarioSprite
        ld      de,P2_SPR_BAK
        ld      c,$04
        ldir
        ld      a,(P2_STATE+3)
        ld      (P2_SPR_BAK),a
        ld      a,$0D
        ld      (P2_SPR_BAK+2),a
        jr      duo_paint_p2

duo_score_now:
        push    bc
        ld      a,e
        call    $051C
        pop     bc
        ret

; ---------- cave 2 ----------
        org     $3F30

duo_promote:
        call    duo_lose_life
        ld      hl,MarioSprite
        ld      de,P2_SPR_BAK
        ld      bc,$0004
        ldir
        ld      hl,P2_STATE
        ld      de,Mario
        ld      bc,STATE_LEN
        ldir
        call    $1DA6
        ld      a,$0D
        ld      (MarioSprite+2),a
        ld      a,$01
        ld      (P2_PRIMARY),a
        ld      a,$03
        ld      ($6088),a
        jr      duo_p2_corpse_anim

duo_p2_start_death:
        call    duo_lose_life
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
        jp      duo_paint_p2

; Stock $12CB halo (F4 + rotate)
duo_set_halo:
        ld      hl,P2_SPR_BAK+1
        ld      a,$F4
        rl      (hl)
        rra
        ld      (hl),a
        jp      duo_paint_p2

duo_rivets:
        ld      a,(RivetColInd)
        ld      (P1_RIV_BAK),a
        ld      a,(P2_RIVET_IND)
        ld      (RivetColInd),a
        call    $1A33
        ld      a,(RivetColInd)
        ld      (P2_RIVET_IND),a
        ld      a,(P1_RIV_BAK)
        ld      (RivetColInd),a
        ret

; ---------- cave 3 ----------
        org     $3FC8

; Redraw extra-life icons (task 6, param 1 = lives-1 like stock)
duo_lives_draw:
        ld      de,$0601
        jp      $309F

; Spin → F4 halo hold → vanish (full anim, including flicker)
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
        jp      duo_paint_p2

; ---------- cave 4: attract demo reclaimed ----------
        org     $21D1

; Last player(s) dead: burn an extra if any, else force 0 → stock game over
duo_both_dead:
        ld      a,(Lives)
        cp      $02
        jp      nc,duo_lose_life
        xor     a
        ld      (Lives),a
        ld      ($6040),a
        ret

duo_park_score:
        ld      hl,$6340
        ld      a,(hl)
        ld      (SCR_BAK),a
        ld      (hl),$00
        ret

; Burn one extra life (lives >= 2). At 0 extras, leave counter alone.
duo_lose_life:
        ld      hl,Lives
        ld      a,(hl)
        cp      $02
        ret     c
        dec     (hl)
        ld      a,(hl)
        ld      ($6040),a
        jp      duo_lives_draw

duo_p2_move:
        call    duo_park_score
        call    $1AC3
        call    $2A85
        jp      $1F46
