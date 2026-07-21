#!/usr/bin/env python3
"""Static checks for Duo DK score ownership wiring."""
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from z80asm import assemble  # noqa: E402

SCR_OWNER = 0x626B
HAM_OWNER = 0x626C
HAM_SLOT0 = 0x626D
HAM_SLOT1 = 0x626E


def load_patched():
    zpath = ROOT / "roms" / "patched" / "dkong.zip"
    z = zipfile.ZipFile(zpath)
    chips = ["c_5et_g.bin", "c_5ct_g.bin", "c_5bt_g.bin", "c_5at_g.bin"]
    names = {n.lower().split("/")[-1]: n for n in z.namelist()}
    return b"".join(z.read(names[c]) for c in chips)


def main() -> int:
    prog = load_patched()
    _, syms = assemble((ROOT / "src" / "duodk.asm").read_text())

    # Score add uses SCR_OWNER, not PlayerTurnA
    assert prog[0x0538:0x053B] == bytes([0x3A, SCR_OWNER & 0xFF, SCR_OWNER >> 8])
    assert prog[0x0562:0x0565] == bytes([0x3A, SCR_OWNER & 0xFF, SCR_OWNER >> 8])

    # Immediate score + hammer hit / grab hooks
    assert prog[0x1E15] == 0xCD and prog[0x1E28] == 0xCD
    assert prog[0x2840] == 0xCD
    assert prog[0x296A] == 0xCD and prog[0x296F] == 0xCD

    grab0 = syms["duo_ham_grab0"]
    grab1 = syms["duo_ham_grab1"]
    ham = syms["duo_ham_hit"]
    assert prog[0x296B:0x296D] == bytes([grab0 & 0xFF, grab0 >> 8])
    assert prog[0x2970:0x2972] == bytes([grab1 & 0xFF, grab1 >> 8])

    # grab0 writes HAM_SLOT0; grab1 writes HAM_SLOT1
    g0 = prog[grab0 : grab0 + 12]
    assert bytes([HAM_SLOT0 & 0xFF, HAM_SLOT0 >> 8]) in g0
    g1 = prog[grab1 : grab1 + 12]
    assert bytes([HAM_SLOT1 & 0xFF, HAM_SLOT1 >> 8]) in g1

    # hit: only ld ($6350),a / ret — owner latched at grab (B is clobbered)
    assert prog[ham : ham + 4] == bytes([0x32, 0x50, 0x63, 0xC9])
    # grab tags write HAM_OWNER as well as the slot
    assert bytes([0x32, HAM_OWNER & 0xFF, HAM_OWNER >> 8]) in prog[grab0 : grab1 + 24]

    unpark = syms["duo_unpark"]
    body = prog[unpark : unpark + 12]
    assert body[0:3] == bytes([0x3A, 0x6A, 0x62])  # ld a,(SCR_BAK)
    assert 0xC8 in body  # ret z

    score = syms["duo_score_now"]
    sb = prog[score : score + 24]
    assert sb[1:4] == bytes([0x3A, 0x42, 0x63])  # ld a,($6342)
    assert sb[4] == 0x0F  # rrca — bit0 jump/rivet keeps SCR_OWNER
    assert bytes([0x3A, HAM_OWNER & 0xFF, HAM_OWNER >> 8]) in sb

    print("score-ownership checks passed")
    print(f"  SCR_OWNER=${SCR_OWNER:04X} HAM_OWNER=${HAM_OWNER:04X}")
    print(f"  HAM_SLOT0=${HAM_SLOT0:04X} HAM_SLOT1=${HAM_SLOT1:04X}")
    print(f"  grab0=${grab0:04X} grab1=${grab1:04X} hit=${ham:04X}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
