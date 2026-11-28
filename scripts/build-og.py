#!/usr/bin/env python3
"""Build the link-preview card (og:image) for the next tailgate.

Reads data/schedule.json + data/site.json, picks the next game the same way the
home page does (soonest game that isn't "final" and whose date hasn't passed,
Central time), renders a 1200x630 card to assets/img/og/, and rewrites the
preview meta tags in index.html between the og:start / og:end markers.

Run by .github/workflows/og-preview.yml on every schedule change and once a
day, so the preview rolls over to the next game on its own. Safe to run by hand:

    pip install pillow
    python3 scripts/build-og.py

Per-game overrides (optional) in schedule.json:
    "og": { "image": "assets/img/og-halloween-2026.webp",
            "title": "...", "description": "..." }
"""

import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "scripts" / "fonts"
OUT_DIR = ROOT / "assets" / "img" / "og"
INDEX = ROOT / "index.html"
TZ = ZoneInfo("America/Chicago")

W, H = 1200, 630
CARDINAL = (157, 34, 53)
CARDINAL_BRIGHT = (226, 64, 88)
CREAM = (246, 236, 220)
MUTED = (196, 178, 170)
BG = (22, 14, 16)

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def font(name, size, weight=None):
    f = ImageFont.truetype(str(FONTS / name), size)
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f


def fit(draw, text, name, max_w, start, minimum, weight=None):
    size = start
    while size > minimum:
        f = font(name, size, weight)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return font(name, minimum, weight)


def wrap(draw, text, f, max_w, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while draw.textlength(lines[-1] + "…", font=f) > max_w and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pdate(s):
    return date.fromisoformat(s)


def next_game(games, today):
    upcoming = [g for g in games if g.get("status") != "final" and pdate(g["date"]) >= today]
    return sorted(upcoming, key=lambda g: g["date"])[0] if upcoming else None


def base_card():
    img = Image.new("RGB", (W, H), BG)
    # warm cardinal glow behind the logo
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((-140, -60, 640, 700), fill=170)
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    img.paste(Image.new("RGB", (W, H), (110, 22, 36)), (0, 0), glow)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 14), fill=CARDINAL)
    d.rectangle((0, H - 14, W, H), fill=CARDINAL)
    # logo in a ringed circle
    logo = Image.open(ROOT / "assets" / "img" / "logo.webp").convert("RGB")
    size = 400
    logo = logo.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    cx, cy = 280, H // 2
    ring = 12
    d.ellipse((cx - size // 2 - ring, cy - size // 2 - ring, cx + size // 2 + ring, cy + size // 2 + ring), fill=CREAM)
    img.paste(logo, (cx - size // 2, cy - size // 2), mask)
    return img, d


def render_game(game, site):
    img, d = base_card()
    x, max_w = 540, W - 540 - 60
    edition = (game.get("edition") or {}).get("label", "")
    kicker = (edition or "Next Tailgate").upper()

    d.text((x, 62), kicker, font=fit(d, kicker, "Oswald.ttf", max_w, 34, 22, 600), fill=CARDINAL_BRIGHT)
    d.text((x, 102), "PODS Tailgate", font=fit(d, "PODS Tailgate", "Oswald.ttf", max_w, 84, 56, 700), fill=CREAM)

    matchup = f"Arkansas vs. {game['opponent']}" if game.get("home", True) else f"Arkansas at {game['opponent']}"
    d.text((x, 214), matchup, font=fit(d, matchup, "Oswald.ttf", max_w, 58, 34, 600), fill=CARDINAL_BRIGHT)

    gd = pdate(game["date"])
    when = f"{DAYS[gd.weekday()]} · {MONTHS[gd.month - 1]} {gd.day}"
    t = (game.get("time") or "").strip()
    if t and t.upper() != "TBD":
        when += f" · {t}" + (" kickoff" if "–" not in t and "-" not in t else "")
    d.text((x, 296), when, font=fit(d, when, "Barlow-SemiBold.ttf", max_w, 34, 24), fill=CREAM)

    d.line((x, 356, W - 60, 356), fill=CARDINAL, width=3)

    menu = (game.get("menu") or "").strip()
    if menu:
        d.text((x, 374), "ON THE MENU", font=font("Oswald.ttf", 24, 500), fill=MUTED)
        mf = font("Barlow-Bold.ttf", 42)
        lines = wrap(d, menu, mf, max_w, 2)
        if len(lines) == 2:
            mf = font("Barlow-Bold.ttf", 38)
            lines = wrap(d, menu, mf, max_w, 2)
        for i, line in enumerate(lines):
            d.text((x, 408 + i * 48), line, font=mf, fill=CREAM)

    d.text((x, 528), "We Never Lose a Tailgate.", font=font("Caveat.ttf", 46, 700), fill=MUTED)
    return img


def render_offseason(site):
    img, d = base_card()
    x, max_w = 540, W - 540 - 60
    d.text((x, 120), "RAZORBACK GARDENS · FAYETTEVILLE", font=fit(d, "RAZORBACK GARDENS · FAYETTEVILLE", "Oswald.ttf", max_w, 30, 20, 600), fill=CARDINAL_BRIGHT)
    d.text((x, 164), "PODS Tailgate", font=fit(d, "PODS Tailgate", "Oswald.ttf", max_w, 92, 56, 700), fill=CREAM)
    d.line((x, 300, W - 60, 300), fill=CARDINAL, width=3)
    f = font("Barlow-SemiBold.ttf", 36)
    for i, line in enumerate(wrap(d, "Every home game, in the Gardens. See you next season.", f, max_w, 3)):
        d.text((x, 324 + i * 46), line, font=f, fill=CREAM)
    d.text((x, 500), "We Never Lose a Tailgate.", font=font("Caveat.ttf", 46, 700), fill=MUTED)
    return img


def save_card(img, stem, fingerprint):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # content hash in the name so Facebook / iMessage fetch a fresh image when it changes
    h = hashlib.sha1(fingerprint.encode()).hexdigest()[:8]
    path = OUT_DIR / f"{stem}-{h}.png"
    if not path.exists():
        img.save(path, optimize=True)
    return path.relative_to(ROOT).as_posix()


def esc(s):
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def write_meta(title, description, image_rel, alt, domain):
    url = f"https://{domain}/"
    image = url + image_rel
    width, height = Image.open(ROOT / image_rel).size
    block = "\n".join([
        "  <!-- og:start (auto-generated by scripts/build-og.py; edit data/schedule.json instead) -->",
        f'  <meta property="og:title" content="{esc(title)}">',
        f'  <meta property="og:description" content="{esc(description)}">',
        f'  <meta property="og:image" content="{esc(image)}">',
        f'  <meta property="og:image:width" content="{width}">',
        f'  <meta property="og:image:height" content="{height}">',
        f'  <meta property="og:image:alt" content="{esc(alt)}">',
        f'  <meta property="og:url" content="{url}">',
        '  <meta property="og:type" content="website">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <meta name="twitter:title" content="{esc(title)}">',
        f'  <meta name="twitter:description" content="{esc(description)}">',
        f'  <meta name="twitter:image" content="{esc(image)}">',
        "  <!-- og:end -->",
    ])
    html = INDEX.read_text(encoding="utf-8")
    marked = re.compile(r"  <!-- og:start.*?<!-- og:end -->", re.S)
    if marked.search(html):
        new = marked.sub(lambda _: block, html)
    else:
        # first run: replace the hand-written og/twitter tags
        legacy = re.compile(r'(?:  <meta (?:property="og:[^"]+"|name="twitter:[^"]+")[^>]*>\n)+')
        if not legacy.search(html):
            sys.exit("index.html: couldn't find the og tags to replace")
        new = legacy.sub(lambda _: block + "\n", html, count=1)
    if new != html:
        INDEX.write_text(new, encoding="utf-8")
        return True
    return False


def main():
    schedule = json.loads((ROOT / "data" / "schedule.json").read_text(encoding="utf-8"))
    site = json.loads((ROOT / "data" / "site.json").read_text(encoding="utf-8"))
    domain = site.get("domain", "podstailgate.com")
    today = datetime.now(TZ).date()
    game = next_game(schedule.get("games", []), today)

    if game:
        og = game.get("og") or {}
        edition = (game.get("edition") or {}).get("label", "")
        matchup = f"Arkansas vs. {game['opponent']}" if game.get("home", True) else f"Arkansas at {game['opponent']}"
        gd = pdate(game["date"])
        title = og.get("title") or (f"PODS Tailgate: {edition}" if edition else f"PODS Tailgate: {matchup}")
        bits = [f"{matchup}, {MONTHS[gd.month - 1]} {gd.day}."]
        if game.get("menu"):
            bits.append(f"On the menu: {game['menu']}.")
        bits.append("Find us in the Razorback Gardens. We Never Lose a Tailgate.")
        description = og.get("description") or " ".join(bits)
        if og.get("image"):
            image_rel = og["image"]
        else:
            stem = f"{game['date']}-{slug(game['opponent'])}"
            fp = json.dumps([game.get(k) for k in ("date", "opponent", "home", "time", "menu")] + [edition, 2])
            image_rel = save_card(render_game(game, site), stem, fp)
        alt = f"PODS Tailgate: {matchup}, {MONTHS[gd.month - 1]} {gd.day}"
        label = f"{game['date']} {matchup}"
    else:
        title = f"PODS Tailgate: {site.get('tagline', 'The Razorback tailgate in the Gardens.')}"
        description = "Every Razorback home game in the Gardens, in front of the Bathroom Pavilion. See you next season."
        image_rel = save_card(render_offseason(site), "offseason", "offseason-2")
        alt = "PODS Tailgate logo"
        label = "off-season"

    changed = write_meta(title, description, image_rel, alt, domain)
    print(f"Next up: {label}\nImage:   {image_rel}\nindex.html {'updated' if changed else 'already current'}")


if __name__ == "__main__":
    main()
