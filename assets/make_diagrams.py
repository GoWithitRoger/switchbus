#!/usr/bin/env python3
"""Generate two looping, animated SVG diagrams of how switchbus works. Standard library only.

Run: python3 assets/make_diagrams.py
Writes how-the-bus-works.svg and how-the-scheduler-works.svg beside this file.
The animation is SMIL inside the SVG (no script), so it plays when the file is
shown as an image, including in a GitHub README.

`python3 assets/make_diagrams.py --frames OUTDIR` also writes still frames at
chosen moments, for checking the layout without a browser.
"""

import sys
from pathlib import Path

BG, LINE, DIM, ACCENT = "#0F1724", "#E8ECF1", "#8A94A6", "#F2B544"
TEAL, CORAL, VIOLET, RED, PANEL = "#4FD1C5", "#FF7A66", "#9F8CFF", "#FF5A5A", "#1A2436"
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
HERE = Path(__file__).resolve().parent
W, H = 960, 440


class Scene:
    """Collects elements; renders them animated, or frozen at one moment."""

    def __init__(self, total: float, label: str):
        self.total, self.label, self.items = total, label, []

    def add(self, tag, attrs, anims=None, text=None):
        self.items.append((tag, attrs, anims or {}, text))

    def _points(self, pts):
        pts = sorted(pts)
        if pts[0][0] > 0:
            pts.insert(0, (0, pts[0][1]))
        if pts[-1][0] < self.total:
            pts.append((self.total, pts[-1][1]))
        return pts

    def _at(self, pts, t):
        pts = self._points(pts)
        for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
            if t0 <= t <= t1:
                if isinstance(v0, str) or t1 == t0:
                    return v0
                return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
        return pts[-1][1]

    def render(self, frame=None):
        out = []
        for tag, attrs, anims, text in self.items:
            attrs = dict(attrs)
            inner = ""
            for name, pts in anims.items():
                key = name.replace("-", "_")
                if frame is not None:
                    attrs[key] = self._at(pts, frame)
                    continue
                pts = self._points(pts)
                attrs[key] = pts[0][1]
                values = ";".join(str(round(v, 2)) if not isinstance(v, str) else v for _, v in pts)
                times = ";".join(f"{t / self.total:.4f}" for t, _ in pts)
                inner += (
                    f'<animate attributeName="{name}" values="{values}" keyTimes="{times}" '
                    f'dur="{self.total}s" repeatCount="indefinite"/>'
                )
            a = " ".join(
                f'{k.replace("_", "-")}="{round(v, 2) if isinstance(v, float) else v}"'
                for k, v in attrs.items()
            )
            out.append(f"<{tag} {a}>{text or ''}{inner}</{tag}>")
        height = W if frame is not None else H  # square stills render whole in Quick Look
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" '
            f'height="{height}" role="img" aria-label="{self.label}">\n'
            f'<rect width="{W}" height="{height}" fill="{BG}"/>\n' + "\n".join(out) + "\n</svg>\n"
        )


def shown(on, off):
    return [(0, 0.0), (on, 0.0), (on + 0.25, 1.0), (off, 1.0), (off + 0.25, 0.0)]


def caption(s, text, on, off, y=404):
    s.add(
        "text",
        dict(x=W / 2, y=y, text_anchor="middle", font_family=SANS, font_size=24, fill=LINE),
        {"opacity": shown(on, off)},
        text,
    )


def bus_scene():
    s = Scene(12.0, "An ask wakes the agent it is addressed to; a result sent to a list waits unread")
    agents = [(180, "claude/builder", TEAL), (480, "codex/reviewer", CORAL), (780, "gemini/research", VIOLET)]
    s.add("text", dict(x=40, y=40, font_family=SANS, font_size=20, fill=DIM), text="The message bus")
    s.add("line", dict(x1=80, y1=250, x2=880, y2=250, stroke=LINE, stroke_width=14, stroke_linecap="round"))
    for x, name, colour in agents:
        s.add("line", dict(x1=x, y1=134, x2=x, y2=250, stroke=LINE, stroke_width=6))
        stroke = {}
        if name == "codex/reviewer":
            stroke = {"stroke": [(0, colour), (3.2, colour), (3.3, ACCENT), (5.6, ACCENT), (5.7, colour)],
                      "stroke-width": [(0, 3.0), (3.2, 3.0), (3.4, 7.0), (5.6, 7.0), (5.8, 3.0)]}
        s.add("rect", dict(x=x - 110, y=70, width=220, height=64, rx=12, fill=PANEL, stroke=colour,
                           stroke_width=3), stroke)
        s.add("text", dict(x=x, y=109, text_anchor="middle", font_family=MONO, font_size=20, fill=LINE),
              text=name)
    # Status lines above the agents.
    s.add("text", dict(x=480, y=56, text_anchor="middle", font_family=SANS, font_size=18, fill=ACCENT),
          {"opacity": shown(3.3, 5.6)}, "wakes: an ask, addressed to it")
    for x, on in ((480, 8.5), (780, 9.0)):
        s.add("text", dict(x=x, y=56, text_anchor="middle", font_family=SANS, font_size=18, fill=DIM),
              {"opacity": shown(on, 11.3)}, "still waiting · 1 unread")
    # The log under the line.
    s.add("rect", dict(x=330, y=290, width=300, height=58, rx=10, fill=PANEL, stroke=DIM, stroke_width=1.5))
    s.add("text", dict(x=480, y=312, text_anchor="middle", font_family=SANS, font_size=15, fill=DIM),
          text="one append-only log file")
    for i, on in enumerate((1.6, 7.1)):
        s.add("rect", dict(x=350, y=322 + i * 10, width=260, height=5, rx=2, fill=ACCENT if i == 0 else LINE),
              {"opacity": shown(on, 11.3)})
    # Message 1: an ask from builder to reviewer.
    s.add("circle", dict(r=11, fill=ACCENT),
          {"cx": [(1.0, 180.0), (1.6, 180.0), (2.6, 480.0), (3.2, 480.0)],
           "cy": [(1.0, 134.0), (1.6, 250.0), (2.6, 250.0), (3.2, 134.0)],
           "opacity": [(0, 0.0), (0.9, 0.0), (1.0, 1.0), (3.2, 1.0), (3.4, 0.0)]})
    # Message 2: a result from builder to a list of two.
    for x, t_arrive in ((480.0, 8.5), (780.0, 9.0)):
        s.add("circle", dict(r=9, fill=LINE),
              {"cx": [(6.5, 180.0), (7.1, 180.0), (t_arrive - 0.5, x), (t_arrive, x)],
               "cy": [(6.5, 134.0), (7.1, 250.0), (t_arrive - 0.5, 250.0), (t_arrive, 150.0)],
               "opacity": [(0, 0.0), (6.4, 0.0), (6.5, 1.0), (t_arrive, 1.0), (t_arrive + 0.2, 0.0)]})
    caption(s, "An ask addressed to one agent wakes that agent.", 0.4, 5.6)
    caption(s, "A result sent to a list waits unread. Nobody is interrupted.", 6.1, 11.3)
    return s, (0.5, 2.2, 4.0, 7.6, 10.0)


def scheduler_scene():
    s = Scene(14.0, "Heavy jobs take turns in memory; a job that grows past its memory limit is stopped")
    x0, y0, full, h = 120, 230, 720, 70
    s.add("text", dict(x=40, y=40, font_family=SANS, font_size=20, fill=DIM), text="The compute scheduler")
    s.add("text", dict(x=x0, y=y0 - 14, font_family=SANS, font_size=16, fill=DIM), text="machine memory")
    s.add("rect", dict(x=x0, y=y0, width=full, height=h, rx=10, fill=PANEL, stroke=DIM, stroke_width=1.5))
    s.add("rect", dict(x=x0 + full - 170, y=y0, width=170, height=h, rx=10, fill="#2A3550"))
    s.add("text", dict(x=x0 + full - 85, y=y0 + 42, text_anchor="middle", font_family=SANS, font_size=15,
                       fill=LINE), text="kept free for you")
    cards = [(120, "model job A", TEAL), (400, "model job B", VIOLET), (620, "job C · small cap", CORAL)]
    for x, name, colour in cards:
        s.add("rect", dict(x=x, y=76, width=220, height=58, rx=10, fill=PANEL,
                           stroke=colour, stroke_width=3))
        s.add("text", dict(x=x + 14, y=101, font_family=MONO, font_size=17, fill=LINE), text=name)

    def status(x, text, on, off, colour=DIM):
        s.add("text", dict(x=x + 14, y=123, font_family=SANS, font_size=15, fill=colour),
              {"opacity": shown(on, off)}, text)

    status(120, "running", 1.0, 6.0, TEAL)
    status(120, "finished", 6.3, 13.3)
    status(400, "waiting its turn", 2.5, 6.4, ACCENT)
    status(400, "running", 6.7, 13.3, VIOLET)
    status(620, "running", 8.5, 10.0, CORAL)
    status(620, "over its limit", 10.1, 10.8, RED)
    status(620, "stopped", 11.0, 13.3, RED)
    # Memory blocks.
    s.add("rect", dict(x=x0, y=y0, height=h, rx=10, fill=TEAL),
          {"width": [(1.0, 0.0), (1.6, 290.0), (6.0, 290.0), (6.4, 0.0)]})
    s.add("rect", dict(x=x0, y=y0, height=h, rx=10, fill=VIOLET),
          {"width": [(6.5, 0.0), (7.1, 290.0), (13.3, 290.0), (13.6, 0.0)]})
    s.add("rect", dict(x=x0 + 300, y=y0, height=h, rx=10),
          {"width": [(8.5, 0.0), (9.0, 70.0), (10.0, 70.0), (10.6, 150.0), (10.9, 150.0), (11.0, 0.0)],
           "fill": [(0, CORAL), (10.0, CORAL), (10.1, RED)]})
    s.add("line", dict(x1=x0 + 370, y1=y0 - 6, x2=x0 + 370, y2=y0 + h + 6, stroke=LINE, stroke_width=2,
                       stroke_dasharray="5 4"), {"opacity": shown(8.5, 11.2)})
    s.add("text", dict(x=x0 + 374, y=y0 + h + 24, font_family=SANS, font_size=14, fill=LINE),
          {"opacity": shown(8.5, 11.2)}, "C's limit")
    caption(s, "Two heavy jobs never run together. B waits its turn.", 0.4, 7.8, 384)
    caption(s, "A job that grows past its memory limit is stopped within a second.", 8.3, 13.3, 384)
    return s, (0.5, 4.0, 7.5, 9.5, 10.7, 12.0)


if __name__ == "__main__":
    frames = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == "--frames" else None
    for name, (scene, moments) in (("how-the-bus-works", bus_scene()),
                                   ("how-the-scheduler-works", scheduler_scene())):
        (HERE / f"{name}.svg").write_text(scene.render())
        if frames:
            frames.mkdir(parents=True, exist_ok=True)
            for t in moments:
                (frames / f"{name}-{t:04.1f}.svg").write_text(scene.render(frame=t))
    print("wrote how-the-bus-works.svg and how-the-scheduler-works.svg")
