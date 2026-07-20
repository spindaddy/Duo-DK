#!/usr/bin/env python3
"""
Duo DK PCB build
  1) Verify original dkong program CRC (round-trip identity)
  2) Assemble src/duodk.asm into the high-score code cave
  3) Apply hooks + co-op convenience patches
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

CAVE_ORG = 0x1486
CAVE_END = 0x1615  # must not overrun into $1615 end-of-level
# Unused Ikegami leftover ASCII after TM stub — second injection cave
CAVE2_ORG = 0x3F30
CAVE2_END = 0x3FA0  # pie-factory ladder patch lives at $3FA0
# Unused bitmap tail after ladder patch at $3FC0
CAVE3_ORG = 0x3FC8
CAVE3_END = 0x4000
# Attract demo input table + driver (skipped in attract) — death spin cave
CAVE4_ORG = 0x21D1
CAVE4_END = 0x2207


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
    # High-score entry disabled: co-op bak RAM lives in the HS table ($6100+),
    # so post-game HS checks see garbage and used to leave GameMode1=playing
    # with mode2=0 → endless restart / credit freak-out. Always return to attract.
    patch_bytes(prog, 0x072C, bytes([0x75, 0x14]))  # mode $15 → #1475
    patch_bytes(prog, 0x142D, bytes([0xC3, 0x75, 0x14]))  # after GAME OVER → #1475

    # Upright input: LD A,(IN0) -> CALL duo_in_primary (IN1 if P2 promoted)
    duo_in = syms["duo_in_primary"]
    patch_bytes(prog, 0x0098, bytes([0xCD, duo_in & 0xFF, duo_in >> 8]))

    # Game start: stock clear P1 score task ($0100) — patched task #1 clears BOTH
    patch_bytes(prog, 0x094E, bytes([0x11, 0x00, 0x01, 0xCD, 0x9F, 0x30]))

    # Task #1 ($05A0): clear P1+P2+combined scores, display all three
    patch_bytes(
        prog,
        0x05A0,
        bytes(
            [
                0xAF,  # xor a
                0x21, 0xB2, 0x60,  # ld hl,$60B2
                0x06, 0x09,  # ld b,9  (P1 + P2 + combined)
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

    # After each score add (#0540): was "update high score if beaten".
    # BCD-add P1+P2 → $60B8 and redraw middle.
    # NOTE: must not "ld b,n" after "ld bc,$60B8" (clobbers high byte of dest).
    patch_bytes(
        prog,
        0x0540,
        bytes(
            [
                0xB7,  # or a  (clear carry)
                0x21, 0xB2, 0x60,  # ld hl,$60B2  P1
                0x11, 0xB5, 0x60,  # ld de,$60B5  P2
                0x01, 0xB8, 0x60,  # ld bc,$60B8  combined
                0x3E, 0x03,  # ld a,3
                # loop:
                0xF5,  # push af
                0x1A,  # ld a,(de)
                0x8E,  # adc a,(hl)
                0x27,  # daa
                0x02,  # ld (bc),a
                0x23,  # inc hl
                0x13,  # inc de
                0x03,  # inc bc
                0xF1,  # pop af
                0x3D,  # dec a
                0x20, 0xF4,  # jr nz, loop
                0xC3, 0xDA, 0x05,  # jp $05DA  draw middle score
            ]
        ),
    )

    # Score awards: apply immediately while PlayerTurnA is still correct.
    duo_score = syms["duo_score_now"]
    score_call = bytes([0xCD, duo_score & 0xFF, duo_score >> 8])
    patch_bytes(prog, 0x1E15, score_call)
    patch_bytes(prog, 0x1E28, score_call)

    # Shared starting lives = 7
    patch_bytes(prog, 0x0210, bytes([0x3E, 0x07]))
    # Shared lives: we DEC on every death; stock #12F2 must not DEC again
    patch_byte(prog, 0x12FC, 0x00)

    # --- Always co-op: 1 credit, either start button, never alternating 2P ---
    patch_bytes(prog, 0x08DE, bytes([0x00, 0x00, 0x00]))
    patch_bytes(prog, 0x0902, bytes([0xCA, 0x06, 0x09]))

    # Attract: stock title; demo skipped. INSERT COIN blink omitted for now
    # (needs ROM space — death anim restored instead).
    # Mode0 → clear (#07C3); mode1 → title (#07CB)
    patch_bytes(prog, 0x0748, bytes([0xC3, 0x07]))
    patch_bytes(prog, 0x074A, bytes([0xCB, 0x07]))
    # Skip demo play / demo death
    patch_bytes(prog, 0x074E, bytes([0xC3, 0x07]))
    patch_bytes(prog, 0x0750, bytes([0xC3, 0x07]))
    # Stock title entry (no duo_title_frame hook)
    # Dwell on title (~2.5s) before attract loop
    patch_byte(prog, 0x083F, 0xA0)
    # $1977 CALL #21EE → NOPs (demo driver reclaimed)
    patch_bytes(prog, 0x1977, bytes([0x00, 0x00, 0x00]))

    # --- Title / attract / coin-up (exact lengths, ROM charset) ---
    # $36B4 was "HIGH SCORE" (10) — middle label for combined total
    patch_bytes(prog, 0x36B4, encode_msg("TEAM SCORE"))
    # $36CE "HOW HIGH CAN YOU GET " (20) — leave stock
    # $36E6 msgs include VRAM addr + text + $3F end.
    # Msg 9 body at $36E8 is 20 chars; msg A body at $36FF is 21 chars.
    patch_bytes(prog, 0x36E8, encode_msg("   PRESS START      "))  # 20
    patch_bytes(prog, 0x36FF, encode_msg("   PRESS START       "))  # 21
    # $37D4 "INSERT COIN" (11) — leave stock
    # $37E5 "PLAYER" (6) within "  PLAYER    COIN"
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
        names = {n.lower(): n for n in zin.namelist()}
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
        if start == CAVE_ORG:
            if end > CAVE_END:
                raise SystemExit(
                    f"ERROR: code cave overflow ${end:04X} > ${CAVE_END:04X} "
                    f"({end - CAVE_END} bytes over)"
                )
        elif start == CAVE2_ORG:
            if end > CAVE2_END:
                raise SystemExit(
                    f"ERROR: cave2 overflow ${end:04X} > ${CAVE2_END:04X} "
                    f"({end - CAVE2_END} bytes over)"
                )
        elif start == CAVE3_ORG:
            if end > CAVE3_END:
                raise SystemExit(
                    f"ERROR: cave3 overflow ${end:04X} > ${CAVE3_END:04X} "
                    f"({end - CAVE3_END} bytes over)"
                )
        elif start == CAVE4_ORG:
            if end > CAVE4_END:
                raise SystemExit(
                    f"ERROR: cave4 overflow ${end:04X} > ${CAVE4_END:04X} "
                    f"({end - CAVE4_END} bytes over)"
                )
        else:
            raise SystemExit(f"ERROR: unexpected org ${start:04X}")
        patched[start:end] = data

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
