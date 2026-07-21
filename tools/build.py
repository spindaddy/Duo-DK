#!/usr/bin/env python3
"""
Duo DK PCB build
  1) Verify original dkong program CRC (round-trip identity)
  2) Assemble src/duodk.asm into reclaimed ROM caves
  3) Apply hooks + co-op convenience patches (stock HS name entry kept)
  4) Emit 4x 2532 images, MAME zip, and IPS
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from z80asm import AsmError, assemble  # noqa: E402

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
# Unused NOPs after ladder patch ($3FBA–$3FBF)
CAVE2B_ORG = 0x3FBA
CAVE2B_END = 0x3FC0
# Unused bitmap tail after ladder patch at $3FC0
CAVE3_ORG = 0x3FC8
CAVE3_END = 0x4000
# Attract demo input table + driver (skipped in attract) — death spin cave
CAVE4_ORG = 0x21D1
CAVE4_END = 0x2207
# End-of-level check — either player may finish (replaces stock $1E57–$1E8B)
CAVE_EOL_ORG = 0x1E57
CAVE_EOL_END = 0x1E8C
# Unused zeros after play jump table — how-high skip stub
CAVE5_ORG = 0x0732
CAVE5_END = 0x073C
# Unused attract jump-table padding — HS dwell stub
CAVE6_ORG = 0x0758
CAVE6_END = 0x075C
# Dead attract coin-digit tail (RET at $07A3) — 1UP+2UP draw
CAVE_HUD_ORG = 0x07A4
CAVE_HUD_END = 0x07C3
# How-high meters reclaimed: shared "PRESS START" string (msgs 9/A)
PRESS_START_ORG = 0x3CF0
# Full DUO KONG logo $3D08–$3D6B; stock level-init table stays at $3D9C
CAVE7_ORG = 0x3D6C
CAVE7_END = 0x3D9C
LOGO_ORG = 0x3D08
LOGO_END = 0x3D6C
# How-high / 1P–2P button messages (skipped attract copy) — score/hammer helpers
CAVE8_ORG = 0x36CC
CAVE8_END = 0x3715
# After JP at $0A53 — former 1UP body (cutscene helpers)
CAVE_1UP_ORG = 0x0A56
CAVE_1UP_END = 0x0A63


# Allowed injection ranges (segment start may merge adjacent orgs)
CAVE_RANGES = [
    (CAVE5_ORG, CAVE5_END),
    (CAVE6_ORG, CAVE6_END),
    (CAVE_HUD_ORG, CAVE_HUD_END),
    (CAVE_2P_ORG, CAVE_2P_END),
    (CAVE_HH_ORG, CAVE_HH_END),
    (CAVE_1UP_ORG, CAVE_1UP_END),
    (CAVE_GO1_ORG, CAVE_GO1_END),
    (CAVE_GO2_ORG, CAVE_GO2_END),
    (CAVE_TM_ORG, CAVE_TM_END),
    (CAVE2_ORG, CAVE2_END),
    (CAVE2B_ORG, CAVE2B_END),
    (CAVE3_ORG, CAVE3_END),
    (CAVE4_ORG, CAVE4_END),
    (CAVE_EOL_ORG, CAVE_EOL_END),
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
    # $1275: LD DE / CALL $309F -> JP duo_init + NOPs (preserve $127C death entry)
    patch_bytes(
        prog,
        0x1275,
        bytes([0xC3, duo_init & 0xFF, duo_init >> 8, 0x00, 0x00, 0x00]),
    )
    # Jump table: reclaim unused 2P / how-high modes for co-op code
    patch_bytes(prog, 0x0706, bytes([0x37, 0x0A]))  # mode 2 → #0A37
    patch_bytes(prog, 0x0708, bytes([0x37, 0x0A]))  # mode 3 → #0A37
    patch_bytes(prog, 0x070A, bytes([0x37, 0x0A]))  # mode 4 → #0A37
    # Mode 8: set mode $0A then return (next frame runs level draw). Must not
    # execute #0C91 while GameMode2==8 — that INC would hit unused mode 9 ($0000).
    skip_hh = syms["duo_skip_howhigh"]
    patch_bytes(prog, 0x0712, bytes([skip_hh & 0xFF, skip_hh >> 8]))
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
    patch_bytes(prog, 0x0A4D, bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x00]))  # pad → fall into 1UP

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

    # Hammer: tag slot owner on grab; latch HAM_OWNER from that slot on smash.
    ham_hit = syms["duo_ham_hit"]
    grab0 = syms["duo_ham_grab0"]
    grab1 = syms["duo_ham_grab1"]
    patch_bytes(prog, 0x2840, bytes([0xCD, ham_hit & 0xFF, ham_hit >> 8]))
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

    # Shared starting lives = 7
    patch_bytes(prog, 0x0210, bytes([0x3E, 0x07]))
    # Shared lives: we DEC on every death; stock #12F2 must not DEC again
    patch_byte(prog, 0x12FC, 0x00)

    # --- Always co-op: 1 credit, either start button, never alternating 2P ---
    patch_bytes(prog, 0x08DE, bytes([0x00, 0x00, 0x00]))
    patch_bytes(prog, 0x0902, bytes([0xCA, 0x06, 0x09]))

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

    # Title: skip Jumpmen draw (cave7 reclaimed for score helpers)
    patch_bytes(prog, 0x081C, bytes([0x00, 0x00, 0x00]))

    # 1UP routine → always draw 1UP + 2UP (stock #09EE reclaimed by co-op)
    draw_ups = syms["duo_draw_1up2up"]
    patch_bytes(prog, 0x0A53, bytes([0xC3, draw_ups & 0xFF, draw_ups >> 8]))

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

    # Title end: show 1UP+2UP + scores
    screen_hud = syms.get("duo_screen_hud")
    if screen_hud is None:
        # Inline: JP draw_ups — scores already on attract/play; title gets labels
        patch_bytes(prog, 0x082C, bytes([0xC3, draw_ups & 0xFF, draw_ups >> 8]))
    else:
        patch_bytes(prog, 0x082C, bytes([0xC3, screen_hud & 0xFF, screen_hud >> 8]))

    # Press-start: after clear, draw UPs then clear NoCredits (was xor a; ld (NoCredits),a)
    # CALL draw_ups; XOR A; LD (NoCredits),A — 7 bytes at $08BD overwriting 4+3
    patch_bytes(
        prog,
        0x08BD,
        bytes(
            [
                0xCD, draw_ups & 0xFF, draw_ups >> 8,  # call duo_draw_1up2up
                0xAF,  # xor a
                0x32, 0x07, 0x60,  # ld (NoCredits),a
            ]
        ),
    )
    # Shift: original ld de,#030C / call #309F must still run. We took 7 bytes
    # from a 4-byte xor/ld — next bytes were 11 0C 03 CD 9F 30. After our 7:
    # need ld de / call at 08C4. Write them explicitly.
    patch_bytes(
        prog,
        0x08C4,
        bytes([0x11, 0x0C, 0x03, 0xCD, 0x9F, 0x30]),
    )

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
    # Msgs 9/A bodies reclaimed for cave8; shared string in how-high meters.
    # VRAM word $7729 matches stock msg 9/A; body 20 chars + $3F end.
    press = bytes([0x29, 0x77]) + encode_msg("   PRESS START      ") + bytes([0x3F])
    assert len(press) == 23
    patch_bytes(prog, PRESS_START_ORG, press)
    patch_bytes(prog, 0x365D, bytes([PRESS_START_ORG & 0xFF, PRESS_START_ORG >> 8]))
    patch_bytes(prog, 0x365F, bytes([PRESS_START_ORG & 0xFF, PRESS_START_ORG >> 8]))
    # $37D4 "INSERT COIN" (11) — keep
    # Skip "PLAYER/CO-OP … COIN" pricing line + coin-count digits on insert-coin attract
    patch_bytes(prog, 0x0787, bytes([0x00, 0x00, 0x00, 0x00]))  # was INC E / CALL #309F
    patch_byte(prog, 0x07A3, 0xC9)  # RET — skip coins-needed digits at #756C/#768C
    # $37E5 "PLAYER" (6) within "  PLAYER    COIN" — unused now; leave or blank
    patch_bytes(prog, 0x37E5, encode_msg("CO-OP "))

def write_chips(prog: bytes, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, off in CHIPS:
        p = out_dir / name
        p.write_bytes(prog[off : off + 4096])
        paths.append(p)
    return paths


def write_zip(src_zip: Path, chip_dir: Path, dest_zip: Path) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(src_zip) as zin, zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        chip_map = {c.lower(): (chip_dir / c).read_bytes() for c, _ in CHIPS}
        written = set()
        for name in zin.namelist():
            low = name.lower().split("/")[-1]
            if low in chip_map:
                zout.writestr(low, chip_map[low])
                written.add(low)
            else:
                zout.writestr(low, zin.read(name))
        for low, data in chip_map.items():
            if low not in written:
                zout.writestr(low, data)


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
    for start, data in segments:
        end = start + len(data)
        print(f"  ${start:04X}-${end:04X} ({len(data)} bytes)")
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

    # Also stage into roms/ for local MAME test (does not overwrite original symlink target if careful)
    mame_roms = ROOT / "roms" / "patched"
    mame_roms.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_zip, mame_roms / "dkong.zip")

    print(f"wrote chips: {out_dir}")
    print(f"wrote MAME zip: {out_zip}")
    print(f"wrote IPS: {ips_path}")
    print(f"patched SHA1: {sha1(patched)}")
    print("\nMAME test:")
    print(f'  mame dkong -rompath "{mame_roms}" -window')
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
