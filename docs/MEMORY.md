# Duo DK memory / ROM map

Reference disassembly: [`vendor/dkdasm/dkong.asm`](../vendor/dkdasm/dkong.asm) (furrykef/dkdasm).

## ROM — co-op caves

Stock high-score **name entry** at `$1486–$1614` (mode `$15`) is restored. Co-op code lives in reclaimed unused 2P / how-high / attract holes:

| Range | Use |
|-------|-----|
| `$09D6–$0A36` | Frame / init / back (former 2P start modes 2–4) |
| `$0BDA–$0C90` | P2 pass (former how-high; mode 8 → `$0C91`) |
| `$1344–$138E` | Input / paint / score helpers (former 2P GO `$0F`) |
| `$138F–$1395` | `duo_mode10` — always sets mode `$14` (team HS check) |
| `$1396–$13C9` | `duo_spawn_p2` (former 2P GO `$11–$13`) |
| `$1E57–$1E8B` | End-of-level: P1 **or** P2 Y at girl finishes |
| `$3F38–$3FA0` | Promote / rivets / P2 death start |
| `$3FC8–$4000` | Lives draw / P2 spin anim |
| `$21D1–$2207` | Both-dead / lose-life / P2 move (former attract demo) |

### Hooks / patches

| Address | Use |
|---------|-----|
| `$1275` | Mario spawn tail → `JP duo_init` |
| `$19C2` | Main play → `JP duo_frame` |
| `$0098` | Upright input → `CALL duo_in_primary` (IN1 only while mode `$0C`) |
| `$0706–$070A` | Modes 2–4 → `#0A37` (skip reclaimed 2P start) |
| `$0712` | Mode 8 → `duo_skip_howhigh` at `$0732` (timer `$A0`, mode `$0A`; skip how-high) |
| `$0732–$073B` | `duo_skip_howhigh` stub (stock jump-table padding) |
| `$0720`, `$0724–$0728` | Modes `$0F`,`$11–$13` → `#141E` |
| `$130C` | `LD HL,$60B8` — percolate **TEAM SCORE** for name entry |
| `$072C` | Mode `$15` → `#1486` (stock initials; **not** skipped) |
| `$0540` | Live P1+P2 BCD sum → `$60B8` (not stock HS chase) |

After GAME OVER, mode `$10` → `$14` checks `$611C`; if the team total qualifies, mode `$15` runs stock NAME REGISTRATION (one shared name via P1 stick / IN0).

## RAM (hack)

Bak RAM is **outside** the high-score table (`$6100–$61A9`) and HS scratch.

| Address | Use |
|---------|-----|
| `$61D0–$61F6` | `P2_STATE` — P2 mario-personal block (`$27` bytes; past HS scratch `$61CA`) |
| `$6231–$6257` | `P1_BAK` — saved P1 mario block during P2 pass |
| `$6258–$625B` | `P2_SPR_BAK` |
| `$625C–$625F` | `P1_SPR_BAK` |
| `$6260` | `P2_INIT` |
| `$6261` | `P2_DIED` |
| `$6262` | `P2_RAW` (jump edge) |
| `$6263–$6264` | `IN_BAK` — saved InputState |
| `$6265` | `P2_PRIMARY` — survivor uses IN1 as Mario |
| `$6266` | `P2_DEATH` — P2 death-spin active |
| `$6267` | `P2_DTH_CNT` |
| `$6268` | `P2_RIVET_IND` |
| `$6269` | `P1_RIV_BAK` |
| `$626A` | `SCR_BAK` |
| `$626B` | `SCR_OWNER` — who earns jump/prize/rivet/bonus |
| `$626C` | `HAM_OWNER` — who earns hammer smash (from slot at hit) |
| `$626D` | `HAM_SLOT0` — player who grabbed hammer 0 |
| `$626E` | `HAM_SLOT1` — player who grabbed hammer 1 |
| `$6223` | Elevator ride flag (stock `#6398`; per-player via mario swap) |
| `$6A70–$6A73` | Visible P2 sprite |
| `$60B2–$60B4` | P1 score |
| `$60B5–$60B7` | P2 score |
| `$60B8–$60BA` | **TEAM SCORE** (combined; HS + middle label) |
| `$6228` | Shared lives (start 7) |
| `$6048` | `P2NumLives` — cleared on `duo_init` so GO never takes 2P handoff `$17` |

Only `$6200–$6226` is swapped for P2 (not screen/lives/level at `$6227+`).

## Player / I/O (stock)

| Address | Meaning |
|---------|---------|
| `$7C00` IN0 | P1 stick + jump (also name entry) |
| `$7C80` IN1 | P2 stick + jump |
| `$6200` | Mario alive |
| `$694C–$694F` | Mario sprite |
| `$600A` | GameMode2 (`$0C` = playing) |
| `$6010` / `$6011` | InputState / RawInput |

## Play frame (mode `$0C`)

1. Save P1 block + sprite
2. Load P2 into mario regs; feed IN1 (with P2 jump-edge)
3. P2 move / rivets / prize / hammer hooks; `CALL $2808`
4. Store result to P2; paint `$6A70`
5. Restore P1; if P2 died, start P2 death anim (P1 keeps playing)
6. If P1 died and P2 alive, promote P2 into Mario (`P2_PRIMARY`, IN1)
