#!/usr/bin/env python3
"""Builds the profile README and its monochrome SVG panels.

    pip install fonttools ephem
    GH_TOKEN=... python readme/build.py

Text is drawn as outlines so the panels look the same everywhere GitHub
shows them. Edit content.json for the words; run this to redraw.
Without a token the last fetched numbers (data.json) are used.
"""

import datetime as dt
import json
import os
import urllib.request
from html import escape
from pathlib import Path

import ephem
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ASSETS = ROOT / "assets"

W = 840  # panel width
P = 32  # inner padding
R = 22  # corner radius

THEMES = {
    "dark": {
        "bg": "#0a0a0a",
        "top": "#161616",  # cards fade from this down to bg
        "edge": ("#ffffff", 0.09),  # hairline around each card
        "line": "#262626",
        "dim": "#8e8e8e",
        "mid": "#b0b0b0",
        "fg": "#f2f2f2",
        # data shades, quietest first; all but the first carry meaning
        "ramp": ["#1f1f1f", "#6e6e6e", "#8e8e8e", "#bdbdbd", "#f2f2f2"],
        # the moon is bright in both appearances; only its surroundings change
        "moon": {"lit": ("#ffffff", "#c9c9c9"), "shade": "#2a2a2a", "rim": None},
    },
    "light": {
        "bg": "#f2f2f2",
        "top": "#fafafa",
        "edge": ("#000000", 0.07),
        "line": "#dedede",
        "dim": "#6b6b6b",
        "mid": "#555555",
        "fg": "#0a0a0a",
        "ramp": ["#e3e3e3", "#858585", "#6b6b6b", "#4a4a4a", "#0a0a0a"],
        "moon": {"lit": ("#ffffff", "#ececec"), "shade": "#8f8f8f", "rim": "#8f8f8f"},
    },
}

# Text sizes follow the iOS text styles at the default size, and nothing
# goes below the 11 pt minimum.
LARGE, TITLE1, TITLE2, BODY, SUBHEAD, FOOTNOTE, CAPTION = 34, 28, 22, 17, 15, 13, 12


def contrast(a, b):
    def lum(c):
        ch = [int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        ch = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


for _name, _t in THEMES.items():
    for _bg in (_t["bg"], _t["top"]):
        for _key in ("dim", "mid", "fg"):  # text: 4.5:1
            assert contrast(_t[_key], _bg) >= 4.5, (_name, _key, _bg)
        for _shade in _t["ramp"][1:]:  # meaningful graphics: 3:1
            assert contrast(_shade, _bg) >= 3, (_name, _shade, _bg)


# ---------------------------------------------------------------- text


class Face:
    def __init__(self, file, weight):
        font = TTFont(HERE / "fonts" / file)
        instancer.instantiateVariableFont(font, {"wght": weight}, inplace=True)
        self.glyphs = font.getGlyphSet()
        self.cmap = font.getBestCmap()
        self.upm = font["head"].unitsPerEm

    def _names(self, text):
        return [self.cmap.get(ord(ch)) or self.cmap[ord("?")] for ch in text]

    def width(self, text, size, track=0.0):
        k = size / self.upm
        return sum(self.glyphs[n].width * k + track for n in self._names(text)) - (
            track if text else 0
        )

    def path(self, text, x, y, size, track=0.0):
        k = size / self.upm
        pen = SVGPathPen(self.glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        for name in self._names(text):
            self.glyphs[name].draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
            x += self.glyphs[name].width * k + track
        return pen.getCommands()


SANS = Face("Geist.ttf", 400)
MED = Face("Geist.ttf", 500)
BOLD = Face("Geist.ttf", 600)
MONO = Face("GeistMono.ttf", 400)


def text(s, x, y, size, fill, face=SANS, anchor="start", track=0.0):
    if anchor != "start":
        w = face.width(s, size, track)
        x -= w if anchor == "end" else w / 2
    return f'<path fill="{fill}" d="{face.path(s, x, y, size, track)}"/>'


def label(s, x, y, fill, anchor="start", size=FOOTNOTE):
    """A quiet caption above or beside the thing it names."""
    return text(s, x, y, size, fill, MED, anchor)


def title(s, x, y, size, fill, anchor="start"):
    """Headlines sit tight, the larger the tighter."""
    return text(s, x, y, size, fill, BOLD, anchor, track=-size * 0.022)


def wrap(s, face, size, width):
    lines, cur = [], ""
    for word in s.split(" "):
        trial = f"{cur} {word}".strip()
        if cur and face.width(trial, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur]


def rule(y, t, x0=P, x1=W - P):
    return f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="1" fill="{t["line"]}"/>'


def svg(width, height, alt, body, t, x0=0, x1=None):
    """One panel. x0/x1 inset the card so paired tiles get a gutter."""
    x1 = width if x1 is None else x1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(alt)}">'
        f"<title>{escape(alt)}</title>"
        f'<defs><linearGradient id="card" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{t["top"]}"/><stop offset="1" stop-color="{t["bg"]}"/>'
        f"</linearGradient></defs>"
        f'<rect x="{x0 + 0.5}" y="0.5" width="{x1 - x0 - 1}" height="{height - 1}" rx="{R}" '
        f'fill="url(#card)" stroke="{t["edge"][0]}" stroke-opacity="{t["edge"][1]}"/>'
        f'{"".join(body)}</svg>\n'
    )


# ---------------------------------------------------------------- data

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes {
        name
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def load_data(login):
    cache = HERE / "data.json"
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        return json.loads(cache.read_text())
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-readme"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        payload = json.load(res)
    if payload.get("errors"):
        raise SystemExit(f"GitHub API error: {payload['errors']}")
    user = payload["data"]["user"]
    cc = user["contributionsCollection"]
    langs = {}
    for repo in user["repositories"]["nodes"]:
        if repo["name"] == login:  # this repo's own build script is not a project
            continue
        for edge in repo["languages"]["edges"]:
            langs[edge["node"]["name"]] = langs.get(edge["node"]["name"], 0) + edge["size"]
    data = {
        "total": cc["contributionCalendar"]["totalContributions"],
        "weeks": [
            [[d["date"], d["contributionCount"]] for d in w["contributionDays"]]
            for w in cc["contributionCalendar"]["weeks"]
        ],
        "stats": {
            "Commits": cc["totalCommitContributions"],
            "Pull requests": cc["totalPullRequestContributions"],
            "Issues": cc["totalIssueContributions"],
            "Reviews": cc["totalPullRequestReviewContributions"],
        },
        "languages": sorted(langs.items(), key=lambda kv: -kv[1]),
    }
    cache.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    return data


# ---------------------------------------------------------------- moon

# ephem works out where the moon really is; the named phases are the
# moments it reaches them, so "Full moon" means within half a day of one.
EVENTS = [
    (ephem.previous_new_moon, ephem.next_new_moon, "New moon"),
    (ephem.previous_first_quarter_moon, ephem.next_first_quarter_moon, "First quarter"),
    (ephem.previous_full_moon, ephem.next_full_moon, "Full moon"),
    (ephem.previous_last_quarter_moon, ephem.next_last_quarter_moon, "Last quarter"),
]


def moon_state(now):
    """The lit fraction (0-1), whether it is waxing, and the phase's name."""
    date = ephem.Date(now.astimezone(dt.timezone.utc).replace(tzinfo=None))
    lit = ephem.Moon(date).moon_phase
    waxing = ephem.next_full_moon(date) < ephem.next_new_moon(date)
    for previous, following, name in EVENTS:
        if min(date - previous(date), following(date) - date) < 0.5:  # days
            return lit, waxing, name
    half = "crescent" if lit < 0.5 else "gibbous"
    return lit, waxing, f'{"Waxing" if waxing else "Waning"} {half}'


def moon(cx, cy, r, lit, waxing, t):
    """The disc as seen from the northern hemisphere: waxing lights the right.

    The terminator is a half-ellipse; its width follows the lit fraction.
    """
    rx = r * abs(1 - 2 * lit)
    gibbous = lit > 0.5
    outer = 1 if waxing else 0
    inner = outer if gibbous else 1 - outer
    m = t["moon"]
    lit = (
        f"M{cx} {cy - r}A{r} {r} 0 0 {outer} {cx} {cy + r}"
        f"A{rx:.2f} {r} 0 0 {inner} {cx} {cy - r}Z"
    )
    return (
        f'<defs><radialGradient id="glow"><stop offset="0.6" stop-color="{t["fg"]}" '
        f'stop-opacity="0.10"/><stop offset="1" stop-color="{t["fg"]}" stop-opacity="0"/>'
        f'</radialGradient><radialGradient id="lit" cx="0.42" cy="0.36" r="0.75">'
        f'<stop offset="0.35" stop-color="{m["lit"][0]}"/>'
        f'<stop offset="1" stop-color="{m["lit"][1]}"/></radialGradient></defs>'
        f'<circle cx="{cx}" cy="{cy}" r="{r * 1.3:.0f}" fill="url(#glow)"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{m["shade"]}"/>'
        f'<path d="{lit}" fill="url(#lit)"/>'
        + (  # on a light card the bright side needs an outline to hold its edge
            f'<circle cx="{cx}" cy="{cy}" r="{r - 0.5}" fill="none" stroke="{m["rim"]}"/>'
            if m["rim"]
            else ""
        )
    )


# -------------------------------------------------------------- panels


def hero(c, now, t):
    lit, waxing, phase = moon_state(now)
    r = 100
    cx, cy = W - P - r - 24, 60 + r
    body = [
        label(f'{c["login"]} · {c["location"]}', P, 54, t["dim"]),
        moon(cx, cy, r, lit, waxing, t),
        label(f"Moon today · {phase} {round(lit * 100)}%", cx, 326, t["dim"], "middle"),
        title(c["name"], P - 6, 240, 140, t["fg"]),
        text(c["tagline"], P, 294, TITLE2, t["fg"], MED),
        text(c["subline"], P, 326, BODY, t["mid"]),
    ]
    alt = f'{c["name"]} — {c["tagline"]} — {c["subline"]}'
    return svg(W, 372, alt, body, t), alt


def github(c, d, t):
    body = [
        title("GitHub", P, 62, TITLE1, t["fg"]),
        text(f'@{c["login"]}', W - P, 60, FOOTNOTE, t["dim"], MONO, "end"),
        rule(88, t),
        text("Contributions in the last year", P, 126, BODY, t["mid"]),
        text(f'{d["total"]:,}', W - P, 126, BODY, t["fg"], MONO, "end"),
    ]

    # one dot per day, a column per week; busier days are both
    # brighter and larger, so the shade never carries the count alone
    weeks = d["weeks"]
    pitch = (W - 2 * P) / len(weeks)
    dot = pitch * 0.36
    top = 156
    counts = sorted(n for w in weeks for _, n in w if n)
    cuts = [counts[len(counts) * q // 4] for q in (1, 2, 3)] if counts else []
    prev_month, last_x = None, -99
    for i, week in enumerate(weeks):
        x = P + pitch * i + pitch / 2
        for date, n in week:
            day = dt.date.fromisoformat(date)
            row = (day.weekday() + 1) % 7  # Sunday first
            level = 0 if not n else 1 + sum(n >= cut for cut in cuts)
            body.append(
                f'<circle cx="{x:.1f}" cy="{top + row * pitch:.1f}" '
                f'r="{pitch * (0.2 + 0.055 * level):.2f}" '
                f'fill="{t["ramp"][level]}"/>'
            )
        month = dt.date.fromisoformat(week[0][0]).month
        if month != prev_month and prev_month is not None and x - last_x > 40:
            name = dt.date(2000, month, 1).strftime("%b")
            body.append(label(name, x - dot, top + 7 * pitch + 16, t["dim"], size=CAPTION))
            last_x = x
        prev_month = month
    y = round(top + 7 * pitch + 36)
    body.append(rule(y, t))

    # languages: one bar, then the list
    langs = d["languages"][:4]
    total = sum(size for _, size in d["languages"]) or 1
    shades = t["ramp"][:0:-1]
    body.append(text("Languages by code size", P, y + 38, BODY, t["mid"]))
    x, bar_y = P, y + 58
    body.append(
        f'<clipPath id="pill"><rect x="{P}" y="{bar_y}" width="{W - 2 * P}" height="8" rx="4"/>'
        f"</clipPath>"
    )
    for i, (name, size) in enumerate(langs):
        w = (W - 2 * P) * size / total
        body.append(
            f'<rect x="{x:.1f}" y="{bar_y}" width="{max(w - 2, 1):.1f}" height="8" '
            f'clip-path="url(#pill)" fill="{shades[i]}"/>'
        )
        x += w
    if W - P - x > 3:  # everything outside the top four
        body.append(
            f'<rect x="{x:.1f}" y="{bar_y}" width="{W - P - x:.1f}" height="8" '
            f'clip-path="url(#pill)" fill="{t["line"]}"/>'
        )
    col_w = (W - 2 * P - 48) / 2
    rows = (len(langs) + 1) // 2
    for i, (name, size) in enumerate(langs):
        cx0 = P + (i // rows) * (col_w + 48)
        ry = bar_y + 44 + (i % rows) * 32
        body += [
            f'<circle cx="{cx0 + 5.5}" cy="{ry - 5.5}" r="5.5" fill="{shades[i]}"/>',
            text(name, cx0 + 24, ry, BODY, t["fg"]),
            text(f"{size / total * 100:.1f}%", cx0 + col_w, ry, SUBHEAD, t["mid"], MONO, "end"),
        ]
        if i % rows < rows - 1:
            body.append(rule(ry + 11, t, cx0, cx0 + col_w))
    y = bar_y + 44 + (rows - 1) * 32 + 30
    body.append(rule(y, t))

    # last-year numbers
    cell = (W - 2 * P) / len(d["stats"])
    for i, (name, n) in enumerate(d["stats"].items()):
        body += [
            label(name, P + cell * i, y + 36, t["dim"]),
            title(f"{n:,}", P + cell * i - 1, y + 76, LARGE, t["fg"]),
        ]
    stats = ", ".join(f"{k} {v:,}" for k, v in d["stats"].items())
    top_langs = ", ".join(f"{n} {s / total * 100:.1f}%" for n, s in langs)
    alt = (
        f'GitHub — Contributions in the last year: {d["total"]:,} / '
        f"Languages: {top_langs} / {stats}"
    )
    return svg(W, y + 108, alt, body, t), alt


def heading(name, note, t):
    body = [
        title(name, P, 54, TITLE1, t["fg"]),
        text(note, W - P, 52, FOOTNOTE, t["dim"], MONO, "end"),
    ]
    return svg(W, 88, name, body, t), name


def go(cx, cy, t):
    """The round "open" button in a card's corner."""
    return (
        f'<circle cx="{cx}" cy="{cy}" r="15" fill="{t["line"]}"/>'
        f'<path d="M{cx - 2.5} {cy - 5.5}l5.5 5.5l-5.5 5.5" fill="none" stroke="{t["fg"]}" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def tile(item, wide, side, t):
    """A project card. Half-width cards leave a gutter on their inner side."""
    w = W if wide else W // 2
    x0, x1 = (4, w) if side == "right" else (0, w if wide else w - 4)
    h = 168
    body = [
        label(" · ".join(filter(None, [item["lang"], item.get("owner")])), x0 + P, 48, t["dim"]),
        title(item["name"], x0 + P - 1, h - 60, TITLE2, t["fg"]),
        text(item["desc"], x0 + P, h - 34, SUBHEAD, t["mid"]),
        go(x1 - P - 15, h - P - 15, t),
    ]
    alt = f'{item["name"]} — {item["desc"]}, {item["lang"]}'
    return svg(w, h, alt, body, t, x0, x1), alt


def focus(c, t):
    body = [title("Focus", P, 62, TITLE1, t["fg"]), rule(88, t)]
    y, col = 88, 252
    for i, (key, value) in enumerate(c["focus"]):
        lines = wrap(value, SANS, BODY, W - P - col)
        body.append(text(key, P, y + 40, BODY, t["mid"]))
        for j, line in enumerate(lines):
            body.append(text(line, col, y + 40 + j * 26, BODY, t["fg"]))
        y += 62 + (len(lines) - 1) * 26
        if i < len(c["focus"]) - 1:
            body.append(rule(y, t))
    alt = "Focus — " + " / ".join(f"{k}: {v}" for k, v in c["focus"])
    return svg(W, y + 10, alt, body, t), alt


def contact(item, side, t):
    w = W // 2
    x0, x1 = (4, w) if side == "right" else (0, w - 4)
    body = [
        label(item["label"], x0 + P, 36, t["dim"]),
        text(item["value"], x0 + P, 64, BODY, t["fg"], BOLD),
        go(x1 - P - 15, 46, t),
    ]
    alt = f'{item["label"]}: {item["value"]}'
    return svg(w, 92, alt, body, t, x0, x1), alt


def footer(c, now, t):
    body = [
        title(c["name"], P, 43, BODY, t["fg"]),
        label(f"Updated {now:%Y-%m-%d}", W - P, 42, t["dim"], "end"),
    ]
    alt = f'{c["name"]} — updated {now:%Y-%m-%d}'
    return svg(W, 70, alt, body, t), alt


# -------------------------------------------------------------- output


def picture(name, alt, width="100%", href=None):
    tag = (
        f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">'
        f'<img src="assets/{name}-light.svg" width="{width}" alt="{escape(alt)}"></picture>'
    )
    return f'<a href="{href}">{tag}</a>' if href else tag


def main():
    c = json.loads((HERE / "content.json").read_text())
    d = load_data(c["login"])
    now = dt.datetime.now(dt.timezone.utc)
    ASSETS.mkdir(exist_ok=True)
    keep = set()

    def emit(name, draw):
        for theme, t in THEMES.items():
            out, alt = draw(t)
            (ASSETS / f"{name}-{theme}.svg").write_text(out)
            keep.add(f"{name}-{theme}.svg")
        return alt

    profile = f'https://github.com/{c["login"]}'
    md = [picture("hero", emit("hero", lambda t: hero(c, now, t))), ""]
    md += [picture("github", emit("github", lambda t: github(c, d, t))), ""]

    projects = [
        picture(
            "projects",
            emit("projects", lambda t: heading("Projects", f'{len(c["projects"])} repositories', t)),
        )
    ]
    row, side = "", "left"
    for item in c["projects"]:
        wide = item.get("wide", False)
        name = f'tile-{item["slug"]}'
        alt = emit(name, lambda t: tile(item, wide, side, t))
        row += picture(name, alt, "100%" if wide else "50%", item["url"])
        if wide or side == "right":
            projects.append(row)
            row, side = "", "left"
        else:
            side = "right"
    if row:
        projects.append(row)
    md += ["\n".join(projects), ""]

    md += [picture("focus", emit("focus", lambda t: focus(c, t))), ""]

    row = ""
    for i, item in enumerate(c["contacts"]):
        side = "right" if i % 2 else "left"
        name = f'contact-{item["slug"]}'
        row += picture(name, emit(name, lambda t: contact(item, side, t)), "50%", item["url"])
    md += [
        picture("contact", emit("contact", lambda t: heading("Contact", "", t))) + "\n" + row,
        "",
    ]
    md += [picture("footer", emit("footer", lambda t: footer(c, now, t)), href=profile), ""]

    for old in ASSETS.glob("*.svg"):
        if old.name not in keep:
            old.unlink()
    (ROOT / "README.md").write_text("\n".join(md))


if __name__ == "__main__":
    main()
