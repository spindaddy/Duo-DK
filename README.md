# Duo DK — Simultaneous 2-Player Donkey Kong (Arcade PCB)

Burnable Z80 ROM hack for **stock Nintendo Donkey Kong** PCBs. Two Jumpmen, two 4-way sticks + jump, shared lives.

This is **not** the dual-MAME “DK Bros” approach. Patched program EPROMs run on real hardware (and in a single MAME instance for testing).

## Quick start

1. Put original **US set 1** `dkong.zip` in `roms/` (or `roms/original/`).
2. Build:

```bash
python3 tools/build.py
```

3. Test in MAME:

```bash
mame dkong -rompath build/roms -window
```

4. Burn:
   - Stock PCB: four bins in `build/duodk/` — see [docs/BURN.md](docs/BURN.md).
   - Braze HS kit: `build/DuoDK-braze.zip` → `braze-27256/dk_12_duodk.bin` (keep the kit).

## Controls

| | Player 1 | Player 2 |
|--|----------|----------|
| Stick + jump | IN0 (cabinet P1) | IN1 (cabinet P2) |

**One credit, any start** — both players are always in; there is no alternating 2P mode. Map MAME P1 and P2 sticks + jump.

Attract shows stock title; mid-screen score label is **TEAM SCORE**.

## What’s in Phase 1

- Second Jumpman (green clothes at `$6A70`; color PROM pens from DK hacking guide)
- Full stock movement/jump/climb for P2 via state-swap + IN1
- Hostile collision for both; shared lives (start 7)
- Combined **TEAM SCORE**; stock NAME REGISTRATION for one shared name if the team total makes the table
- 1-credit / either start convenience patches

See [docs/MEMORY.md](docs/MEMORY.md) for hooks and RAM.

## Layout

| Path | Role |
|------|------|
| `src/duodk.asm` | Injected Z80 |
| `tools/build.py` | Assemble, patch, emit bins/zip/IPS |
| `tools/z80asm.py` | Minimal Z80 assembler |
| `vendor/dkdasm/` | Reference disassembly |
| `build/duodk/` | Burnable `c_5*t_g.bin` |
| `build/DuoDK-braze.zip` | Braze 27256 drop-in + 2532 fallback |
| `extras/mame-coop/` | Old dual-MAME experiment (not for PCB) |

## Legal

Nintendo owns Donkey Kong. This repo ships **patches and tools only**. You must supply ROMs you are entitled to use. The Braze 27256 drop-in is built at compile time from Braze Technologies’ public kit-owner `dk_12.bin` plus Duo deltas (for owners of a Braze DK HS kit).
