#!/usr/bin/env python3
"""Build DUO KONG marquee from original DK letter sprites + programmatic U.

Method: extract D / starred O from original; Pillow U; erase DONKEY letter
pixels into white band; restore Pauline; paste DUO; keep KONG byte-identical.
"""
from __future__ import annotations

import math
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SRC = Path(
    "/Users/jasonspindler/.cursor/projects/"
    "Users-jasonspindler-Downloads-Duo-DK/assets/"
    "image-50ed38b3-b77b-4ef0-9777-90721d2d0b2f.png"
)
ART = Path(__file__).resolve().parents[1] / "art"
OUT_NATIVE = ART / "Duo-Kong-marquee-native.png"
OUT_PRINT = ART / "Duo-Kong-marquee.png"
PRINT_SIZE = (6630, 1858)


def dilate(mask: np.ndarray, n: int = 2) -> np.ndarray:
    out = mask.copy()
    for _ in range(n):
        p = np.pad(out, 1, constant_values=False)
        out = (
            out
            | p[:-2, 1:-1]
            | p[2:, 1:-1]
            | p[1:-1, :-2]
            | p[1:-1, 2:]
            | p[:-2, :-2]
            | p[:-2, 2:]
            | p[2:, :-2]
            | p[2:, 2:]
        )
    return out


def components(mask: np.ndarray, min_n: int = 800) -> list[dict]:
    h, w = mask.shape
    labels = np.zeros(mask.shape, dtype=np.int32)
    lid = 0
    comps: list[dict] = []
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or labels[y, x]:
                continue
            lid += 1
            q = deque([(y, x)])
            labels[y, x] = lid
            pix: list[tuple[int, int]] = []
            while q:
                cy, cx = q.popleft()
                pix.append((cy, cx))
                for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    ny, nx = cy + dy, cx + dx
                    if (
                        0 <= ny < h
                        and 0 <= nx < w
                        and mask[ny, nx]
                        and labels[ny, nx] == 0
                    ):
                        labels[ny, nx] = lid
                        q.append((ny, nx))
            if len(pix) < min_n:
                continue
            ys = [p[0] for p in pix]
            xs = [p[1] for p in pix]
            comps.append(
                {
                    "pix": pix,
                    "n": len(pix),
                    "x0": min(xs),
                    "x1": max(xs),
                    "y0": min(ys),
                    "y1": max(ys),
                }
            )
    return sorted(comps, key=lambda c: c["x0"])


def seed_comp(comp: dict, shape: tuple[int, int]) -> np.ndarray:
    s = np.zeros(shape, dtype=bool)
    for y, x in comp["pix"]:
        s[y, x] = True
    return s


def extract_letter(
    arr0: np.ndarray,
    seed: np.ndarray,
    white: np.ndarray,
    black: np.ndarray,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Blue fill + outline only — no open white-band halo in alpha."""
    letter_black = black & dilate(seed, 5)
    letter_white = white & dilate(seed, 3) & dilate(letter_black, 3)
    letter_white |= white & dilate(seed, 2)
    letter = seed | letter_black | letter_white
    # Drop open-band white (mostly-white neighborhood, little blue nearby)
    for y, x in zip(*np.where(letter & white & ~seed)):
        pw = white[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3]
        pb = seed[max(0, y - 3) : y + 4, max(0, x - 3) : x + 4]
        if pw.size and pw.mean() > 0.75 and pb.sum() < 3:
            letter[y, x] = False
    ys, xs = np.where(letter)
    y0, y1, x0, x1 = map(int, (ys.min(), ys.max(), xs.min(), xs.max()))
    rgba = arr0[y0 : y1 + 1, x0 : x1 + 1].copy()
    rgba[~letter[y0 : y1 + 1, x0 : x1 + 1], 3] = 0
    return Image.fromarray(rgba), (x0, y0, x1, y1)


def build_u(height: int, lean: float, blue_rgb: tuple[int, int, int]) -> Image.Image:
    stem, ww, bw = 15, 3, 2
    scale = 4
    body_h = (height - 2 * (ww + bw)) * scale
    body_w = int(body_h * 0.66)
    stem_s, ww_s, bw_s = stem * scale, ww * scale, bw * scale
    margin = bw_s + ww_s + stem_s + 8
    cw, ch = body_w + 2 * margin, body_h + 2 * margin

    def umask(stroke: int) -> np.ndarray:
        m = Image.new("L", (cw, ch), 0)
        d = ImageDraw.Draw(m)
        left, right = margin, margin + body_w
        top, bot = margin, margin + body_h
        rad = (right - left) / 2.0
        cx = (left + right) / 2.0
        cy_arc = bot - rad
        pts: list[tuple[int, int]] = [(left, top), (left, int(cy_arc))]
        for deg in range(180, -1, -2):
            ang = math.radians(deg)
            pts.append(
                (
                    int(cx + rad * math.cos(ang)),
                    int(cy_arc + rad * math.sin(ang)),
                )
            )
        pts.append((right, top))
        d.line(pts, fill=255, width=stroke, joint="curve")
        r = max(1, stroke // 2)
        d.ellipse([left - r, top - r, left + r, top + r], fill=255)
        d.ellipse([right - r, top - r, right + r, top + r], fill=255)
        m = m.filter(ImageFilter.GaussianBlur(radius=0.5))
        return np.array(m) >= 100

    def layer_rgba(mask: np.ndarray, rgb: tuple[int, int, int]) -> Image.Image:
        out = np.zeros((ch, cw, 4), dtype=np.uint8)
        out[mask, 0] = rgb[0]
        out[mask, 1] = rgb[1]
        out[mask, 2] = rgb[2]
        out[mask, 3] = 255
        return Image.fromarray(out)

    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    layer = Image.alpha_composite(
        layer, layer_rgba(umask(stem_s + 2 * ww_s + 2 * bw_s), (0, 0, 0))
    )
    layer = Image.alpha_composite(
        layer, layer_rgba(umask(stem_s + 2 * ww_s), (255, 255, 255))
    )
    layer = Image.alpha_composite(layer, layer_rgba(umask(stem_s), blue_rgb))

    cy = ch / 2.0
    extra = int(abs(lean) * ch) + 10
    pad = Image.new("RGBA", (cw + 2 * extra, ch), (0, 0, 0, 0))
    pad.paste(layer, (extra, 0))
    sheared = pad.transform(
        pad.size,
        Image.Transform.AFFINE,
        (1.0, lean, -lean * cy, 0.0, 1.0, 0.0),
        resample=Image.Resampling.BILINEAR,
    )
    a = np.array(sheared)
    ys, xs = np.where(a[:, :, 3] > 0)
    u = sheared.crop(
        (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    )
    nw = max(1, int(round(u.size[0] * height / u.size[1])))
    return u.resize((nw, height), Image.Resampling.LANCZOS)


def main() -> None:
    original = Image.open(SRC).convert("RGBA")
    arr0 = np.array(original)
    h, w = arr0.shape[:2]
    r0 = arr0[:, :, 0].astype(np.int16)
    g0 = arr0[:, :, 1].astype(np.int16)
    b0 = arr0[:, :, 2].astype(np.int16)

    blue = (b0 > 90) & (b0 > r0 + 30) & (b0 > g0 + 15) & (r0 < 100) & (g0 < 130)
    white = (r0 > 200) & (g0 > 200) & (b0 > 200)
    black = (r0 < 55) & (g0 < 55) & (b0 < 55)
    stripe = ((r0 > 160) & (g0 < 110) & (b0 < 90)) | (
        (r0 > 190) & (g0 > 150) & (b0 < 90) & (g0 > b0 + 40)
    )

    band_w = (r0 > 220) & (g0 > 220) & (b0 > 220)
    bc = np.full(w, np.nan)
    for x in range(w):
        ys = np.where(band_w[:, x])[0]
        if len(ys) > 10:
            bc[x] = ys.mean()
    bc = np.interp(np.arange(w), np.where(~np.isnan(bc))[0], bc[~np.isnan(bc)])
    near_band = np.zeros((h, w), dtype=bool)
    for x in range(w):
        cy = int(bc[x])
        near_band[max(0, cy - 85) : min(h, cy + 85), x] = True
    blue2 = blue & near_band

    majors = components(blue2)
    assert len(majors) >= 10, len(majors)
    donkey, kong = majors[:6], majors[6:10]

    # --- D and starred O (DONKEY O is complete + starred; KONG O often merges with K) ---
    d_img, d_box = extract_letter(arr0, seed_comp(donkey[0], (h, w)), white, black)
    o_img, o_box = extract_letter(arr0, seed_comp(donkey[1], (h, w)), white, black)
    print("D", d_img.size, d_box)
    print("O", o_img.size, o_box, "(starred from DONKEY; same art as KONG O)")

    da = np.array(d_img)
    dm = (
        (da[:, :, 2] > 90)
        & (da[:, :, 2] > da[:, :, 0].astype(int) + 30)
        & (da[:, :, 3] > 200)
    )
    blue_rgb = tuple(int(v) for v in np.median(da[dm][:, :3], axis=0))

    lxs, lys = [], []
    for y in range(kong[0]["y0"], kong[0]["y1"] + 1):
        xs = np.where(blue2[y, kong[0]["x0"] : kong[0]["x0"] + 40])[0]
        if len(xs):
            lxs.append(kong[0]["x0"] + int(xs[0]))
            lys.append(y)
    lean = float(np.polyfit(lys, lxs, 1)[0])
    print(f"lean={lean:.4f} blue={blue_rgb}")

    xs_f, bots = [], []
    for x in range(kong[0]["x0"], kong[-1]["x1"] + 1):
        ys = np.where(blue2[:, x])[0]
        if len(ys) > 5:
            xs_f.append(x)
            bots.append(int(ys.max()))
    slope_bot = float(np.polyfit(xs_f, bots, 1)[0])
    k_sx = kong[0]["x0"] + 15
    bot_b = int(np.where(blue2[:, k_sx])[0].max()) - slope_bot * k_sx
    yk_gap = kong[0]["x0"] - donkey[5]["x1"] - 1

    u_img = build_u(d_img.size[1], lean, blue_rgb)
    print("U", u_img.size)
    d_img.save(ART / "_spr_D.png")
    u_img.save(ART / "_spr_U.png")
    o_img.save(ART / "_spr_O_kong.png")

    if o_img.size[1] != d_img.size[1]:
        nw = max(1, int(round(o_img.size[0] * d_img.size[1] / o_img.size[1])))
        o_s = o_img.resize((nw, d_img.size[1]), Image.Resampling.LANCZOS)
    else:
        o_s = o_img

    # --- Pauline tight bbox ---
    zone = np.zeros((h, w), dtype=bool)
    zone[0:128, 248:440] = True
    brown = (
        zone
        & (r0 > 70)
        & (r0 < 130)
        & (g0 > 35)
        & (g0 < 80)
        & (b0 < 45)
        & (r0 > g0 + 10)
    )
    hair = zone & (r0 > 200) & (g0 > 110) & (g0 < 190) & (b0 < 70) & (r0 > g0 + 40)
    skin = zone & (r0 > 195) & (g0 > 140) & (g0 < 200) & (b0 > 110) & (b0 < 170)
    dress = zone & (r0 > 140) & (g0 < 70) & (b0 < 70)
    py, px = np.where(brown | hair | skin | dress)
    pauline_bbox = (
        max(0, int(px.min()) - 2),
        max(0, int(py.min()) - 2),
        min(w - 1, int(px.max()) + 2),
        min(128, int(py.max()) + 2),
    )
    print("Pauline", pauline_bbox)
    pauline_crop = original.crop(pauline_bbox)

    # --- DONKEY erase: letter-colored + JPEG fringe ONLY (never blank wipe) ---
    donk_seed = np.zeros((h, w), dtype=bool)
    for c in donkey:
        for y, x in c["pix"]:
            donk_seed[y, x] = True

    letter_black = black & dilate(donk_seed, 6)
    letter_white = white & dilate(donk_seed, 3) & dilate(letter_black, 4)
    donk_mask = donk_seed | letter_black | letter_white

    # JPEG / AA fringe: near letters, not stripe, not clean white
    near8 = dilate(donk_seed, 8)
    fringe = near8 & ~donk_mask & ~stripe & near_band
    clean_white = (r0 > 225) & (g0 > 225) & (b0 > 225)
    fringe &= ~clean_white
    # gray / bluish residue only
    grayish = (np.abs(r0.astype(int) - g0) < 45) & (np.abs(g0.astype(int) - b0) < 45)
    weak_blue = (b0 > r0) & (b0 < 160) & (r0 < 140)
    darkish = (r0 < 180) & (g0 < 180) & (b0 < 180)
    donk_mask |= fringe & (grayish | weak_blue | darkish)

    px0, py0, px1, py1 = pauline_bbox
    donk_mask[py0 : py1 + 1, px0 : px1 + 1] = False
    donk_mask[:, kong[0]["x0"] - 3 :] = False
    donk_mask[:, : max(0, donkey[0]["x0"] - 8)] = False

    print("donk_mask", int(donk_mask.sum()))

    whites = []
    for x in range(430, 570, 3):
        cy = int(bc[x])
        for y in range(cy - 6, cy + 6):
            if band_w[y, x] and not donk_mask[y, x]:
                whites.append(arr0[y, x, :3])
    med = np.median(np.stack(whites), axis=0).astype(int)
    WHITE = (int(med[0]), int(med[1]), int(med[2]), 255)

    work_a = arr0.copy()
    work_a[donk_mask] = WHITE
    work = Image.fromarray(work_a)

    # LAST before DUO
    work.paste(pauline_crop, (pauline_bbox[0], pauline_bbox[1]))

    # --- Place DUO on shared KONG baseline ---
    def blue_bottom(sprite: Image.Image) -> int:
        a = np.array(sprite)
        r, g, b, al = a[:, :, 0], a[:, :, 1], a[:, :, 2], a[:, :, 3]
        bm = (b > 90) & (b > r.astype(int) + 30) & (al > 200)
        if not bm.any():
            return int(np.where(al > 128)[0].max())
        return int(np.where(bm)[0].max())

    def paste_letter(base: Image.Image, sprite: Image.Image, x: int) -> None:
        bb = blue_bottom(sprite)
        cx = x + sprite.size[0] // 2
        y = int(round((bot_b + slope_bot * cx) - bb))
        base.paste(sprite, (int(x), y), sprite)

    sprite_gap = -6
    k_x0 = kong[0]["x0"]
    oa = np.array(o_s)
    ob = (
        (oa[:, :, 2] > 90)
        & (oa[:, :, 2] > oa[:, :, 0].astype(int) + 30)
        & (oa[:, :, 3] > 200)
    )
    o_blue_right = int(np.where(ob)[1].max())
    x_o = k_x0 - yk_gap - 1 - o_blue_right
    x_u = x_o - sprite_gap - u_img.size[0]
    x_d = x_u - sprite_gap - d_img.size[0]
    print(f"DUO @ {x_d},{x_u},{x_o}  K@{k_x0} gap={yk_gap}")

    paste_letter(work, d_img, x_d)
    paste_letter(work, u_img, x_u)
    paste_letter(work, o_s, x_o)

    kong_seed = np.zeros((h, w), dtype=bool)
    for c in kong:
        for y, x in c["pix"]:
            kong_seed[y, x] = True
    kong_full = kong_seed | (dilate(kong_seed, 5) & (white | black))
    final = np.array(work)
    final[kong_full] = arr0[kong_full]

    # Restore any stripe pixels accidentally whitened
    fr, fg, fb = [final[:, :, i].astype(np.int16) for i in range(3)]
    destroyed = ((fr > 230) & (fg > 230) & (fb > 230)) & stripe
    final[destroyed] = arr0[destroyed]

    # Wipe residual gray JPEG ghosts near old DONKEY (protect DUO + Pauline)
    blue_n = (
        (fb > 90) & (fb > fr + 30) & (fb > fg + 15) & (fr < 100) & (fg < 130)
    )
    protect = dilate(blue_n, 5)
    clean = (fr > 245) & (fg > 245) & (fb > 245)
    residue = (
        dilate(donk_seed, 9)
        & ~protect
        & ~stripe
        & ~clean
        & near_band
        & (np.abs(fr - fg) < 50)
        & (np.abs(fg - fb) < 50)
        & (fr > 40)
    )
    residue[py0 : py1 + 1, px0 : px1 + 1] = False
    residue[:, kong[0]["x0"] - 2 :] = False
    final[residue] = WHITE

    # Soft Pauline restore under DUO overlap
    pc = arr0[py0 : py1 + 1, px0 : px1 + 1]
    reg = final[py0 : py1 + 1, px0 : px1 + 1].copy()
    rr, gg, bb = reg[:, :, 0].astype(int), reg[:, :, 1].astype(int), reg[:, :, 2].astype(int)
    is_duo = (bb > 90) & (bb > rr + 30) & (bb > gg + 15) & (rr < 100)
    is_duo_edge = dilate(is_duo, 3) & (
        ((rr > 200) & (gg > 200) & (bb > 200)) | ((rr < 55) & (gg < 55) & (bb < 55))
    )
    keep = is_duo | is_duo_edge
    reg[~keep] = pc[~keep]
    final[py0 : py1 + 1, px0 : px1 + 1] = reg

    final[kong_full] = arr0[kong_full]
    assert np.array_equal(final[kong_full], arr0[kong_full]), "KONG altered"
    print("KONG byte-identical OK")

    work = Image.fromarray(final)
    work.save(OUT_NATIVE)
    work.resize(PRINT_SIZE, Image.Resampling.LANCZOS).save(OUT_PRINT)
    print("saved", OUT_NATIVE, work.size)
    print("saved", OUT_PRINT, PRINT_SIZE)

    side = Image.new("RGB", (1300, 320), (30, 30, 30))
    side.paste(original.crop((260, 30, 910, 255)).resize((640, 225)), (10, 50))
    side.paste(work.crop((260, 30, 910, 255)).resize((640, 225)), (650, 50))
    dr = ImageDraw.Draw(side)
    dr.text((10, 10), "ORIGINAL", fill=(255, 220, 0))
    dr.text((650, 10), "DUO KONG", fill=(0, 255, 200))
    side.save(ART / "_dbg_side_by_side.png")
    work.crop((260, 30, 910, 255)).save(ART / "_verify_title.png")
    work.crop(pauline_bbox).save(ART / "_verify_pauline.png")
    duo = work.crop((max(0, x_d - 8), 50, k_x0 + 8, 250))
    duo.resize((duo.size[0] * 2, duo.size[1] * 2), Image.Resampling.NEAREST).save(
        ART / "_dbg_duo_x2.png"
    )


if __name__ == "__main__":
    main()
