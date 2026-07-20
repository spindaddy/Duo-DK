#!/usr/bin/env python3
"""Minimal Z80 assembler for Duo DK ROM injection (ORG/equ/labels/db/dw + common ops)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REGS8 = {"b": 0, "c": 1, "d": 2, "e": 3, "h": 4, "l": 5, "a": 7, "(hl)": 6}
REGS16 = {"bc": 0, "de": 1, "hl": 2, "sp": 3}
REGS16_PUSH = {"bc": 0, "de": 1, "hl": 2, "af": 3}


class AsmError(Exception):
    pass


def parse_number(tok: str, symbols: dict[str, int]) -> int:
    tok = tok.strip().lower()
    if tok in symbols:
        return symbols[tok]
    # Allow 1_000 style integers only for pure numeric tokens
    numish = tok.replace("_", "")
    if numish.startswith("$"):
        return int(numish[1:], 16)
    if numish.startswith("0x"):
        return int(numish[2:], 16)
    if numish.endswith("h") and re.match(r"^[0-9a-f]+h$", numish):
        return int(numish[:-1], 16)
    if numish.startswith("%"):
        return int(numish[1:], 2)
    if re.match(r"^-?\d+$", numish):
        return int(numish, 10)
    # simple expr: sym+N / sym-N
    m = re.match(r"^([a-z_][a-z0-9_]*)\s*([+-])\s*(\$?[0-9a-f]+h?|\d+)$", tok)
    if m:
        base = symbols.get(m.group(1))
        if base is None:
            raise AsmError(f"unknown symbol {m.group(1)}")
        rhs = parse_number(m.group(3), symbols)
        return base + rhs if m.group(2) == "+" else base - rhs
    raise AsmError(f"bad number/symbol: {tok}")


def tokenize_operands(s: str) -> list[str]:
    parts: list[str] = []
    cur = []
    depth = 0
    for ch in s:
        if ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return [p for p in parts if p]


def assemble(source: str, base_org: int = 0) -> tuple[list[tuple[int, bytearray]], dict[str, int]]:
    lines = source.splitlines()
    symbols: dict[str, int] = {}
    # Pass 1: collect labels / equ / org sizes
    pc = base_org
    ops: list[tuple[int, str, str, int]] = []  # pc, mnemonic, operands, lineno

    for lineno, raw in enumerate(lines, 1):
        line = raw.split(";")[0].strip()
        if not line:
            continue
        # label:
        if ":" in line:
            label, rest = line.split(":", 1)
            label = label.strip()
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", label):
                raise AsmError(f"line {lineno}: bad label {label}")
            symbols[label.lower()] = pc
            line = rest.strip()
            if not line:
                continue
        parts = line.split(None, 1)
        mnem = parts[0].lower()
        opargs = parts[1] if len(parts) > 1 else ""
        if mnem == "org":
            pc = parse_number(opargs, symbols)
            continue

        # name equ value
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+equ\s+(.+)$", line, re.I)
        if m:
            symbols[m.group(1).lower()] = parse_number(m.group(2), symbols)
            continue

        size = estimate_size(mnem, opargs)
        ops.append((pc, mnem, opargs, lineno))
        pc += size

    # Pass 2: emit into sparse PC map, then pack contiguous segments
    if not ops:
        return [], symbols
    by_pc: dict[int, bytes] = {}
    for pc, mnem, opargs, lineno in ops:
        try:
            code = encode(mnem, opargs, symbols, pc)
        except AsmError as e:
            raise AsmError(f"line {lineno}: {e}") from e
        expected = estimate_size(mnem, opargs)
        if len(code) != expected:
            raise AsmError(
                f"line {lineno}: size mismatch for {mnem} {opargs}: "
                f"est {expected} got {len(code)}"
            )
        by_pc[pc] = code

    # Merge contiguous instruction bytes into segments
    pcs = sorted(by_pc)
    segments: list[tuple[int, bytearray]] = []
    seg_start = pcs[0]
    buf = bytearray(by_pc[pcs[0]])
    next_pc = pcs[0] + len(by_pc[pcs[0]])
    for pc in pcs[1:]:
        code = by_pc[pc]
        if pc == next_pc:
            buf += code
            next_pc += len(code)
        else:
            segments.append((seg_start, buf))
            seg_start = pc
            buf = bytearray(code)
            next_pc = pc + len(code)
    segments.append((seg_start, buf))

    symbols["__base__"] = segments[0][0]
    symbols["__end__"] = segments[-1][0] + len(segments[-1][1])
    symbols["__segments__"] = [(s, len(b)) for s, b in segments]
    return segments, symbols


def estimate_size(mnem: str, opargs: str) -> int:
    # Encode with dummy symbols by using a dry encode that may fail on unknowns —
    # instead duplicate logic lightly.
    ops = tokenize_operands(opargs)
    if mnem in ("nop", "ret", "di", "ei", "cpl", "scf", "ccf", "rlca", "rrca", "rla", "rra"):
        return 1
    if mnem == "halt":
        return 1
    if mnem in ("db", "defb"):
        return max(1, len(ops))
    if mnem in ("dw", "defw"):
        return max(2, 2 * len(ops))
    if mnem == "ds":
        return 1  # patched below — use encode path; estimate via ops
    if mnem == "ds":
        pass
    if mnem in ("push", "pop") and ops:
        return 1
    if mnem in ("exx",):
        return 1
    if mnem == "ex" and ops:
        return 1
    if mnem in ("jp", "call"):
        if len(ops) == 1:
            return 3
        return 3
    if mnem in ("jr", "djnz"):
        return 2
    if mnem == "ret" and ops:
        return 1
    if mnem == "rst":
        return 1
    if mnem in ("and", "or", "xor", "cp", "add", "adc", "sub", "sbc", "inc", "dec"):
        ops = tokenize_operands(opargs)
        if not ops:
            return 1
        if mnem in ("inc", "dec"):
            return 1
        if mnem in ("add", "adc", "sbc") and len(ops) == 2 and ops[0].lower() == "hl":
            return 1 if mnem == "add" else 2
        last = ops[-1].lower()
        if last in REGS8:
            return 1
        return 2  # immediate n
    if mnem == "ld":
        a, b = (ops + ["", ""])[:2]
        a, b = a.lower(), b.lower()
        if a in REGS8 and b in REGS8:
            return 1
        if a in REGS8 and not b.startswith("("):
            return 2
        if a in REGS16 and not b.startswith("("):
            return 3
        if a == "(hl)" and b in REGS8:
            return 1
        if a in REGS8 and b == "(hl)":
            return 1
        if a.startswith("(") and a.endswith(")") and b == "a":
            # (nn),a or (bc),a etc
            inner = a[1:-1]
            if inner in ("bc", "de"):
                return 1
            return 3
        if a == "a" and b.startswith("("):
            inner = b[1:-1]
            if inner in ("bc", "de"):
                return 1
            return 3
        if a == "hl" and b.startswith("("):
            return 3  # LD HL,(nn) = 2A nn nn
        if a.startswith("(") and b == "hl":
            return 3  # LD (nn),HL = 22 nn nn
        if a in ("bc", "de", "sp") and b.startswith("("):
            return 4  # ED 4B/5B/7B
        if a.startswith("(") and b in ("bc", "de", "sp"):
            return 4
        if a == "sp" and b == "hl":
            return 1
        return 3
    if mnem.startswith("bit") or mnem.startswith("res") or mnem.startswith("set"):
        return 2
    if mnem in ("rlc", "rrc", "rl", "rr", "sla", "sra", "srl"):
        return 2
    if mnem == "out" or mnem == "in":
        return 2
    if mnem in ("ldir", "lddr", "ldi", "ldd", "cpir", "cpdr", "cpi", "cpd", "inir", "indir", "otir", "otdr"):
        return 2
    if mnem in ("neg", "retn", "reti", "im"):
        return 2 if mnem != "im" else 2
    # default
    return 3


def encode(mnem: str, opargs: str, symbols: dict[str, int], pc: int) -> bytes:
    ops = tokenize_operands(opargs)
    if mnem == "nop":
        return bytes([0x00])
    if mnem == "ret" and not ops:
        return bytes([0xC9])
    if mnem == "ret" and ops:
        cc = {"nz": 0xC0, "z": 0xC8, "nc": 0xD0, "c": 0xD8, "po": 0xE0, "pe": 0xE8, "p": 0xF0, "m": 0xF8}
        return bytes([cc[ops[0].lower()]])
    if mnem == "di":
        return bytes([0xF3])
    if mnem == "ei":
        return bytes([0xFB])
    if mnem == "cpl":
        return bytes([0x2F])
    if mnem == "scf":
        return bytes([0x37])
    if mnem == "ccf":
        return bytes([0x3F])
    if mnem == "rlca":
        return bytes([0x07])
    if mnem == "rrca":
        return bytes([0x0F])
    if mnem == "rla":
        return bytes([0x17])
    if mnem == "rra":
        return bytes([0x1F])
    if mnem == "exx":
        return bytes([0xD9])
    if mnem == "ex" and len(ops) == 2:
        if ops[0].lower() == "de" and ops[1].lower() == "hl":
            return bytes([0xEB])
        if ops[0].lower() == "af" and ops[1].lower().replace("'", "") == "af":
            return bytes([0x08])
        if ops[0].lower() == "(sp)" and ops[1].lower() == "hl":
            return bytes([0xE3])
    if mnem in ("db", "defb"):
        return bytes(parse_number(x, symbols) & 0xFF for x in ops)
    if mnem in ("dw", "defw"):
        out = bytearray()
        for x in ops:
            v = parse_number(x, symbols) & 0xFFFF
            out += bytes([v & 0xFF, v >> 8])
        return bytes(out)
    if mnem == "ds":
        n = parse_number(ops[0], symbols)
        fill = parse_number(ops[1], symbols) if len(ops) > 1 else 0
        return bytes([fill & 0xFF] * n)

    if mnem == "push":
        return bytes([0xC5 | (REGS16_PUSH[ops[0].lower()] << 4)])
    if mnem == "pop":
        return bytes([0xC1 | (REGS16_PUSH[ops[0].lower()] << 4)])

    if mnem == "rst":
        n = parse_number(ops[0], symbols)
        return bytes([0xC7 | n])

    if mnem == "jp":
        if len(ops) == 1:
            if ops[0].lower() == "(hl)":
                return bytes([0xE9])
            nn = parse_number(ops[0], symbols) & 0xFFFF
            return bytes([0xC3, nn & 0xFF, nn >> 8])
        cc = {"nz": 0xC2, "z": 0xCA, "nc": 0xD2, "c": 0xDA, "po": 0xE2, "pe": 0xEA, "p": 0xF2, "m": 0xFA}
        nn = parse_number(ops[1], symbols) & 0xFFFF
        return bytes([cc[ops[0].lower()], nn & 0xFF, nn >> 8])

    if mnem == "call":
        if len(ops) == 1:
            nn = parse_number(ops[0], symbols) & 0xFFFF
            return bytes([0xCD, nn & 0xFF, nn >> 8])
        cc = {"nz": 0xC4, "z": 0xCC, "nc": 0xD4, "c": 0xDC, "po": 0xE4, "pe": 0xEC, "p": 0xF4, "m": 0xFC}
        nn = parse_number(ops[1], symbols) & 0xFFFF
        return bytes([cc[ops[0].lower()], nn & 0xFF, nn >> 8])

    if mnem == "jr":
        if len(ops) == 1:
            target = parse_number(ops[0], symbols)
            off = target - (pc + 2)
            if off < -128 or off > 127:
                raise AsmError(f"JR out of range ({off})")
            return bytes([0x18, off & 0xFF])
        cc = {"nz": 0x20, "z": 0x28, "nc": 0x30, "c": 0x38}
        target = parse_number(ops[1], symbols)
        off = target - (pc + 2)
        if off < -128 or off > 127:
            raise AsmError(f"JR out of range ({off})")
        return bytes([cc[ops[0].lower()], off & 0xFF])

    if mnem == "djnz":
        target = parse_number(ops[0], symbols)
        off = target - (pc + 2)
        if off < -128 or off > 127:
            raise AsmError(f"DJNZ out of range ({off})")
        return bytes([0x10, off & 0xFF])

    if mnem in ("inc", "dec"):
        r = ops[0].lower()
        if r in REGS8:
            base = 0x04 if mnem == "inc" else 0x05
            return bytes([base | (REGS8[r] << 3)])
        if r in REGS16:
            base = 0x03 if mnem == "inc" else 0x0B
            return bytes([base | (REGS16[r] << 4)])

    if mnem in ("and", "or", "xor", "cp", "sub"):
        table = {"add": 0x80, "adc": 0x88, "sub": 0x90, "sbc": 0x98, "and": 0xA0, "xor": 0xA8, "or": 0xB0, "cp": 0xB8}
        # note: add/adc/sbc need "a," prefix often
        arg = ops[-1].lower()
        if arg in REGS8:
            return bytes([table[mnem] | REGS8[arg]])
        n = parse_number(ops[-1], symbols) & 0xFF
        imm = {"add": 0xC6, "adc": 0xCE, "sub": 0xD6, "sbc": 0xDE, "and": 0xE6, "xor": 0xEE, "or": 0xF6, "cp": 0xFE}
        return bytes([imm[mnem], n])

    if mnem in ("add", "adc", "sbc"):
        # add a,r / add hl,rr / add a,n
        if len(ops) == 2 and ops[0].lower() == "hl" and ops[1].lower() in REGS16:
            base = {"add": 0x09, "adc": None, "sbc": None}[mnem]
            if mnem == "add":
                return bytes([0x09 | (REGS16[ops[1].lower()] << 4)])
            if mnem == "adc":
                return bytes([0xED, 0x4A | (REGS16[ops[1].lower()] << 4)])
            if mnem == "sbc":
                return bytes([0xED, 0x42 | (REGS16[ops[1].lower()] << 4)])
        table = {"add": 0x80, "adc": 0x88, "sbc": 0x98}
        arg = ops[-1].lower()
        if arg in REGS8:
            return bytes([table[mnem] | REGS8[arg]])
        n = parse_number(ops[-1], symbols) & 0xFF
        imm = {"add": 0xC6, "adc": 0xCE, "sbc": 0xDE}
        return bytes([imm[mnem], n])

    if mnem in ("ldi", "ldd", "ldir", "lddr"):
        return bytes([0xED, {"ldi": 0xA0, "ldd": 0xA8, "ldir": 0xB0, "lddr": 0xB8}[mnem]])
    if mnem == "neg":
        return bytes([0xED, 0x44])

    if mnem == "ld":
        a, b = ops[0].lower(), ops[1].lower()
        if a in REGS8 and b in REGS8:
            return bytes([0x40 | (REGS8[a] << 3) | REGS8[b]])
        if a in REGS8 and b not in REGS8 and not b.startswith("("):
            n = parse_number(ops[1], symbols) & 0xFF
            return bytes([0x06 | (REGS8[a] << 3), n])
        if a in REGS16 and not b.startswith("("):
            nn = parse_number(ops[1], symbols) & 0xFFFF
            return bytes([0x01 | (REGS16[a] << 4), nn & 0xFF, nn >> 8])
        if a == "a" and b == "(bc)":
            return bytes([0x0A])
        if a == "a" and b == "(de)":
            return bytes([0x1A])
        if a == "(bc)" and b == "a":
            return bytes([0x02])
        if a == "(de)" and b == "a":
            return bytes([0x12])
        if a == "a" and b.startswith("(") and b.endswith(")"):
            nn = parse_number(b[1:-1], symbols) & 0xFFFF
            return bytes([0x3A, nn & 0xFF, nn >> 8])
        if a.startswith("(") and a.endswith(")") and b == "a":
            nn = parse_number(a[1:-1], symbols) & 0xFFFF
            return bytes([0x32, nn & 0xFF, nn >> 8])
        if a == "hl" and b.startswith("(") and b.endswith(")"):
            nn = parse_number(b[1:-1], symbols) & 0xFFFF
            return bytes([0x2A, nn & 0xFF, nn >> 8])
        if a.startswith("(") and a.endswith(")") and b == "hl":
            nn = parse_number(a[1:-1], symbols) & 0xFFFF
            return bytes([0x22, nn & 0xFF, nn >> 8])
        if a in ("bc", "de", "sp") and b.startswith("("):
            nn = parse_number(b[1:-1], symbols) & 0xFFFF
            op = {"bc": 0x4B, "de": 0x5B, "sp": 0x7B}[a]
            return bytes([0xED, op, nn & 0xFF, nn >> 8])
        if a.startswith("(") and b in ("bc", "de", "sp"):
            nn = parse_number(a[1:-1], symbols) & 0xFFFF
            op = {"bc": 0x43, "de": 0x53, "sp": 0x73}[b]
            return bytes([0xED, op, nn & 0xFF, nn >> 8])
        if a == "sp" and b == "hl":
            return bytes([0xF9])
        raise AsmError(f"unsupported ld {opargs}")

    if mnem in ("bit", "res", "set"):
        # bit b,r
        bitn = parse_number(ops[0], symbols) & 7
        r = ops[1].lower()
        base = {"bit": 0x40, "res": 0x80, "set": 0xC0}[mnem]
        return bytes([0xCB, base | (bitn << 3) | REGS8[r]])

    if mnem in ("rlc", "rrc", "rl", "rr", "sla", "sra", "srl"):
        r = ops[0].lower()
        base = {"rlc": 0x00, "rrc": 0x08, "rl": 0x10, "rr": 0x18, "sla": 0x20, "sra": 0x28, "srl": 0x38}[mnem]
        return bytes([0xCB, base | REGS8[r]])

    raise AsmError(f"unsupported opcode {mnem} {opargs}")


# Fix estimate_size for ds
_orig_estimate = estimate_size


def estimate_size(mnem: str, opargs: str) -> int:  # noqa: F811
    if mnem == "ds":
        ops = tokenize_operands(opargs)
        # can't know without symbols — use encode in pass1 carefully
        # For pass1 we parse with empty extra symbols for numeric only
        try:
            return parse_number(ops[0], {})
        except AsmError:
            return parse_number(ops[0], {"__dummy__": 0}) if False else 16
    return _orig_estimate(mnem, opargs)


def main() -> None:
    if len(sys.argv) < 3:
        print(f"usage: {sys.argv[0]} input.asm output.bin", file=sys.stderr)
        sys.exit(2)
    src = Path(sys.argv[1]).read_text()
    segments, syms = assemble(src)
    # Concatenate segments with gaps zero-filled only for single-cave dumps
    if not segments:
        Path(sys.argv[2]).write_bytes(b"")
        return
    base = segments[0][0]
    end = segments[-1][0] + len(segments[-1][1])
    buf = bytearray(end - base)
    for start, data in segments:
        off = start - base
        buf[off : off + len(data)] = data
    Path(sys.argv[2]).write_bytes(buf)
    print(f"assembled {sum(len(d) for _, d in segments)} bytes in {len(segments)} segment(s)")
    for start, data in segments:
        print(f"  ${start:04X}-${start+len(data):04X} ({len(data)} bytes)")
    for k, v in sorted(syms.items()):
        if not k.startswith("__"):
            print(f"  {k}=${v:04X}")


if __name__ == "__main__":
    main()
