"""Every terminal session the documentation shows is run here and compared with what the page prints.

The hero image is drawn from docs/readme/session.txt, and the `console` blocks of the README, of the worked
example's page and of docs/method.md are sessions too. Each is run again, in a throwaway copy of the repository,
and must print exactly what is shown. When a tool's output changes, these fail until `make shots` writes the new
output into the pages.
"""
import os
import shutil
import sys

from helpers import ROOT

sys.path.insert(0, os.path.join(ROOT, "docs", "readme", "src"))
import session  # noqa: E402

HAVE_SHELL = shutil.which("bash") is not None and sys.platform != "win32"


def _check(shown, where, cwd="."):
    commands, expected = session.parse(shown)
    assert commands, f"{where}: a console block with no command"
    for (cmd, got), want in zip(session.run(commands, cwd), expected):
        assert got == want, f"{where}: `{cmd.splitlines()[0]}` prints\n{got}\n--- but the page shows\n{want}"


def test_hero_session_is_what_the_tools_print():
    if not HAVE_SHELL:
        return
    shown = open(session.TRANSCRIPT, encoding="utf-8").read()
    assert session.parse(shown)[0] == session.HERO
    _check(shown, "docs/readme/session.txt")
    lines = shown.rstrip("\n").split("\n")
    assert len(lines) <= 30 and max(len(x) for x in lines) <= session.COLUMNS


def test_every_console_block_is_what_the_tools_print():
    if not HAVE_SHELL:
        return
    blocks = [(page, b) for page in session.PAGES for b in session.console_blocks(page)]
    assert len(blocks) >= 12, "the pages lost their sessions"
    skip = os.environ.get("SKIP_SESSIONS_WITH")                # set by scripts/mutation.py, which says when it is safe
    for page, block in blocks:
        if skip and skip in block:
            continue
        _check(block, page, session.PAGES[page])
