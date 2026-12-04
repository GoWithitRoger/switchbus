#!/usr/bin/env python3
"""Generate how-the-scheduler-works.svg: heavy jobs as cards on a board. Standard library only.

Run: python3 assets/make_kanban.py
`python3 assets/make_kanban.py --frames OUTDIR` also writes still frames for checking.

Three jobs move across Waiting, Running, Done and Stopped in a 15-second loop:
one AI-model job at a time, a test run beside it, the next model job starting
when the first finishes, and a job stopped after it grows past its memory limit.
Same SMIL machinery as make_diagrams.py.
"""

import sys
from pathlib import Path

import make_diagrams as md
from make_diagrams import ACCENT, CORAL, DIM, LINE, PANEL, RED, SANS, TEAL, VIOLET, Scene, shown

md.W, md.H = 960, 520
TOTAL, END = 15.0, 14.3
GREEN = "#7BD88F"
COL_W, GAP, X0, TOP = 222, 14, 10, 56
COLS = ["Waiting", "Running", "Done", "Stopped"]
CARD_W, CARD_H = 200, 98
TRACK = 176          # memory bar track width; the limit tick sits at LIMIT_AT
LIMIT_AT = 126


def col_x(i):
    return X0 + i * (COL_W + GAP)


def slot(col, row):
    """Top-left corner of a card slot."""
    x = col_x(col) + (COL_W - CARD_W) / 2
    if col == 1:                                   # Running has two labelled lanes
        return x, (124, 284)[row]
    return x, 104 + row * 112


def fade_all():
    return [(0, 0.0), (0.3, 1.0), (END, 1.0), (END + 0.4, 0.0)]


def move(path):
    """path: [(t, (x, y)), ...] -> x and y keyframes, holding between moves."""
    xs = [(t, float(p[0])) for t, p in path]
    ys = [(t, float(p[1])) for t, p in path]
    return xs, ys


def card(s, path, title, who, colour, needs, bar=None, status=(), red_at=None):
    """bar: [(t, width)], drawn only while width > 0. status: [(on, off, words, colour)]."""
    xs, ys = move(path)
    off = lambda pts, d: [(t, v + d) for t, v in pts]          # noqa: E731
    stroke = [(0, colour)] if red_at is None else [(0, colour), (red_at - 0.05, colour), (red_at, RED)]
    border = {"stroke": stroke, "x": xs, "y": ys, "opacity": fade_all()}
    s.add("rect", dict(width=CARD_W, height=CARD_H, rx=10, fill=PANEL, stroke=colour, stroke_width=2.5), border)
    s.add("circle", dict(r=5, fill=colour), {"cx": off(xs, 18), "cy": off(ys, 24), "opacity": fade_all()})
    s.add("text", dict(font_family=SANS, font_size=15, font_weight="bold", fill=LINE),
          {"x": off(xs, 30), "y": off(ys, 29), "opacity": fade_all()}, title)
    s.add("text", dict(font_family=SANS, font_size=13, fill=DIM),
          {"x": off(xs, 12), "y": off(ys, 50), "opacity": fade_all()}, f"{who} · needs {needs}")
    for on, until, words, tint in status:
        s.add("text", dict(font_family=SANS, font_size=13, fill=tint),
              {"x": off(xs, 12), "y": off(ys, 72), "opacity": shown(on, until)}, words)
    if bar:
        shown_while = [(0, 0.0), (bar[0][0], 0.0), (bar[0][0] + 0.2, 1.0), (bar[-1][0], 1.0),
                       (bar[-1][0] + 0.2, 0.0)]
        s.add("rect", dict(height=8, rx=4, width=TRACK, fill="#2A3550"),
              {"x": off(xs, 12), "y": off(ys, 80), "opacity": shown_while})
        fill = [(0, colour)]
        over = [t for t, w in bar if w > LIMIT_AT]
        if over:
            fill = [(0, colour), (over[0] - 0.05, colour), (over[0], RED)]
        s.add("rect", dict(height=8, rx=4),
              {"x": off(xs, 12), "y": off(ys, 80), "width": [(t, float(w)) for t, w in bar],
               "fill": fill, "opacity": shown_while})
        s.add("rect", dict(width=2, height=16, fill=LINE),
              {"x": off(xs, 12 + LIMIT_AT), "y": off(ys, 76), "opacity": shown_while})


def scene():
    s = Scene(TOTAL, "Heavy jobs as cards on a board: one AI model job runs at a time, a test run goes beside it, "
                     "the next model job starts when the first finishes, and a job that grows past its memory "
                     "limit is stopped")
    for i, name in enumerate(COLS):
        x = col_x(i)
        s.add("rect", dict(x=x, y=TOP, width=COL_W, height=394, rx=12, fill="#141E30", stroke="#2A3550",
                           stroke_width=1.5))
        s.add("text", dict(x=x + 16, y=TOP + 30, font_family=SANS, font_size=17, font_weight="bold",
                           fill={"Done": GREEN, "Stopped": RED}.get(name, LINE)), text=name)
    rx = col_x(1) + 12
    s.add("text", dict(x=rx, y=116, font_family=SANS, font_size=12, fill=DIM), text="AI MODEL · ONE AT A TIME")
    s.add("text", dict(x=rx, y=276, font_family=SANS, font_size=12, fill=DIM), text="BUILD OR TEST · ALONGSIDE")
    s.add("text", dict(x=30, y=36, font_family=SANS, font_size=17, fill=DIM),
          text="compute: heavy jobs from all your assistants, on one board")

    # Claude Code tags photos: runs first, finishes at 7.0.
    card(s, [(0, slot(0, 0)), (1.0, slot(0, 0)), (1.6, slot(1, 0)), (7.0, slot(1, 0)), (7.6, slot(2, 1))],
         "Tag 3,000 photos", "Claude Code", TEAL, "6 GB",
         bar=[(1.6, 0), (3.0, 92), (7.0, 92)],
         status=[(7.7, END, "✓ finished", GREEN)])
    # Gemini runs the tests beside it, finishes first.
    card(s, [(0, slot(0, 2)), (1.4, slot(0, 2)), (2.0, slot(1, 1)), (5.0, slot(1, 1)), (5.6, slot(2, 0))],
         "Run the test suite", "Gemini", VIOLET, "2 GB",
         bar=[(2.0, 0), (3.0, 64), (5.0, 64)],
         status=[(5.7, END, "✓ finished", GREEN)])
    # Codex waits its turn, runs, grows past its limit and is stopped.
    card(s, [(0, slot(0, 1)), (1.0, slot(0, 1)), (1.6, slot(0, 0)), (7.6, slot(0, 0)), (8.2, slot(1, 0)), (11.2, slot(1, 0)), (11.8, slot(3, 0))],
         "Transcribe lectures", "Codex", CORAL, "4 GB",
         bar=[(8.2, 0), (9.0, 100), (10.0, 118), (10.6, 160), (11.2, 160)],
         status=[(1.7, 7.5, "waiting its turn", ACCENT), (10.6, 11.2, "over its limit", RED),
                 (11.9, END, "stopped: too much memory", RED)],
         red_at=10.6)

    captions = [(0.3, 7.4, "One AI-model job runs at a time. A test run can go beside it if memory allows."),
                (7.6, 10.4, "When the first model job finishes, the next one in line starts."),
                (10.6, END, "A job that grows past the memory it asked for is stopped before the Mac runs out.")]
    for on, until, words in captions:
        s.add("text", dict(x=480, y=490, text_anchor="middle", font_family=SANS, font_size=17, fill=LINE),
              {"opacity": shown(on, until)}, words)
    return s, (0.8, 3.5, 6.0, 8.8, 10.8, 13.0)


def main():
    s, moments = scene()
    if len(sys.argv) == 3 and sys.argv[1] == "--frames":
        out = Path(sys.argv[2])
        out.mkdir(parents=True, exist_ok=True)
        for t in moments:
            (out / f"scheduler-{t:04.1f}.svg").write_text(s.render(frame=t))
        return
    (md.HERE / "how-the-scheduler-works.svg").write_text(s.render())


if __name__ == "__main__":
    main()
