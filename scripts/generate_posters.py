r"""Generate the demo poster images from local shapes and typography."""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "static" / "images" / "posters"
W, H = 600, 900

FONT_DIR = Path("C:/Windows/Fonts")
SERIF = FONT_DIR / "georgiab.ttf"
SERIF_LIGHT = FONT_DIR / "georgia.ttf"
SANS = FONT_DIR / "bahnschrift.ttf"
SANS_BOLD = FONT_DIR / "arialbd.ttf"
DISPLAY = FONT_DIR / "ariblk.ttf"


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size=size)


def gradient(top: tuple[int, int, int], bottom: tuple[int, int, int], size=(W, H)) -> Image.Image:
    img = Image.new("RGB", size, top)
    draw = ImageDraw.Draw(img)
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line((0, y, size[0], y), fill=color)
    return img


def radial_glow(img: Image.Image, center, radius, color, opacity=180):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x, y = center
    for i in range(18, 0, -1):
        r = radius * i / 18
        alpha = int(opacity * (1 - i / 19) ** 1.8)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(*color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(radius * 0.16))
    img.alpha_composite(layer) if img.mode == "RGBA" else img.paste(layer, (0, 0), layer)


def grain(img: Image.Image, rng: random.Random, strength=16):
    noise = Image.effect_noise(img.size, strength).convert("L")
    grain_layer = Image.merge("RGB", (noise, noise, noise))
    return Image.blend(img, grain_layer, 0.055)


def vignette(img: Image.Image, strength=130):
    mask = Image.new("L", img.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((-W * 0.22, -H * 0.16, W * 1.22, H * 1.16), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(95))
    dark = Image.new("RGB", img.size, (0, 0, 0))
    return Image.composite(img, dark, mask)


def wrap(draw, text, fnt, max_width):
    words = text.split()
    lines, current = [], ""
    for word in words:
        attempt = f"{current} {word}".strip()
        if draw.textlength(attempt, font=fnt) <= max_width:
            current = attempt
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def centered(draw, text, y, fnt, fill, max_width=W - 100, spacing=12):
    for line in wrap(draw, text, fnt, max_width):
        width = draw.textlength(line, font=fnt)
        draw.text(((W - width) / 2, y), line, font=fnt, fill=fill)
        y += fnt.size + spacing
    return y


def spaced_text(draw, xy, text, fnt, fill, tracking=8):
    x, y = xy
    for char in text:
        draw.text((x, y), char, font=fnt, fill=fill)
        x += draw.textlength(char, font=fnt) + tracking


def spaced_width(draw, text, fnt, tracking=8):
    return sum(draw.textlength(c, font=fnt) + tracking for c in text) - tracking


def footer(img: Image.Image, draw: ImageDraw.ImageDraw, *, top="A COPS RELEASE", bottom="IN THEATRES"):
    draw.line((60, H - 82, W - 60, H - 82), fill=(255, 255, 255, 55), width=1)
    small = font(SANS, 11)
    draw.text((60, H - 66), top, font=small, fill=(235, 235, 235))
    draw.text((W - 60 - draw.textlength(bottom, font=small), H - 66), bottom, font=small, fill=(200, 200, 200))


def finish(img: Image.Image, name: str, rng: random.Random):
    img = img.convert("RGB")
    img = vignette(grain(img, rng))
    img.save(OUT / name, quality=93, optimize=True, progressive=True)


def poster_odyssey():
    rng = random.Random(101)
    img = gradient((3, 14, 24), (1, 7, 10)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # Stars
    for _ in range(110):
        x, y = rng.randint(20, W - 20), rng.randint(20, 470)
        r = rng.choice([1, 1, 1, 2])
        draw.ellipse((x, y, x + r, y + r), fill=(225, 215, 185, rng.randint(60, 170)))
    # Moon and its reflection path
    radial_glow(img, (W // 2, 260), 185, (238, 213, 154), 110)
    draw = ImageDraw.Draw(img)
    draw.ellipse((W // 2 - 83, 177, W // 2 + 83, 343), fill=(235, 216, 171))
    draw.ellipse((W // 2 - 60, 194, W // 2 + 98, 326), fill=(246, 231, 194))
    draw.line((0, 448, W, 448), fill=(181, 186, 161, 90), width=1)
    # Sea bands
    for i in range(26):
        y = 452 + i * 15
        shade = 55 + i * 2
        draw.line((0, y, W, y), fill=(9, min(95, shade), min(102, shade + 6), 180), width=1)
    # Ship silhouette
    hull = [(214, 585), (386, 585), (355, 620), (245, 620)]
    draw.polygon(hull, fill=(3, 8, 10))
    draw.rectangle((292, 470, 298, 590), fill=(3, 8, 10))
    draw.polygon([(298, 478), (392, 560), (298, 570)], fill=(10, 18, 19))
    draw.polygon([(292, 495), (238, 565), (292, 572)], fill=(8, 15, 16))
    draw.polygon([(196, 585), (262, 585), (250, 605), (210, 605)], fill=(2, 6, 8))
    for i in range(8):
        draw.arc((230 + i * 6, 620 + i * 2, 370 - i * 6, 660 + i * 2), 5, 175, fill=(110, 132, 126, 90), width=1)
    # Typography
    top = font(SANS, 13)
    draw.text((60, 58), "A CHRISTOPHER NOLAN FILM", font=top, fill=(213, 198, 166))
    title = font(SERIF, 67)
    tw = draw.textlength("THE ODYSSEY", font=title)
    draw.text(((W - tw) / 2, 672), "THE ODYSSEY", font=title, fill=(238, 219, 176))
    tag = font(SERIF_LIGHT, 19)
    centered(draw, "The journey home is only the beginning.", 760, tag, (207, 201, 182), max_width=460, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="JULY 2026")
    finish(img, "the-odyssey.jpg", rng)


def poster_alien():
    rng = random.Random(202)
    img = gradient((1, 7, 5), (5, 18, 11)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    radial_glow(img, (300, 170), 230, (97, 180, 104), 95)
    draw = ImageDraw.Draw(img)
    # Narrow beam
    draw.polygon([(286, 0), (314, 0), (350, 610), (250, 610)], fill=(105, 165, 105, 22))
    # Eggs
    for cx, cy, rx, ry, tilt in [(168, 694, 82, 120, 8), (300, 710, 95, 143, 0), (456, 700, 70, 110, -7)]:
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(3, 9, 6), outline=(80, 113, 78), width=2)
        draw.arc((cx - rx * 0.55, cy - ry * 0.72, cx + rx * 0.55, cy - ry * 0.05), 200, 340, fill=(130, 159, 118), width=2)
        draw.arc((cx - rx * 0.66, cy - ry * 0.72, cx + rx * 0.66, cy + ry * 0.12), 20, 160, fill=(56, 87, 63), width=1)
        for k in range(3):
            draw.line((cx - rx * .3 + k * 28, cy - ry * .78, cx - rx * .18 + k * 28, cy - ry * .58), fill=(124, 149, 111), width=1)
    # Alien silhouette suggestion: elongated head
    draw.ellipse((410, 565, 520, 655), fill=(2, 6, 5))
    draw.polygon([(462, 606), (550, 620), (486, 648), (460, 628)], fill=(2, 6, 5))
    draw.ellipse((442, 599, 458, 613), fill=(86, 137, 92))
    # Type
    draw.text((60, 58), "IN SPACE, TERROR EVOLVES", font=font(SANS, 13), fill=(139, 183, 145))
    title = font(SANS_BOLD, 102)
    tw = draw.textlength("ALIEN", font=title)
    draw.text(((W - tw) / 2, 445), "ALIEN", font=title, fill=(222, 231, 218))
    sub = font(SANS, 30)
    sw = spaced_width(draw, "ROMULUS", sub, 18)
    spaced_text(draw, ((W - sw) / 2, 563), "ROMULUS", sub, (154, 196, 156), 18)
    tag = font(SANS, 15)
    centered(draw, "THE DARKEST PLACE IS BEYOND THE STARS.", 785, tag, (156, 181, 160), max_width=480, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="AUGUST 2024")
    finish(img, "alien-romulus.jpg", rng)


def poster_oppenheimer():
    rng = random.Random(303)
    img = gradient((8, 4, 3), (2, 2, 2)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    radial_glow(img, (300, 390), 330, (255, 119, 29), 140)
    draw = ImageDraw.Draw(img)
    # Blast disc and smoke
    for r, color in [(142, (255, 221, 150)), (120, (255, 168, 61)), (92, (255, 112, 24))]:
        draw.ellipse((300 - r, 390 - r, 300 + r, 390 + r), fill=color)
    draw.ellipse((230, 330, 370, 445), fill=(255, 238, 198))
    for i in range(14):
        y = 300 - i * 9
        spread = 80 + i * 16
        draw.arc((300 - spread, y - 38, 300 + spread, y + 38), 190, 350, fill=(120, 63, 30, 150), width=2)
    for _ in range(45):
        x, y = rng.randint(80, 520), rng.randint(60, 500)
        draw.line((x, y, x + rng.randint(-10, 10), y + rng.randint(5, 24)), fill=(255, 183, 81, rng.randint(40, 130)), width=1)
    # Silhouette spectator
    draw.ellipse((284, 682, 316, 718), fill=(4, 3, 3))
    draw.polygon([(276, 752), (324, 752), (336, 866), (264, 866)], fill=(4, 3, 3))
    draw.ellipse((278, 672, 322, 700), fill=(4, 3, 3))
    draw.rectangle((270, 698, 330, 704), fill=(4, 3, 3))
    # Type
    draw.text((60, 58), "THE WORLD FOREVER CHANGES", font=font(SANS, 12), fill=(238, 170, 102))
    title = font(SANS, 53)
    tw = spaced_width(draw, "OPPENHEIMER", title, 7)
    spaced_text(draw, ((W - tw) / 2, 484), "OPPENHEIMER", title, (250, 242, 225), 7)
    tag = font(SANS, 14)
    centered(draw, "THE WORLD CHANGED WHEN THE LIGHT ARRIVED.", 775, tag, (213, 171, 132), max_width=480, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="JULY 2023")
    finish(img, "oppenheimer.jpg", rng)


def poster_barbie():
    rng = random.Random(404)
    img = gradient((255, 92, 170), (255, 203, 226)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # Stripes
    for x in range(-300, 900, 74):
        draw.polygon([(x, 0), (x + 30, 0), (x + 210, H), (x + 180, H)], fill=(255, 255, 255, 18))
    radial_glow(img, (300, 360), 245, (255, 241, 176), 140)
    draw = ImageDraw.Draw(img)
    draw.ellipse((225, 220, 375, 370), fill=(255, 235, 140))
    # Abstract doll silhouette / star burst
    draw.ellipse((282, 425, 318, 461), fill=(90, 16, 60))
    draw.polygon([(272, 466), (328, 466), (350, 620), (250, 620)], fill=(90, 16, 60))
    draw.polygon([(272, 485), (238, 585), (256, 592), (292, 500)], fill=(90, 16, 60))
    draw.polygon([(328, 485), (362, 585), (344, 592), (308, 500)], fill=(90, 16, 60))
    for i in range(12):
        ang = i * math.pi / 6
        x1, y1 = 300 + math.cos(ang) * 60, 535 + math.sin(ang) * 60
        x2, y2 = 300 + math.cos(ang) * 104, 535 + math.sin(ang) * 104
        draw.line((x1, y1, x2, y2), fill=(255, 255, 255, 95), width=3)
    title = font(DISPLAY, 132)
    tw = draw.textlength("BARBIE", font=title)
    draw.text(((W - tw) / 2, 650), "BARBIE", font=title, fill=(255, 255, 255), stroke_width=2, stroke_fill=(191, 35, 111))
    tag = font(SANS, 15)
    centered(draw, "A PERFECT WORLD HAS A VERY IMPERFECT EDGE.", 790, tag, (104, 20, 69), max_width=460, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="JULY 2023")
    finish(img, "barbie.jpg", rng)


def poster_tenet():
    rng = random.Random(505)
    img = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W // 2, H), fill=(126, 15, 31))
    draw.rectangle((W // 2, 0, W, H), fill=(7, 39, 67))
    for y in range(H):
        t = y / H
        draw.line((0, y, 8, y), fill=(196, 41, 55, 70))
        draw.line((W - 8, y, W, y), fill=(30, 104, 145, 70))
    radial_glow(img, (300, 320), 250, (238, 231, 218), 55)
    draw = ImageDraw.Draw(img)
    # Circular time motif
    for r in (142, 168, 204):
        draw.arc((300 - r, 320 - r, 300 + r, 320 + r), 30, 210, fill=(236, 236, 230, 150), width=2)
        draw.arc((300 - r, 320 - r, 300 + r, 320 + r), 210, 390, fill=(236, 236, 230, 50), width=1)
    draw.polygon([(300, 148), (315, 180), (300, 172), (285, 180)], fill=(244, 240, 228))
    draw.polygon([(300, 492), (315, 460), (300, 468), (285, 460)], fill=(244, 240, 228))
    draw.line((300, 150, 300, 490), fill=(244, 240, 228, 60), width=1)
    title = font(SANS, 121)
    tw = spaced_width(draw, "TENET", title, 22)
    spaced_text(draw, ((W - tw) / 2, 610), "TENET", title, (250, 247, 238), 22)
    tag = font(SANS, 15)
    centered(draw, "TIME RUNS BACKWARD. TRUST NOTHING.", 760, tag, (235, 228, 213), max_width=440, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="AUGUST 2020")
    finish(img, "tenet.jpg", rng)


def poster_coco():
    rng = random.Random(606)
    img = gradient((32, 9, 64), (9, 4, 22)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # Papel picado
    for i, x in enumerate(range(-20, W + 40, 80)):
        color = [(255, 171, 54), (232, 63, 111), (87, 191, 160), (244, 204, 92)][i % 4]
        draw.polygon([(x, 0), (x + 72, 0), (x + 36, 54)], fill=(*color, 150))
    radial_glow(img, (300, 360), 260, (255, 154, 46), 120)
    draw = ImageDraw.Draw(img)
    draw.ellipse((215, 270, 385, 440), fill=(255, 181, 61))
    # Guitar silhouette
    draw.ellipse((235, 480, 365, 690), fill=(23, 8, 18))
    draw.ellipse((262, 535, 338, 623), fill=(255, 170, 52, 70))
    draw.rectangle((288, 620, 312, 790), fill=(23, 8, 18))
    draw.ellipse((270, 770, 330, 820), fill=(23, 8, 18))
    for i in range(4):
        draw.line((292, 640 + i * 26, 308, 640 + i * 26), fill=(236, 175, 70), width=2)
    # Marigold petals
    for _ in range(80):
        x, y = rng.randint(0, W), rng.randint(470, H - 40)
        draw.ellipse((x, y, x + rng.randint(2, 5), y + rng.randint(2, 4)), fill=(255, 158, 45, rng.randint(40, 130)))
    title = font(SERIF, 132)
    tw = draw.textlength("COCO", font=title)
    draw.text(((W - tw) / 2, 620), "COCO", font=title, fill=(255, 211, 107), stroke_width=2, stroke_fill=(47, 18, 23))
    tag = font(SANS, 15)
    centered(draw, "SOME SONGS NEVER LEAVE THE FAMILY.", 790, tag, (242, 214, 167), max_width=450, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="NOVEMBER 2017")
    finish(img, "coco.jpg", rng)


def poster_man_of_steel():
    rng = random.Random(707)
    img = gradient((8, 20, 34), (2, 6, 11)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # Cold light and metallic rays
    radial_glow(img, (300, 275), 265, (91, 161, 208), 105)
    draw = ImageDraw.Draw(img)
    for i in range(40):
        x = rng.randint(0, W)
        draw.line((x, 0, x + rng.randint(-120, 120), H), fill=(142, 189, 221, rng.randint(6, 20)), width=1)
    # Abstract shield / S
    shield = [(300, 150), (410, 184), (394, 330), (300, 428), (206, 330), (190, 184)]
    draw.polygon(shield, outline=(183, 216, 237, 160), width=3)
    s_font = font(SANS_BOLD, 150)
    box = draw.textbbox((0, 0), "S", font=s_font)
    sw, sh = box[2] - box[0], box[3] - box[1]
    draw.text((300 - sw / 2 - box[0], 286 - sh / 2 - box[1]), "S", font=s_font,
              fill=(239, 244, 245), stroke_width=2, stroke_fill=(197, 216, 228))
    # Red cape streak
    draw.polygon([(250, 410), (352, 360), (420, 520), (300, 470), (235, 535)], fill=(137, 18, 24, 190))
    # Ground
    draw.polygon([(0, 700), (W, 670), (W, H), (0, H)], fill=(4, 10, 15))
    for i in range(8):
        draw.line((0, 720 + i * 16, W, 690 + i * 16), fill=(74, 102, 119, 40), width=1)
    title = font(SANS, 55)
    tw = spaced_width(draw, "MAN OF STEEL", title, 7)
    spaced_text(draw, ((W - tw) / 2, 570), "MAN OF STEEL", title, (230, 240, 245), 7)
    tag = font(SANS, 14)
    centered(draw, "A WORLD MADE OF STEEL STILL NEEDS HOPE.", 780, tag, (169, 196, 213), max_width=470, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="JUNE 2013")
    finish(img, "man-of-steel.jpg", rng)


def poster_spider_man():
    rng = random.Random(808)
    img = gradient((161, 23, 36), (8, 47, 95)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    # Web
    center = (90, 60)
    for angle in range(0, 360, 18):
        rad = math.radians(angle)
        draw.line((center[0], center[1], center[0] + math.cos(rad) * 1100, center[1] + math.sin(rad) * 1100), fill=(255, 238, 224, 55), width=2)
    for r in range(75, 850, 62):
        draw.arc((center[0] - r, center[1] - r, center[0] + r, center[1] + r), 12, 160, fill=(255, 238, 224, 38), width=1)
    # Abstract spider mark
    draw.ellipse((276, 310, 324, 392), fill=(20, 9, 15))
    draw.ellipse((286, 270, 314, 318), fill=(20, 9, 15))
    for sx, sy, ex, ey in [(284, 330, 210, 270), (284, 350, 186, 340), (284, 370, 208, 420),
                           (316, 330, 390, 270), (316, 350, 414, 340), (316, 370, 392, 420)]:
        draw.line((sx, sy, ex, ey), fill=(20, 9, 15), width=11)
        draw.ellipse((ex - 7, ey - 7, ex + 7, ey + 7), fill=(20, 9, 15))
    # City skyline
    draw.rectangle((0, 720, W, H), fill=(7, 13, 25, 220))
    x = 0
    while x < W:
        bw, bh = rng.randint(24, 64), rng.randint(35, 150)
        draw.rectangle((x, 720 - bh, x + bw, 720), fill=(10, 18, 31, 235))
        for wy in range(720 - bh + 10, 710, 16):
            for wx in range(x + 8, x + bw - 6, 13):
                if rng.random() < 0.35:
                    draw.rectangle((wx, wy, wx + 3, wy + 4), fill=(240, 184, 79, 150))
        x += bw + rng.randint(6, 15)
    # Type
    draw.text((60, 58), "THE ORIGINAL WEB-SLINGER", font=font(SANS, 13), fill=(255, 222, 194))
    title = font(SANS, 66)
    tw = spaced_width(draw, "SPIDER-MAN", title, 4)
    spaced_text(draw, ((W - tw) / 2, 505), "SPIDER-MAN", title, (255, 244, 231), 4)
    year = font(SANS, 19)
    yw = spaced_width(draw, "2002", year, 8)
    spaced_text(draw, ((W - yw) / 2, 592), "2002", year, (255, 194, 104), 8)
    tag = font(SANS, 14)
    centered(draw, "A HERO IS BORN BETWEEN THE WEBS.", 780, tag, (255, 225, 205), max_width=440, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="MAY 2002")
    finish(img, "spider-man-2002.jpg", rng)


def poster_titanic():
    rng = random.Random(909)
    img = gradient((3, 12, 30), (1, 5, 14)).convert("RGBA")
    draw = ImageDraw.Draw(img)
    for _ in range(130):
        x, y = rng.randint(10, W - 10), rng.randint(10, 470)
        r = rng.choice([1, 1, 2])
        draw.ellipse((x, y, x + r, y + r), fill=(236, 240, 246, rng.randint(70, 180)))
    radial_glow(img, (438, 210), 130, (223, 230, 244), 80)
    draw = ImageDraw.Draw(img)
    draw.ellipse((398, 170, 478, 250), fill=(229, 235, 245))
    # Iceberg
    draw.polygon([(0, 560), (110, 435), (205, 505), (285, 470), (360, 570), (0, 620)], fill=(103, 143, 162))
    draw.polygon([(0, 580), (80, 500), (180, 545), (275, 505), (360, 590), (0, 640)], fill=(142, 179, 194))
    # Ship
    draw.polygon([(172, 545), (455, 545), (420, 590), (205, 590)], fill=(8, 11, 18))
    draw.rectangle((235, 475, 390, 545), fill=(9, 13, 21))
    draw.rectangle((252, 445, 370, 478), fill=(10, 15, 24))
    for i in range(2):
        draw.rectangle((272 + i * 60, 410, 287 + i * 60, 448), fill=(9, 13, 21))
    for xx in range(245, 386, 14):
        for yy in range(484, 540, 13):
            draw.rectangle((xx, yy, xx + 5, yy + 4), fill=(245, 196, 105, 210))
    # Reflection
    draw.polygon([(205, 592), (420, 592), (360, 650), (250, 650)], fill=(28, 35, 46, 100))
    for i in range(8):
        draw.line((205 + i * 8, 650 + i * 4, 420 - i * 8, 650 + i * 4), fill=(94, 118, 132, 45), width=1)
    title = font(SERIF, 82)
    tw = draw.textlength("TITANIC", font=title)
    draw.text(((W - tw) / 2, 650), "TITANIC", font=title, fill=(234, 214, 167))
    tag = font(SERIF_LIGHT, 18)
    centered(draw, "A LOVE STORY AGAINST THE EDGE OF THE ATLANTIC.", 770, tag, (203, 209, 218), max_width=470, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="DECEMBER 1997")
    finish(img, "titanic.jpg", rng)


def poster_knives_out():
    rng = random.Random(1111)
    img = gradient((44, 9, 18), (7, 5, 10)).convert("RGBA")
    radial_glow(img, (300, 225), 210, (210, 160, 92), 105)
    draw = ImageDraw.Draw(img)
    # A round library window, then a knife cutting across the frame.
    draw.ellipse((158, 68, 442, 352), outline=(213, 181, 133, 120), width=3)
    draw.ellipse((181, 91, 419, 329), outline=(126, 74, 56, 150), width=1)
    for angle in range(0, 360, 30):
        rad = math.radians(angle)
        draw.line((300, 210, 300 + math.cos(rad) * 152, 210 + math.sin(rad) * 152),
                  fill=(96, 55, 43, 60), width=1)
    draw.ellipse((286, 196, 314, 224), fill=(222, 190, 133, 180))
    # Blade and handle.
    draw.polygon([(137, 508), (382, 250), (410, 277), (171, 542)], fill=(216, 220, 216, 235))
    draw.polygon([(137, 508), (171, 542), (159, 559), (125, 524)], fill=(166, 170, 169, 220))
    draw.line((363, 269, 393, 297), fill=(255, 248, 226, 190), width=3)
    draw.rectangle((92, 520, 139, 557), fill=(98, 20, 30), outline=(212, 175, 117, 160), width=2)
    draw.line((110, 520, 110, 557), fill=(212, 175, 117, 130), width=1)
    # Small type and a two-line title.
    draw.text((60, 48), "A RIAN JOHNSON MYSTERY", font=font(SANS, 11), fill=(220, 191, 148, 210))
    title = font(SERIF, 90)
    for text, y in (("KNIVES", 548), ("OUT", 638)):
        tw = spaced_width(draw, text, title, 5)
        spaced_text(draw, ((W - tw) / 2, y), text, title, (239, 224, 196), 5)
    draw.line((230, 748, 370, 748), fill=(178, 48, 55, 220), width=3)
    tag = font(SANS, 13)
    centered(draw, "EVERYONE IS A SUSPECT.", 772, tag, (219, 193, 158), max_width=420, spacing=6)
    footer(img, draw, top="A COPS RELEASE", bottom="NOVEMBER 2019")
    finish(img, "knives-out.jpg", rng)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for builder in (
        poster_odyssey, poster_alien, poster_oppenheimer, poster_barbie,
        poster_tenet, poster_knives_out, poster_coco, poster_man_of_steel,
        poster_spider_man, poster_titanic,
    ):
        builder()
        print(f"wrote {builder.__name__}")
    # Contact sheet for quick visual review; not used by the app.
    thumbs = []
    for path in sorted(OUT.glob("*.jpg")):
        thumb = Image.open(path).resize((200, 300))
        thumbs.append((path.name, thumb))
    (ROOT / "instance").mkdir(exist_ok=True)
    columns = 3
    rows = math.ceil(len(thumbs) / columns)
    sheet = Image.new("RGB", (columns * 220, rows * 340), (16, 20, 28))
    d = ImageDraw.Draw(sheet)
    label_font = ImageFont.truetype(str(SANS), 12)
    for i, (name, thumb) in enumerate(thumbs):
        x, y = 10 + (i % columns) * 220, 10 + (i // columns) * 340
        sheet.paste(thumb, (x, y))
        d.text((x, y + 306), name, font=label_font, fill=(220, 220, 220))
    sheet.save(ROOT / "instance" / "poster_contact_sheet.jpg", quality=90)


if __name__ == "__main__":
    main()
