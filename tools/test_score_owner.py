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

    # Immediate score + hammer grab hooks; hit site stays stock LD (#6350),A
    assert prog[0x1E15] == 0xCD and prog[0x1E28] == 0xCD
    assert prog[0x2840:0x2843] == bytes([0x32, 0x50, 0x63])
    assert prog[0x296A] == 0xCD and prog[0x296F] == 0xCD

    grab0 = syms["duo_ham_grab0"]
    grab1 = syms["duo_ham_grab1"]
    assert prog[0x296B:0x296D] == bytes([grab0 & 0xFF, grab0 >> 8])
    assert prog[0x2970:0x2972] == bytes([grab1 & 0xFF, grab1 >> 8])

    # grab0 writes HAM_SLOT0; grab1 writes HAM_SLOT1
    g0 = prog[grab0 : grab0 + 12]
    assert bytes([HAM_SLOT0 & 0xFF, HAM_SLOT0 >> 8]) in g0
    g1 = prog[grab1 : grab1 + 12]
    assert bytes([HAM_SLOT1 & 0xFF, HAM_SLOT1 >> 8]) in g1

    # grab tags write HAM_OWNER as well as the slot
    assert bytes([0x32, HAM_OWNER & 0xFF, HAM_OWNER >> 8]) in prog[grab0 : grab1 + 24]

    # Death hides only the hammer the dying player is swinging.
    drop = syms["duo_drop_hammer"]
    one = syms["duo_drop_one"]
    assert one == drop + 14
    assert prog[drop : drop + 8] == bytes([0x4F, 0x21, HAM_SLOT0 & 0xFF, HAM_SLOT0 >> 8, 0x11, 0x81, 0x66, 0xCD])
    assert prog[drop + 8 : drop + 10] == bytes([one & 0xFF, one >> 8])
    assert prog[drop + 10 : drop + 14] == bytes([0x23, 0x11, 0x91, 0x66])
    # owner match, then +01 must be set, then clear +01/+00 and that sprite X
    assert prog[one : one + 23] == bytes.fromhex("7eb9c01ab7c8af121d127be6100f0fc6185f166aaf12c9")
    assert prog[syms["duo_lose_life"]] == 0xCD
    assert prog[syms["duo_lose_life"] + 1 : syms["duo_lose_life"] + 3] == bytes(
        [drop & 0xFF, drop >> 8]
    )
    # A is not the dying player on the promote path or the P2 pass.
    lose = syms["duo_lose_life"]
    p1 = syms["duo_lose_p1"]
    p2 = syms["duo_lose_p2"]
    assert prog[p1 : p1 + 4] == bytes([0xAF, 0xC3, lose & 0xFF, lose >> 8])
    assert prog[p2 : p2 + 5] == bytes([0x3E, 0x01, 0xC3, lose & 0xFF, lose >> 8])
    assert prog[syms["duo_lose_promo"]] == 0xCD
    assert prog[syms["duo_lose_promo"] + 1 : syms["duo_lose_promo"] + 3] == bytes([p1 & 0xFF, p1 >> 8])
    assert prog[syms["duo_p2_start_death"]] == 0xCD
    assert prog[syms["duo_p2_start_death"] + 1 : syms["duo_p2_start_death"] + 3] == bytes(
        [p2 & 0xFF, p2 >> 8]
    )
    assert prog[syms["duo_surv_die"]] == 0xCD
    assert prog[syms["duo_surv_die"] + 1 : syms["duo_surv_die"] + 3] == bytes([lose & 0xFF, lose >> 8])

    unpark = syms["duo_unpark"]
    body = prog[unpark : unpark + 12]
    assert body[0:3] == bytes([0x3A, 0x6A, 0x62])  # ld a,(SCR_BAK)
    assert 0xC8 in body  # ret z

    score = syms["duo_score_now"]
    sb = prog[score : score + 24]
    assert sb[0:3] == bytes([0x3A, 0x42, 0x63])  # ld a,($6342)
    assert sb[3] == 0x0F  # rrca — bit0 jump/rivet keeps SCR_OWNER
    assert bytes([0x3A, HAM_OWNER & 0xFF, HAM_OWNER >> 8]) in sb
    finish = syms["duo_score_finish"]
    # Tail jumps to a wrapper that adds the score and restores B.
    # #051C leaves B = 1..3, and #1E3B stores B as the points-sprite tile.
    assert bytes([0xC3, finish & 0xFF, finish >> 8]) in sb
    assert prog[finish : finish + 7] == bytes(
        [0xC5, 0x7B, 0xCD, 0x1C, 0x05, 0xC1, 0xC9]
    )
    # P2 rivet win is ld a,$01 then the Pauline-facing exit, not a stray RET.
    p2a = syms["duo_eol_p2_a"]
    assert prog[p2a : p2a + 2] == bytes([0x3E, 0x01])
    win = syms["duo_eol_p2_win"]
    assert prog[win + 9 : win + 12] == bytes([0xC3, p2a & 0xFF, p2a >> 8])
    # Primary P2 already occupies the Mario block; P2_SPR_BAK is P1's corpse.
    # Skip that copy. Otherwise stage P2's sprite X into $6203 (cutscene side)
    # and copy the 4 sprite bytes so the winner stays green.
    copy4 = syms["duo_copy4"]
    assert prog[copy4 : copy4 + 15] == bytes(
        [
            0x3A, 0x65, 0x62,  # ld a,(P2_PRIMARY)
            0xB7,  # or a
            0xC0,  # ret nz
            0x7E,  # ld a,(hl)
            0x32, 0x03, 0x62,  # ld (Mario+3),a
            0x01, 0x04, 0x00,  # ld bc,4
            0xED, 0xB0,  # ldir
            0xC9,  # ret
        ]
    )

    check_drop_behavior(prog, drop)
    check_nearest(prog, syms)
    print("score-ownership checks passed")
    print(f"  SCR_OWNER=${SCR_OWNER:04X} HAM_OWNER=${HAM_OWNER:04X}")
    print(f"  HAM_SLOT0=${HAM_SLOT0:04X} HAM_SLOT1=${HAM_SLOT1:04X}")
    print(f"  grab0=${grab0:04X} grab1=${grab1:04X} drop=${drop:04X}")
    return 0


def check_nearest(prog: bytes, syms: dict) -> None:
    """Barrels and fires aim at the nearer living player."""
    aim_y = syms["duo_aim_y"]
    aim_x = syms["duo_aim_x"]
    spawn = syms["duo_spawn_x"]
    pick = syms["duo_pick"]
    assert aim_y == 0x0763
    assert aim_x == aim_y + 7
    assert spawn == aim_x + 8
    assert spawn + 7 == 0x0779
    assert pick == 0x0918
    assert syms["duo_abs"] == 0x1278
    assert prog[0x127B] == 0xC9  # abs tail
    assert prog[0x0778] == 0xC9
    assert prog[0x0916:0x0918] == bytes([0x18, 0x20])
    assert prog[0x0938:0x093B] == bytes([0x22, 0x0E, 0x60])

    def call3(addr, target):
        assert prog[addr : addr + 3] == bytes([0xCD, target & 0xFF, target >> 8]), hex(addr)

    for addr in (0x217F, 0x32EA, 0x3363):
        call3(addr, aim_y)
    call3(0x2194, aim_x)
    assert prog[0x2197:0x219B] == bytes([0x21, 0x10, 0x60, 0xBB])
    call3(0x20A8, aim_y)
    assert prog[0x20A6:0x20A8] == bytes([0x20, 0x0D])
    assert prog[0x20AB:0x20B2] == bytes([0x47, 0xDD, 0x7E, 0x05, 0xD6, 0x16, 0xB8])
    assert prog[0x20B2:0x20B5] == bytes([0xD2, 0xC3, 0x20])
    call3(0x34BF, spawn)
    call3(0x3487, spawn)
    assert prog[0x348A:0x348F] == bytes([0x21, 0xAC, 0x3A, 0xCB, 0x7F])
    assert prog[0x348F:0x3492] == bytes([0xCA, 0xA8, 0x34])

    def run(entry, enemy, *, c=0x15, d=0x42, e=0x33, p1x=0x20, p1y=0x50, p2_alive=1, p2x=0xE0, p2y=0x90):
        mem = bytearray(prog[:0x4000]) + bytearray(0xC000)
        ix = 0x6700
        mem[ix + 3] = enemy
        mem[0x6203] = p1x
        mem[0x6205] = p1y
        mem[0x61D0] = p2_alive
        mem[0x61D3] = p2x
        mem[0x61D5] = p2y
        r = {
            "a": 0, "b": 0xAB, "c": c, "d": d, "e": e,
            "h": 0, "l": 0, "ix": ix, "sp": 0x7000, "pc": entry, "cy": 0,
        }

        def rb(n):
            return mem[n]

        def push(v):
            r["sp"] = (r["sp"] - 2) & 0xFFFF
            mem[r["sp"]] = v & 0xFF
            mem[r["sp"] + 1] = (v >> 8) & 0xFF

        def pop():
            v = mem[r["sp"]] | (mem[r["sp"] + 1] << 8)
            r["sp"] = (r["sp"] + 2) & 0xFFFF
            return v

        push(0xFFFF)
        for _ in range(80):
            if r["pc"] == 0xFFFF:
                break
            op = rb(r["pc"])
            r["pc"] += 1
            if op == 0xC5:
                push((r["b"] << 8) | r["c"])
            elif op == 0xC1:
                v = pop()
                r["b"], r["c"] = v >> 8, v & 0xFF
            elif op == 0x0E:
                r["c"] = rb(r["pc"]); r["pc"] += 1
            elif op == 0x06:
                r["b"] = rb(r["pc"]); r["pc"] += 1
            elif op == 0x3A:
                nn = rb(r["pc"]) | (rb(r["pc"] + 1) << 8)
                r["pc"] += 2
                r["a"] = rb(nn)
            elif op == 0xB7:
                r["cy"] = 0
            elif op == 0x28:
                off = rb(r["pc"]); r["pc"] += 1
                if off >= 128:
                    off -= 256
                if r["a"] == 0:
                    r["pc"] = (r["pc"] + off) & 0xFFFF
            elif op == 0x90:
                res = r["a"] - r["b"]
                r["cy"] = 1 if res < 0 else 0
                r["a"] = res & 0xFF
            elif op == 0x96:
                res = r["a"] - rb((r["h"] << 8) | r["l"])
                r["cy"] = 1 if res < 0 else 0
                r["a"] = res & 0xFF
            elif op == 0xCD:
                nn = rb(r["pc"]) | (rb(r["pc"] + 1) << 8)
                r["pc"] += 2
                push(r["pc"])
                r["pc"] = nn
            elif op == 0x4F:
                r["c"] = r["a"]
            elif op == 0x21:
                r["l"] = rb(r["pc"]); r["h"] = rb(r["pc"] + 1); r["pc"] += 2
            elif op == 0x78:
                r["a"] = r["b"]
            elif op == 0x7E:
                r["a"] = rb((r["h"] << 8) | r["l"])
            elif op == 0x23:
                hl = (((r["h"] << 8) | r["l"]) + 1) & 0xFFFF
                r["h"], r["l"] = hl >> 8, hl & 0xFF
            elif op == 0xB9:
                r["cy"] = 1 if r["a"] < r["c"] else 0
            elif op == 0xD8:
                if r["cy"]:
                    r["pc"] = pop()
            elif op == 0xD0:
                if not r["cy"]:
                    r["pc"] = pop()
            elif op == 0xC9:
                r["pc"] = pop()
            elif op == 0xED and rb(r["pc"]) == 0x44:
                r["pc"] += 1
                r["a"] = (-r["a"]) & 0xFF
            elif op == 0xDD and rb(r["pc"]) == 0x46:
                disp = rb(r["pc"] + 1)
                if disp >= 128:
                    disp -= 256
                r["pc"] += 2
                r["b"] = rb((r["ix"] + disp) & 0xFFFF)
            else:
                raise AssertionError(f"unhandled op ${op:02X} at ${r['pc'] - 1:04X}")
        else:
            raise AssertionError("aim routine did not return")
        assert r["c"] == c and r["d"] == d and r["e"] == e
        assert r["b"] == (0x80 if entry == spawn else enemy)
        return r["a"]

    # P2 dead: the Mario block wins even when a stale P2 X is closer.
    assert run(aim_x, 0x10, p2_alive=0, p1x=0x20, p2x=0x12) == 0x20
    # Enemy on the left chases P1. Enemy on the right chases P2.
    assert run(aim_x, 0x10, p1x=0x20, p2x=0xE0) == 0x20
    assert run(aim_x, 0xD0, p1x=0x20, p2x=0xE0) == 0xE0
    # Equal distance prefers P2.
    assert run(aim_x, 0x80, p1x=0x70, p2x=0x90) == 0x90
    # Y is the chosen player's Y, not the X.
    assert run(aim_y, 0x10, p1x=0x20, p1y=0x55, p2x=0xE0, p2y=0x99) == 0x55
    assert run(aim_y, 0xD0, p1x=0x20, p1y=0x55, p2x=0xE0, p2y=0x99) == 0x99
    # Spawn measures from center $80. P1 at $20 is nearer than P2 at $F0.
    assert run(spawn, 0x00, p1x=0x20, p2x=0xF0) == 0x20
    assert run(spawn, 0x00, p1x=0x10, p2x=0x90) == 0x90


def check_drop_behavior(prog: bytes, drop: int) -> None:
    """Run duo_drop_hammer against the two hammer objects."""

    def run(who, slot0, slot1, wield0, wield1, x0, x1):
        mem = {
            HAM_SLOT0: slot0,
            HAM_SLOT1: slot1,
            0x6680: 1,
            0x6681: wield0,
            0x6690: 1,
            0x6691: wield1,
            0x6A18: x0,
            0x6A1C: x1,
        }
        regs = {"a": who, "b": 0, "c": 0, "d": 0, "e": 0, "h": 0, "l": 0, "z": 0}
        stack = []
        pc = drop
        for _ in range(80):
            op = prog[pc]
            pc += 1
            if op == 0x4F:  # ld c,a
                regs["c"] = regs["a"]
            elif op == 0x21:  # ld hl,nn
                regs["l"] = prog[pc]
                regs["h"] = prog[pc + 1]
                pc += 2
            elif op == 0x11:  # ld de,nn
                regs["e"] = prog[pc]
                regs["d"] = prog[pc + 1]
                pc += 2
            elif op == 0xCD:  # call
                stack.append(pc + 2)
                pc = prog[pc] | (prog[pc + 1] << 8)
            elif op == 0x23:  # inc hl
                n = ((regs["h"] << 8) | regs["l"]) + 1
                regs["h"], regs["l"] = (n >> 8) & 0xFF, n & 0xFF
            elif op == 0x7E:  # ld a,(hl)
                regs["a"] = mem.get((regs["h"] << 8) | regs["l"], 0)
            elif op == 0xB9:  # cp c
                regs["z"] = int(regs["a"] == regs["c"])
            elif op == 0xC0:  # ret nz
                if not regs["z"]:
                    if not stack:
                        return mem
                    pc = stack.pop()
            elif op == 0x1A:  # ld a,(de)
                regs["a"] = mem.get((regs["d"] << 8) | regs["e"], 0)
            elif op == 0xB7:  # or a
                regs["a"] &= 0xFF
                regs["z"] = int(regs["a"] == 0)
            elif op == 0xC8:  # ret z
                if regs["z"]:
                    if not stack:
                        return mem
                    pc = stack.pop()
            elif op == 0xAF:  # xor a
                regs["a"] = 0
                regs["z"] = 1
            elif op == 0x12:  # ld (de),a
                mem[(regs["d"] << 8) | regs["e"]] = regs["a"]
            elif op == 0x1D:  # dec e
                regs["e"] = (regs["e"] - 1) & 0xFF
            elif op == 0x7B:  # ld a,e
                regs["a"] = regs["e"]
            elif op == 0xE6:  # and n
                regs["a"] &= prog[pc]
                pc += 1
            elif op == 0x0F:  # rrca
                regs["a"] = ((regs["a"] >> 1) | ((regs["a"] & 1) << 7)) & 0xFF
            elif op == 0xC6:  # add a,n
                regs["a"] = (regs["a"] + prog[pc]) & 0xFF
                pc += 1
            elif op == 0x5F:  # ld e,a
                regs["e"] = regs["a"]
            elif op == 0x16:  # ld d,n
                regs["d"] = prog[pc]
                pc += 1
            elif op == 0xC9:  # ret
                if not stack:
                    return mem
                pc = stack.pop()
            else:
                raise AssertionError(f"unhandled op ${op:02X} at ${pc-1:04X}")
        raise AssertionError("drop did not return")

    # P1 swinging hammer 0; hammer 1 still on the girder
    mem = run(0, 0, 0, 1, 0, 0x40, 0x80)
    assert mem[0x6681] == 0 and mem[0x6680] == 0 and mem[0x6A18] == 0
    assert mem[0x6691] == 0 and mem[0x6690] == 1 and mem[0x6A1C] == 0x80
    # P2 swinging hammer 1; hammer 0 on the girder, slot still 0 from boot
    mem = run(1, 0, 1, 0, 1, 0x40, 0x90)
    assert mem[0x6680] == 1 and mem[0x6A18] == 0x40
    assert mem[0x6691] == 0 and mem[0x6690] == 0 and mem[0x6A1C] == 0
    # Both swinging; only the dying player's hammer goes
    mem = run(0, 0, 1, 1, 1, 0x40, 0x90)
    assert mem[0x6A18] == 0 and mem[0x6681] == 0
    assert mem[0x6A1C] == 0x90 and mem[0x6691] == 1 and mem[0x6690] == 1
    # Nobody swinging: a death leaves both girder hammers
    mem = run(0, 0, 0, 0, 0, 0x40, 0x90)
    assert mem[0x6A18] == 0x40 and mem[0x6A1C] == 0x90
    assert mem[0x6680] == 1 and mem[0x6690] == 1
    # P2's hammer stays when P1 dies
    mem = run(0, 1, 0, 1, 0, 0x40, 0x90)
    assert mem[0x6A18] == 0x40 and mem[0x6681] == 1 and mem[0x6680] == 1


if __name__ == "__main__":
    raise SystemExit(main())
