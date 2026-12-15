# Burning Duo DK onto a Donkey Kong PCB

## What you need

- Original **Donkey Kong US set 1** program EPROMs (or a working board to dump)
- Four blank **2532** EPROMs (or 2732 + adapters, depending on your board)
- EPROM programmer
- This repo’s build output: `build/duodk/*.bin`

Build first (requires your `dkong.zip`):

```bash
python3 tools/build.py
```

## Chip map (same 16 KiB image, different socket labels)

| File | CPU address | 2-board CPU socket | 4-board CPU socket |
|------|-------------|--------------------|--------------------|
| `c_5et_g.bin` | `$0000–$0FFF` | **5E** | **5F** |
| `c_5ct_g.bin` | `$1000–$1FFF` | **5C** | **5G** |
| `c_5bt_g.bin` | `$2000–$2FFF` | **5B** | **5H** |
| `c_5at_g.bin` | `$3000–$3FFF` | **5A** | **5K** |

Also burn the Duo **color** PROMs for green P2 clothes (`prom-color/c-2j.bpr`, `prom-color/c-2k.bpr` from the arcade package). Leave graphics and sound PROMs stock.

## Braze High Score Save kit

If the board already has a Braze / Brasington HS daughterboard, prefer the single **27256** drop-in in `build/DuoDK-braze.zip` → `braze-27256/dk_12_duodk.bin` (keep the kit installed; do not burn the four CPU-board program chips). See `BURN-BRAZE.txt` inside that zip. The four 2532 images remain as a fallback if you remove the Braze board.

## Cabinet controls (Nintendo Classic edge)

Upright DK panels with two 4-way sticks are already wired for simultaneous sticks. The stock game only reads P2 on the other player’s turn; Duo DK reads **IN1** every frame for player 2.

| Signal | Edge (Nintendo Classic) |
|--------|-------------------------|
| P1 Right / Left / Up / Down / Jump | K / L / M / N / P |
| P2 Right / Left / Up / Down / Jump | 9 / 10 / 11 / 12 / 13 |
| P1 Start / P2 Start | J / 8 |
| Coin | H |

(Exact pin letters vary slightly by pinout sheet; use your board’s Nintendo Classic pinout.)

## MAME test before you burn

```bash
mame dkong -rompath build/roms -window
```

Expect “WRONG CHECKSUMS” — that means the hack is loaded. Map MAME **P2** stick + jump to your second joystick (same bits as the PCB’s IN1).

## IPS distribution

`build/duodk.ips` patches a concatenated 16 KiB program image (5E+5C+5B+5A order). Prefer shipping the four `.bin` files or the patched `dkong.zip` for MAME; burn only the four program bins to iron.
