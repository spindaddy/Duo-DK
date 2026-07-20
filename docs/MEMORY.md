# Duo DK memory / ROM map (Phase 1)

Reference disassembly: [`vendor/dkdasm/dkong.asm`](../vendor/dkdasm/dkong.asm) (furrykef/dkdasm).

## ROM

| Range | Use |
|-------|-----|
| `$0000–$3FFF` | Program EPROMs (16 KiB total) |
| `$1486–$15EB` | **Duo DK code cave** (replaces high-score name entry) |
| `$072C` | Mode `$15` vector → `duo_skip_hs` (skips initials) |
| `$1275` | Mario spawn tail → `JP duo_init` |
| `$19C2` | Main play NOPs → `JP duo_frame` |
| `$08DE` / `$0902` | Start/credit convenience patches |

Almost no free `$FF` padding exists in stock DK — the cave is reclaimed from the high-score entry routine.

## RAM (hack)

| Address | Use |
|---------|-----|
| `$6100–$6126` | `P1_BAK` — saved P1 mario block during P2 pass |
| `$6127–$614D` | `P2_STATE` — P2 mario-personal block (`$27` bytes) |
| `$614E–$6151` | `P2_SPR_BAK` |
| `$6152–$6155` | `P1_SPR_BAK` |
| `$6156` | `P2_INIT` |
| `$6157` | `P2_DIED` |
| `$6158` | `P2_RAW` (jump edge) |
| `$6159–$615A` | saved InputState/RawInput |
| `$615B` | `P2_PRIMARY` — survivor uses IN1 as Mario |
| `$615C` | `P2_DEATH` — P2 death-spin active |
| `$615D` | `P2_DTH_CNT` — spin frames left |
| `$6A70–$6A73` | Visible P2 sprite (X, tile, color, Y) |
| `$60B5–$60B7` | P2 score (stock); filled when `PlayerTurnA=1` during P2 pass |

Only `$6200–$6226` is swapped for P2 (not screen/lives/level at `$6227+`).

## Player / I/O (stock)

| Address | Meaning |
|---------|---------|
| `$7C00` IN0 | P1 stick + jump |
| `$7C80` IN1 | P2 stick + jump |
| `$6200` | Mario alive |
| `$6203` / `$6205` | Mario X / Y |
| `$694C–$694F` | Mario sprite |
| `$600A` | GameMode2 (`$0C` = playing) |
| `$6010` / `$6011` | InputState / RawInput |

## Phase 1 behavior

Each play frame (mode `$0C`):

1. Save P1 block + sprite
2. Load P2 into mario regs; feed IN1 (with P2 jump-edge)
3. `CALL $1AC3` + `CALL $2808`
4. Store result to P2; paint `$6A70`
5. Restore P1; if P2 died, despawn P2 only (P1 keeps playing)
6. If P1 died and P2 alive, promote P2 into Mario (`P2_PRIMARY`, IN1)

## Phase 2+ (not done)

Dual hammers, rivet sharing, barrel steer handoff, separate scores — extend from this swap model or dedicated P2 routines once more ROM is reclaimed (attract / unused tables).
