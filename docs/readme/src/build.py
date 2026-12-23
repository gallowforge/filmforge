#!/usr/bin/env python3
"""build.py: make every README image of filmforge, from what the tools print today.

  python3 docs/readme/src/build.py        (or: make shots)

It writes, into docs/readme/:
  session.txt                   the hero session as text: the commands and exactly what they printed
  hero-dark.webp, -light.webp   that session as a flat terminal window, straight on, at twice the size it is shown
  pipeline-dark.svg, -light.svg the nine stages, the gate after each, and where credits are spent
  social.png                    the 1280 x 640 card for the repository's social preview

Nothing here is drawn by hand or decorated: the terminal is the real output in a monospace face on a flat ground,
with a one-pixel border in GitHub's border colour and 10 px corners, transparent outside. Needs Pillow and a
monospace font (JetBrains Mono, DejaVu Sans Mono, Liberation Mono or Menlo; FORGE_FONT_MONO names another).
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SRC = Path(__file__).resolve().parent
OUT = SRC.parent
ROOT = SRC.parents[2]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "tools"))
import forgekit as fk  # noqa: E402
import session  # noqa: E402

# GitHub's own colours, so the images sit on its page in either theme
THEMES = {
    "dark": dict(ground="#0d1117", border="#30363d", text="#e6edf3", muted="#8b949e", ok="#3fb950", bad="#f85149"),
    "light": dict(ground="#ffffff", border="#d0d7de", text="#1f2328", muted="#656d76", ok="#1a7f37", bad="#cf222e"),
}
# colour carries meaning only: green passes, red stops, the prompt and the continuation lines step back
MEANING = [(re.compile(r"^(ok:|FITS:)"), "ok"), (re.compile(r"^(ERROR|REFUSED:)"), "bad"),
           (re.compile(r"(COMPLETE)$"), "ok")]

WIDTH, SCALE = 840, 2                # shown at 840 CSS px, drawn at twice that
FONT_PX, LINE_PX, PAD_X, PAD_Y, RADIUS = 15, 23, 24, 20, 10


def mono(px):
    """The monospace face at this size, laid out character by character: no ligatures, so `--` and `->` are drawn
    as the two characters the tools printed."""
    f = fk.font(px, "mono")
    path = getattr(f, "path", None)
    return ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.BASIC) if path else f


def spans(line, command):
    """Split one line of the session into (text, colour name) runs."""
    if command == "first":
        return [("$ ", "muted"), (line[2:], "text")]
    if command == "more":
        return [(line, "text")]
    for rx, colour in MEANING:
        m = rx.search(line)
        if m:
            return [(line[:m.start()], "text"), (m.group(0), colour), (line[m.end():], "text")]
    return [(line, "text")]


def session_lines(text):
    """Every line of a transcript with its kind: the first line of a command, a continuation, or output."""
    out, inside = [], False
    for line in text.rstrip("\n").split("\n"):
        if line.startswith("$ "):
            kind = "first"
        elif inside:
            kind = "more"
        else:
            kind = "output"
        inside = kind != "output" and line.endswith("\\")
        out.append((line, kind))
    return out


def window(size, theme, scale):
    """A flat rounded rectangle with a hairline border, transparent outside. Drawn large and reduced, so the
    corners are smooth."""
    w, h = size
    k = 4
    big = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=RADIUS * scale * k, fill=theme["border"])
    edge = scale * k                                      # one CSS pixel
    d.rounded_rectangle((edge, edge, w * k - 1 - edge, h * k - 1 - edge), radius=(RADIUS - 1) * scale * k,
                        fill=theme["ground"])
    return big.resize((w, h), Image.LANCZOS)


def draw_lines(img, lines, theme, x, y, font, line_h):
    d = ImageDraw.Draw(img)
    advance = d.textlength("M", font=font)
    for row, (line, kind) in enumerate(lines):
        col = 0
        for text, colour in spans(line, kind):
            d.text((x + col * advance, y + row * line_h), text, font=font, fill=theme[colour])
            col += len(text)


def terminal(lines, theme, width=WIDTH, scale=SCALE, font_px=FONT_PX, line_px=LINE_PX, pad_x=PAD_X, pad_y=PAD_Y):
    font = mono(font_px * scale)
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    widest = max(len(line) for line, _ in lines) * probe.textlength("M", font=font)
    if widest > (width - 2 * pad_x) * scale:
        raise SystemExit(f"the session is too wide for the window: {widest / scale:.0f} px of {width - 2 * pad_x}")
    height = 2 * pad_y + line_px * len(lines)
    img = window((width * scale, height * scale), theme, scale)
    ascent_gap = (line_px - font_px) * scale // 2          # centre the text in its line
    draw_lines(img, lines, theme, pad_x * scale, pad_y * scale + ascent_gap - scale, font, line_px * scale)
    return img


# ---- the pipeline diagram ----------------------------------------------------------------------------------------------

STAGES = [                                   # (stage, what its gate needs, in two short lines)
    ("brief", "ceiling set", "and approved"),
    ("story", "shot list valid,", "plan fits"),
    ("style", "sheets proven,", "signed off"),
    ("score", "score measured,", "cuts on the music"),
    ("paint", "prompts linted,", "frames judged"),
    ("motion", "preview", "signed off"),
    ("sound", "narration fits,", "mix exists"),
    ("deliver", "archive verified,", "signed off"),
    ("retro", "lessons", "written"),
]
SPENDS = ("style", "score", "paint")         # credits are spent in these stages; in motion only for video
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"


def pipeline_svg(theme):
    w, box_w, box_h, top = 840, 78, 36, 44
    gap = (w - 2 - 9 * box_w) / 8
    xs = [1 + i * (box_w + gap) for i in range(9)]
    mid = top + box_h / 2
    t, m, line = theme["text"], theme["muted"], theme["border"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="168" viewBox="0 0 {w} 168" '
           f'font-family="{SANS}" role="img" aria-labelledby="t">',
           '<title id="t">The nine stages of a production in order: brief, story, style, score, paint, motion, '
           'sound, deliver, retro. A gate follows each stage. Credits are spent in style, score and paint, and '
           'in motion only when the plan has video.</title>']
    # where credits are spent: one bracket over style, score and paint, and a note over motion
    first, last = xs[2], xs[4] + box_w
    out.append(f'<path d="M{first:.1f} {top - 8}v-6H{last:.1f}v6" fill="none" stroke="{m}" stroke-width="1"/>')
    out.append(f'<text x="{(first + last) / 2:.1f}" y="{top - 20}" font-size="12" fill="{t}" text-anchor="middle">'
               'credits are spent here</text>')
    mx = xs[5] + box_w / 2
    out.append(f'<path d="M{xs[5]:.1f} {top - 8}v-6h{box_w}v6" fill="none" stroke="{m}" stroke-width="1" '
               'stroke-dasharray="3 3"/>')
    out.append(f'<text x="{mx:.1f}" y="{top - 20}" font-size="12" fill="{m}" text-anchor="middle">only for video</text>')
    for i, (name, need1, need2) in enumerate(STAGES):
        x = xs[i]
        out.append(f'<rect x="{x:.1f}" y="{top}" width="{box_w}" height="{box_h}" rx="6" fill="none" '
                   f'stroke="{line}" stroke-width="1"/>')
        out.append(f'<text x="{x + box_w / 2:.1f}" y="{mid + 4.5:.1f}" font-size="13" font-weight="600" fill="{t}" '
                   f'text-anchor="middle">{name}</text>')
        gx = x + box_w + gap / 2 if i < 8 else None
        if gx is not None:                               # the connector, and the gate on it
            out.append(f'<path d="M{x + box_w:.1f} {mid}H{xs[i + 1]:.1f}" stroke="{line}" stroke-width="1"/>')
            out.append(f'<path d="M{gx:.1f} {mid - 5}l5 5l-5 5l-5-5z" fill="{m}"/>')
        for k, need in enumerate((need1, need2)):
            out.append(f'<text x="{x + box_w / 2:.1f}" y="{top + box_h + 20 + 15 * k}" font-size="11" fill="{m}" '
                       f'text-anchor="middle">{need}</text>')
    out.append(f'<path d="M6 {150 - 5}l5 5l-5 5l-5-5z" fill="{m}"/>')
    out.append(f'<text x="18" y="154" font-size="12" fill="{m}">a gate: production.py will not advance the film, '
               'or log a spend in a later stage, until every check under the stage passes</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ---- the social preview card -------------------------------------------------------------------------------------------

def social(lines):
    theme = THEMES["dark"]
    img = Image.new("RGB", (1280, 640), theme["ground"])
    d = ImageDraw.Draw(img)
    d.text((56, 44), "filmforge", font=mono(64), fill=theme["text"])
    promise = ["The technique for painted films made with AI,", "written down and checked at every gate."]
    for i, text in enumerate(promise):
        d.text((58, 136 + 40 * i), text, font=mono(28), fill=theme["muted"])
    # the part of the hero session where the lint stops the spend, as the same flat window
    start = next(i for i, (line, _) in enumerate(lines) if "ledger.py prompts" in line)
    end = next(i for i, (line, _) in enumerate(lines) if line.startswith("$ ") and "archive.py" in line)
    part = lines[start:end]
    term = terminal(part, theme, width=1168, scale=1, font_px=21, line_px=34, pad_x=28, pad_y=24)
    img.paste(term, (56, 640 - 56 - term.height), term)
    return img


def main():
    text = session.transcript(session.run(session.HERO))
    session.TRANSCRIPT.write_text(text, encoding="utf-8")
    lines = session_lines(text)
    made = [session.TRANSCRIPT]
    for name, theme in THEMES.items():
        path = OUT / f"hero-{name}.webp"
        terminal(lines, theme).save(path, "WEBP", lossless=True, quality=100, method=6)
        made.append(path)
        path = OUT / f"pipeline-{name}.svg"
        path.write_text(pipeline_svg(theme), encoding="utf-8")
        made.append(path)
    path = OUT / "social.png"
    social(lines).save(path, optimize=True)
    made.append(path)
    for p in made:
        print(f"wrote {p.relative_to(ROOT)}  ({p.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
