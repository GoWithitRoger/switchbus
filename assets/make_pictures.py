#!/usr/bin/env python3
"""Draw the README and docs pictures as SVG files. Standard library only.

Run: python3 assets/make_pictures.py
Writes, beside this file:
  two-assistants.svg            two assistants exchange a question and an answer through `bus`
  two-assistants-light.svg      same, locked to light colors for GitHub's <picture> theme toggle
  two-assistants-dark.svg       same, locked to dark colors for GitHub's <picture> theme toggle
  who-is-working.svg            what an assistant tells you when you ask who is working
  who-is-working-light.svg      same, locked to light colors
  who-is-working-dark.svg       same, locked to dark colors
  how-the-scheduler-works.svg   heavy jobs moving across a board: waiting, running, finished or stopped
  how-the-scheduler-works-light.svg
  how-the-scheduler-works-dark.svg

The message text, agent names, projects and states are read from examples.json,
which capture_examples.py records by running the real `bus` and `compute`. What an
assistant says in its own window, and the board of jobs, are illustrations.

Each file is a plain image: no script, no fonts or links to fetch. Base SVGs follow
the reader's light or dark setting (`prefers-color-scheme`), while the `-light` and
`-dark` variants lock one palette so GitHub's manual theme toggle renders the matching
theme via `<picture>`. Every picture has its own background, so it reads on either
GitHub theme. Motion is SMIL. Nothing is ever hidden to make the motion work, so a
picture caught at any moment, or shown where animation does not play, is still complete.

One unit in a picture is one pixel at the README's full width (830 px). Keep text
at 12 units or more.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIDTH = 830
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"

# name: (light, dark). Used as class="f-name" (fill) and class="s-name" (stroke).
COLORS = {
    "bg": ("#ffffff", "#0d1117"), "frame": ("#d1d9e0", "#3d444d"),
    "panel": ("#f6f8fa", "#151b23"), "card": ("#ffffff", "#212830"), "line": ("#d1d9e0", "#3d444d"),
    "ink": ("#1f2328", "#f0f6fc"), "dim": ("#59636e", "#9198a1"), "slot": ("#b7c0c9", "#4a525c"),
    "glow": ("#e7ecf0", "#2a313c"),
    "msg": ("#fff8c5", "#3a2d0a"), "msgline": ("#d4a72c", "#9e6a03"), "msgink": ("#7d4e00", "#e3b341"),
    "ok": ("#1a7f37", "#3fb950"), "warn": ("#9a6700", "#d29922"), "stop": ("#cf222e", "#f85149"),
    "stopbg": ("#ffebe9", "#3d1a1c"), "bar": ("#6e7781", "#8b949e"),
    "claude": ("#d1570a", "#f0883e"), "codex": ("#0e8a7d", "#2dd4bf"),
    "gemini": ("#2f6feb", "#6ea8fe"), "antigravity": ("#8250df", "#b392f0"),
}
ASSISTANTS = {"claude": "Claude Code", "codex": "Codex", "gemini": "Gemini", "antigravity": "Antigravity"}
EASE = "0.4 0 0.2 1"

Keys = list[tuple[float, object]]  # (seconds, value) pairs; a value is a number or an "x y" string


def style(theme: str = "auto") -> str:
    def rules(index: int) -> str:
        return "".join(f".f-{n}{{fill:{c[index]}}}.s-{n}{{stroke:{c[index]}}}" for n, c in COLORS.items())

    base = f"<style>text{{font-family:{SANS}}}.mono{{font-family:{MONO}}}.b{{font-weight:600}}.i{{font-style:italic}}"
    if theme == "light":
        return f"{base}{rules(0)}</style>"
    if theme == "dark":
        return f"{base}{rules(1)}</style>"
    return f"{base}{rules(0)}@media (prefers-color-scheme:dark){{{rules(1)}}}</style>"


def esc(words: str) -> str:
    return html.escape(words, quote=True)


def text(x: float, y: float, words: str, size: float = 14, fill: str = "ink", cls: str = "", anchor: str = "start",
         extra: str = "", inner: str = "") -> str:
    assert size >= 12, f"text under 12 units is too small at README width: {words!r}"
    classes = f"f-{fill} {cls}".strip()
    anchored = "" if anchor == "start" else f' text-anchor="{anchor}"'
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" class="{classes}"{anchored}{extra}>'
            f"{esc(words)}{inner}</text>")


def rect(x: float, y: float, w: float, h: float, fill: str = "panel", stroke: str | None = None, rx: float = 0,
         extra: str = "", inner: str = "") -> str:
    line = f' class="f-{fill} s-{stroke}" stroke-width="1"' if stroke else f' class="f-{fill}"'
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}"{line}{extra}>{inner}</rect>'


class Loop:
    """Builds SMIL animations that all share one repeating duration."""

    def __init__(self, seconds: float):
        self.seconds = seconds

    def _keys(self, keys: Keys) -> Keys:
        keys = sorted(keys, key=lambda k: k[0])
        if keys[0][0] > 0:
            keys.insert(0, (0, keys[0][1]))
        if keys[-1][0] < self.seconds:
            keys.append((self.seconds, keys[-1][1]))
        return keys

    def _timing(self, keys: Keys, smooth: bool) -> str:
        values = ";".join(f"{v:g}" if isinstance(v, (int, float)) else str(v) for _, v in keys)
        times = ";".join(f"{t / self.seconds:.4f}".rstrip("0").rstrip(".") for t, _ in keys)
        spline = f' calcMode="spline" keySplines="{";".join([EASE] * (len(keys) - 1))}"' if smooth else ""
        return f'values="{values}" keyTimes="{times}"{spline} dur="{self.seconds:g}s" repeatCount="indefinite"'

    def animate(self, attribute: str, keys: Keys, smooth: bool = False) -> str:
        return f'<animate attributeName="{attribute}" {self._timing(self._keys(keys), smooth)}/>'

    def move(self, keys: Keys) -> str:
        """Slide a group between "x y" positions, easing in and out of each move."""
        return (f'<animateTransform attributeName="transform" type="translate" '
                f'{self._timing(self._keys(keys), True)}/>')

    def pulse(self, on: float, off: float, fade: float = 0.3) -> str:
        """Opacity 0, up to 1 between `on` and `off`, back to 0."""
        return self.animate("opacity", [(0, 0), (on, 0), (on + fade, 1), (off, 1), (off + fade, 0)])


def picture(name: str, height: int, label: str, parts: list[str]) -> None:
    """Write an adaptive SVG plus dedicated -light and -dark variants for GitHub's <picture> theme toggle."""
    body = "\n".join(parts)
    stem = Path(name).stem
    variants = [(name, "auto"), (f"{stem}-light.svg", "light"), (f"{stem}-dark.svg", "dark")]
    for filename, theme in variants:
        (HERE / filename).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
            f'role="img" aria-label="{esc(label)}">\n<title>{esc(label)}</title>\n{style(theme)}\n'
            f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="12" class="f-bg s-frame"/>\n'
            f"{body}\n</svg>\n")
        print(f"wrote {filename}")


def who(agent: str) -> tuple[str, str]:
    """'codex/tests' -> ('codex', 'Codex'): the color key and the display name of its harness."""
    key = agent.split("/")[0]
    return key, ASSISTANTS[key]


# ---------------------------------------------------------------- two-assistants.svg

def window(x: float, y: float, w: float, h: float, agent: dict, loop: Loop | None = None, ping_at: float = 0) -> str:
    """An assistant's window: its name, bus name, project and what it said it is doing (from its `hello`)."""
    key, name = who(agent["agent"])
    ping = ""
    if loop:  # a ring spreads from the dot when a message arrives
        ping = (f'<circle cx="{x + 22}" cy="{y + 22}" r="6" fill="none" class="s-{key}" stroke-width="2" opacity="0">'
                + loop.animate("r", [(ping_at, 6), (ping_at + 1.1, 13)])
                + loop.animate("opacity", [(0, 0), (ping_at, 0), (ping_at + 0.05, 0.9), (ping_at + 1.1, 0)])
                + "</circle>")
    return "".join([
        rect(x, y, w, h, "panel", "line", 10),
        f'<circle cx="{x + 22}" cy="{y + 22}" r="6" class="f-{key}"/>', ping,
        text(x + 36, y + 27, name, 15.5, cls="b"),
        text(x + w - 18, y + 27, agent["agent"], 12.5, "dim", "mono", "end"),
        text(x + 20, y + 47, f'{agent["project"]} · {agent["doing"]}', 13, "dim"),
        f'<line x1="{x + 1}" y1="{y + 60}" x2="{x + w - 1}" y2="{y + 60}" class="s-line" stroke-width="1"/>',
    ])


def said(x: float, y: float, w: float, lines: list[str], loop: Loop, on: float, off: float) -> str:
    """Lines an assistant says, with a soft highlight while it is that assistant's turn."""
    glow = rect(x + 10, y - 19, w - 20, len(lines) * 20 + 12, "glow", rx=8, extra=' opacity="0"',
                inner=loop.pulse(on, off, 0.4))
    return glow + "".join(text(x + 20, y + i * 20, line, 14.5) for i, line in enumerate(lines))


def meanwhile(x: float, y: float, lines: list[str]) -> str:
    """What the other assistant is doing at the same time, in a quieter voice."""
    return "".join(text(x + 20, y + i * 20, line, 13.5, "dim", "i") for i, line in enumerate(lines))


def message(y: float, label: str, subject: str, to_right: bool, loop: Loop, at: float, note: str = "") -> str:
    """A message crossing from one window to the other, drawn as a tag that points at its recipient."""
    x1, x2, h, tip, r = 118, 712, 54, 22, 8
    if to_right:
        shape = (f"M{x1 + r},{y} H{x2} L{x2 + tip},{y + h / 2} L{x2},{y + h} H{x1 + r} "
                 f"a{r},{r} 0 0 1 -{r},-{r} V{y + r} a{r},{r} 0 0 1 {r},-{r} Z")
        start = "-44 0"
    else:
        shape = (f"M{x2 - r},{y} H{x1} L{x1 - tip},{y + h / 2} L{x1},{y + h} H{x2 - r} "
                 f"a{r},{r} 0 0 0 {r},-{r} V{y + r} a{r},{r} 0 0 0 -{r},-{r} Z")
        start = "44 0"
    # The tag rests in place for the whole loop; on its turn it slides in again from the sender's side.
    slide = loop.move([(0, "0 0"), (at, "0 0"), (at + 0.02, start), (at + 1.0, "0 0")])
    fade = loop.animate("opacity", [(0, 1), (at, 1), (at + 0.02, 0.35), (at + 0.7, 1)])
    return (f"<g>{slide}{fade}"
            f'<path d="{shape}" class="f-msg s-msgline" stroke-width="1.5" stroke-linejoin="round"/>'
            + text(x1 + 18, y + 22, label, 12.5, "msgink", "mono b")
            + (text(x2 - 14, y + 22, note, 12.5, "msgink", anchor="end") if note else "")
            + text(x1 + 18, y + 42, subject, 13.5, "ink", "mono") + "</g>")


def two_assistants(examples: dict) -> None:
    bus = examples["bus"]
    ask, reply = bus["ask"], bus["reply"]
    agents = {row["agent"]: row for row in bus["agents"]}
    asker, answerer = agents[ask["from"]], agents[reply["from"]]
    asker_name, answerer_name = who(ask["from"])[1], who(reply["from"])[1]
    loop = Loop(16)
    left, right, top, w, h = 16, 425, 46, 389, 388
    parts = [
        text(20, 30, "Two assistants on one Mac, working in the same project", 14, "dim"),
        text(WIDTH - 50, 30, "a message sent through bus", 13, "dim", anchor="end"),
        f'<rect x="{WIDTH - 42}" y="19" width="22" height="14" rx="3" class="f-msg s-msgline" stroke-width="1.5"/>',
        window(left, top, w, h, asker, loop, ping_at=9.0),
        window(right, top, w, h, answerer, loop, ping_at=4.2),
        said(left, top + 86, w, ["I need to add a test hook to upload.js.",
                                 f"{answerer_name} is in this project too, so I'll",
                                 "ask before I change that file."], loop, 0.4, 3.0),
        meanwhile(right, top + 86, ["Building the search page.", "Listening for messages."]),
        message(top + 150, f'ask · {ask["from"]} → {ask["to"][0]}', ask["subject"], True, loop, 3.2,
                f'delivered in {bus["ask_delivered_after_s"]:.1f} s'),
        meanwhile(left, top + 232, ["Waiting for the answer."]),
        said(right, top + 232, w, [f"{asker_name} asks whether I'm changing upload.js.",
                                   "I'm not. I'll tell it to go ahead."], loop, 4.6, 7.8),
        message(top + 268, f'reply · {reply["from"]} → {reply["to"][0]}', reply["subject"], False, loop, 8.0),
        said(left, top + 350, w, [f"{answerer_name} says go ahead.", "Adding the test hook now."], loop, 9.4, 12.6),
        meanwhile(right, top + 350, ["Back to the search page."]),
    ]
    ask_subject = ask["subject"].rstrip(".")
    picture("two-assistants.svg", top + h + 16, (
        f"Two assistant windows side by side. {asker_name} is about to change a file, sees that {answerer_name} is "
        f"working in the same project, and sends it a question through bus: {ask_subject}. {answerer_name} "
        f"receives it within about a second and replies: {reply['subject']} {asker_name} carries on."), parts)


# ---------------------------------------------------------------- who-is-working.svg

def state_words(row: dict) -> tuple[str, str]:
    """An agent's `bus agents` row -> (words, color)."""
    if row["state"] == "needs-user":
        return "needs you", "warn"
    words = row["state"] or "no state given"
    return (f"{words}, listening" if row["waiting"] else words), "ok" if row["state"] == "working" else "dim"


def who_is_working(examples: dict) -> None:
    rows = examples["bus"]["agents"]
    asked = next(row for row in rows if row["waiting"])   # the session you are typing in
    key, name = who(asked["agent"])
    needing = [who(row["agent"])[1] for row in rows if row["state"] == "needs-user"]
    count = {1: "One assistant", 2: "Two assistants", 3: "Three assistants", 4: "Four assistants"}[len(rows)]
    projects = {1: "one project", 2: "two projects", 3: "three projects"}[len({row["project"] for row in rows})]
    answer = f"{count}, in {projects}." + (f" {' and '.join(needing)} is waiting for you." if needing else "")
    top, x, w = 46, 16, WIDTH - 32
    rows = sorted(rows, key=lambda r: (r["state"] == "needs-user", r["agent"] != asked["agent"]))
    heights = [52 if row["state"] == "needs-user" and row["stateNote"] else 34 for row in rows]
    height = 142 + sum(heights) + 6 * len(rows) + 8
    parts = [
        text(20, 30, "Ask any assistant who is working", 14, "dim"),
        rect(x, top, w, height, "panel", "line", 10),
        f'<circle cx="{x + 22}" cy="{top + 22}" r="6" class="f-{key}"/>',
        text(x + 36, top + 27, name, 15.5, cls="b"),
        text(x + w - 18, top + 27, asked["agent"], 12.5, "dim", "mono", "end"),
        f'<line x1="{x + 1}" y1="{top + 42}" x2="{x + w - 1}" y2="{top + 42}" class="s-line" stroke-width="1"/>',
        # Your question, on the right like a sent message.
        text(x + w - 20, top + 66, "You", 12.5, "dim", anchor="end"),
        rect(x + w - 336, top + 74, 316, 36, "card", "line", 18),
        text(x + w - 178, top + 97, "Who is working on this Mac right now?", 14.5, anchor="middle"),
        text(x + 20, top + 130, answer, 14.5),
    ]
    y = top + 142
    for row, row_height in zip(rows, heights):
        row_key, row_name = who(row["agent"])
        words, color = state_words(row)
        parts += [
            rect(x + 14, y, w - 28, row_height, "card", "line", 8),
            f'<circle cx="{x + 32}" cy="{y + 17}" r="5" class="f-{row_key}"/>',
            text(x + 44, y + 22, row_name, 13.5, cls="b"),
            text(x + 160, y + 22, row["project"], 13, "dim", "mono"),
            text(x + 310, y + 22, row["doing"], 13.5),
            text(x + w - 30, y + 22, words, 13.5, color, "b", "end"),
        ]
        if row_height > 34:
            parts.append(text(x + 310, y + 41, f"It asks: “{row['stateNote']}”", 13.5, "warn"))
        y += row_height + 6
    label = "; ".join(f'{who(r["agent"])[1]} on {r["project"]}, {r["doing"]}, {state_words(r)[0]}'
                      + (f' ({r["stateNote"]})' if r["state"] == "needs-user" else "") for r in rows)
    picture("who-is-working.svg", top + height + 16,
            f"In a {name} window you ask: who is working on this Mac right now? It answers: {answer} "
            f"Then it lists each one: {label}.", parts)


# ---------------------------------------------------------------- how-the-scheduler-works.svg

CARD_W, CARD_H = 234, 96
STOPPED_H = 116                 # a stopped job's card is taller, to hold the reason in large type
BAR_X, BAR_W = 74, 144
MARGIN_GB = 1   # kill_margin_gb in compute/rules.example.toml: a job is stopped past its cap plus this
Spans = list[tuple[float, float]]  # (from, to) seconds within the loop


def bar_at(gb: float, asked: float) -> float:
    """Where `gb` falls on a memory bar whose full width is what the job asked for plus the margin."""
    return round(BAR_W * gb / (asked + MARGIN_GB), 1)


def during(spans: Spans, total: float, fade: float = 0.3) -> Keys:
    """Opacity keys: 1 inside each span, 0 outside. A span that touches the loop's start or end does not fade there."""
    keys: Keys = []
    for on, off in sorted(spans):
        keys += [(on, 0), (on + fade, 1)] if on > 0 else [(0, 1)]
        keys += [(off, 1), (off + fade, 0)] if off < total else [(total, 1)]
    return keys if keys[0][0] == 0 else [(0, 0), *keys]


def job_card(loop: Loop, key: str, title: str, kind: str, asked: float, path: Keys, visible: Keys, *,
             waiting: Spans = (), running: Spans = (), memory: Keys = (), finished: Spans = (),
             stopped: Spans = ()) -> str:
    """One job. `path` moves it between places on the board. `waiting`, `running`, `finished` and `stopped` say
    when each of those states shows on the card. `memory` is its use in GB over time, drawn as a bar against a
    mark at the amount it asked for; use past the mark is drawn in red."""
    def state(inner: str, spans: Spans) -> str:
        keys = during(spans, loop.seconds)
        return f'<g opacity="{keys[0][1]:g}">{loop.animate("opacity", keys)}{inner}</g>'

    heights: Keys = [(0, CARD_H)]
    if stopped:
        heights = [(t, STOPPED_H if on else CARD_H) for t, on in during(stopped, loop.seconds, fade=0.4)]
    parts = [
        rect(0, 0, CARD_W, heights[0][1], "card", "line", 8,
             inner=loop.animate("height", heights, smooth=True) if stopped else ""),
        f'<circle cx="18" cy="20" r="5" class="f-{key}"/>',
        text(30, 25, title, 14, cls="b"),
        text(16, 45, f"{ASSISTANTS[key]} · {kind}", 12.5, "dim"),
    ]
    if waiting:
        parts.append(state(text(16, 70, "Waiting its turn", 13, "warn", "b"), waiting))
    if running:
        mark = bar_at(asked, asked)
        within = [(t, min(bar_at(gb, asked), mark)) for t, gb in memory]
        over = [(t, max(bar_at(gb, asked) - mark, 0)) for t, gb in memory]
        parts.append(state(
            text(16, 66, "memory", 12, "dim")
            + rect(BAR_X, 57, BAR_W, 8, "glow", rx=4)
            + rect(BAR_X, 57, within[0][1], 8, "bar", rx=4, inner=loop.animate("width", within))
            + rect(BAR_X + mark, 57, over[0][1], 8, "stop", inner=loop.animate("width", over))
            + rect(BAR_X + mark - 1, 52, 2, 23, "ink")                     # the mark, labeled just below
            + text(BAR_X + mark - 5, 86, f"asked for {asked:g} GB", 12, "ink", anchor="end"), running))
    if finished:
        tick = ('<path d="M17 66 l4 4 l7 -9" fill="none" class="s-ok" stroke-width="2.2" stroke-linecap="round" '
                'stroke-linejoin="round"/>')
        parts.append(state(tick + text(34, 70, "Finished", 13, "ok", "b"), finished))
    if stopped:
        parts.append(state(
            rect(10, 56, CARD_W - 20, 50, "stopbg", rx=6) + rect(20, 65, 11, 11, "stop", rx=2)
            + text(38, 76, "Stopped", 16, "stop", "b")
            + text(20, 96, f"Asked for {asked:g} GB. Used over {asked + MARGIN_GB:g}.", 13, cls="b"), stopped))
    return (f'<g transform="translate({path[0][1]})" opacity="{visible[0][1]:g}">{loop.move(path)}'
            f'{loop.animate("opacity", visible)}{"".join(parts)}</g>')


def scheduler() -> None:
    """The loop opens on its last scene, a stopped job, and holds it: that is the frame shown before any motion.
    Then the moving cards fade, go back unseen, and the story runs from the start to that scene again."""
    total, back = 22.0, 3.45                     # `back`: when the faded cards return to their first places
    loop = Loop(total)
    top, col_w, col_h = 46, 258, 304
    cols = [16, 286, 556]
    pad = (col_w - CARD_W) / 2

    def place(col: int, y: float) -> str:
        return f"{cols[col] + pad:g} {y:g}"

    first, second = place(0, top + 40), place(0, top + 144)        # the line of waiting jobs
    model, beside = place(1, top + 62), place(1, top + 192)        # the two kinds of running job
    ended = [place(2, top + 40), place(2, top + 144)]

    def route(*stops: tuple[float, str]) -> Keys:
        """A card's path through the story, from its last place (held as the loop opens) back to its first."""
        return [(0, stops[-1][1]), (back - 0.05, stops[-1][1]), (back - 0.03, stops[0][1]), *stops]

    seen: Keys = [(0, 1), (3.0, 1), (3.3, 0), (back + 0.3, 0), (back + 0.65, 1)]
    parts = [text(20, 30, "compute: heavy jobs from all your assistants take turns", 14, "dim")]
    for x, name in zip(cols, ("Waiting", "Running", "Finished or stopped")):
        parts += [rect(x, top, col_w, col_h, "panel", "line", 10), text(x + 16, top + 27, name, 15, cls="b")]
    # Empty places show as dashed outlines whenever no card sits on them.
    for spot in (first, model, beside):
        px, py = (float(v) for v in spot.split())
        parts.append(f'<rect x="{px + 3:g}" y="{py + 3:g}" width="{CARD_W - 6}" height="{CARD_H - 6}" rx="6" '
                     f'fill="none" class="s-slot" stroke-width="1.5" stroke-dasharray="5 5"/>')
    px, py = (float(v) for v in first.split())
    nobody = during([(0, 2.7), (17.0, total)], total)
    parts.append(text(px + CARD_W / 2, py + 53, "nobody waiting", 13, "dim", anchor="middle",
                      extra=f' opacity="{nobody[0][1]:g}"', inner=loop.animate("opacity", nobody)))
    ex, ey = (float(v) for v in ended[0].split())
    nothing = during([(back + 0.3, 8.6)], total)
    parts.append(text(ex + CARD_W / 2, ey + 53, "nothing yet", 13, "dim", anchor="middle",
                      extra=f' opacity="{nothing[0][1]:g}"', inner=loop.animate("opacity", nothing)))
    parts += [text(cols[1] + pad, top + 54, "AI model: one at a time", 12.5, "dim"),
              text(cols[1] + pad, top + 184, "Build or test: alongside if it fits", 12.5, "dim")]

    parts += [
        # Gemini's test run goes beside the model jobs throughout. It never moves.
        job_card(loop, "gemini", "Run the test suite", "build or test", 2, [(0, beside)], [(0, 1)],
                 running=[(0, total)], memory=[(0, 1.3), (11, 1.5), (total, 1.3)]),
        # Claude Code's model job is running. It finishes.
        job_card(loop, "claude", "Tag 3,000 photos", "AI model", 6,
                 route((back, model), (8.5, model), (9.3, ended[0])), seen,
                 running=[(back, 8.8)], memory=[(0, 3.4), (4.0, 3.4), (8.5, 4.6)],
                 finished=[(0, back), (9.0, total)]),
        # Codex's model job is next in line. It runs, grows past what it asked for plus the margin, and is stopped.
        job_card(loop, "codex", "Transcribe episodes", "AI model", 4,
                 route((back, first), (9.5, first), (10.3, model), (14.6, model), (15.4, ended[1])), seen,
                 waiting=[(back, 9.8)], running=[(10.1, 14.8)],
                 memory=[(0, 0), (10.4, 0), (12.0, 3.5), (12.8, 4.0), (14.4, 5.0)],
                 stopped=[(0, back), (15.0, total)]),
        # Antigravity's model job is second in line. It moves up, then starts once Codex's job is stopped.
        job_card(loop, "antigravity", "Caption the photos", "AI model", 8,
                 route((back, second), (9.7, second), (10.5, first), (15.8, first), (16.6, model)), seen,
                 waiting=[(back, 16.1)], running=[(0, back), (16.4, total)],
                 memory=[(0, 2.6), (back - 0.05, 2.6), (back, 0), (16.6, 0), (21, 2.6)]),
    ]
    captions = [
        ([(back + 0.2, 8.5)], "One AI-model job runs at a time. A build or test run can go alongside if memory allows."),
        ([(8.8, 12.5)], "When a job ends, the next one in line starts."),
        ([(0, 3.0), (12.8, total)],
         f"A job that grows past the memory it asked for, plus a {MARGIN_GB} GB margin, is stopped."),
    ]
    for spans, words in captions:
        keys = during(spans, total)
        parts.append(text(WIDTH / 2, top + col_h + 30, words, 15, anchor="middle",
                          extra=f' opacity="{keys[0][1]:g}"', inner=loop.animate("opacity", keys)))
    picture("how-the-scheduler-works.svg", top + col_h + 48, (
        "A board with three columns: Waiting, Running, and Finished or stopped. One AI-model job runs at a time "
        "while a test run goes beside it. The next AI-model job waits its turn and starts when the first finishes. "
        f"It grows past the 4 GB it asked for plus a {MARGIN_GB} GB margin and is stopped; its card reads: Stopped. "
        f"Asked for 4 GB. Used over {4 + MARGIN_GB}. Then the job after it starts."), parts)


def main() -> None:
    examples = json.loads((HERE / "examples.json").read_text())
    two_assistants(examples)
    who_is_working(examples)
    scheduler()


if __name__ == "__main__":
    main()
