"""Writes the animated SVG images of the README.

    python make_readme_svgs.py <out_dir> [freeze_seconds]

Standard library only. With freeze_seconds every animation is paused at that
second of the loop, so a still frame can be rendered and checked.

Every listing drawn here is made up. All other words come from the README.
"""
import html
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
FREEZE = float(sys.argv[2]) if len(sys.argv) > 2 else None

MONO = "ui-monospace,SFMono-Regular,'Cascadia Mono',Consolas,'Liberation Mono',Menlo,monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
CW = 9.0  # width of one monospace character at 15px, forced with textLength

# Entering and leaving: fast start, soft landing. Moving on screen: slow, fast, slow.
EASE_OUT = "cubic-bezier(.23,1,.32,1)"
EASE_IO = "cubic-bezier(.77,0,.175,1)"
BOX = "transform-box:fill-box;transform-origin:center;"

# Dark slate card. One accent (the blue of a Telegram alert), green for a
# match, a muted red for a listing that a hard filter rejected.
P = {
    "bg": "#0e1318",
    "panel": "#151c24",
    "bar": "#1b242e",
    "line": "#2a3644",
    "dim": "#6b7a8b",
    "ink": "#e8eef4",
    "ink2": "#a3b3c2",
    "accent": "#58b4ee",
    "good": "#5fcf92",
    "bad": "#e5806f",
}


class Sheet:
    """Collects the CSS of one image. All times are seconds on one shared loop."""

    def __init__(self, loop):
        self.loop = loop
        self.css = []
        self.n = 0

    def name(self, prefix="a"):
        self.n += 1
        return f"{prefix}{self.n}"

    def anim(self, points, box=False, prefix="a"):
        """points: [(seconds, css, easing to the next point or None)] -> class name.

        The first point also holds from 0, the last one holds to the end of the loop.
        """
        idn = self.name(prefix)
        pts = sorted(points, key=lambda p: p[0])
        if pts[0][0] > 0:
            pts.insert(0, (0, pts[0][1], None))
        if pts[-1][0] < self.loop:
            pts.append((self.loop, pts[-1][1], None))
        body = ""
        for p in pts:
            t, css = p[0], p[1]
            ease = p[2] if len(p) > 2 else None
            if ease:
                css += f";animation-timing-function:{ease}"
            body += f"{t / self.loop * 100:.3f}%{{{css}}}"
        self.css.append(f".{idn}{{{BOX if box else ''}animation:{idn} {self.loop:g}s linear infinite}}@keyframes {idn}{{{body}}}")
        return idn

    def enter(self, t_in, t_out, dy=8, dur=0.45, leave=0.2, scale=None):
        """Comes in from dy pixels below (or from a scale), leaves faster than it came."""
        if scale is None:
            hid, shown = f"opacity:0;transform:translateY({dy}px)", "opacity:1;transform:translateY(0px)"
            gone = "opacity:0;transform:translateY(0px)"
        else:
            hid, shown = f"opacity:0;transform:scale({scale})", "opacity:1;transform:scale(1)"
            gone = "opacity:0;transform:scale(1)"
        return self.anim(
            [(t_in, hid, EASE_OUT), (t_in + dur, shown, None), (t_out, shown, EASE_OUT), (t_out + leave, gone, None)],
            box=scale is not None,
        )

    def visible(self, t_in, t_out, dur=0.3, leave=0.2):
        return self.anim([(t_in, "opacity:0", EASE_OUT), (t_in + dur, "opacity:1", None), (t_out, "opacity:1", EASE_OUT), (t_out + leave, "opacity:0", None)])


def esc_len(text):
    return len(html.unescape(text))


def mono(x, y, text, fill, size=15, weight=400, cls="", anchor="start"):
    w = esc_len(text) * CW * size / 15
    if anchor == "middle":
        x -= w / 2
    elif anchor == "end":
        x -= w
    c = f"m {cls}".strip()
    return (
        f'<text class="{c}" x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" fill="{fill}" '
        f'textLength="{w:g}" lengthAdjust="spacing" xml:space="preserve">{text}</text>'
    )


def sans(x, y, text, fill, size=16, weight=400, cls="", extra=""):
    c = f"s {cls}".strip()
    return f'<text class="{c}" x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" fill="{fill}" {extra}>{text}</text>'


def check(cx, cy, col, r=9, cls=""):
    return (
        f'<g class="{cls}"><circle cx="{cx:g}" cy="{cy:g}" r="{r}" fill="{col}" fill-opacity=".14" stroke="{col}" stroke-width="1.5"/>'
        f'<path d="M{cx - r * 0.42:g} {cy + r * 0.02:g}l{r * 0.3:g} {r * 0.32:g} {r * 0.56:g}-{r * 0.66:g}" fill="none" stroke="{col}" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></g>'
    )


def chip(x_right, cy, text, col, size=10.5, cls=""):
    """A small rounded label whose right edge sits at x_right."""
    tw = esc_len(text) * CW * size / 15
    w = tw + 16
    x = x_right - w
    return (
        f'<g class="{cls}"><rect x="{x:g}" y="{cy - 9:g}" width="{w:g}" height="18" rx="9" fill="{col}" fill-opacity=".12" '
        f'stroke="{col}" stroke-opacity=".55"/>' + mono(x + 8, cy + 3.6, text, col, size=size, weight=600) + "</g>"
    )


# Line icons, drawn in a 24 px box.
ICONS = {
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3M12 15v2"/>',
    "browser": '<rect x="3" y="4" width="18" height="16" rx="2.500"/><path d="M3 9h18M6.500 6.500h.01M9.500 6.500h.01M7.500 13h9M7.500 16.500h5"/>',
    "db": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3"/>',
    "funnel": '<path d="M4 5h16l-6 7.500V19l-4-2v-4.500z"/>',
    "spark": '<path d="M11 4l1.900 4.900 4.900 1.900-4.900 1.900L11 17.600l-1.900-4.900-4.900-1.900 4.900-1.900zM18.500 15.500v4M16.500 17.500h4"/>',
    "plane": '<path d="M21 4L3 11l6 2.500 2.500 6.500zM9 13.500L21 4"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 7.500V12l3 2"/>',
    "house": '<path d="M4 11l8-7 8 7M6.500 9.500V19h11V9.500M10.500 19v-5h3v5"/>',
    "warn": '<path d="M12 4.500l8.500 15h-17zM12 10.500v4M12 17.200v.01"/>',
    "tick": '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
}


def icon(name, x, y, col, size=24, sw=1.6):
    k = size / 24
    return (
        f'<g transform="translate({x:g} {y:g}) scale({k:g})" fill="none" stroke="{col}" stroke-width="{sw / k:.2f}" '
        f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name].replace(".500", ".5").replace("00", "")}</g>'
    )


def terminal(x, y, w, h, title):
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{P["panel"]}" stroke="{P["line"]}" filter="url(#sh)"/>'
        f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="33" rx="11" fill="{P["bar"]}"/>'
        f'<rect x="{x + 1}" y="{y + 20}" width="{w - 2}" height="14" fill="{P["bar"]}"/>'
        f'<circle cx="{x + 19}" cy="{y + 17}" r="4.5" fill="{P["dim"]}"/>'
        f'<circle cx="{x + 35}" cy="{y + 17}" r="4.5" fill="{P["dim"]}"/>'
        f'<circle cx="{x + 51}" cy="{y + 17}" r="4.5" fill="{P["dim"]}"/>'
        + mono(x + w - 16, y + 21, title, P["dim"], size=12, anchor="end")
        + f'<line x1="{x + 1}" y1="{y + 34}" x2="{x + w - 1}" y2="{y + 34}" stroke="{P["line"]}"/>'
    )


def doc(label, S, body, w=1200, h=420, glow=None, defs=""):
    freeze = ""
    if FREEZE is not None:
        freeze = f"*{{animation-play-state:paused!important;animation-delay:-{FREEZE}s!important}}"
    base = (
        f".m{{font-family:{MONO}}}.s{{font-family:{SANS}}}text{{font-variant-ligatures:none}}"
        ".blink{animation:blink 1.06s steps(1,end) infinite}@keyframes blink{0%{opacity:1}50%{opacity:0}100%{opacity:1}}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    gx, gy, gcol = glow or (w * 0.72, h * 0.5, P["accent"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{label}"><title>{label}</title>'
        f"<defs><style>{base}{''.join(S.css)}{freeze}</style>"
        '<pattern id="dots" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<circle cx="2" cy="2" r="1" fill="{P["line"]}" opacity=".5"/></pattern>'
        f'<radialGradient id="glow" cx="{gx:g}" cy="{gy:g}" r="{h * 0.9:g}" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="{gcol}" stop-opacity=".16"/><stop offset=".55" stop-color="{gcol}" stop-opacity=".04"/>'
        f'<stop offset="1" stop-color="{gcol}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="ink" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="{P["ink2"]}"/></linearGradient>'
        '<filter id="sh" x="-10%" y="-15%" width="120%" height="150%"><feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000" flood-opacity=".42"/></filter>'
        f'<clipPath id="card"><rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16"/></clipPath>{defs}</defs>'
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="16" fill="{P["bg"]}" stroke="{P["line"]}"/>'
        f'<g clip-path="url(#card)"><rect width="{w}" height="{h}" fill="url(#dots)"/><rect width="{w}" height="{h}" fill="url(#glow)"/></g>'
        f"{body}</svg>"
    )


def write(name, svg):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.svg").write_text(svg, encoding="utf-8", newline="\n")
    print(name, len(svg.encode("utf-8")))


# ---------------------------------------------------------------- hero.svg


def hero():
    S = Sheet(13.0)
    END = 11.9  # everything that came in leaves here; the rest of the loop is empty
    b = []

    # Left: what it is, in the README's first lines. Does not move.
    b.append(mono(64, 124, "WG-GESUCHT AGENT", P["accent"], size=12, weight=600))
    b.append(sans(62, 182, "wg-gefunden", "url(#ink)", size=50, weight=700, extra='letter-spacing="-1"'))
    b.append(sans(64, 228, "One feed. One filter pass.", P["ink"], size=19, weight=600))
    b.append(sans(64, 254, "Only listings you actually care about.", P["ink"], size=19, weight=600))
    b.append(sans(64, 294, "WG-Gesucht + Kleinanzeigen crawlers, deterministic", P["ink2"], size=13.5))
    b.append(sans(64, 314, "filtering, optional AI scoring, Telegram delivery.", P["ink2"], size=13.5))

    # Middle: the stream of fresh listings. (title, price, source, verdict, passes)
    X, W, H = 512, 296, 64
    rows = [
        ("1-zi altona", "780 €", "wg-gesucht", "wrong district", False),
        ("2-zi eppendorf", "1.450 €", "kleinanzeigen", "over rent cap", False),
        ("wg-zimmer eimsbüttel", "640 €", "wg-gesucht", "outside date window", False),
        ("2-zi winterhude", "890 €", "wg-gesucht", "match 8/10", True),
    ]
    b.append(mono(X, 56, "fresh listings", P["dim"], size=11))
    b.append(mono(X + W, 56, "hard filters", P["dim"], size=11, anchor="end"))
    t_match = 0
    for i, (title, price, source, verdict, ok) in enumerate(rows):
        y = 72 + i * 76
        te = 0.4 + i * 1.3  # the card comes in
        tv = te + 0.7  # the filters decide
        face = (
            f'<rect x="{X}" y="{y}" width="{W}" height="{H}" rx="10" fill="{P["panel"]}" stroke="{P["line"]}"/>'
            + icon("house", X + 14, y + 12, P["ink2"], size=18)
            + mono(X + 42, y + 27, title, P["ink"], size=13, weight=600)
            + mono(X + W - 16, y + 27, price, P["ink2"], size=13, anchor="end")
            + mono(X + 42, y + 48, source, P["dim"], size=11)
        )
        pop = S.anim([(tv + 0.1, "opacity:0;transform:scale(.9)", EASE_OUT), (tv + 0.5, "opacity:1;transform:scale(1)", None)], box=True)
        if ok:
            t_match = tv
            grp = S.enter(te, END)
            ring = S.anim([(tv, "opacity:0", EASE_OUT), (tv + 0.35, "opacity:1", None)])
            b.append(
                f'<g class="{grp}">{face}'
                f'<rect class="{ring}" x="{X}" y="{y}" width="{W}" height="{H}" rx="10" fill="{P["good"]}" fill-opacity=".05" stroke="{P["good"]}" stroke-width="1.5"/>'
                + chip(X + W - 16, y + 44, verdict, P["good"], cls=pop)
                + "</g>"
            )
        else:
            # Comes in, is judged, dims and slides out of the stream. Its resting
            # (un-animated) state is the rejected one.
            a, z, out = "translate(0px,8px)", "translate(0px,0px)", "translate(-16px,0px)"
            grp = S.anim(
                [
                    (te, f"opacity:0;transform:{a}", EASE_OUT),
                    (te + 0.45, f"opacity:1;transform:{z}", None),
                    (tv, f"opacity:1;transform:{z}", EASE_IO),
                    (tv + 0.45, f"opacity:1;transform:{out}", None),
                    (END, f"opacity:1;transform:{out}", EASE_OUT),
                    (END + 0.2, f"opacity:0;transform:{out}", None),
                ]
            )
            dim = S.anim([(tv, "opacity:1", EASE_OUT), (tv + 0.4, "opacity:.5", None)])
            b.append(
                f'<g class="{grp}" transform="translate(-16 0)"><g class="{dim}" opacity=".5">{face}</g>'
                + chip(X + W - 16, y + 44, verdict, P["bad"], cls=pop)
                + "</g>"
            )

    # Right: the phone the alert lands on.
    px, py, pw, ph = 928, 32, 208, 356
    b.append(
        f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="28" fill="{P["panel"]}" stroke="{P["line"]}" filter="url(#sh)"/>'
        f'<rect x="{px + 8}" y="{py + 8}" width="{pw - 16}" height="{ph - 16}" rx="21" fill="{P["bg"]}" stroke="{P["line"]}"/>'
        f'<rect x="{px + pw / 2 - 22:g}" y="{py + 15}" width="44" height="6" rx="3" fill="{P["line"]}"/>'
        f'<circle cx="{px + 32}" cy="{py + 50}" r="11" fill="{P["accent"]}" fill-opacity=".14" stroke="{P["accent"]}" stroke-opacity=".6"/>'
        + icon("plane", px + 25, py + 43, P["accent"], size=13, sw=1.4)
        + mono(px + 52, py + 48, "Telegram", P["ink"], size=12, weight=600)
        + mono(px + 52, py + 62, "alerts", P["dim"], size=10)
        + f'<line x1="{px + 9}" y1="{py + 74}" x2="{px + pw - 9}" y2="{py + 74}" stroke="{P["line"]}"/>'
    )

    # The match travels from its card to the phone.
    yc = 72 + 3 * 76 + H / 2
    x0, x1 = X + W + 20, px - 18
    b.append(
        f'<path d="M{X + W + 10} {yc:g}H{px - 12}" stroke="{P["dim"]}" stroke-opacity=".7" stroke-width="1.5" stroke-dasharray="2 6" stroke-linecap="round"/>'
        f'<path d="M{px - 16} {yc - 4:g}l4 4-4 4" fill="none" stroke="{P["dim"]}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    tp = t_match + 0.7
    d = x1 - x0
    fly = S.anim(
        [
            (tp, "opacity:0;transform:translateX(0px)", EASE_OUT),
            (tp + 0.15, "opacity:1;transform:translateX(0px)", EASE_IO),
            (tp + 0.85, f"opacity:1;transform:translateX({d}px)", EASE_OUT),
            (tp + 1.05, f"opacity:0;transform:translateX({d}px)", None),
        ]
    )
    b.append(
        f'<g class="{fly}" opacity="0"><circle cx="{x0}" cy="{yc:g}" r="13" fill="{P["bg"]}" stroke="{P["accent"]}" stroke-width="1.5"/>'
        + icon("plane", x0 - 8, yc - 8, P["accent"], size=15, sw=1.5)
        + "</g>"
    )

    # The message, laid out like the bot's real Telegram alert.
    tb = tp + 0.85
    bx, by, bw, bh = px + 16, 204, pw - 32, 164
    tx = bx + 12
    b.append(
        f'<g class="{S.enter(tb, END)}"><rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="12" fill="{P["bar"]}" stroke="{P["line"]}"/>'
    )
    lines = [
        icon("house", tx - 1, by + 11, P["ink2"], size=13, sw=1.4) + mono(tx + 18, by + 22, "2-zi winterhude", P["ink"], size=11.5, weight=600),
        mono(tx, by + 42, "890 € · wg-gesucht", P["ink2"], size=10.5),
        chip(tx + 72, by + 62, "Match 8/10", P["good"], size=10) + chip(tx + 144, by + 62, "Scam 1/10", P["ink2"], size=10),
        icon("tick", tx - 1, by + 79, P["good"], size=12, sw=1.6) + mono(tx + 17, by + 89, "Furnished", P["ink"], size=10.5),
        icon("tick", tx - 1, by + 96, P["good"], size=12, sw=1.6) + mono(tx + 17, by + 106, "Balcony", P["ink"], size=10.5),
        icon("warn", tx - 1, by + 113, P["ink2"], size=12, sw=1.5) + mono(tx + 17, by + 123, "No washing machine", P["ink"], size=10.5),
        f'<path d="M{tx} {by + 144}h96" stroke="{P["accent"]}" stroke-width="2" stroke-linecap="round" stroke-opacity=".8"/>'
        + mono(bx + bw - 10, by + 148, "18:26", P["dim"], size=9.5, anchor="end"),
    ]
    for i, ln in enumerate(lines):
        b.append(f'<g class="{S.enter(tb + 0.12 + i * 0.06, END, dy=6)}">{ln}</g>')
    b.append("</g>")

    label = (
        "wg-gefunden: fresh listings from WG-Gesucht and Kleinanzeigen pass the hard filters, "
        "three are rejected and the one match is sent to Telegram"
    )
    write("hero", doc(label, S, "".join(b), glow=(900, 330, P["accent"])))


# ---------------------------------------------------------------- flow.svg


def flow():
    S = Sheet(13.0)
    END = 11.9
    b = []
    b.append(mono(66, 56, "SYSTEM FLOW", P["accent"], size=12, weight=600))
    b.append(sans(66, 96, "From fresh listings to one low-noise feed", P["ink"], size=26, weight=700))

    # The README's own list of what one run does, in its order.
    steps = [
        ("lock", "session", "logs in with your", "WG account session"),
        ("browser", "crawl", "fresh listings", "with Playwright"),
        ("db", "dedupe", "against persisted", "seen IDs"),
        ("funnel", "filter", "deterministic", "hard filters"),
        ("spark", "AI score", "optional AI analysis", "on the shortlist"),
        ("plane", "alert", "compact", "Telegram alerts"),
    ]
    X0, W, H, PITCH = 66, 168, 140, 180
    RY, CY = 148, 180  # rail, top of the cards
    cx = [X0 + W / 2 + k * PITCH for k in range(6)]
    # The dot rests 0.5 s on a station and needs 0.7 s to the next one.
    ta = [0.7 + k * 1.2 for k in range(6)]

    b.append(f'<path d="M{cx[0]:g} {RY}H{cx[5]:g}" stroke="{P["line"]}" stroke-width="2" stroke-linecap="round"/>')
    pts = [(ta[0], "stroke-dashoffset:1;opacity:1", None)]
    dot = [(0.4, "opacity:0;transform:translateX(0px)", EASE_OUT), (ta[0], "opacity:1;transform:translateX(0px)", None)]
    for k in range(5):
        off0, off1 = 1 - k / 5, 1 - (k + 1) / 5
        pts.append((ta[k] + 0.5, f"stroke-dashoffset:{off0:g};opacity:1", EASE_IO))
        pts.append((ta[k + 1], f"stroke-dashoffset:{off1:g};opacity:1", None))
        dot.append((ta[k] + 0.5, f"opacity:1;transform:translateX({k * PITCH}px)", EASE_IO))
        dot.append((ta[k + 1], f"opacity:1;transform:translateX({(k + 1) * PITCH}px)", None))
    pts += [(END, "stroke-dashoffset:0;opacity:1", EASE_OUT), (END + 0.2, "stroke-dashoffset:0;opacity:0", None), (END + 0.25, "stroke-dashoffset:1;opacity:0", None)]
    dot += [(ta[5] + 0.6, f"opacity:1;transform:translateX({5 * PITCH}px)", EASE_OUT), (ta[5] + 0.8, f"opacity:0;transform:translateX({5 * PITCH}px)", None)]
    b.append(
        f'<path class="{S.anim(pts)}" d="M{cx[0]:g} {RY}H{cx[5]:g}" pathLength="1" stroke-dasharray="1" stroke="{P["accent"]}" stroke-width="2"/>'
    )

    for k, (ico, name, d1, d2) in enumerate(steps):
        x = X0 + k * PITCH
        on = S.visible(ta[k], END)
        lift = S.anim(
            [
                (ta[k], "transform:translateY(4px)", EASE_OUT),
                (ta[k] + 0.4, "transform:translateY(0px)", None),
                (END, "transform:translateY(0px)", EASE_OUT),
                (END + 0.3, "transform:translateY(4px)", None),
            ]
        )
        # station on the rail and its stem down to the card
        b.append(
            f'<path d="M{cx[k]:g} {RY + 8}V{CY - 8}" stroke="{P["line"]}" stroke-width="1.5" stroke-linecap="round" stroke-dasharray="1 5"/>'
            f'<circle cx="{cx[k]:g}" cy="{RY}" r="6" fill="{P["bg"]}" stroke="{P["line"]}" stroke-width="2"/>'
            f'<circle class="{on}" cx="{cx[k]:g}" cy="{RY}" r="6" fill="{P["accent"]}" stroke="{P["bg"]}" stroke-width="2"/>'
        )
        b.append(
            f'<g class="{lift}"><rect x="{x}" y="{CY}" width="{W}" height="{H}" rx="12" fill="{P["panel"]}" stroke="{P["line"]}"/>'
            f'<rect class="{on}" x="{x}" y="{CY}" width="{W}" height="{H}" rx="12" fill="{P["accent"]}" fill-opacity=".04" stroke="{P["accent"]}" stroke-width="1.5"/>'
            f'<rect x="{x + 16}" y="{CY + 16}" width="40" height="40" rx="10" fill="{P["bar"]}" stroke="{P["line"]}"/>'
            + icon(ico, x + 24, CY + 24, P["ink"])
            + check(x + W - 26, CY + 36, P["good"], cls=S.enter(ta[k] + 0.1, END, scale=0.9))
            + mono(x + 16, CY + 86, name, P["ink"], size=15, weight=600)
            + sans(x + 16, CY + 108, d1, P["ink2"], size=12.5)
            + sans(x + 16, CY + 125, d2, P["ink2"], size=12.5)
            + "</g>"
        )

    # the travelling dot, drawn last so it sits on top of the stations
    b.append(
        f'<g class="{S.anim(dot)}" opacity="0"><circle cx="{cx[0]:g}" cy="{RY}" r="12" fill="{P["accent"]}" fill-opacity=".22"/>'
        f'<circle cx="{cx[0]:g}" cy="{RY}" r="6" fill="{P["accent"]}"/></g>'
    )

    b.append(icon("clock", 66, 359, P["dim"], size=18, sw=1.5))
    b.append(mono(92, 373, "designed to run as a cron job", P["ink2"], size=12.5))
    b.append(mono(92 + 30 * 7.5, 373, "· example crontab: WG-Gesucht every 10 min, Kleinanzeigen every 15 min", P["dim"], size=12.5))

    label = (
        "One run of the bot as six stations on a rail: session, crawl, dedupe, filter, AI score, alert. "
        "A dot moves from station to station and each card is checked off when it arrives"
    )
    write("flow", doc(label, S, "".join(b), glow=(600, 250, P["accent"])))


# --------------------------------------------------------------- setup.svg


def setup():
    S = Sheet(14.0)
    END = 13.4
    PER = 0.055
    x, y, w, h = 64, 32, 1072, 244
    tx = x + 24
    b = [terminal(x, y, w, h, "quick start")]
    defs = ""
    # The commands of the README's Quick Start, with the step each belongs to.
    cmds = [
        ("pip install -r requirements.txt", "# 1) install"),
        ("playwright install chromium", ""),
        ("cp .env.example .env", "# 2) add secrets in .env"),
        ("streamlit run scripts/ui.py", "# 3) configure with the Streamlit UI"),
        ("python scripts/login.py", "# 4) create initial WG session"),
        ("python main.py", "# 5) run bot"),
    ]
    t = 0.3
    starts = []
    for cmd, _ in cmds:
        starts.append(t)
        t += len(cmd) * PER + 0.25
    t_out = t  # the bot answers
    for i, (cmd, note) in enumerate(cmds):
        ly = y + 66 + i * 26
        t0 = starts[i]
        n = len(cmd)
        cwid = n * CW
        t1 = t0 + n * PER
        t_next = starts[i + 1] if i + 1 < len(cmds) else t_out
        line = S.anim([(max(t0 - 0.15, 0), "opacity:0", EASE_OUT), (t0, "opacity:1", None), (END, "opacity:1", EASE_OUT), (END + 0.2, "opacity:0", None)])
        cover = S.anim([(t0, "transform:translateX(0px)", f"steps({n},end)"), (t1, f"transform:translateX({cwid:g}px)", None)])
        cursor = S.anim([(0, "opacity:1", None), (t_next - 0.02, "opacity:1", "steps(1,end)"), (t_next, "opacity:0", None)])
        cx0 = tx + 2 * CW
        defs += f'<clipPath id="c{i}"><rect x="{cx0:g}" y="{ly - 18}" width="{cwid + 14:g}" height="26"/></clipPath>'
        b.append(
            f'<g class="{line}">'
            + mono(tx, ly, "$", P["dim"])
            + mono(cx0, ly, html.escape(cmd), P["ink"])
            + f'<g clip-path="url(#c{i})"><g class="{cover}" transform="translate({cwid:g} 0)">'
            f'<rect x="{cx0:g}" y="{ly - 18}" width="{cwid + 20:g}" height="26" fill="{P["panel"]}"/>'
            f'<g class="{cursor}" opacity="0"><rect class="blink" x="{cx0 + 2:g}" y="{ly - 14}" width="8" height="18" rx="1" fill="{P["accent"]}"/></g>'
            "</g></g>"
            + (mono(tx + 38 * CW, ly, html.escape(note), P["dim"], size=13, cls=S.visible(t1 + 0.1, END)) if note else "")
            + "</g>"
        )
    ly = y + 66 + len(cmds) * 26
    b.append(
        f'<g class="{S.enter(t_out + 0.15, END, dy=6)}">'
        + mono(tx, ly, "→ MATCH", P["good"], weight=600)
        + mono(tx + 38 * CW, ly, "# the Telegram alert lands: setup is working", P["dim"], size=13)
        + "</g>"
    )
    label = (
        "A terminal types the Quick Start commands: pip install, playwright install chromium, copy .env, "
        "streamlit run scripts/ui.py, python scripts/login.py, python main.py, and the first MATCH appears"
    )
    write("setup", doc(label, S, "".join(b), h=308, glow=(600, 160, P["accent"]), defs=defs))


hero()
flow()
setup()
