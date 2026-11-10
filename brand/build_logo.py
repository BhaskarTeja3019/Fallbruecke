"""Builds the Fallbrücke logo files as clean SVG (text converted to outlines, so no font is needed)."""
import io
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

FONTS = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

NAVY, ORANGE, WHITE = "#13295A", "#F28C1B", "#FFFFFF"


def load(weight):
    data = (FONTS / f"montserrat-latin-{weight}-normal.woff2").read_bytes()
    font = TTFont(io.BytesIO(data))
    buf = io.BytesIO()
    font.flavor = None
    font.save(buf)
    raw = buf.getvalue()
    return font, raw


def shape(text, weight, size, tracking=0.0):
    """Return (svg path d, advance width, glyph x positions) for text at `size` px, baseline y=0."""
    font, raw = load(weight)
    face = hb.Face(raw)
    hbfont = hb.Font(face)
    upem = face.upem
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbfont, buf, {"kern": True, "liga": False})
    gs = font.getGlyphSet()
    order = font.getGlyphOrder()
    scale = size / upem
    x = 0.0
    parts, xs = [], []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = order[info.codepoint]
        pen = SVGPathPen(gs)
        tpen = TransformPen(pen, (scale, 0, 0, -scale, x + pos.x_offset * scale, -pos.y_offset * scale))
        gs[name].draw(tpen)
        parts.append(pen.getCommands())
        xs.append((x, pos.x_advance * scale))
        x += pos.x_advance * scale + tracking * size
    return " ".join(parts), x - tracking * size, xs


def mark(navy=NAVY, orange=ORANGE, paper=WHITE):
    """The symbol in a 480x360 box: two people joined by bridge arcs over a prepared case file."""
    return f"""<g>
<circle cx="133" cy="40" r="38" fill="{navy}"/>
<circle cx="372" cy="46" r="36" fill="{orange}"/>
<path d="M2 236 C34 130 140 80 292 82 C190 98 116 150 84 236 Z" fill="{navy}"/>
<path d="M146 156 C214 92 352 72 422 140 C448 166 464 200 472 236 L394 236 C378 182 334 140 262 132 C218 128 178 138 146 156 Z" fill="{orange}"/>
<path d="M182 160 H298 L342 204 V334 Q342 356 320 356 H182 Q160 356 160 334 V182 Q160 160 182 160 Z" fill="{paper}" stroke="{navy}" stroke-width="15" stroke-linejoin="round"/>
<path d="M298 162 V192 Q298 206 312 206 H340" fill="none" stroke="{navy}" stroke-width="15" stroke-linejoin="round"/>
<path d="M198 222 H262 M198 254 H302 M198 286 H238" stroke="{navy}" stroke-width="13" stroke-linecap="round"/>
<path d="M252 296 L274 318 L312 274" fill="none" stroke="{orange}" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>
</g>"""


def wordmark(fill=NAVY, dots=ORANGE, size=200):
    d, width, xs = shape("Fallbrucke", 800, size, tracking=-0.01)
    ux, uw = xs[6]  # the "u"
    cx = ux + uw / 2
    r = size * 0.085
    gap = size * 0.125
    cy = -size * 0.79
    circles = f'<circle cx="{cx - gap:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{dots}"/><circle cx="{cx + gap:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{dots}"/>'
    return f'<path d="{d}" fill="{fill}"/>{circles}', width


def tagline(fill=NAVY, dash=ORANGE, size=64):
    d, width, _ = shape("Ihr Fall. Klar vorbereitet.", 500, size, tracking=0.0)
    return d, width


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{title}">'
            f"<title>{title}</title>{body}</svg>\n")


def write(name, content):
    (OUT / name).write_text(content, encoding="utf-8")


def logo(dark=False, with_tagline=False):
    navy = WHITE if dark else NAVY
    paper = NAVY if dark else WHITE
    wm, wm_w = wordmark(fill=navy)
    # Mark 480x360 scaled to 1.0; wordmark baseline aligned near the mark's lower third.
    mark_w, mark_h, gap = 480, 360, 56
    base_y = 268
    body = f'<g transform="translate(0,0)">{mark(navy=navy, paper=paper)}</g>'
    body += f'<g transform="translate({mark_w + gap},{base_y})">{wm}</g>'
    width = mark_w + gap + wm_w
    height = mark_h
    if with_tagline:
        td, tw = tagline()
        tx = mark_w + gap + (wm_w - tw) / 2
        ty = base_y + 112
        dash_w = 70
        body += f'<g transform="translate({tx:.1f},{ty})"><path d="{td}" fill="{navy}"/></g>'
        body += (f'<path d="M{tx - 30 - dash_w:.1f} {ty - 22} H{tx - 30:.1f} M{tx + tw + 30:.1f} {ty - 22} H{tx + tw + 30 + dash_w:.1f}" '
                 f'stroke="{ORANGE}" stroke-width="7" stroke-linecap="round"/>')
        height = max(height, ty + 20)
    return svg(width, height, body, "Fallbrücke" + (" – Ihr Fall. Klar vorbereitet." if with_tagline else ""))


write("fallbruecke-logo.svg", logo())
write("fallbruecke-logo-dark.svg", logo(dark=True))
write("fallbruecke-logo-tagline.svg", logo(with_tagline=True))
write("fallbruecke-logo-tagline-dark.svg", logo(dark=True, with_tagline=True))
write("fallbruecke-mark.svg", svg(480, 360, mark(), "Fallbrücke"))
write("fallbruecke-mark-dark.svg", svg(480, 360, mark(navy=WHITE, paper=NAVY), "Fallbrücke"))
wm, wm_w = wordmark()
write("fallbruecke-wordmark.svg", svg(wm_w, 210, f'<g transform="translate(0,200)">{wm}</g>', "Fallbrücke"))
# App icon: white rounded square, mark centred with breathing room.
icon_body = ('<rect width="512" height="512" rx="112" fill="#FFFFFF"/>'
             f'<g transform="translate(66,114) scale(0.79)">{mark()}</g>')
write("app-icon.svg", svg(512, 512, icon_body, "Fallbrücke"))
# Favicon: navy tile so it reads at 16 px; the case file stays white.
fav_body = ('<rect width="512" height="512" rx="112" fill="#13295A"/>'
            f'<g transform="translate(57,106) scale(0.83)">{mark(navy=WHITE, paper="#13295A")}</g>')
write("favicon.svg", svg(512, 512, fav_body, "Fallbrücke"))
print("written:", sorted(p.name for p in OUT.iterdir()))
