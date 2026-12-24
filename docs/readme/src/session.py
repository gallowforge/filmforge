#!/usr/bin/env python3
"""session.py: run a terminal session for real and return exactly what it printed.

The README's hero image and every `console` block in the pages below are sessions of the tools on the worked
example. None of them is typed by hand: this module runs the commands in a throwaway copy of the repository and
records the output, and tests/test_readme_sessions.py fails when a page shows anything else.

  python3 docs/readme/src/session.py            # print the hero session
  python3 docs/readme/src/session.py --write    # write it to docs/readme/session.txt
  python3 docs/readme/src/session.py --refresh  # run every console block again and write what it prints now
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TRANSCRIPT = ROOT / "docs" / "readme" / "session.txt"
COLUMNS = 88                       # the tools wrap their findings at 88 columns; so does everything shown

# The hero session: the plan is priced, the lint finds the one prompt that lost its lock, the spend is refused,
# and the pack is hashed and proven complete.
HERO = [
    "cd examples/the-lantern-moth && T=../../tools",
    "python3 $T/shotlist.py validate shotlist.yaml --ledger continuity.yaml",
    "python3 $T/budget.py shotlist.yaml --production production.yaml | tail -2",
    "python3 $T/ledger.py prompts continuity.yaml --prompts prompts \\\n    --style style-lock.yaml --shotlist shotlist.yaml",
    "python3 $T/production.py spend 2.75 --item s03 --production production.yaml",
    "python3 $T/archive.py build . --require archive-required.txt",
]

# The pages that show sessions, and the folder each page's sessions start in.
EXAMPLE = os.path.join("examples", "the-lantern-moth")
PAGES = {"README.md": ".", os.path.join(EXAMPLE, "README.md"): EXAMPLE, os.path.join("docs", "method.md"): EXAMPLE}
BLOCK = re.compile(r"^```console\n(.*?)^```", flags=re.S | re.M)

SKIP = shutil.ignore_patterns(".git", "docs", "__pycache__", ".pytest_cache", "node_modules", "*.pyc",
                              "MANIFEST.sha256", "manifest.json", ".venv", "venv")
MARK = "\x1e"


def copy_repo(work):
    """A clean copy of the repository: the files git knows (tracked, or new and not ignored), so nothing a reader
    generated while trying the example changes what a session prints. Without git, everything but caches."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                             capture_output=True, check=True).stdout.decode()
        files = [f for f in out.split("\0") if f and (ROOT / f).is_file() and not f.startswith("docs/")]
    except (OSError, subprocess.CalledProcessError):
        files = []
    if not files:
        shutil.copytree(ROOT, work, ignore=SKIP)
        return
    for f in files:
        (work / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, work / f)


def run(commands, cwd="."):
    """Run the commands in one shell, in a fresh copy of the repository, starting in `cwd` (relative to its
    root). Returns [(command, output), ...]."""
    script = ["set +e", f"cd '{cwd}'"]
    for i, cmd in enumerate(commands):
        script.append(f"printf '\\n{MARK}%s\\n' {i}")
        script.append("{ " + cmd + "\n} 2>&1")
    script.append(f"printf '\\n{MARK}end\\n'")
    env = {"PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
           "LC_ALL": "C", "COLUMNS": str(COLUMNS), "PYTHONDONTWRITEBYTECODE": "1",
           "OPENBLAS_NUM_THREADS": "1"}     # one thread each: the arrays are small, and a thread per core only spins
    with tempfile.TemporaryDirectory(prefix="forge-session-") as tmp:
        work = Path(tmp) / "filmforge"
        copy_repo(work)
        env["HOME"] = tmp
        out = subprocess.run(["bash", "-c", "\n".join(script)], cwd=work, env=env, capture_output=True,
                             text=True, check=True).stdout
    chunks = out.split(f"\n{MARK}")[1:]
    result = []
    for cmd, chunk in zip(commands, chunks):
        body = chunk.split("\n", 1)[1] if "\n" in chunk else ""
        result.append((cmd, body.rstrip("\n")))
    return result


def transcript(pairs):
    """The session as a terminal shows it: `$ command`, then what it printed."""
    lines = []
    for cmd, out in pairs:
        lines.append("$ " + cmd)
        if out:
            lines.append(out)
    return "\n".join(lines) + "\n"


def parse(text):
    """The commands of a transcript: lines starting `$ `, with their `\\` continuation lines."""
    commands, expected = [], []
    lines = text.rstrip("\n").split("\n")
    i = 0
    while i < len(lines):
        if lines[i].startswith("$ "):
            cmd = lines[i][2:]
            while cmd.endswith("\\") and i + 1 < len(lines):
                i += 1
                cmd += "\n" + lines[i]
            commands.append(cmd)
            expected.append([])
        elif commands:
            expected[-1].append(lines[i])
        i += 1
    return commands, ["\n".join(e) for e in expected]


def console_blocks(page):
    return BLOCK.findall((ROOT / page).read_text(encoding="utf-8"))


def refresh():
    """Rewrite every console block of every page with what its commands print now. Returns the blocks changed."""
    changed = 0
    for page, cwd in PAGES.items():
        text = (ROOT / page).read_text(encoding="utf-8")

        def again(m):
            return "```console\n" + transcript(run(parse(m.group(1))[0], cwd)) + "```"
        new = BLOCK.sub(again, text)
        changed += sum(a != b for a, b in zip(BLOCK.findall(text), BLOCK.findall(new)))
        if new != text:
            (ROOT / page).write_text(new, encoding="utf-8")
    return changed


def main():
    if "--refresh" in sys.argv:
        n = sum(len(console_blocks(p)) for p in PAGES)
        print(f"{n} console blocks run again, {refresh()} changed")
        return 0
    text = transcript(run(HERO))
    if "--write" in sys.argv:
        TRANSCRIPT.write_text(text, encoding="utf-8")
        print(f"wrote {TRANSCRIPT.relative_to(ROOT)}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
