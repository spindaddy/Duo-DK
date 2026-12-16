#!/usr/bin/env python3
"""
Duo DK PCB build
  1) Verify original dkong program CRC (round-trip identity)
  2) Assemble src/duodk.asm into reclaimed ROM caves
  3) Apply hooks + co-op convenience patches (stock HS name entry kept)
  4) Emit 4x 2532 images, MAME zip, IPS, arcade package, MiSTer MRA/zip,
     and Braze pack (27256 drop-in + 4x2532 fallback)
"""

from __future__ import annotations

import binascii
import hashlib
import io
import re
import shutil
import struct
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from z80asm import AsmError, assemble  # noqa: E402

# Official Braze DK HS kit EPROM (27256) — hosted for kit owners; CRC matches MAME dkonghs.
BRAZE_DK12_URL = "https://www.brasington.org/arcade/download/dk_12.bin"
BRAZE_DK12_CRC32 = 0x2DD82C1D
BRAZE_DK12_SHA1 = "d5e28962a784b1f9169d248f0f416748ab7b5315"

# MAME braze_decrypt_rom bit order (dkong.cpp): PCB data/address line swap, not a cipher.
_BRAZE_DATA_BITS = (1, 4, 5, 7, 6, 0, 3, 2)
_BRAZE_ADDR_BITS = (7, 2, 3, 1, 0, 6, 4, 5)

CHIPS = [
    ("c_5et_g.bin", 0x0000),  # 2-board 5E / 4-board 5F
    ("c_5ct_g.bin", 0x1000),  # 2-board 5C / 4-board 5G
    ("c_5bt_g.bin", 0x2000),  # 2-board 5B / 4-board 5H
    ("c_5at_g.bin", 0x3000),  # 2-board 5A / 4-board 5K
]
OTHER_ROM_NAMES = [
    "c-2j.bpr",
    "c-2k.bpr",
    "l_4m_b.bin",
    "l_4n_b.bin",
    "l_4r_b.bin",
    "l_4s_b.bin",
    "s_3i_b.bin",
    "s_3j_b.bin",
    "v-5e.bpr",
    "v_3pt.bin",
    "v_5h_b.bin",
]

# P2 Jumpman sprite attribute (see duo_paint_p2 / duo_green_mario).
# Cloned from Mario attr $02 with clothes pen set to hacking5 green.
# Must be $07+ — v-5e.bpr only uses color codes $00–$06 (girders/bg).
# Must not be $0F: that slot is the opaque black used by the three
# 16x16 covers above Kong's ladder (#0FB5) and the elevator caps.
P2_SPRITE_COLOR = 0x0D
MARIO_SPRITE_COLOR = 0x02
# donkeykonghacks.net/page_hacking5.html — green = c-2j $0E, c-2k $0B
P2_GREEN_J = 0x0E
P2_GREEN_K = 0x0B

# Known-good SHA1 of concatenated US set 1 program ROMs (16 KiB)
PROG_SHA1 = "1cf2565131fb90940979659aa6493f7081dd0211"

# Co-op caves (stock HS name entry $1486–$1614 restored)
# Unused 2P start modes 2–4
CAVE_2P_ORG = 0x09D6
CAVE_2P_END = 0x0A37
# How-high intro (jump table mode 8 → $0C91)
CAVE_HH_ORG = 0x0BDA
CAVE_HH_END = 0x0C91
# Unused 2P GO handoff mode $0F (+ former mode-$10 bytes through $1395)
CAVE_GO1_ORG = 0x1344
CAVE_GO1_END = 0x1396
# Spawn + mode $10 bridge (modes $11–$13 hole)
CAVE_GO2_ORG = 0x1396
CAVE_GO2_END = 0x13CA
# Unused Ikegami leftover ASCII after TM stub — second injection cave
# P2 elev/conveyor ride tail $3F24–$3F37; cave2 starts $3F38
CAVE_TM_ORG = 0x3F24
CAVE_TM_END = 0x3F38
CAVE2_ORG = 0x3F38
CAVE2_END = 0x3FA0  # pie-factory ladder patch lives at $3FA0
# Who-died entries. Pricing line $37E1–$3805 is duo_drop_hammer
# (insert-coin task NOP'd at $0787). $3806–$380C is the duplicate
# "(C) 1981" bytes; intro girder table starts at $380D.
CAVE2B_ORG = 0x3FBA
CAVE2B_END = 0x3FC9  # duo_copy4; ex-$3FC0 ladder stub relocated
CAVE_HAM_ORG = 0x37E1
CAVE_HAM_END = 0x380D
CAVE3_ORG = 0x3FC9
CAVE3_END = 0x4000
# Attract demo input table + driver (skipped in attract) — death spin cave
CAVE4_ORG = 0x21D1
CAVE4_END = 0x2207
# End-of-level check — Y finish + rivet SCR_OWNER (replaces stock $1E57–$1E8B)
CAVE_EOL_ORG = 0x1E57
CAVE_EOL_END = 0x1E8C
# Unused zeros after play jump table — how-high skip stub
CAVE5_ORG = 0x0732
CAVE5_END = 0x073C
# Attract jump-table modes 5–7 unused — mode-$0D P2 spin tick
CAVE6_ORG = 0x0752
CAVE6_END = 0x075C
# Attract mode-1 demo. Table sends mode 1 to duo_attract_wait.
CAVE_AIM_ORG = 0x0763
CAVE_AIM_END = 0x0779
# 2P start. $0916 is rewritten to JR $0938, so $0918–$0937 is free.
CAVE_PICK_ORG = 0x0918
CAVE_PICK_END = 0x0938
# Three NOPs after JP duo_init. NEG falls into the RET at $127B.
CAVE_ABS_ORG = 0x1278
CAVE_ABS_END = 0x127B
# Dead attract coin-digit tail (includes stock $07A3) — 1UP+2UP draw + press-start HUD
CAVE_HUD_ORG = 0x07A3
CAVE_HUD_END = 0x07C3
# How-high meters reclaimed: shared "PRESS START" string (msgs 9/A)
PRESS_START_ORG = 0x3CF0
PRESS_START_END = 0x3CFE  # 14 bytes; tune stub follows
# How-high tune after level draw (CALL from $0D62). Logo starts $3D08.
CAVE_HHMUS_ORG = 0x3CFE
CAVE_HHMUS_END = 0x3D08
# Full DUO KONG logo $3D08–$3D6B; stock level-init table stays at $3D9C
CAVE7_ORG = 0x3D6C
CAVE7_END = 0x3D9C
LOGO_ORG = 0x3D08
LOGO_END = 0x3D6C
# How-high / 1P–2P button messages (skipped attract copy) — score/hammer helpers
# Climb lim reclaims unused "PUSH" message ($3715–$371B; task NOP'd)
CAVE8_ORG = 0x36CC
CAVE8_END = 0x371C
# $0A50 green mario; $0A56+ cutscene helpers (1UP entry JP at $0A4D)
CAVE_1UP_ORG = 0x0A50
CAVE_1UP_END = 0x0A63
# 1UP/2UP flasher. Both labels stay drawn; the call at $02C7 is NOP'd.
CAVE_FLASH_ORG = 0x0315
CAVE_FLASH_END = 0x0350
# Rivet Pauline facing ($04BE–$0513). Help writer at $0514 stays.
CAVE_FACE_ORG = 0x04BE
CAVE_FACE_END = 0x0514
# Fireball spawn pads. #34CF AND #06 only uses offsets 0,2,4,6.
CAVE_FBR_ORG = 0x3ACC
CAVE_FBR_END = 0x3AD4
CAVE_FBL_ORG = 0x3ADC
CAVE_FBL_END = 0x3AE4


# Allowed injection ranges (segment start may merge adjacent orgs)
CAVE_RANGES = [
    (CAVE5_ORG, CAVE5_END),
    (CAVE6_ORG, CAVE6_END),
    (CAVE_AIM_ORG, CAVE_AIM_END),
    (CAVE_PICK_ORG, CAVE_PICK_END),
    (CAVE_ABS_ORG, CAVE_ABS_END),
    (CAVE_HUD_ORG, CAVE_HUD_END),
    (CAVE_2P_ORG, CAVE_2P_END),
    (CAVE_HH_ORG, CAVE_HH_END),
    (CAVE_1UP_ORG, CAVE_1UP_END),
    (CAVE_FLASH_ORG, CAVE_FLASH_END),
    (CAVE_FACE_ORG, CAVE_FACE_END),
    (CAVE_FBR_ORG, CAVE_FBR_END),
    (CAVE_FBL_ORG, CAVE_FBL_END),
    (CAVE_GO1_ORG, CAVE_GO1_END),
    (CAVE_GO2_ORG, CAVE_GO2_END),
    (CAVE_TM_ORG, CAVE_TM_END),
    (CAVE2_ORG, CAVE2_END),
    (CAVE2B_ORG, CAVE2B_END),
    (CAVE_HAM_ORG, CAVE_HAM_END),
    (CAVE3_ORG, CAVE3_END),
    (CAVE4_ORG, CAVE4_END),
    (CAVE_EOL_ORG, CAVE_EOL_END),
    (CAVE_HHMUS_ORG, CAVE_HHMUS_END),
    (CAVE7_ORG, CAVE7_END),
    (CAVE8_ORG, CAVE8_END),
]


def find_source_zip() -> Path:
    candidates = [
        ROOT / "roms" / "original" / "dkong.zip",
        ROOT / "roms" / "dkong.zip",
        Path.home() / "roms" / "dkong.zip",
        Path("/Users/jasonspindler/roms/dkong.zip"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise SystemExit(
        "ERROR: Place original US set 1 dkong.zip in roms/original/ or roms/\n"
        "(symlink is fine; ROMs are not committed)"
    )


def load_program(zpath: Path) -> bytearray:
    with zipfile.ZipFile(zpath) as z:
        names = {n.lower(): n for n in z.namelist()}
        prog = bytearray()
        for chip, _ in CHIPS:
            key = chip.lower()
            if key not in names:
                raise SystemExit(f"ERROR: {chip} missing from {zpath}")
            data = z.read(names[key])
            if len(data) != 4096:
                raise SystemExit(f"ERROR: {chip} size {len(data)}, expected 4096")
            prog += data
    return prog


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def patch_byte(prog: bytearray, addr: int, value: int) -> None:
    prog[addr] = value & 0xFF


def patch_bytes(prog: bytearray, addr: int, data: bytes) -> None:
    prog[addr : addr + len(data)] = data


CHARS = "0123456789       ABCDEFGHIJKLMNOPQRSTUVWXYZ@-"


def encode_msg(text: str) -> bytes:
    out = bytearray()
    for ch in text:
        idx = CHARS.find(ch)
        if idx < 0:
            raise SystemExit(f"cannot encode character {ch!r} in DK charset")
        out.append(idx)
    return bytes(out)


def apply_hooks(prog: bytearray, syms: dict[str, int]) -> None:
    duo_frame = syms["duo_frame"]
    duo_init = syms["duo_init"]
    # $19C2: three NOPs -> JP duo_frame
    patch_bytes(prog, 0x19C2, bytes([0xC3, duo_frame & 0xFF, duo_frame >> 8]))
    # TEMP: P1 does not die to hostiles or falls. P2 still does, in the P2 pass.
    # Remove this block to restore P1.
    assert prog[0x19A1:0x19A7] == bytes([0xCD, 0x85, 0x2A, 0xCD, 0x46, 0x1F])
    assert prog[0x19B3:0x19B6] == bytes([0xCD, 0x08, 0x28])
    patch_bytes(prog, 0x19A1, bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))
    patch_bytes(prog, 0x19B3, bytes([0x00, 0x00, 0x00]))
    # $1275: LD DE / CALL $309F -> JP duo_init. $1278–$127A is duo_abs;
    # $127B RET is its tail. $127C death entry stays.
    patch_bytes(prog, 0x1275, bytes([0xC3, duo_init & 0xFF, duo_init >> 8]))
    # Jump table: reclaim unused 2P / how-high modes for co-op code
    patch_bytes(prog, 0x0706, bytes([0x37, 0x0A]))  # mode 2 → #0A37
    patch_bytes(prog, 0x0708, bytes([0x37, 0x0A]))  # mode 3 → #0A37
    patch_bytes(prog, 0x070A, bytes([0x37, 0x0A]))  # mode 4 → #0A37
    # Mode 8: set mode $0A then return (next frame runs level draw). Must not
    # execute #0C91 while GameMode2==8 — that INC would hit unused mode 9 ($0000).
    skip_hh = syms["duo_skip_howhigh"]
    patch_bytes(prog, 0x0712, bytes([skip_hh & 0xFF, skip_hh >> 8]))
    # Mode $0B: stock #123C. How-high tune is armed once at end of level draw.
    # Mode $0D: wrap #127C so P2 corpse keeps spinning during Mario death.
    death_tick = syms["duo_death_tick"]
    patch_bytes(prog, 0x071C, bytes([death_tick & 0xFF, death_tick >> 8]))
    # $40 → $A0 so the tune is heard before play. Patch the immediate only.
    patch_byte(prog, 0x0D69, 0xA0)
    # CALL #2441 → CALL duo_hh_arm (checksum, then how-high tune).
    hh_arm = syms["duo_hh_arm"]
    patch_bytes(prog, 0x0D62, bytes([0xCD, hh_arm & 0xFF, hh_arm >> 8]))
    patch_bytes(prog, 0x0720, bytes([0x1E, 0x14]))  # mode $0F → #141E (HS setup)
    patch_bytes(prog, 0x0724, bytes([0x1E, 0x14]))  # mode $11 → #141E
    patch_bytes(prog, 0x0726, bytes([0x1E, 0x14]))  # mode $12 → #141E
    patch_bytes(prog, 0x0728, bytes([0x1E, 0x14]))  # mode $13 → #141E
    # Mode $10 stub (duo_mode10) — always → mode $14
    mode10 = syms["duo_mode10"]
    patch_bytes(prog, 0x0722, bytes([mode10 & 0xFF, mode10 >> 8]))
    # Percolate TEAM SCORE ($60B8) for one shared name entry (A=1 already at $130A)
    patch_bytes(prog, 0x130C, bytes([0x21, 0xB8, 0x60]))  # LD HL,$60B8

    # Upright input: LD A,(IN0) -> CALL duo_in_primary (IN1 if P2 promoted)
    duo_in = syms["duo_in_primary"]
    patch_bytes(prog, 0x0098, bytes([0xCD, duo_in & 0xFF, duo_in >> 8]))

    # Game start: stock clear P1 score task ($0100) — patched task #1 clears BOTH
    patch_bytes(prog, 0x094E, bytes([0x11, 0x00, 0x01, 0xCD, 0x9F, 0x30]))

    # Mode $05 HUD ($0A37): stock draws TEAM + P1 only after screen clear.
    # Use task #2 param 3 so $05E0 draws TEAM, then P2 (000000), then P1.
    patch_bytes(prog, 0x0A3D, bytes([0x11, 0x03, 0x02]))  # was #0202 (team only)
    patch_bytes(prog, 0x0A43, bytes([0x11, 0x00, 0x06]))  # lives (was P1 #0200)
    patch_bytes(prog, 0x0A46, bytes([0xCD, 0x9F, 0x30]))
    patch_bytes(prog, 0x0A49, bytes([0x21, 0x0A, 0x60, 0x34]))  # inc GameMode2
    # $0A4D was pad NOPs into $0A53 JP; collapse to one JP and free $0A50–$0A55.

    # Task #1 ($05A0): clear P1+P2+combined scores, display all three
    # Combined is 4 BCD bytes ($60B8–$60BB) for 7–8 digit TEAM SCORE.
    # Ends at $05BB — duo_eol_y occupies $05BB–$05C5.
    patch_bytes(
        prog,
        0x05A0,
        bytes(
            [
                0xAF,  # xor a
                0x21, 0xB2, 0x60,  # ld hl,$60B2
                0x06, 0x0A,  # ld b,10  (P1 + P2 + team 4)
                0x77,  # ld (hl),a
                0x23,  # inc hl
                0x10, 0xFC,  # djnz
                0xAF,  # xor a
                0xCD, 0xC6, 0x05,  # call $05C6 display P1
                0x3E, 0x01,  # ld a,1
                0xCD, 0xC6, 0x05,  # call $05C6 display P2
                0x3E, 0x02,  # ld a,2
                0xC3, 0xC6, 0x05,  # jp $05C6 display combined (middle)
            ]
        ),
    )

    # After each score add (#0540): BCD-add P1+P2 -> $60B8 (3 bytes).
    # DJNZ preserves DAA carry. Millions finished at $05B8 (IX=$60BB).
    patch_bytes(
        prog,
        0x0540,
        bytes(
            [
                0xB7,  # or a  (clear carry)
                0x21, 0xB2, 0x60,  # ld hl,$60B2  P1
                0x11, 0xB5, 0x60,  # ld de,$60B5  P2
                0xDD, 0x21, 0xB8, 0x60,  # ld ix,$60B8  combined
                0x06, 0x03,  # ld b,3
                # loop:
                0x1A,  # ld a,(de)
                0x8E,  # adc a,(hl)
                0x27,  # daa
                0xDD, 0x77, 0x00,  # ld (ix+0),a
                0x23,  # inc hl
                0x13,  # inc de
                0xDD, 0x23,  # inc ix
                0x10, 0xF4,  # djnz loop
                0xC3, 0xB8, 0x05,  # jp $05B8  store millions + draw
            ]
        ),
    )

    # $05B8: orphaned after shortened task-1 clear — finish $60BB from carry, draw.
    # Entry from $0540: IX=$60BB, carry = millions (0/1). Display-only -> duo_team_draw.
    team_draw = syms["duo_team_draw"]
    patch_bytes(
        prog,
        0x05B8,
        bytes(
            [
                0x3E, 0x00,  # ld a,0  (flags preserved)
                0x17,  # rla  -> A = carry
                0xDD, 0x77, 0x00,  # ld (ix+0),a  -> $60BB
                0xC3, team_draw & 0xFF, team_draw >> 8,  # jp duo_team_draw
            ]
        ),
    )

    # Team display (task A=2 / $05DA): 4 BCD bytes from $60BB at VRAM $7661
    patch_bytes(
        prog,
        0x05DA,
        bytes([0xC3, team_draw & 0xFF, team_draw >> 8]),
    )

    # Elevator ride flag: stock #6398 → $6223 (unused mario-block byte, swapped
    # per player). Lets P2 keep their own ride state across the P2 pass.
    # LD A,(nn) / LD (nn),A — only the address bytes change (98 63 → 23 62).
    for addr in (0x2746, 0x2768, 0x2784, 0x29E9, 0x2A90):
        patch_bytes(prog, addr, bytes([0x23, 0x62]))

    # Pie-factory retractables: #1D76 used to skip the broken-ladder ceiling
    # on screen $02, so either player could climb in every ladder position.
    # duo_climb_gate allows the climb only while that ladder is all the way
    # up (status 0). Other screens keep the stock ceiling. Carry = do not move.
    climb_gate = syms["duo_climb_gate"]
    assert prog[0x1D76:0x1D8A] == bytes(
        [
            0x3A, 0x1A, 0x62,
            0xA7,
            0xCA, 0x8A, 0x1D,
            0x32, 0x19, 0x62,
            0x3A, 0x1C, 0x62,
            0xD6, 0x13,
            0x21, 0x05, 0x62,
            0xBE,
            0xD0,
        ]
    )
    patch_bytes(
        prog,
        0x1D76,
        bytes(
            [
                0xCD, climb_gate & 0xFF, climb_gate >> 8,
                0xD8,  # ret c
                0xC3, 0x8A, 0x1D,  # jp $1D8A
            ]
        )
        + bytes(13),
    )
    # Both players are always in. Don't blank 1UP / 2UP (flasher body is the gate).
    assert prog[0x02C7:0x02CA] == bytes([0xCD, 0x15, 0x03])
    patch_bytes(prog, 0x02C7, bytes([0x00, 0x00, 0x00]))

    # Score RAM: $055F / $0538 use SCR_OWNER ($626B) instead of PlayerTurnA.
    # Earn sites latch SCR_OWNER; awards then credit the earner regardless of pass.
    patch_bytes(prog, 0x0539, bytes([0x6B, 0x62]))  # ld a,(SCR_OWNER)
    patch_bytes(prog, 0x0563, bytes([0x6B, 0x62]))  # ld a,(SCR_OWNER)

    # Score awards: add immediately (task #309F deferred after turn restore).
    duo_score = syms["duo_score_now"]
    score_call = bytes([0xCD, duo_score & 0xFF, duo_score >> 8])
    patch_bytes(prog, 0x1E15, score_call)  # hammer / prize
    patch_bytes(prog, 0x1E28, score_call)  # jump-over

    # Earn sites: LD (#6340),A → CALL duo_arm_score (latches SCR_OWNER).
    arm = syms["duo_arm_score"]
    arm_call = bytes([0xCD, arm & 0xFF, arm >> 8])
    patch_bytes(prog, 0x1A03, arm_call)  # prize pickup
    patch_bytes(prog, 0x1C2C, arm_call)  # jump over item
    patch_bytes(prog, 0x1AAC, arm_call)  # rivet

    # Rivet ending step 0 forces the girl body to $13 (face right).
    # Face her toward the winner, then the stock timer at $1814 still runs.
    face = syms["duo_face_win2"]
    assert prog[0x180F:0x1814] == bytes([0x21, 0x05, 0x69, 0x36, 0x13])
    patch_bytes(
        prog,
        0x180F,
        bytes([0xC3, face & 0xFF, face >> 8, 0x00, 0x00]),
    )

    # Hammer: tag slot owner on grab; latch HAM_OWNER from that slot on smash.
    # $2840 stays stock LD (#6350),A — duo_ham_hit was a no-op wrapper.
    grab0 = syms["duo_ham_grab0"]
    grab1 = syms["duo_ham_grab1"]
    # $296A / $296F: LD (IX+n),1 / RET → CALL grab / RET / NOP
    patch_bytes(
        prog,
        0x296A,
        bytes([0xCD, grab0 & 0xFF, grab0 >> 8, 0xC9, 0x00]),
    )
    patch_bytes(
        prog,
        0x296F,
        bytes([0xCD, grab1 & 0xFF, grab1 >> 8, 0xC9, 0x00]),
    )
    # Conveyor mario-ladder sprite stub moved out of $3FC0 (hammer drop cave).
    ladder_spr = syms["duo_ladder_spr"]
    patch_bytes(prog, 0x2285, bytes([0xCD, ladder_spr & 0xFF, ladder_spr >> 8]))

    # Shared starting lives = 7
    patch_bytes(prog, 0x0210, bytes([0x3E, 0x07]))
    # Shared lives: we DEC on every death; stock #12F2 must not DEC again
    patch_byte(prog, 0x12FC, 0x00)

    # --- Always co-op: 1 credit, either start button, never alternating 2P ---
    patch_bytes(prog, 0x08DE, bytes([0x00, 0x00, 0x00]))
    patch_bytes(prog, 0x0902, bytes([0xCA, 0x06, 0x09]))
    # $0916 JP $0938 -> JR, freeing $0918 for duo_pick. $0913 still clears
    # PlayerTurnB / TwoPlayerGame. Displacement from $0918 to $0938 is $20.
    patch_bytes(prog, 0x0916, bytes([0x18, 0x20]))

    # Nearest living player. Y sites expect A = player Y. X site expects A
    # and then CP E (barrel X is in E; HL must be InputState again).
    # Spawn sites expect A = player X so the following BIT 7,A still works.
    # Conveyor spawn's HL is the Y-motion table, so reload it after the call.
    aim_y = syms["duo_aim_y"]
    aim_x = syms["duo_aim_x"]
    spawn_x = syms["duo_spawn_x"]
    call_y = bytes([0xCD, aim_y & 0xFF, aim_y >> 8])
    call_x = bytes([0xCD, aim_x & 0xFF, aim_x >> 8])
    call_spawn = bytes([0xCD, spawn_x & 0xFF, spawn_x >> 8])
    for addr in (0x217F, 0x32EA, 0x3363):
        patch_bytes(prog, addr, call_y)
    # #2194 LD HL,InputState / #2197 LD A,(Mario+3) / #219A CP E
    patch_bytes(prog, 0x2194, call_x + bytes([0x21, 0x10, 0x60, 0xBB]))
    # #20A6 JP NZ,#20B5 -> JR NZ (frees one byte) so the edge test can
    # CALL aim_y, keep barrel Y-16 in A, and CP the chosen player's Y.
    # #20B2 JP NC,#20C3 stays.
    patch_bytes(
        prog,
        0x20A6,
        bytes([0x20, 0x0D]) + call_y + bytes([0x47, 0xDD, 0x7E, 0x05, 0xD6, 0x16, 0xB8]),
    )
    patch_bytes(prog, 0x34BF, call_spawn)
    # #3487 LD HL,#3AAC / LD A / BIT 7,A -> call, then restore the table.
    patch_bytes(prog, 0x3487, call_spawn + bytes([0x21, 0xAC, 0x3A, 0xCB, 0x7F]))

    # Attract only: HS table ↔ title (demo still skipped). No gameplay impact.
    # 0:#0779 HS  1:dwell  2:#07C3 clear  3:#07CB title  4:#084B wait→0
    attract_wait = syms["duo_attract_wait"]
    patch_bytes(prog, 0x0748, bytes([0x79, 0x07]))  # mode0 → stock HS attract
    patch_bytes(
        prog,
        0x074A,
        bytes([attract_wait & 0xFF, attract_wait >> 8]),
    )  # mode1 → dwell
    patch_bytes(prog, 0x074C, bytes([0xC3, 0x07]))  # mode2 → clear (was demo spawn)
    patch_bytes(prog, 0x074E, bytes([0xCB, 0x07]))  # mode3 → title (was demo play)
    patch_bytes(prog, 0x0750, bytes([0x4B, 0x08]))  # mode4 → wait, reset to 0
    # Longer dwell on HS and title (~2.5s) — patch immediates, not LD opcodes
    patch_byte(prog, 0x0792, 0xA0)  # #0779 LD (WaitTimerMSB),n
    patch_byte(prog, 0x083F, 0xA0)  # title end LD (WaitTimerMSB),n
    # Mode4/#084B: RST18 not RST20 so title timer $A0 is ~2.5s, not minutes
    patch_byte(prog, 0x084B, 0xDF)
    # $1977 CALL #21EE → NOPs (demo driver reclaimed for co-op cave)
    patch_bytes(prog, 0x1977, bytes([0x00, 0x00, 0x00]))

    # 1UP routine → always draw 1UP + 2UP (stock #09EE reclaimed by co-op).
    # Entry at $0A4D (frees $0A50–$0A55 for duo_green_mario). Retarget stock
    # callers that used $0A53.
    draw_ups = syms["duo_draw_1up2up"]
    draw_jp = bytes([0xC3, draw_ups & 0xFF, draw_ups >> 8])
    patch_bytes(prog, 0x0A4D, draw_jp)
    for addr in (0x01F1, 0x0798):
        if prog[addr] == 0xCD or prog[addr] == 0xC3:
            patch_bytes(prog, addr + 1, bytes([0x4D, 0x0A]))
        else:
            raise SystemExit(f"ERROR: unexpected opcode at ${addr:04X} for 1UP retarget")

    # Title: draw HUD in place of TM (3 free bytes). Must not JP from $082C —
    # that overwrites the palette-flash stub at $082D (LD A,(#638B)).
    patch_bytes(prog, 0x081C, bytes([0xCD, 0x98, 0x07]))  # CALL #0798 HUD
    # Leave stock $082C RET + $082D LD A,(#638B) intact.

    # Insert-coin attract: after 1UP+2UP, queue P1+P2+TEAM scores then RET
    # (replaces dead TwoPlayerGame/#09EE gate + coin digits)
    patch_bytes(
        prog,
        0x079B,
        bytes(
            [
                0x11, 0x03, 0x02,  # ld de,#0203
                0xCD, 0x9F, 0x30,  # call #309F
                0xC9,  # ret
            ]
        ),
    )

    # Press-start: clear then HUD (stock xor/NoCredits path unchanged)
    ps_clear = syms["duo_ps_clear"]
    patch_bytes(prog, 0x08BA, bytes([0xCD, ps_clear & 0xFF, ps_clear >> 8]))
    # Kill "PUSH" task (LD DE,#030C / CALL #309F) — PRESS START is msgs 9/A.
    patch_bytes(prog, 0x08C1, bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))

    # --- Title / attract / coin-up (exact lengths, ROM charset) ---
    # Full girder logo at $3D08: DONKEY KONG → DUO KONG (stock $B0 tile).
    # Must end at $3D6B — title helpers at $3D6C; stock init table at $3D9C.
    logo = bytes.fromhex(
        "052f77050f7702f07602cf7602d276058876058f76016876016c76056f76"
        "034976014f76015376052f7605087601ec7505ef7505c87502d07502b175"
        "058875058f75016875016c75054875035075052f75010f7501137501ef74"
        "01f17401f37402d17400"
    )
    assert len(logo) == LOGO_END - LOGO_ORG and logo[-1] == 0
    patch_bytes(prog, LOGO_ORG, logo)
    # Skip drawing "(C) 1981" — keep LD DE,#031E / INC DE so msg $1F still runs
    patch_bytes(prog, 0x080F, bytes([0x00, 0x00, 0x00]))
    # $3F09 "NINTENDO OF AMERICA INC." → "NOT FOR COMMERCIAL USE"
    # Keep VRAM word + $3F end; body must stay 24 chars.
    title_note = "NOT FOR COMMERCIAL USE  "
    assert len(title_note) == 24
    patch_bytes(prog, 0x3F0B, encode_msg(title_note) + bytes([0x3F]))
    # Checksum at $2441 sums $3F0C..$3F11 with a constant; retune so it still passes
    chk = sum(encode_msg(title_note)[1:7]) & 0xFF
    patch_byte(prog, 0x2445, (-chk) & 0xFF)  # LD A,n at $2444
    # $36B4 was "HIGH SCORE" (10) — middle label for combined total
    patch_bytes(prog, 0x36B4, encode_msg("TEAM SCORE"))
    # Msgs 9/A → shared PRESS START at INSERT COIN VRAM ($76A7).
    # 14 bytes; $3CFE–$3D07 is duo_hh_arm.
    press = bytes([0xA7, 0x76]) + encode_msg("PRESS START") + bytes([0x3F])
    assert len(press) == PRESS_START_END - PRESS_START_ORG
    patch_bytes(prog, PRESS_START_ORG, press)
    patch_bytes(prog, 0x365D, bytes([PRESS_START_ORG & 0xFF, PRESS_START_ORG >> 8]))
    patch_bytes(prog, 0x365F, bytes([PRESS_START_ORG & 0xFF, PRESS_START_ORG >> 8]))
    # $37D4 "INSERT COIN" (11) — keep
    # Skip "PLAYER … COIN" pricing line + coin-count digits on insert-coin attract.
    # The string itself is duo_drop_hammer. Point msg $1C at INSERT COIN.
    patch_bytes(prog, 0x0787, bytes([0x00, 0x00, 0x00, 0x00]))  # was INC E / CALL #309F
    patch_bytes(prog, 0x3683, bytes([0xD2, 0x37]))
    # $07A3+ is duo_draw_1up2up / duo_ps_clear (reclaimed coin-digit tail)

def write_chips(prog: bytes, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, off in CHIPS:
        p = out_dir / name
        p.write_bytes(prog[off : off + 4096])
        paths.append(p)
    return paths


def patch_p2_green_palette(c2j: bytes, c2k: bytes) -> tuple[bytes, bytes]:
    """Clone Mario sprite pens into P2's attribute with green clothes.

    Per https://www.donkeykonghacks.net/page_hacking5.html Jumpman clothes
    sit on the third pen of sprite group $02 (PROM offsets $0A/$4A/$8A/$CA).
    We leave that red for P1 and build the same 4-pen group at P2_SPRITE_COLOR
    with clothes = c-2j $0E / c-2k $0B (guide green).
    """
    if len(c2j) != 256 or len(c2k) != 256:
        raise SystemExit(f"ERROR: color PROM size j={len(c2j)} k={len(c2k)}, expected 256")
    j = bytearray(c2j)
    k = bytearray(c2k)
    src0 = MARIO_SPRITE_COLOR * 4
    dst0 = P2_SPRITE_COLOR * 4
    for bank in (0x00, 0x40, 0x80, 0xC0):
        for pen in range(4):
            j[bank + dst0 + pen] = j[bank + src0 + pen]
            k[bank + dst0 + pen] = k[bank + src0 + pen]
        # Clothes pen (relative +2) → guide green
        j[bank + dst0 + 2] = P2_GREEN_J
        k[bank + dst0 + 2] = P2_GREEN_K
    return bytes(j), bytes(k)


def load_other_roms(src_zip: Path) -> dict[str, bytes]:
    """Stock non-program ROMs from US set 1, with P2-green color PROMs."""
    with zipfile.ZipFile(src_zip) as zin:
        names = {n.lower().split("/")[-1]: n for n in zin.namelist()}
        out: dict[str, bytes] = {}
        for name in OTHER_ROM_NAMES:
            key = name.lower()
            if key not in names:
                raise SystemExit(f"ERROR: {name} missing from source zip (need full US set 1)")
            out[key] = zin.read(names[key])
    j, k = patch_p2_green_palette(out["c-2j.bpr"], out["c-2k.bpr"])
    out["c-2j.bpr"] = j
    out["c-2k.bpr"] = k
    return out


def write_zip(src_zip: Path, chip_dir: Path, dest_zip: Path) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    others = load_other_roms(src_zip)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        chip_map = {c.lower(): (chip_dir / c).read_bytes() for c, _ in CHIPS}
        written = set()
        for low, data in {**others, **chip_map}.items():
            zout.writestr(low, data)
            written.add(low)
        # Keep any unexpected extra files from the source zip
        with zipfile.ZipFile(src_zip) as zin:
            for name in zin.namelist():
                low = name.lower().split("/")[-1]
                if low not in written:
                    zout.writestr(low, zin.read(name))


def rom_crcs(rom_zip: Path) -> dict[str, str]:
    """CRC32 (8 hex lowercase) for each file inside a MAME-style zip."""
    out: dict[str, str] = {}
    with zipfile.ZipFile(rom_zip) as z:
        for info in z.infolist():
            name = info.filename.split("/")[-1]
            data = z.read(info.filename)
            out[name] = f"{binascii.crc32(data) & 0xFFFFFFFF:08x}"
    return out


def write_arcade_release(src_zip: Path, chip_dir: Path, dest_zip: Path) -> None:
    """Full US-set-1 arcade package: patched program EPROMs + Duo color PROMs.

    Layout (PCB / burner friendly):
      eprom-2532/   — four program chips to burn
      prom-color/   — c-2j.bpr / c-2k.bpr (P2 green clothes)
      prom-stock/   — other graphics / sound PROMs (unchanged)
      dkong/        — flat complete set
      dkong.zip     — complete set for MAME or board dumps
      BURN.txt      — socket map
    """
    burn_txt = """Duo DK — arcade PCB burn package (Donkey Kong US set 1)

HARDWARE
  Target: stock Nintendo Donkey Kong PCB (2-board or 4-board CPU).
  Cabinet: upright with two 4-way sticks + jump (IN0 = P1, IN1 = P2).

BURN THESE (2532 / compatible) — folder eprom-2532/
  c_5et_g.bin   CPU $0000-$0FFF   socket 5E (2-board) / 5F (4-board)
  c_5ct_g.bin   CPU $1000-$1FFF   socket 5C (2-board) / 5G (4-board)
  c_5bt_g.bin   CPU $2000-$2FFF   socket 5B (2-board) / 5H (4-board)
  c_5at_g.bin   CPU $3000-$3FFF   socket 5A (2-board) / 5K (4-board)

BURN THESE (color PROMs, P2 green clothes) — folder prom-color/
  c-2j.bpr
  c-2k.bpr
  (Mario/P1 stays red; P2 uses sprite attr $0D with guide green $0E/$0B.
   Leave attr $0F black — it covers the girders above Kong's ladder.)

DO NOT BURN (stock, included for a complete set) — folder prom-stock/
  v-5e.bpr
  l_4m_b.bin  l_4n_b.bin  l_4r_b.bin  l_4s_b.bin
  s_3i_b.bin  s_3j_b.bin
  v_3pt.bin  v_5h_b.bin

MAME / MiSTer
  Use dkong.zip (or DuoDK.zip from build/) with the Duo DK .mra:
    mame dkong -rompath <folder-with-dkong.zip> -window

Controls: one credit, either start — both players always active.
"""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    others = load_other_roms(src_zip)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("BURN.txt", burn_txt)
        for chip, _ in CHIPS:
            data = (chip_dir / chip).read_bytes()
            if len(data) != 4096:
                raise SystemExit(f"ERROR: {chip} size {len(data)}, expected 4096")
            zout.writestr(f"eprom-2532/{chip}", data)
            zout.writestr(f"dkong/{chip}", data)
        for name in OTHER_ROM_NAMES:
            key = name.lower()
            data = others[key]
            if key in ("c-2j.bpr", "c-2k.bpr"):
                zout.writestr(f"prom-color/{name}", data)
            else:
                zout.writestr(f"prom-stock/{name}", data)
            zout.writestr(f"dkong/{name}", data)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as inner:
            for chip, _ in CHIPS:
                inner.writestr(chip, (chip_dir / chip).read_bytes())
            for name in OTHER_ROM_NAMES:
                inner.writestr(name, others[name.lower()])
        zout.writestr("dkong.zip", buf.getvalue())


def _bitswap8(val: int, order: tuple[int, ...]) -> int:
    """MAME bitswap<8>(val, b7..b0): order[i] is the source bit for new bit (7-i)."""
    out = 0
    for i, src in enumerate(order):
        if val & (1 << src):
            out |= 1 << (7 - i)
    return out


def braze_decrypt(rom: bytes) -> bytes:
    """Descramble a Braze DK EPROM image to CPU address space (MAME braze_decrypt_rom)."""
    if len(rom) == 0x8000:
        src = rom + rom  # 27256 mirrored like MAME ROM_RELOAD
    elif len(rom) == 0x10000:
        src = rom
    else:
        raise ValueError(f"Braze ROM size {len(rom)}, expected 32768 or 65536")
    dest = bytearray(0x10000)
    for mem in range(0x10000):
        newmem = (_bitswap8(mem >> 8, _BRAZE_ADDR_BITS) << 8) | (mem & 0xFF)
        dest[newmem] = _bitswap8(src[mem], _BRAZE_DATA_BITS)
    return bytes(dest)


def braze_encrypt(plain: bytes) -> bytes:
    """Inverse of braze_decrypt (64 KiB plain → 64 KiB scrambled)."""
    if len(plain) != 0x10000:
        raise ValueError(f"plain size {len(plain)}, expected 65536")
    data_enc = [0] * 256
    for b in range(256):
        data_enc[_bitswap8(b, _BRAZE_DATA_BITS)] = b
    addr_inv = {_bitswap8(h, _BRAZE_ADDR_BITS): h for h in range(256)}
    out = bytearray(0x10000)
    for newmem in range(0x10000):
        mem = (addr_inv[newmem >> 8] << 8) | (newmem & 0xFF)
        out[mem] = data_enc[plain[newmem]]
    return bytes(out)


def load_braze_dk12() -> bytes:
    """Load official dk_12.bin (cache under build/cache/, else download)."""
    cache = ROOT / "build" / "cache" / "dk_12.bin"
    candidates = [
        cache,
        ROOT / "roms" / "dk_12.bin",
        ROOT / "vendor" / "braze" / "dk_12.bin",
    ]
    data: bytes | None = None
    for path in candidates:
        if path.is_file():
            data = path.read_bytes()
            break
    if data is None:
        print(f"fetching Braze dk_12.bin from {BRAZE_DK12_URL}")
        try:
            with urllib.request.urlopen(BRAZE_DK12_URL, timeout=60) as resp:
                data = resp.read()
        except (urllib.error.URLError, TimeoutError) as exc:
            raise SystemExit(
                "ERROR: need Braze dk_12.bin to build the 27256 drop-in.\n"
                f"  Download: {BRAZE_DK12_URL}\n"
                f"  Save as:  {cache}\n"
                f"  ({exc})"
            ) from exc
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    if len(data) != 0x8000:
        raise SystemExit(f"ERROR: dk_12.bin size {len(data)}, expected 32768")
    crc = binascii.crc32(data) & 0xFFFFFFFF
    digest = hashlib.sha1(data).hexdigest()
    if crc != BRAZE_DK12_CRC32 or digest != BRAZE_DK12_SHA1:
        raise SystemExit(
            f"ERROR: dk_12.bin hash mismatch (crc32={crc:08x} sha1={digest}); "
            f"expected Braze DK HS 1.2 (crc32={BRAZE_DK12_CRC32:08x})"
        )
    return data


def make_braze_duodk_27256(duo_16k: bytes, stock_16k: bytes, dk12: bytes) -> bytes:
    """Merge Duo deltas into descrambled Braze 1.2, re-scramble for a 27256.

    Starts from official dk_12.bin (stock game + Braze hooks/menus/firmware),
    then overlays only bytes where Duo differs from stock. That keeps Braze
    boot/diagnostics/HS hooks that Duo does not touch. The sole intentional
    overwrite of a Braze game hook is $134B–$134E (Duo reclaims the old 2P
    GO cave). GFX/sound on the PCB stay stock; only the daughterboard EPROM
    is replaced (same model as Jeff's Foundry Braze upgrade).
    """
    if len(duo_16k) != 0x4000 or len(stock_16k) != 0x4000:
        raise ValueError("duo/stock program images must be 16384 bytes")
    plain = bytearray(braze_decrypt(dk12))
    for i, (d, s) in enumerate(zip(duo_16k, stock_16k)):
        if d == s:
            continue
        plain[i] = d
        plain[0x8000 + i] = d  # mirrored bank on 32K kits
    scrambled = braze_encrypt(bytes(plain))
    out = scrambled[0:0x8000]
    if out != scrambled[0x8000:]:
        raise SystemExit("ERROR: Braze re-scramble halves diverged (internal bug)")
    # Sanity: firmware window unchanged; Duo deltas present in game window
    check = braze_decrypt(out)
    if check[0x6000:0x8000] != plain[0x6000:0x8000]:
        raise SystemExit("ERROR: Braze firmware region corrupted during merge")
    for i, (d, s) in enumerate(zip(duo_16k, stock_16k)):
        if d != s and check[i] != d:
            raise SystemExit(f"ERROR: Duo delta missing at ${i:04X} after merge")
    return out


def write_braze_release(chip_dir: Path, stock_16k: bytes, dest_zip: Path) -> None:
    """Braze DK pack: 27256 drop-in for HS kits + 4×2532 fallback if kit removed.

    Drop-in is built from official Braze dk_12.bin (line scramble reverse-
    engineered in MAME) with Duo program deltas overlaid — same approach as
    commercial Braze-compatible hacks (e.g. Foundry for Brasington HS kits).
    Combo / DDK / IKE 27512 images are not produced (different dual-game layout).
    """
    concat = bytearray()
    for chip, _ in CHIPS:
        data = (chip_dir / chip).read_bytes()
        if len(data) != 4096:
            raise SystemExit(f"ERROR: {chip} size {len(data)}, expected 4096")
        concat += data
    duo_16k = bytes(concat)
    dk12 = load_braze_dk12()
    drop_in = make_braze_duodk_27256(duo_16k, stock_16k, dk12)
    drop_crc = binascii.crc32(drop_in) & 0xFFFFFFFF

    burn = f"""Duo DK — Braze DK kit / program-EPROM pack
==========================================

OPTION A (preferred on a Braze High Score Save kit) — single 27256
  Keep the Braze daughterboard installed. Burn ONLY:

    braze-27256/dk_12_duodk.bin   ({len(drop_in)} bytes, CRC32 {drop_crc:08X})

  into the EPROM socket on the Braze HS PCB (same chip Braze ships as
  dk_12.bin — 27256 / 32 KiB). Do NOT change the four program EPROMs on
  the original CPU board; the kit overrides them.

  Built from Braze Donkey Kong HS kit 1.2 (public kit-owner image) with
  Duo co-op deltas merged, then re-scrambled (MAME bitswap). Retains Braze
  boot diagnostics, settings menu, free-play, and EEPROM high-score save
  hooks that Duo does not replace. Duo overwrites Braze's hook at
  $134B–$134E (old 2P GO / lives path) because that cave holds co-op code.

  NOT for: Double Donkey Kong (ddk_12), DK/JR combo (kong_12), or IKE
  (kong_ike) 27512 images — different layouts. Use Option B, or ask for
  a dedicated combo build.

OPTION B — remove Braze, burn four 2532s on the CPU board
  1) Remove the Braze daughterboard; restore the stock Z80 in the CPU socket.
  2) Burn the four program chips below.
  3) Leave graphics / sound / color PROMs stock.

  MAME names (folder eprom-2532/) — also in build/duodk/
    c_5et_g.bin   CPU $0000-$0FFF
    c_5ct_g.bin   CPU $1000-$1FFF
    c_5bt_g.bin   CPU $2000-$2FFF
    c_5at_g.bin   CPU $3000-$3FFF

  2-board CPU sockets (folder socket-2board/) — Braze tech-doc labels
    5E.bin  → socket 5E   ($0000)   = c_5et_g.bin
    5C.bin  → socket 5C   ($1000)   = c_5ct_g.bin
    5B.bin  → socket 5B   ($2000)   = c_5bt_g.bin
    5A.bin  → socket 5A   ($3000)   = c_5at_g.bin

  4-board CPU sockets (folder socket-4board/)
    5F.bin  → socket 5F   ($0000)   = c_5et_g.bin
    5G.bin  → socket 5G   ($1000)   = c_5ct_g.bin
    5H.bin  → socket 5H   ($2000)   = c_5bt_g.bin
    5K.bin  → socket 5K   ($3000)   = c_5at_g.bin

  EPROM type: 2532 (or 2732 + adapter). Optional: duodk-16k.bin (concat).

DO NOT REPLACE (either option)
  Sound (s_3i / s_3j), video chars (v_*), sprites (l_*), color PROMs.

CONTROLS
  One credit, either start — both players always active.
  P1 = IN0, P2 = IN1 (second stick + jump on the Nintendo Classic edge).

RELATED PACKAGES
  Full MAME/PCB set:  build/DuoDK-arcade-complete.zip
  MiSTer:             build/DuoDK.zip + build/Duo DK (Co-op).mra
                      (or build/DuoDK-mister.zip)

SOURCE NOTE
  Stock Braze image: {BRAZE_DK12_URL}
  Scramble: MAME nintendo/dkong.cpp braze_decrypt_rom (data + A8–A15 swap).
"""
    board_2 = [
        ("5E.bin", "c_5et_g.bin"),
        ("5C.bin", "c_5ct_g.bin"),
        ("5B.bin", "c_5bt_g.bin"),
        ("5A.bin", "c_5at_g.bin"),
    ]
    board_4 = [
        ("5F.bin", "c_5et_g.bin"),
        ("5G.bin", "c_5ct_g.bin"),
        ("5H.bin", "c_5bt_g.bin"),
        ("5K.bin", "c_5at_g.bin"),
    ]
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("BURN-BRAZE.txt", burn)
        zout.writestr("README.txt", burn)
        zout.writestr("braze-27256/dk_12_duodk.bin", drop_in)
        for chip, _ in CHIPS:
            zout.writestr(f"eprom-2532/{chip}", (chip_dir / chip).read_bytes())
        for name, chip in board_2:
            zout.writestr(f"socket-2board/{name}", (chip_dir / chip).read_bytes())
        for name, chip in board_4:
            zout.writestr(f"socket-4board/{name}", (chip_dir / chip).read_bytes())
        zout.writestr("duodk-16k.bin", duo_16k)
    print(f"  Braze 27256 drop-in CRC32={drop_crc:08X}")


def write_mister_package(rom_zip: Path, mra_path: Path, dest_zip: Path) -> None:
    """SD-card friendly MiSTer pack: DuoDK.zip + matching .mra."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    readme = """Duo DK — MiSTer package
=======================

1. Copy DuoDK.zip to /media/fat/games/mame/  (or your MAME rompath).
2. Copy "Duo DK (Co-op).mra" to /media/fat/_Arcade/ (or a Donkey Kong folder).
3. Launch from the Arcade menu — RBF is donkeykong (same as stock DK).

Program CRC32s in the .mra must match DuoDK.zip (regenerated by tools/build.py).
Controls: map P1 and P2 sticks + jump; one credit / either start = co-op.
"""
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("README.txt", readme)
        zout.writestr("DuoDK.zip", rom_zip.read_bytes())
        zout.writestr(mra_path.name, mra_path.read_bytes())


def write_mister_mra(rom_zip: Path, dest_mra: Path, zip_name: str = "DuoDK.zip") -> None:
    """Generate a MiSTer .mra from the official DK US Set 1 template + Duo DK CRCs."""
    template = ROOT / "mister" / "_template_DonkeyKong_US_Set1.mra"
    if not template.is_file():
        raise SystemExit(
            f"ERROR: missing {template} — re-download Arcade-DonkeyKong US Set 1 .mra"
        )
    crcs = rom_crcs(rom_zip)
    required = [c for c, _ in CHIPS] + OTHER_ROM_NAMES
    for name in required:
        if name not in crcs:
            raise SystemExit(f"ERROR: {name} missing from {rom_zip} (needed for MRA)")

    text = template.read_text()
    text = text.replace("<name>Donkey Kong</name>", "<name>Duo DK</name>", 1)
    text = text.replace("<homebrew>no</homebrew>", "<homebrew>yes</homebrew>", 1)
    text = text.replace("<version>Set 1</version>", "<version>Co-op hack</version>", 1)
    text = text.replace("<setname>dkong</setname>", "<setname>duodk</setname>", 1)
    text = text.replace("<about></about>", "<about>Duo DK — simultaneous 2P co-op ROM hack of Donkey Kong (US set 1)</about>", 1)
    text = text.replace(
        "<players>2 (alternating)</players>",
        "<players>2 (simultaneous)</players>",
        1,
    )
    # Drop stock md5 (concat image differs); point zip at DuoDK.zip
    text = re.sub(
        r'<rom index="0" md5="[0-9a-fA-F]+" zip="dkong\.zip">',
        f'<rom index="0" zip="{zip_name}">',
        text,
        count=1,
    )
    # Update CRC on every <part> that references a ROM file by name
    def _repl_part(m: re.Match[str]) -> str:
        name = m.group(1)
        if name not in crcs:
            return m.group(0)
        return f'<part crc="{crcs[name]}" name="{name}"></part>'

    text = re.sub(
        r'<part crc="[0-9a-fA-F]+" name="([^"]+)"></part>',
        _repl_part,
        text,
    )
    dest_mra.parent.mkdir(parents=True, exist_ok=True)
    dest_mra.write_text(text)


def write_ips(original: bytes, patched: bytes, path: Path) -> None:
    """Write a simple IPS patch (records for differing runs)."""
    assert len(original) == len(patched)
    out = bytearray(b"PATCH")
    i = 0
    n = len(patched)
    while i < n:
        if original[i] == patched[i]:
            i += 1
            continue
        start = i
        while i < n and (original[i] != patched[i] or (i - start) < 1):
            # extend while different; stop at long equal run
            if original[i] == patched[i]:
                # look ahead — break if 5+ equal
                j = i
                while j < n and original[j] == patched[j] and j - i < 5:
                    j += 1
                if j - i >= 5 or j == n:
                    break
            i += 1
            if i - start >= 0xFFFF:
                break
        chunk = patched[start:i]
        out += struct.pack(">I", start)[1:]  # 24-bit offset
        out += struct.pack(">H", len(chunk))
        out += chunk
    out += b"EOF"
    path.write_bytes(out)


def build() -> int:
    src_zip = find_source_zip()
    print(f"source ROM: {src_zip}")
    original = load_program(src_zip)
    digest = sha1(original)
    print(f"program SHA1: {digest}")
    if digest != PROG_SHA1:
        print(
            "WARNING: program SHA1 does not match known US set 1.\n"
            f"  expected {PROG_SHA1}\n"
            "  Continuing anyway — verify you have dkong US set 1."
        )
    else:
        print("round-trip identity: OK (matches US set 1 program CRC/SHA1)")

    # Identity rebuild (no patches) — proves chip split
    id_dir = ROOT / "build" / "identity"
    write_chips(original, id_dir)
    id_prog = bytearray()
    for name, _ in CHIPS:
        id_prog += (id_dir / name).read_bytes()
    assert sha1(id_prog) == digest
    print(f"identity chips written to {id_dir}")

    # Assemble injection (may be multiple ORG segments)
    asm_path = ROOT / "src" / "duodk.asm"
    try:
        segments, syms = assemble(asm_path.read_text())
    except AsmError as e:
        raise SystemExit(f"ASM ERROR: {e}") from e

    total = sum(len(d) for _, d in segments)
    print(f"assembled Duo DK ({total} bytes, {len(segments)} segment(s))")
    patched = bytearray(original)
    covered: list[tuple[int, int]] = []
    for start, data in segments:
        end = start + len(data)
        print(f"  ${start:04X}-${end:04X} ({len(data)} bytes)")
        for prev_lo, prev_hi in covered:
            if start < prev_hi and end > prev_lo:
                raise SystemExit(
                    f"ERROR: segment ${start:04X}-${end:04X} overlaps "
                    f"${prev_lo:04X}-${prev_hi:04X}"
                )
        covered.append((start, end))
        for addr in range(start, end):
            if not any(lo <= addr < hi for lo, hi in CAVE_RANGES):
                raise SystemExit(
                    f"ERROR: byte ${addr:04X} outside allowed caves "
                    f"(segment ${start:04X}-${end:04X})"
                )
        patched[start:end] = data
    # Stock name-entry ROM must remain intact
    if patched[0x1486:0x1615] != original[0x1486:0x1615]:
        raise SystemExit("ERROR: stock HS name-entry ROM at $1486–$1614 was modified")

    for name in ("duo_frame", "duo_init"):
        if name not in syms:
            raise SystemExit(f"ERROR: missing label {name}")
        print(f"  {name}=${syms[name]:04X}")

    apply_hooks(patched, syms)

    out_dir = ROOT / "build" / "duodk"
    write_chips(patched, out_dir)
    out_zip = ROOT / "build" / "roms" / "dkong.zip"
    write_zip(src_zip, out_dir, out_zip)
    ips_path = ROOT / "build" / "duodk.ips"
    write_ips(bytes(original), bytes(patched), ips_path)

    # Clear names for distribution / MiSTer / Braze
    duodk_zip = ROOT / "build" / "DuoDK.zip"
    shutil.copy2(out_zip, duodk_zip)
    arcade_zip = ROOT / "build" / "DuoDK-arcade-complete.zip"
    write_arcade_release(src_zip, out_dir, arcade_zip)
    braze_zip = ROOT / "build" / "DuoDK-braze.zip"
    write_braze_release(out_dir, bytes(original), braze_zip)
    mra_build = ROOT / "build" / "Duo DK (Co-op).mra"
    mra_mister = ROOT / "mister" / "Duo DK (Co-op).mra"
    write_mister_mra(out_zip, mra_build, zip_name="DuoDK.zip")
    shutil.copy2(mra_build, mra_mister)
    mister_zip = ROOT / "build" / "DuoDK-mister.zip"
    write_mister_package(duodk_zip, mra_build, mister_zip)

    # Also stage into roms/ for local MAME test (does not overwrite original symlink target if careful)
    mame_roms = ROOT / "roms" / "patched"
    mame_roms.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_zip, mame_roms / "dkong.zip")

    print(f"wrote chips: {out_dir}")
    print(f"wrote MAME zip: {out_zip}")
    print(f"wrote DuoDK.zip: {duodk_zip}")
    print(f"wrote arcade package: {arcade_zip}")
    print(f"wrote Braze package: {braze_zip}")
    print(f"wrote MiSTer MRA: {mra_build}")
    print(f"wrote MiSTer package: {mister_zip}")
    print(f"wrote IPS: {ips_path}")
    print(f"patched SHA1: {sha1(patched)}")
    print("program CRCs:")
    for name, crc in sorted(rom_crcs(out_zip).items()):
        if name.startswith("c_5"):
            print(f"  {name}: {crc}")
    print("\nMAME test:")
    print(f'  mame dkong -rompath "{mame_roms}" -window')
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
