#!/usr/bin/env python3
"""Generate the switchbus icon and banner as SVG. Standard library only.

Run: python3 assets/make_graphics.py
Writes icon.svg (512 x 512) and banner.svg (1280 x 640) beside this file.

The mark is one line bent into an S: two assistants at its ends, and a switch point
in the middle where the line changes direction.
"""

from pathlib import Path

INK, LINE, ACCENT = "#0B111C", "#F3F6FA", "#F2B544"
TEAL, BLUE, VIOLET = "#4FD1C5", "#7FB7FF", "#9F8CFF"
HERE = Path(__file__).resolve().parent
TRACE = "M348 152 H212 a52 52 0 0 0 0 104 H300 a52 52 0 0 1 0 104 H164"

DEFS = f"""<defs>
    <radialGradient id="bg" cx="50%" cy="38%" r="75%">
      <stop offset="0" stop-color="#22304D"/><stop offset="1" stop-color="{INK}"/>
    </radialGradient>
    <linearGradient id="trace" gradientUnits="userSpaceOnUse" x1="348" y1="152" x2="164" y2="360">
      <stop offset="0" stop-color="{TEAL}"/><stop offset="0.5" stop-color="{BLUE}"/>
      <stop offset="1" stop-color="{VIOLET}"/>
    </linearGradient>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="14"/>
    </filter>
  </defs>"""


def mark(transform: str = "") -> str:
    def node(x: int, y: int, color: str) -> str:
        return (
            f'<circle cx="{x}" cy="{y}" r="34" fill="{INK}"/>'
            f'<circle cx="{x}" cy="{y}" r="25" fill="{LINE}"/>'
            f'<circle cx="{x}" cy="{y}" r="10" fill="{color}"/>'
        )

    return f"""<g transform="{transform}" fill="none" stroke-linecap="round">
    <path d="{TRACE}" stroke="url(#trace)" stroke-width="40" opacity="0.45" filter="url(#glow)"/>
    <path d="{TRACE}" stroke="url(#trace)" stroke-width="36"/>
    {node(348, 152, TEAL)}
    {node(164, 360, VIOLET)}
    <circle cx="256" cy="256" r="27" fill="{INK}"/>
    <circle cx="256" cy="256" r="18" fill="{ACCENT}"/>
  </g>"""


def icon() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" aria-label="switchbus icon">
  {DEFS}
  <rect width="512" height="512" rx="112" fill="url(#bg)"/>
  <rect x="1.5" y="1.5" width="509" height="509" rx="110.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.08" stroke-width="3"/>
  {mark()}
</svg>
"""


def banner() -> str:
    mono = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    sans = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 640" width="1280" height="640" role="img" aria-label="switchbus: a message bus and a compute scheduler for AI coding assistants">
  {DEFS}
  <rect width="1280" height="640" fill="url(#bg)"/>
  {mark("translate(70 64)")}
  <text x="560" y="312" font-family="{mono}" font-size="108" font-weight="700" fill="{LINE}">switch<tspan fill="{ACCENT}">bus</tspan></text>
  <text x="564" y="378" font-family="{sans}" font-size="31" fill="{LINE}" fill-opacity="0.8">A message bus and a compute scheduler</text>
  <text x="564" y="420" font-family="{sans}" font-size="31" fill="{LINE}" fill-opacity="0.8">for AI coding assistants sharing one machine</text>
</svg>
"""


if __name__ == "__main__":
    (HERE / "icon.svg").write_text(icon())
    (HERE / "banner.svg").write_text(banner())
    print("wrote icon.svg and banner.svg")
