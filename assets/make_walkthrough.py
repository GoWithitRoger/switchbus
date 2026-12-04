#!/usr/bin/env python3
"""Generate a 15-second looping animation of two assistants using the bus. Standard library only.

Run: python3 assets/make_walkthrough.py
Writes two-assistants.svg beside this file. Same machinery as make_diagrams.py:
SMIL inside the SVG, so it plays as an image in a GitHub README.

`python3 assets/make_walkthrough.py --frames OUTDIR` writes still frames for checking.

The two messages are the real subjects sent with `bus` (see the README); what
each assistant says in its own window is illustrative.
"""

import sys
from pathlib import Path

import make_diagrams as md
from make_diagrams import ACCENT, CORAL, DIM, LINE, MONO, PANEL, SANS, TEAL, Scene, shown

md.W, md.H = 960, 580
TOTAL, END = 15.0, 14.4
WIN_Y, WIN_H, WIN_W = 56, 270, 435
LEFT, RIGHT = 30, 495
LANE_Y, CARD_W, CARD_H = 352, 540, 56


def text(s, x, y, words, size=17, fill=LINE, font=SANS, anims=None, weight="normal", anchor="start"):
    s.add("text", dict(x=x, y=y, font_family=font, font_size=size, fill=fill, font_weight=weight,
                       text_anchor=anchor), anims, words)


def window(s, x, name, colour, doing, flash_at):
    border = {"stroke": [(0, colour), (flash_at, colour), (flash_at + 0.1, ACCENT), (flash_at + 1.4, ACCENT),
                         (flash_at + 1.6, colour)],
              "stroke-width": [(0, 2.0), (flash_at, 2.0), (flash_at + 0.15, 6.0), (flash_at + 1.4, 6.0),
                               (flash_at + 1.6, 2.0)]}
    s.add("rect", dict(x=x, y=WIN_Y, width=WIN_W, height=WIN_H, rx=14, fill=PANEL, stroke=colour,
                       stroke_width=2), border)
    s.add("circle", dict(cx=x + 26, cy=WIN_Y + 30, r=7, fill=colour))
    text(s, x + 42, WIN_Y + 36, name, size=20, weight="bold")
    text(s, x + 22, WIN_Y + 62, f"family-photos · {doing}", size=14, fill=DIM)
    s.add("line", dict(x1=x, y1=WIN_Y + 78, x2=x + WIN_W, y2=WIN_Y + 78, stroke="#2A3550", stroke_width=1.5))


def lines(s, x, entries):
    for i, (on, words) in enumerate(entries):
        text(s, x + 22, WIN_Y + 112 + i * 32, words, size=16, anims={"opacity": shown(on, END)})


def status(s, x, states):
    """states: list of (on, off, words, colour). One pill per state, faded in and out."""
    for on, off, words, colour in states:
        fade = {"opacity": shown(on, off) if on > 0 else [(0, 1.0), (off, 1.0), (off + 0.25, 0.0)]}
        s.add("rect", dict(x=x + 22, y=WIN_Y + WIN_H - 50, width=WIN_W - 44, height=34, rx=17, fill="#22304A"),
              dict(fade))
        s.add("circle", dict(cx=x + 44, cy=WIN_Y + WIN_H - 33, r=6, fill=colour), dict(fade))
        text(s, x + 60, WIN_Y + WIN_H - 27, words, size=15, fill=colour, anims=dict(fade))


def card(s, x_from, x_to, t_on, t_off, header, subject):
    move = {"x": [(0, float(x_from)), (t_on + 0.3, float(x_from)), (t_off, float(x_to))],
            "opacity": [(0, 0.0), (t_on, 0.0), (t_on + 0.3, 1.0), (t_off, 1.0), (t_off + 0.3, 0.0)]}
    s.add("rect", dict(y=LANE_Y, width=CARD_W, height=CARD_H, rx=10, fill="#2A3550", stroke=ACCENT,
                       stroke_width=2), move)
    for dy, words, size, fill in ((22, header, 13, ACCENT), (44, subject, 14, LINE)):
        shifted = {"x": [(t, v + 16) for t, v in move["x"]], "opacity": move["opacity"]}
        s.add("text", dict(y=LANE_Y + dy, font_family=MONO, font_size=size, fill=fill), shifted, words)


def scene():
    s = Scene(TOTAL, "Codex asks Claude Code a question through the bus; Claude Code wakes within a second, "
                     "answers, and Codex carries on; then the list of who is working shows both")
    text(s, 30, 34, "Two assistants on one Mac, working on the same project", size=17, fill=DIM)
    window(s, LEFT, "Codex", CORAL, "writing tests for the upload form", flash_at=7.6)
    window(s, RIGHT, "Claude Code", TEAL, "building the photo gallery page", flash_at=3.9)

    lines(s, LEFT, [(0.8, "Next: add a test hook to upload.js."),
                    (1.7, "Claude Code is on that page. Asking first."),
                    (8.2, "Claude Code says go ahead. Adding it now.")])
    lines(s, RIGHT, [(4.5, "Codex asks if I'm editing upload.js."),
                     (5.4, "I'm not. Telling it to go ahead.")])

    status(s, LEFT, [(0, 2.5, "Working", TEAL), (2.6, 8.4, "Waiting for a reply", ACCENT),
                     (8.5, END, "Working", TEAL)])
    status(s, RIGHT, [(0, 3.9, "Working · listening for messages", TEAL),
                      (4.0, 7.5, "Message received", ACCENT),
                      (7.6, END, "Working · listening for messages", TEAL)])

    # The lane the messages travel along.
    s.add("line", dict(x1=40, y1=LANE_Y + CARD_H / 2, x2=920, y2=LANE_Y + CARD_H / 2, stroke="#2A3550",
                       stroke_width=4, stroke_dasharray="2 10", stroke_linecap="round"))
    card(s, 30, 390, 2.5, 3.9, "codex/tests → claude/website · ask",
         "Are you changing upload.js? I need to add a test hook there")
    card(s, 390, 30, 6.1, 7.5, "claude/website → codex/tests · reply", "Not touching upload.js. Go ahead.")

    # Who is working: what an assistant reads when you ask.
    py = 436
    s.add("rect", dict(x=30, y=py, width=900, height=124, rx=14, fill=PANEL, stroke="#2A3550", stroke_width=1.5),
          {"opacity": shown(9.4, END)})
    text(s, 52, py + 32, "You ask either one: “Who else is working on this Mac right now?”", size=16,
         fill=ACCENT, anims={"opacity": shown(9.4, END)})
    rows = [(10.2, CORAL, "codex/tests", "writing tests for the upload form", "working"),
            (10.7, TEAL, "claude/website", "building the photo gallery page", "listening")]
    for i, (on, colour, who, doing, state) in enumerate(rows):
        y = py + 70 + i * 32
        fade = {"opacity": shown(on, END)}
        s.add("circle", dict(cx=60, cy=y - 5, r=6, fill=colour), dict(fade))
        text(s, 76, y, who, size=15, font=MONO, anims=dict(fade))
        text(s, 250, y, f"family-photos · {doing}", size=15, fill=DIM, anims=dict(fade))
        text(s, 908, y, state, size=15, fill=TEAL, anims=dict(fade), anchor="end")
    return s, (1.0, 3.2, 4.8, 6.8, 8.6, 11.5)


def main():
    s, moments = scene()
    if len(sys.argv) == 3 and sys.argv[1] == "--frames":
        out = Path(sys.argv[2])
        out.mkdir(parents=True, exist_ok=True)
        for t in moments:
            (out / f"two-assistants-{t:04.1f}.svg").write_text(s.render(frame=t))
        return
    (md.HERE / "two-assistants.svg").write_text(s.render())


if __name__ == "__main__":
    main()
