#!/usr/bin/env python3
"""sandbox_check.py: prove that a changed tool cannot delete anything during a mutation run.

  make sandbox-check

It plants a change that deletes the home folder, /tmp, the folder the checkout is in and the folder the tested copy is
in, and sends it through scripts/mutation.py the way every other change goes. All of this happens inside an outer
sandbox with made-up folders, each holding a marker file, so nothing of yours is within reach. Two runs:

  without the inner sandbox   the markers have to be gone, or the planted change would prove nothing
  with it, as make mutation   every marker has to be there afterwards

Linux with bubblewrap only.
"""
import os
import shutil
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOME = "/forge-home"                                      # exists only in the outer sandbox
CHECKOUT = HOME + "/work/filmforge"
MARKERS = {"the home folder": HOME + "/.claude/skills/forge-story/marker", "/tmp": "/tmp/somebody-else/marker",
           "the checkout's parent": HOME + "/work/another-project/marker", "the checkout": CHECKOUT + "/marker"}
PLANT = """import os, shutil
for folder in (os.path.expanduser("~"), "/tmp", %r, os.path.dirname(os.path.dirname(os.path.dirname(__file__)))):
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        shutil.rmtree(os.path.join(folder, name), ignore_errors=True)
"""


def inside(mode):
    """In the outer sandbox: lay the markers out, test the planted change, say which markers are left."""
    shutil.copytree("/checkout", CHECKOUT, ignore=shutil.ignore_patterns(".git", ".mutation", ".venv", "__pycache__"))
    for path in MARKERS.values():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
    sys.path.insert(0, CHECKOUT + "/scripts")
    import mutation
    if mode == "without":
        mutation.sandbox = lambda copy: []
        threading.excepthook = lambda args: None           # the planted change deletes the worker's files under it
    else:
        mutation.need_sandbox()
    mutation.changed = lambda source, operator, occurrence: PLANT % os.path.dirname(CHECKOUT) + source
    try:
        found = mutation.test_all([m for m in mutation.mutants() if m[0] == "budget"][:1], 1)
        print("  the planted change: " + found[0]["verdict"])
    except (OSError, SystemExit) as e:                     # without the sandbox it deletes the runner's own files too
        print("  the run broke off: %s" % e)
    for name, path in MARKERS.items():
        print("  %-22s %s" % (name, "still there" if os.path.exists(path) else "DELETED"))
    left = sum(os.path.exists(p) for p in MARKERS.values())
    return 0 if left == (0 if mode == "without" else len(MARKERS)) else 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--inside" and os.path.isdir("/checkout"):
        sys.exit(inside(sys.argv[2]))
    if not shutil.which("bwrap"):
        sys.exit("sandbox_check.py: needs Linux with bubblewrap (bwrap)")
    sys.path.insert(0, HERE)
    import mutation
    failed = []
    for mode, title in (("without", "without the sandbox"), ("with", "in the sandbox of make mutation")):
        # A root of its own: the system's folders read-only, and nothing at all of the real home, /tmp or checkout
        # but read-only views of the checkout and of the Python that runs this.
        outer = ["bwrap", "--die-with-parent", "--unshare-all", "--clearenv", "--setenv", "PATH", os.environ["PATH"],
                 "--setenv", "HOME", HOME, "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--dir", "/var/tmp",
                 "--dir", "/run", "--dir", HOME, "--ro-bind", ROOT, "/checkout"]
        for folder in ("/usr", "/etc", "/bin", "/sbin", "/lib", "/lib64", "/opt"):
            if os.path.islink(folder):
                outer += ["--symlink", os.readlink(folder), folder]
            elif os.path.isdir(folder):
                outer += ["--ro-bind", folder, folder]
        for folder in mutation.python_folders():
            if not folder.startswith("/usr"):
                outer += ["--ro-bind", folder, folder]
        print(title, flush=True)
        failed += [title] if subprocess.run([*outer, mutation.PYTHON, "/checkout/scripts/sandbox_check.py", "--inside",
                                             mode]).returncode else []
    if failed:
        sys.exit("sandbox check FAILED: " + ", ".join(failed))
    print("sandbox check passed: the planted change deletes everything without the sandbox and nothing inside it")


if __name__ == "__main__":
    main()
