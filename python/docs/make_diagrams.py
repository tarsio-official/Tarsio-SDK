"""Draws the README's diagrams (docs/*.svg, and a 2x PNG of each):

    parts          the device's parts: the tracker module on the back of the hand and the five fingertip sensors
    origin_offset  what the offset is: a mount's feature measured from the sensor's reference point, fingertip frame
    origin_cad     taking the offset from CAD: two coordinate systems and a measurement between them
    origin_pivot   measuring it in person: the feature held in a dimple while the fingertip rocks around it

The same style as axes.svg (drawn by hand). Labels get their white halo from a copy drawn under them (not paint-order,
which some renderers ignore). Run from anywhere:  python docs/make_diagrams.py   (the PNGs need PySide6)
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# the README's example: the pad's contact point 6 mm toward the fingertip and 19 mm below the reference point
MM = 8.0                                   # drawing scale, px per mm (the fingertip is drawn about to scale)
DX_MM, DY_MM, DZ_MM = -6.0, 0.0, -19.0

RED, GREEN, BLUE, PURPLE = "#d62728", "#17913a", "#1f6fd1", "#8250df"
INK, GRAY, LIGHT = "#1d2127", "#5b6370", "#e3e6ea"
SKIN, SKIN_EDGE = "#f2e6da", "#c9b7a6"
MOUNT, MOUNT_EDGE = "#f6d9ab", "#c98a2e"
CASE = "#3d4451"

STYLE = f"""
    <style>
      .t {{ fill: {INK}; font-size: 15px; }}
      .b {{ font-weight: 600; }}
      .s {{ fill: {GRAY}; font-size: 13px; }}
      .h {{ fill: {INK}; font-size: 17px; font-weight: 600; }}
      .ax {{ font-size: 15px; font-weight: 700; }}
      .lead {{ stroke: #8a929e; stroke-width: 1.2; fill: none; }}
      .dim {{ stroke: {GRAY}; stroke-width: 1.3; fill: none; }}
      .ext {{ stroke: #9aa1ab; stroke-width: 1; stroke-dasharray: 4 3; fill: none; }}
      .mono {{ font-family: Consolas, Menlo, 'DejaVu Sans Mono', monospace; font-size: 14px; fill: {INK}; }}
    </style>"""


def markers() -> str:
    out = []
    for name, color, size in (("ax", RED, 5), ("ay", GREEN, 5), ("az", BLUE, 5), ("ap", PURPLE, 5),
                              ("dm", GRAY, 7), ("dk", INK, 6)):
        out.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="{size}" '
                   f'markerHeight="{size}" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/>'
                   f'</marker>')
    return "\n    ".join(out)


def svg(w: int, h: int, title: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Segoe UI, Roboto, Helvetica, Arial, sans-serif">\n  <title>{title}</title>\n'
            f'  <defs>\n    {markers()}{STYLE}\n  </defs>\n'
            f'  <rect x="0" y="0" width="{w}" height="{h}" rx="14" fill="#ffffff"/>\n{body}\n</svg>\n')


def text(x, y, s, cls="t", anchor="start", fill=None, size=None, weight=None, halo=True) -> str:
    # an inline style, not presentation attributes: the class's CSS would win over those in a browser
    style = "".join(f"{k}: {v}; " for k, v in (("fill", fill), ("font-size", f"{size}px" if size else None),
                                                ("font-weight", weight)) if v)
    extra = f' style="{style.strip()}"' if style else ""
    at = f'class="{cls}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{extra}'
    under = (f'<text {at} stroke="#ffffff" stroke-width="5" stroke-linejoin="round">{s}</text>' if halo else "")
    return f'{under}<text {at}>{s}</text>'


def arrow(x1, y1, x2, y2, color, width=3, marker="ax", dash=None, both=False) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    start = f' marker-start="url(#{marker})"' if both else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}" '
            f'marker-end="url(#{marker})"{start}{d}/>')


def dot_out(x, y, r=7.5) -> str:
    """An axis pointing toward the viewer (a dot in a ring)."""
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#ffffff" stroke="{BLUE}" stroke-width="2.5"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * 0.35:.1f}" fill="{BLUE}"/>')


def cross_in(x, y, color, r=7.5) -> str:
    """An axis pointing away from the viewer (a cross in a ring)."""
    k = r * 0.62
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#ffffff" stroke="{color}" stroke-width="2.5"/>'
            f'<path d="M{x - k:.1f},{y - k:.1f} L{x + k:.1f},{y + k:.1f} M{x - k:.1f},{y + k:.1f} '
            f'L{x + k:.1f},{y - k:.1f}" stroke="{color}" stroke-width="2.2"/>')


def ref_mark(x, y) -> str:
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6.5" fill="#ffffff" stroke="{INK}" stroke-width="2.2"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.4" fill="{INK}"/>')


def feature_mark(x, y) -> str:
    return (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="#ffffff" stroke="{PURPLE}" stroke-width="2.4"/>'
            f'<path d="M{x - 11:.1f},{y:.1f} L{x + 11:.1f},{y:.1f} M{x:.1f},{y - 11:.1f} L{x:.1f},{y + 11:.1f}" '
            f'stroke="{PURPLE}" stroke-width="1.6"/>')


def badge(x, y, n) -> str:
    return (f'<circle cx="{x:.0f}" cy="{y:.0f}" r="12" fill="{INK}"/>'
            f'<text x="{x:.0f}" y="{y + 5:.0f}" text-anchor="middle" font-size="14" font-weight="700" '
            f'fill="#ffffff">{n}</text>')


def steps(x0, y, items, gap=12) -> tuple:
    """Numbered steps: items = [(n, first line (dark), more lines (gray), ...)]. Returns (svg, y after)."""
    out = []
    for n, first, *more in items:
        out.append(badge(x0 + 12, y - 5, n))
        out.append(text(x0 + 34, y, first, "t"))
        for k, line in enumerate(more):
            out.append(text(x0 + 34, y + 19 * (k + 1), line, "s"))
        y += 19 * (len(more) + 1) + gap
    return "\n".join(out), y


# ---- the fingertip with a mount, side view (from the thumb side; the fingertip to the left) ----
# Local coordinates: the mount's feature (the pad's contact point) at (0, 0); y down, as SVG. The reference point is
# at (-DX, DZ) mm from it, i.e. (48, -152) px: up and toward the knuckle.
REF = (-DX_MM * MM, DZ_MM * MM)            # (48, -152): the reference point, from the feature
TOP, BOT = REF[1] + 14, REF[1] + 126       # the finger: the nail line 1.75 mm under the reference point, 14 mm thick
TIP = -30.0
M_TOP, M_BOT, M_FRONT, M_BACK = TOP - 40, BOT + 16, TIP - 20, REF[0] + 106      # the mount: a cap over the fingertip


def mount_path(closed: bool = False) -> str:
    return (f"M{M_BACK:.0f},{M_TOP:.0f} L{M_FRONT + 50:.0f},{M_TOP:.0f} Q{M_FRONT:.0f},{M_TOP:.0f} {M_FRONT:.0f},"
            f"{M_TOP + 50:.0f} L{M_FRONT:.0f},{M_BOT - 50:.0f} Q{M_FRONT:.0f},{M_BOT:.0f} {M_FRONT + 50:.0f},"
            f"{M_BOT:.0f} L{M_BACK:.0f},{M_BOT:.0f}" + (" Z" if closed else ""))


def fingertip_side(length: float = 400, finger: bool = True, closed: bool = False) -> str:
    """The fingertip (skin), the sensor case on its nail, a cap-like mount with a pad under the fingertip: local
    coordinates, the feature at (0, 0)."""
    rx = REF[0]
    g = []
    if finger:
        g.append(f'<path d="M{length:.0f},{TOP:.0f} L{TIP + 60:.0f},{TOP:.0f} Q{TIP:.0f},{TOP:.0f} {TIP - 4:.0f},'
                 f'{(TOP + BOT) / 2:.0f} Q{TIP:.0f},{BOT:.0f} {TIP + 60:.0f},{BOT:.0f} L{length:.0f},{BOT:.0f}" '
                 f'fill="{SKIN}" stroke="{SKIN_EDGE}" stroke-width="3"/>')
        g.append(f'<rect x="{rx - 52:.0f}" y="{TOP - 4:.0f}" width="104" height="6" rx="3" fill="#faf5f0" '
                 f'stroke="#d8c8ba" stroke-width="1.2"/>')
    g.append(f'<path d="{mount_path(closed)}" fill="{MOUNT}" fill-opacity="0.78" stroke="{MOUNT_EDGE}" stroke-width="2.5"/>')
    g.append(f'<rect x="-26" y="{M_BOT - 1:.0f}" width="52" height="{-M_BOT + 1:.0f}" rx="3" fill="{MOUNT_EDGE}"/>')
    # the sensor case on the nail (12 x 3.5 mm), its reference point near its center
    g.append(f'<rect x="{rx - 48:.0f}" y="{TOP - 28:.0f}" width="96" height="28" rx="6" fill="{CASE}"/>')
    return "\n".join(g)


def fingertip_ghost() -> str:
    """The mount and the case as outlines only (the other poses of a rocking fingertip)."""
    rx = REF[0]
    return (f'<path d="{mount_path()}" fill="none" stroke="#a7aeb8" stroke-width="2" stroke-dasharray="7 5"/>'
            f'<rect x="{rx - 48:.0f}" y="{TOP - 28:.0f}" width="96" height="28" rx="6" fill="none" stroke="#a7aeb8" '
            f'stroke-width="2" stroke-dasharray="7 5"/>')


def place(x, y, body, angle=0.0) -> str:
    rot_ = f" rotate({angle:.2f})" if angle else ""
    return f'<g transform="translate({x:.1f} {y:.1f}){rot_}">\n{body}\n</g>'


def rot(p, deg):
    a = math.radians(deg)
    return (p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a))


# ---- 1. the offset ----
def origin_offset() -> str:
    W, H = 1040, 560
    b = [f'<line x1="610" y1="24" x2="610" y2="456" stroke="{LIGHT}" stroke-width="1.5"/>',
         text(24, 38, "Seen from the thumb side", "h")]
    fx, fy = 196, 370                                   # the feature, on the page
    rx, ry = fx + REF[0], fy + REF[1]                   # the reference point
    b.append(place(fx, fy, fingertip_side(length=376)))
    # the fingertip frame at the reference point: +x toward the knuckle, +z out of the nail, +y away from you
    b.append(arrow(rx, ry, rx + 92, ry, RED))
    b.append(arrow(rx, ry, rx, ry - 92, BLUE, marker="az"))
    b.append(text(rx + 100, ry + 5, "+x", "ax", fill=RED))
    b.append(text(rx + 8, ry - 96, "+z", "ax", fill=BLUE))
    b.append(text(rx - 14, ry - 10, "+y", "ax", "end", fill=GREEN))
    # the offset
    b.append(arrow(rx, ry, fx + 4, fy - 12, PURPLE, width=3, marker="ap"))
    b.append(cross_in(rx, ry, GREEN, r=8))
    b.append(feature_mark(fx, fy))
    # dimensions: dx under everything, dz to the right of the mount
    yd = fy + 46
    b.append(f'<path class="ext" d="M{fx:.0f},{fy + 14:.0f} L{fx:.0f},{yd + 8:.0f} M{rx:.0f},{ry + 12:.0f} '
             f'L{rx:.0f},{yd + 8:.0f}"/>')
    b.append(f'<line class="dim" x1="{fx:.0f}" y1="{yd:.0f}" x2="{rx:.0f}" y2="{yd:.0f}" '
             f'marker-start="url(#dm)" marker-end="url(#dm)"/>')
    b.append(text((fx + rx) / 2, yd + 22, f"dx = {DX_MM:g} mm", "t b", "middle"))
    xd = rx + 170
    b.append(f'<path class="ext" d="M{rx + 12:.0f},{ry:.0f} L{xd + 8:.0f},{ry:.0f} M{fx + 30:.0f},{fy:.0f} '
             f'L{xd + 8:.0f},{fy:.0f}"/>')
    b.append(f'<line class="dim" x1="{xd:.0f}" y1="{ry:.0f}" x2="{xd:.0f}" y2="{fy:.0f}" '
             f'marker-start="url(#dm)" marker-end="url(#dm)"/>')
    b.append(text(xd + 12, (ry + fy) / 2 + 5, f"dz = {DZ_MM:g} mm", "t b"))
    # labels
    b.append(f'<path class="lead" d="M{rx - 6:.0f},{ry - 8:.0f} L{rx - 36:.0f},{ry - 70:.0f} L{rx - 56:.0f},'
             f'{ry - 70:.0f}"/>')
    b.append(text(rx - 62, ry - 74, "Reference point", "t b", "end"))
    b.append(text(rx - 62, ry - 56, "finger.position", "s", "end"))
    b.append(f'<path class="lead" d="M{rx + 40:.0f},{ry - 6:.0f} L{rx + 70:.0f},{ry - 46:.0f} L{rx + 214:.0f},'
             f'{ry - 46:.0f}"/>')
    b.append(text(rx + 220, ry - 50, "Fingertip sensor", "t b"))
    b.append(text(rx + 220, ry - 32, "on the nail", "s"))
    b.append(f'<path class="lead" d="M{fx + 120:.0f},{fy - 10:.0f} L{fx + 140:.0f},{fy + 30:.0f}"/>')
    b.append(text(fx + 146, fy + 44, "Your mount", "t b"))
    b.append(text(fx - 32, fy + 10, "Feature", "t b", "end", fill=PURPLE))
    b.append(text(fx - 32, fy + 28, "the pad's contact point", "s", "end"))
    b.append(text(rx - 2, ry + 86, "offset", "t b", fill=PURPLE))

    # ---- right: seen from above ----
    b.append(text(636, 38, "Seen from above (the nail)", "h"))
    cx, cy = 820, 220                                   # the reference point, from above
    fwid = 16 * MM
    b.append(f'<path d="M1010,{cy - fwid / 2:.0f} L{cx - 60:.0f},{cy - fwid / 2:.0f} Q{cx - 112:.0f},'
             f'{cy - fwid / 2:.0f} {cx - 116:.0f},{cy:.0f} Q{cx - 112:.0f},{cy + fwid / 2:.0f} {cx - 60:.0f},'
             f'{cy + fwid / 2:.0f} L1010,{cy + fwid / 2:.0f}" fill="{SKIN}" stroke="{SKIN_EDGE}" stroke-width="3"/>')
    b.append(f'<path d="M{cx + 106:.0f},{cy - fwid / 2 - 16:.0f} L{cx - 92:.0f},{cy - fwid / 2 - 16:.0f} '
             f'Q{cx - 136:.0f},{cy - fwid / 2 - 16:.0f} {cx - 136:.0f},{cy - fwid / 2 + 28:.0f} L{cx - 136:.0f},'
             f'{cy + fwid / 2 - 28:.0f} Q{cx - 136:.0f},{cy + fwid / 2 + 16:.0f} {cx - 92:.0f},'
             f'{cy + fwid / 2 + 16:.0f} L{cx + 106:.0f},{cy + fwid / 2 + 16:.0f}" fill="{MOUNT}" '
             f'fill-opacity="0.78" stroke="{MOUNT_EDGE}" stroke-width="2.5"/>')
    b.append(f'<rect x="{cx - 48:.0f}" y="{cy - 40:.0f}" width="96" height="80" rx="8" fill="{CASE}"/>')
    px = cx + DX_MM * MM
    b.append(f'<rect x="{px - 26:.0f}" y="{cy - 26:.0f}" width="52" height="52" rx="4" fill="none" '
             f'stroke="{MOUNT_EDGE}" stroke-width="2" stroke-dasharray="5 4"/>')
    b.append(arrow(cx, cy, cx + 92, cy, RED))
    b.append(arrow(cx, cy, cx, cy - 92, GREEN, marker="ay"))
    b.append(text(cx + 100, cy + 5, "+x", "ax", fill=RED))
    b.append(text(cx + 8, cy - 96, "+y", "ax", fill=GREEN))
    b.append(arrow(cx - 9, cy, px + 12, cy, PURPLE, width=3, marker="ap"))
    b.append(dot_out(cx, cy, r=8))
    b.append(feature_mark(px, cy))
    b.append(text(cx - 14, cy - 50, "+z", "ax", "end", fill=BLUE))
    y = cy + fwid / 2 + 58
    for k, line in enumerate(("The pad is under the fingertip (dashed), on the",
                              "sensor's centerline: dy = 0.", "",
                              "A left-hand mount that mirrors a right-hand one",
                              "has the opposite sign of dy.")):
        if line:
            b.append(text(636, y + 19 * k, line, "s"))

    # ---- the footer ----
    b.append(f'<line x1="24" y1="470" x2="1016" y2="470" stroke="{LIGHT}" stroke-width="1.5"/>')
    b.append(text(24, 498, f'The offset is the feature measured from the reference point along the sensor\'s own axes: '
                  f'(dx, dy, dz) = ({DX_MM:g}, {DY_MM:g}, {DZ_MM:g}) mm here.', "t"))
    b.append(text(24, 522, f'<tspan fill="{RED}" font-weight="700">+x</tspan> toward the knuckle, '
                  f'<tspan fill="{GREEN}" font-weight="700">+y</tspan> across the nail, '
                  f'<tspan fill="{BLUE}" font-weight="700">+z</tspan> out of the nail. It turns with the '
                  f'fingertip.', "t"))
    b.append(text(24, 546, "⊙ points toward you, ⊗ away from you.", "s"))
    return svg(W, H, "A mount's feature, measured from the sensor's reference point", "\n".join(b))


# ---- 2. from CAD ----
def triad(x, y, label, color=INK, label_dx=14, label_dy=26) -> str:
    """A CAD coordinate system: X right, Z up, Y away (side view)."""
    return "\n".join([arrow(x, y, x + 64, y, RED, width=2.5), arrow(x, y, x, y - 64, BLUE, width=2.5, marker="az"),
                      cross_in(x, y, GREEN, r=6.5), text(x + 70, y + 5, "X", "ax", fill=RED, size=13),
                      text(x + 7, y - 68, "Z", "ax", fill=BLUE, size=13),
                      text(x - 11, y + 20, "Y", "ax", "end", fill=GREEN, size=13),
                      text(x + label_dx, y + label_dy, label, "t b", fill=color)])


def origin_cad() -> str:
    W, H = 1040, 560
    b = [text(24, 38, "In your CAD assembly", "h")]
    b.append('<rect x="24" y="56" width="560" height="460" rx="10" fill="#f6f8fa" stroke="#d0d7de"/>')
    grid = [f"M{gx},58 L{gx},514" for gx in range(44, 584, 24)] + \
           [f"M26,{gy} L582,{gy}" for gy in range(76, 516, 24)]
    b.append(f'<path d="{" ".join(grid)}" stroke="#e6eaef" stroke-width="1"/>')
    fx, fy = 210, 430
    rx, ry = fx + REF[0], fy + REF[1]
    b.append(place(fx, fy, fingertip_side(finger=False, closed=True)))
    b.append(f'<line x1="{rx:.0f}" y1="{ry:.0f}" x2="{fx:.0f}" y2="{fy:.0f}" stroke="{PURPLE}" stroke-width="2" '
             f'stroke-dasharray="6 4"/>')
    b.append(triad(rx, ry, "CS_Sensor", label_dx=94, label_dy=5))
    b.append(triad(fx, fy, "CS_Pad", PURPLE, label_dx=-20, label_dy=34))
    # callouts
    b.append(f'<path class="lead" d="M{rx - 44:.0f},{ry - 10:.0f} L{rx - 110:.0f},{ry - 58:.0f}"/>')
    b.append(badge(rx - 122, ry - 66, 1))
    b.append(text(rx - 122, ry - 88, "the sensor model", "s", "middle"))
    b.append(badge(rx - 30, ry - 56, 2))
    b.append(badge(fx - 52, fy - 36, 3))
    b.append(badge((rx + fx) / 2 + 26, (ry + fy) / 2 - 4, 4))
    b.append(text(rx + 120, ry - 70, "Your mount", "t b"))
    b.append(text(rx + 120, ry - 52, "with the sensor model mated", "s"))
    b.append(text(rx + 120, ry - 34, "in it as your parts hold it", "s"))

    # the measurement, as a CAD tool shows it
    x0 = 616
    b.append(text(x0, 38, "Measure CS_Pad from CS_Sensor", "h"))
    b.append(f'<rect x="{x0}" y="56" width="400" height="152" rx="10" fill="#ffffff" stroke="#d0d7de"/>')
    b.append(text(x0 + 18, 84, "Position, in CS_Sensor's axes", "s", weight="600"))
    rows = (("X", f"{DX_MM:.2f} mm", RED), ("Y", f"{DY_MM:.2f} mm", GREEN), ("Z", f"{DZ_MM:.2f} mm", BLUE))
    for k, (ax, val, col) in enumerate(rows):
        y = 112 + 26 * k
        b.append(f'<text x="{x0 + 24}" y="{y}" font-size="15" font-weight="700" fill="{col}">{ax}</text>')
        b.append(f'<text class="mono" x="{x0 + 160}" y="{y}" text-anchor="end">{val}</text>')
    b.append(text(x0 + 196, 128, "the feature's position:", "s"))
    b.append(text(x0 + 196, 146, "the offset", "s"))
    b.append(f'<text class="mono" x="{x0 + 24}" y="192" fill="{GRAY}">rotation 0, 0, 0 (axes aligned)</text>')
    b.append(arrow(x0 + 200, 218, x0 + 200, 260, INK, width=2.5, marker="dk"))
    b.append(text(x0 + 214, 246, "millimeters to meters", "s"))
    b.append(f'<rect x="{x0}" y="274" width="400" height="58" rx="10" fill="#f6f8fa" stroke="#d0d7de"/>')
    b.append(f'<text class="mono" x="{x0 + 16}" y="298">MOUNTS = {{"index": (</text>')
    b.append(f'<text class="mono" x="{x0 + 32}" y="320">({DX_MM / 1000:g}, {DY_MM / 1000:g}, {DZ_MM / 1000:g}), '
             f'tf.IDENTITY)}}</text>')
    s, _y = steps(x0, 372, (("1", "Mate the sensor model in your mount,", "as your parts really hold it."),
                            ("2", "CS_Sensor: at the model's origin, on its", "axes (they're the fingertip frame)."),
                            ("3", "CS_Pad: at your feature (a point; axes", "too if the feature needs its own)."),
                            ("4", "Measure CS_Pad from CS_Sensor, in", "CS_Sensor's axes; write it in meters.")),
                  gap=6)
    b.append(s)
    return svg(W, H, "Taking the offset from CAD", "\n".join(b))


# ---- 3. measured in person: a pivot ----
def origin_pivot() -> str:
    W, H = 1040, 560
    b = [text(24, 38, "Rock the fingertip around one fixed point", "h")]
    table = 500
    dx, dy = 260, 400                                    # the dimple (the feature) on the page
    b.append(f'<line x1="24" y1="{table}" x2="596" y2="{table}" stroke="#8a929e" stroke-width="3"/>')
    b.append(f'<path d="M{dx - 90},{table} L{dx - 90},{dy} L{dx - 12},{dy} L{dx},{dy + 12} L{dx + 12},{dy} '
             f'L{dx + 90},{dy} L{dx + 90},{table} Z" fill="#d0d7de" stroke="#8a929e" stroke-width="2"/>')
    angles = (-22.0, 0.0, 22.0)
    for a in angles:
        if a:
            b.append(place(dx, dy, fingertip_ghost(), angle=a))
    b.append(place(dx, dy, fingertip_side(length=150)))
    # the reference point's path: an arc around the feature, and the rocking
    r = math.hypot(*REF)
    a0 = math.degrees(math.atan2(REF[1], REF[0]))
    p1, p2 = rot((r, 0), a0 - 32), rot((r, 0), a0 + 32)
    b.append(f'<path d="M{dx + p1[0]:.1f},{dy + p1[1]:.1f} A{r:.1f},{r:.1f} 0 0 1 {dx + p2[0]:.1f},{dy + p2[1]:.1f}" '
             f'fill="none" stroke="{INK}" stroke-width="1.6" stroke-dasharray="6 5"/>')
    for a in angles:
        q = rot(REF, a)
        b.append(f'<line x1="{dx:.1f}" y1="{dy:.1f}" x2="{dx + q[0]:.1f}" y2="{dy + q[1]:.1f}" stroke="{PURPLE}" '
                 f'stroke-width="1.8" stroke-dasharray="5 4" opacity="{1 if a == 0 else 0.6}"/>')
        b.append(ref_mark(dx + q[0], dy + q[1]))
    b.append(feature_mark(dx, dy))
    ra = r + 46
    k1, k2 = rot((ra, 0), a0 - 24), rot((ra, 0), a0 + 24)
    b.append(f'<path d="M{dx + k1[0]:.1f},{dy + k1[1]:.1f} A{ra:.1f},{ra:.1f} 0 0 1 {dx + k2[0]:.1f},'
             f'{dy + k2[1]:.1f}" fill="none" stroke="{INK}" stroke-width="2.4" marker-start="url(#dk)" '
             f'marker-end="url(#dk)"/>')
    top = rot((ra, 0), a0)
    b.append(text(dx + top[0] + 4, dy + top[1] - 30, "rock ±30°, every direction", "t b", "middle"))
    # labels
    q0 = rot(REF, 22)
    b.append(f'<path class="lead" d="M{dx + q0[0] + 8:.0f},{dy + q0[1]:.0f} L{dx + q0[0] + 70:.0f},'
             f'{dy + q0[1] + 30:.0f}"/>')
    b.append(text(dx + q0[0] + 74, dy + q0[1] + 34, "the reference point moves on", "s"))
    b.append(text(dx + q0[0] + 74, dy + q0[1] + 52, "a sphere around the feature", "s"))
    b.append(f'<path class="lead" d="M{dx - 12:.0f},{dy + 4:.0f} L{dx - 146:.0f},{dy + 30:.0f}"/>')
    b.append(text(dx - 150, dy + 50, "the feature stays", "s", "middle", fill=PURPLE, weight="600"))
    b.append(text(dx - 150, dy + 68, "in the dimple", "s", "middle", fill=PURPLE, weight="600"))
    b.append(text(dx + 100, table - 12, "a block fixed to the table", "s"))

    # the steps
    x0 = 636
    b.append(f'<line x1="610" y1="24" x2="610" y2="536" stroke="{LIGHT}" stroke-width="1.5"/>')
    s, y = steps(x0, 70, (("1", "Fix a small dimple next to the hand", "a countersink in a block, taped down"),
                          ("2", "Rest the hand on the table", "the tracker module must not move"),
                          ("3", "Feature in the dimple, record 8 s", "rocking the fingertip ±30° in every",
                           "direction; don't let it slide"),
                          ("4", "Fit", "the point that didn't move is the feature,",
                           "the sphere's radius is the offset"),
                          ("5", "Repeat two or three times", "the offsets should agree within 0.5 mm")))
    b.append(s)
    b.append(f'<rect x="{x0}" y="{y}" width="380" height="88" rx="10" fill="#f6f8fa" stroke="#d0d7de"/>')
    b.append(f'<text class="mono" x="{x0 + 16}" y="{y + 28}">offset (-6.0, 0.1, -19.0) mm</text>')
    b.append(f'<text class="mono" x="{x0 + 16}" y="{y + 50}">rms 0.4 mm</text>')
    b.append(text(x0 + 16, y + 74, "a good fit: rms well under 1 mm", "s"))
    return svg(W, H, "Measuring the offset with a pivot", "\n".join(b))


# ---- the parts: the hand of axes.svg (its coordinates, drawn 1.25x) with the tracker module and fingertip sensors ----
HAND_S, HAND_TX, HAND_TY = 1.25, 40.0, 0.0
# the five fingertip sensors on the nails (hand units): center, size, turn
SENSORS = {"index": ((190, 119.5), (16, 20), 0.0), "middle": ((230, 93.5), (16, 20), 0.0),
           "ring": ((270, 111.5), (16, 20), 0.0), "pinky": ((309, 154), (14, 18), 0.0),
           "thumb": ((114, 276), (16, 20), -38.3)}
MODULE = (204, 256, 88, 70)                # x, y, w, h (hand units), as in axes.svg


def hand_xy(x, y):
    return HAND_TX + HAND_S * x, HAND_TY + HAND_S * y


def hand_back() -> str:
    """The back of a right hand, as in axes.svg (wrist shortened), in hand units."""
    fingers = ((190, 262, 190, 118, 39), (230, 262, 230, 92, 39), (270, 262, 270, 110, 39), (309, 266, 309, 152, 34),
               (190, 372, 108, 268, 43))
    g = ['<g stroke-linecap="round" fill="none" stroke="#c9b7a6">']
    g += [f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke-width="{w}"/>' for a, b, c, d, w in fingers]
    g.append("</g>")
    g.append(f'<rect x="190.5" y="350" width="119" height="122" rx="18" fill="{SKIN}" stroke="{SKIN_EDGE}" '
             f'stroke-width="3"/>')
    g.append(f'<rect x="168.5" y="248.5" width="163" height="153" rx="38" fill="{SKIN}" stroke="{SKIN_EDGE}" '
             f'stroke-width="3"/>')
    g.append(f'<g stroke-linecap="round" fill="none" stroke="{SKIN}">')
    g += [f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke-width="{w - 3}"/>' for a, b, c, d, w in fingers]
    g.append("</g>")
    g.append(f'<rect x="194" y="352" width="112" height="60" fill="{SKIN}"/>')
    g.append('<g fill="#faf5f0" stroke="#d8c8ba" stroke-width="1.5">'
             '<rect x="179" y="106" width="22" height="27" rx="8"/><rect x="219" y="80" width="22" height="27" rx="8"/>'
             '<rect x="259" y="98" width="22" height="27" rx="8"/>'
             '<rect x="299.5" y="142" width="19" height="24" rx="7"/>'
             '<ellipse cx="114" cy="276" rx="10" ry="14" transform="rotate(-38.3 114 276)"/></g>')
    return "\n".join(g)


def parts() -> str:
    W, H = 1040, 620
    b = [text(24, 38, "Seen from the back of a right hand", "h")]
    shapes = [hand_back()]
    # cables first, so their ends tuck under the sensors and the module
    cable = 'fill="none" stroke="#4b5260" stroke-width="2" stroke-linejoin="round"'
    for d in ("M190,130 L190,246 L206,262", "M230,104 L230,262", "M270,122 L270,262", "M309,164 L309,248 L290,268",
              "M121,285 L149,320 Q153,325 158,321 L172,304 L172,288 Q172,280 180,280 L206,280"):
        shapes.append(f'<path d="{d}" {cable}/>')
    # the USB-C cable: from a connector on the module's left side, then down the wrist toward the arm
    shapes.append('<path d="M196,316 L192,316 Q184,316 184,326 L184,348 Q184,360 192,366 Q199,372 199,386 L199,520" '
                  'fill="none" stroke="#8a929e" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    shapes.append('<rect x="194" y="309" width="12" height="14" rx="2" fill="#5b6370"/>')
    x, y, w, h = MODULE
    shapes.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{CASE}"/>')
    for (cx, cy), (sw, sh), turn in SENSORS.values():
        spin = f' transform="rotate({turn} {cx} {cy})"' if turn else ""
        shapes.append(f'<rect x="{cx - sw / 2}" y="{cy - sh / 2}" width="{sw}" height="{sh}" rx="4" fill="{CASE}"{spin}/>')
    b.append(f'<g transform="translate({HAND_TX} {HAND_TY}) scale({HAND_S})">\n' + "\n".join(shapes) + "\n</g>")

    # fingertip sensors: a bracket over the four fingers' sensors (the thumb's is the same part)
    yb, lx = 76, 560
    xs = []
    for name in ("index", "middle", "ring", "pinky"):
        (cx, cy), (sw, sh), _ = SENSORS[name]
        sx, top = hand_xy(cx, cy - sh / 2)
        xs.append(sx)
        b.append(f'<path class="lead" d="M {sx:.1f} {yb} L {sx:.1f} {top - 9:.1f}"/>')
        b.append(f'<circle cx="{sx:.1f}" cy="{top - 6:.1f}" r="3" fill="#8a929e"/>')
    b.append(f'<path class="lead" d="M {min(xs):.1f} {yb} L {lx - 8} {yb}"/>')
    b.append(text(lx, yb + 6, "Fingertip sensors", "t b", size=18))
    b.append(text(lx, yb + 31, "one on each nail, five in all, each cabled", "s", size=14))
    b.append(text(lx, yb + 51, "to the tracker module", "s", size=14))
    b.append(text(lx, yb + 78, 'in the SDK: frame["thumb"] … frame["pinky"]', "mono", fill=GRAY))
    b.append(text(lx, yb + 100, "position, quaternion and status for each", "s", size=14))

    # tracker module
    mx, my = hand_xy(x + w, y + h / 2)
    ly = 350
    b.append(f'<path class="lead" d="M {mx:.1f} {my:.1f} L {lx - 60} {my:.1f} L {lx - 36} {ly - 6} L {lx - 8} {ly - 6}"/>')
    b.append(text(lx, ly, "Tracker module", "t b", size=18))
    b.append(text(lx, ly + 25, "on the back of the hand: it tracks the fingertip", "s", size=14))
    b.append(text(lx, ly + 45, "sensors and computes every pose", "s", size=14))
    b.append(text(lx, ly + 72, "in the SDK: frame.hand", "mono", fill=GRAY))
    b.append(text(lx, ly + 94, "the hand frame is fixed to it", "s", size=14))

    # the USB-C cable, labeled beside the wrist
    cx_, cy_ = hand_xy(199, 440)
    b.append(f'<path class="lead" d="M 132 {cy_ - 6:.1f} L {cx_ - 8:.1f} {cy_ - 6:.1f}"/>')
    b.append(text(24, cy_, "USB-C cable", "t b"))
    b.append(text(24, cy_ + 20, "to your computer:", "s", size=14))
    b.append(text(24, cy_ + 38, "power and data", "s", size=14))
    return svg(W, H, "The device's parts: the tracker module and the fingertip sensors", "\n".join(b))


def write_png(svg_path: Path, scale: float = 2.0) -> bool:
    try:
        from PySide6 import QtCore, QtGui, QtSvg
    except ImportError:
        return False
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(sys.argv[:1])
    r = QtSvg.QSvgRenderer(str(svg_path))
    size = r.defaultSize()
    img = QtGui.QImage(int(size.width() * scale), int(size.height() * scale), QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setRenderHint(QtGui.QPainter.TextAntialiasing)
    r.render(p)
    p.end()
    del app
    return img.save(str(svg_path.with_suffix(".png")))


def main() -> int:
    for name, make in (("parts", parts), ("origin_offset", origin_offset), ("origin_cad", origin_cad),
                       ("origin_pivot", origin_pivot)):
        path = HERE / f"{name}.svg"
        path.write_text(make(), encoding="utf-8", newline="\n")
        png = write_png(path)
        print(path.name, "+ png" if png else "(no PNG: install PySide6)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
