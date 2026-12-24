#!/usr/bin/env python3
"""mutation.py: change the tools one small step at a time and see whether the tests notice.

  make mutation                                     # the whole run; docs/mutation-testing.md has the result
  make mutation MUTATION_FLAGS="--only budget"      # one tool; or one function: --only budget.fit_plan
  scripts/mutation.py --part 2/8                    # every eighth change, for a run shared among machines
  scripts/mutation.py --merge DIR                   # put the parts together, print the score, hold it to --min-score
  scripts/mutation.py --list                        # count the changes and test none of them

A changed tool can delete files: turn one condition round and a clean-up reaches the wrong folder. So the tests run
inside a bubblewrap sandbox, where the whole file system is read-only, the home folder and /tmp are empty throwaway
ones, and there is no network. Without a sandbox nothing is run.

The changes come from Cosmic Ray's operators. Each worker has its own copy of the repository in a temporary folder
and changes a tool there, so the working tree is never touched. A changed tool has to get past the tests in up to
three steps, and the first failure settles it: the tool's own test file; every other test file that imports the
tool, directly or through another one; the documented terminal sessions. A change that passes all of them survived.
The score is printed, and .mutation/report.txt gets every survivor with its diff.
"""
import argparse
import ast
import difflib
import json
import os
import queue
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, ".mutation")
PYTHON = os.path.abspath(sys.executable)                   # no .. in it: the sandbox hides the folders on the way
MEMORY = 3 << 30                       # bytes one test process may map: a changed loop can grow without end
SESSIONS = "test_readme_sessions.py"   # runs the tools as commands, so it reaches every one of them
SLOW_SESSION = "beat_accuracy"         # nine seconds, and it can only change when a tool that script imports does

TOOLS = ["archive", "beatmap", "budget", "contact_sheet", "forgekit", "ledger", "production", "shotlist"]
# Drawing and fonts: what they decide is how a picture looks, which no test here can judge.
NOT_MUTATED = {"beatmap": {"render_png"}, "contact_sheet": {"build", "VERDICT_COL"},
               "forgekit": {"THEME", "_find_font", "font", "text_w", "ellipsize"}}

# Cosmic Ray can put ten other operators in the place of a `+`. Half of them (shifts and bit operators) crash on the
# first float, and the rest are nearly always caught together, so testing them all only flatters the score. Each
# operator gets its nearest counterparts: + and -, * and /, the neighbour and the opposite of a comparison.
SWAPS = {"Add": ["Sub"], "Sub": ["Add"], "Mul": ["Div"], "Div": ["Mul"], "FloorDiv": ["Div"], "Mod": ["FloorDiv"],
         "Pow": ["Mul"], "BitAnd": ["BitOr"], "BitOr": ["BitAnd"], "LShift": ["RShift"], "RShift": ["LShift"]}
COMPARE = {"Eq": ["NotEq"], "NotEq": ["Eq"], "Lt": ["LtE", "GtE"], "LtE": ["Lt", "Gt"], "Gt": ["GtE", "LtE"],
           "GtE": ["Gt", "Lt"], "Is": ["IsNot"], "IsNot": ["Is"]}
OPERATORS = (["core/ReplaceBinaryOperator_%s_%s" % (a, b) for a, to in SWAPS.items() for b in to]
             + ["core/ReplaceComparisonOperator_%s_%s" % (a, b) for a, to in COMPARE.items() for b in to]
             + ["core/ReplaceUnaryOperator_USub_UAdd", "core/ReplaceUnaryOperator_Delete_Not", "core/AddNot",
                "core/ReplaceAndWithOr", "core/ReplaceOrWithAnd", "core/ReplaceTrueWithFalse",
                "core/ReplaceFalseWithTrue", "core/ReplaceBreakWithContinue", "core/ReplaceContinueWithBreak",
                "core/ZeroIterationForLoop", "core/ExceptionReplacer", "core/NumberReplacer"])


# ---- the changes -------------------------------------------------------------------------------------------------------

def source_of(tool):
    with open(os.path.join(ROOT, "tools", tool + ".py"), encoding="utf-8") as f:
        return f.read()


def owners(source):
    """[(first line, last line, name)] of the top-level functions, classes and assignments."""
    out = []
    for node in ast.parse(source).body:
        name = getattr(node, "name", None)
        if isinstance(node, ast.Assign):
            name = node.targets[0].id if isinstance(node.targets[0], ast.Name) else None
        out.append((node.lineno, node.end_lineno, name or "(module)"))
    return out


def mutants():
    """Every change, in a fixed order: (tool, function, line, operator, occurrence)."""
    from cosmic_ray.ast import ast_nodes, get_ast
    from cosmic_ray.plugins import get_operator
    found = []
    for tool in TOOLS:
        source = source_of(tool)
        spans = owners(source)
        nodes = list(ast_nodes(get_ast(source)))
        for name in OPERATORS:
            operator = get_operator(name)()
            occurrence = 0
            for node in nodes:
                for start, _ in operator.mutation_positions(node):
                    owner = next((n for first, last, n in spans if first <= start[0] <= last), "(module)")
                    if owner not in NOT_MUTATED.get(tool, ()):
                        found.append((tool, owner, start[0], name.split("/")[1], occurrence))
                    occurrence += 1
    return sorted(found)


def changed(source, operator, occurrence):
    from cosmic_ray.mutating import mutate_code
    from cosmic_ray.plugins import get_operator
    return mutate_code(source, get_operator("core/" + operator)(), occurrence)


# ---- the sandbox -------------------------------------------------------------------------------------------------------

def thrown_away():
    """True on a machine GitHub makes for one job and then deletes, the only place where no sandbox is needed."""
    return os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"


def python_folders():
    """The folders this Python lives in: its virtual environment, what that was made from, and every link between."""
    found = [os.path.abspath(sys.prefix), os.path.abspath(sys.base_prefix), os.path.realpath(sys.base_prefix)]
    path = PYTHON
    while os.path.islink(path):
        path = os.path.normpath(os.path.join(os.path.dirname(path), os.readlink(path)))
        found.append(os.path.dirname(os.path.dirname(path)))
    return list(dict.fromkeys(found))


def sandbox(copy):
    """The bwrap command that shuts a test run in. Everything is read-only, the copy as well, so that one change
    cannot spoil it for the next; what a test writes goes to a /tmp in memory that ends with the run."""
    home = os.path.realpath(os.path.expanduser("~"))
    hidden = [d for d in dict.fromkeys(("/tmp", "/var/tmp", "/run", home)) if os.path.isdir(d) and d != "/"]
    args = ["bwrap", "--die-with-parent", "--unshare-all", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for folder in hidden:                                 # empty ones in their place
        args += ["--size", str(1 << 30), "--tmpfs", folder]
    for path in python_folders() + [copy]:
        if any(os.path.commonpath([path, h]) == h for h in hidden):
            args += ["--ro-bind", path, path]             # Python, its packages and the copy, back into view
    return args + ["--setenv", "HOME", home, "--setenv", "TMPDIR", "/tmp", "--chdir", copy]


def need_sandbox():
    """Stop, with the reason, unless changed code can be shut in here. The sandbox is tried out, not assumed."""
    if thrown_away():
        print("mutation: a GitHub runner, thrown away after the job: running without a sandbox")
        return
    why = "bubblewrap (bwrap) is not installed" if sys.platform == "linux" else "bubblewrap exists only on Linux"
    if shutil.which("bwrap"):
        with tempfile.TemporaryDirectory(prefix="forge-mutation-") as tmp:
            copy, witness = os.path.join(tmp, "copy"), os.path.join(tmp, "witness")
            os.mkdir(copy)
            open(witness, "w").close()
            tries = [os.path.join(d, ".forge-mutation-%d" % os.getpid())
                     for d in (tmp, copy, ROOT, os.path.expanduser("~"))]
            code = ("import os, sys\nfor p in sys.argv[2:]:\n  try: open(p, 'w').close()\n  except OSError: pass\n"
                    "sys.exit(os.path.exists(sys.argv[1]))")
            ran = subprocess.run([*sandbox(copy), PYTHON, "-c", code, witness, *tries],
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True)
            leaks = [p for p in tries if os.path.exists(p)]
            for p in leaks:
                os.remove(p)
        if ran.returncode == 0 and not leaks:
            return
        why = "the sandbox let a file through to %s" % leaks[0] if leaks else \
            "bubblewrap does not work here (%s)" % (ran.stderr.strip() or "exit code %d" % ran.returncode)
    sys.exit("mutation: not started. A changed tool can delete files, so the tests of changed code run only inside a "
             "sandbox,\nand there is none: %s.\nRun it on Linux with bubblewrap, or start the mutation workflow on "
             "GitHub." % why)


# ---- the tests ---------------------------------------------------------------------------------------------------------

def imports(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def steps_for(tool):
    """The test files a changed tool has to get past, cheapest first: [(files, environment)]."""
    files = {}
    for folder in ("tools", "tests"):
        for name in os.listdir(os.path.join(ROOT, folder)):
            if name.endswith(".py"):
                files[name[:-3]] = imports(os.path.join(ROOT, folder, name))

    def reaches(name, seen):
        if name == tool:
            return True
        seen.add(name)
        return any(reaches(n, seen) for n in files.get(name, ()) if n in files and n not in seen)

    tests = sorted(n for n in files if n.startswith("test_") and n + ".py" != SESSIONS)
    own = [n for n in tests if n == "test_" + tool or n.startswith("test_" + tool + "_")]
    others = [n for n in tests if n not in own and reaches(n, set())]
    steps = [(tuple(os.path.join("tests", n + ".py") for n in step), ()) for step in (own[::-1], others) if step]
    skip = () if reaches(SLOW_SESSION, set()) else (("SKIP_SESSIONS_WITH", SLOW_SESSION),)
    return steps + [((os.path.join("tests", SESSIONS),), skip)]


def limit_memory():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def run_tests(copy, step, limit):
    """Run some test files in a copy of the repository: "passed", "failed" or "timeout"."""
    files, extra = step
    env = dict(os.environ, **dict(extra), PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
               PYTHONHASHSEED="0")
    shut_in = [] if thrown_away() else sandbox(copy)
    proc = subprocess.Popen([*shut_in, PYTHON, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *files],
                            cwd=copy, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, preexec_fn=limit_memory)
    try:
        return "passed" if proc.wait(timeout=limit) == 0 else "failed"
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)               # the tests and every command they started
        proc.wait()
        return "timeout"


def copy_repository(target):
    shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns(".git", ".mutation", "__pycache__", ".pytest_cache",
                                                                "node_modules", ".venv", "venv"))
    return target


def unharmed(copy):
    """Whether the tests still pass on the unchanged tools. In the sandbox a copy cannot be written to. Without it a
    change may have broken the copy or Python, and every change after that one would have counted as caught."""
    if not thrown_away():
        return True
    tests = [os.path.join("tests", n) for n in sorted(os.listdir(os.path.join(ROOT, "tests")))
             if n.startswith("test_") and n.endswith(".py")]
    return run_tests(copy, (tests, ()), 600) == "passed"


def measure(copy, steps):
    """The time limit of each step, from its time on the unchanged tools."""
    limits = {}
    for step in sorted({s for ss in steps.values() for s in ss}):
        started = time.time()
        if run_tests(copy, step, 600) != "passed":
            sys.exit("mutation: %s fails on the unchanged tools; fix that first" % " ".join(step[0]))
        limits[step] = 4 * (time.time() - started) + 10  # the workers share the machine
    return limits


# ---- the run -----------------------------------------------------------------------------------------------------------

def test_all(todo, workers):
    steps = {tool: steps_for(tool) for tool in {m[0] for m in todo}}
    results = []
    with tempfile.TemporaryDirectory(prefix="forge-mutation-") as tmp:
        copies = [copy_repository(os.path.join(tmp, str(n))) for n in range(workers)]
        limits = measure(copies[0], steps)
        jobs, lock, started, harmed = queue.Queue(), threading.Lock(), time.time(), []
        for m in todo:
            jobs.put(m)

        def work(copy):
            while True:
                try:
                    tool, owner, line, operator, occurrence = jobs.get_nowait()
                except queue.Empty:
                    harmed.extend([] if unharmed(copy) else [copy])
                    return
                source = source_of(tool)
                with lock:                                # parso's cache is shared between threads
                    new = changed(source, operator, occurrence)
                path = os.path.join(copy, "tools", tool + ".py")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new)
                verdict, by = "survived", ""
                for step in steps[tool]:
                    said = run_tests(copy, step, limits[step])
                    if said != "passed":
                        verdict, by = ("timeout" if said == "timeout" else "killed"), " ".join(step[0])
                        break
                with open(path, "w", encoding="utf-8") as f:
                    f.write(source)
                diff = "".join(x for x in difflib.unified_diff(source.splitlines(True), new.splitlines(True), n=0)
                               if not x.startswith(("---", "+++", "@@")))
                with lock:
                    results.append(dict(tool=tool, owner=owner, line=line, operator=operator, occurrence=occurrence,
                                        verdict=verdict, by=by, diff=diff))
                    if len(results) % 100 == 0 or len(results) == len(todo):
                        print("  %5d of %d   %4.1f min" % (len(results), len(todo), (time.time() - started) / 60),
                              flush=True)

        threads = [threading.Thread(target=work, args=(c,)) for c in copies]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    if harmed or len(results) != len(todo):
        sys.exit("mutation: a change broke the copy it was tested in, so the results of this run count for nothing")
    return results


def report(results, min_score):
    from importlib.metadata import version
    results.sort(key=lambda r: (r["tool"], r["line"], r["operator"], r["occurrence"]))
    lines = ["Mutation testing of tools/ with Cosmic Ray %s" % version("cosmic_ray"), "",
             "%-18s %7s %7s %8s %9s %7s" % ("tool", "mutants", "killed", "timeout", "survived", "score")]
    score = 0.0
    for tool in TOOLS + ["all"]:
        rows = [r["verdict"] for r in results if tool in ("all", r["tool"])]
        if rows:
            left = rows.count("survived")
            score = 100.0 * (len(rows) - left) / len(rows)
            lines.append("%-18s %7d %7d %8d %9d %6.1f%%" % (tool, len(rows), rows.count("killed"),
                                                            rows.count("timeout"), left, score))
    print("\n" + "\n".join(lines))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        for r in results:
            if r["verdict"] == "survived":
                f.write("\n%s.py:%d  %s  %s #%d\n%s" % (r["tool"], r["line"], r["owner"], r["operator"],
                                                         r["occurrence"], r["diff"]))
    with open(os.path.join(OUT, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=0)
    print("every survivor with its diff: .mutation/report.txt")
    if score < min_score:
        sys.exit("mutation: the score %.1f%% is under the %.1f%% this repository holds" % (score, min_score))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], epilog=__doc__.split("\n", 2)[2],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--workers", type=int, default=2, help="changed copies tested at once (default 2)")
    p.add_argument("--min-score", type=float, default=0.0, help="fail under this score, in percent (not with --only)")
    p.add_argument("--only", help="a tool, or tool.function; several with commas")
    p.add_argument("--part", help="K/N: every Nth change starting at the Kth; writes .mutation/part-K.json")
    p.add_argument("--merge", metavar="DIR", help="read every part-*.json under DIR instead of testing anything")
    p.add_argument("--list", action="store_true", help="count the changes by function and stop")
    a = p.parse_args(argv)

    todo = mutants()
    if a.only:
        wanted = a.only.split(",")
        todo = [m for m in todo if m[0] in wanted or "%s.%s" % m[:2] in wanted]
    if a.list:
        counts = {}
        for m in todo:
            counts[m[:2]] = counts.get(m[:2], 0) + 1
        for (tool, owner), n in counts.items():
            print("%5d  %s.%s" % (n, tool, owner))
        print("%5d  in all" % len(todo))
        return
    if a.merge:
        results = []
        for folder, _, names in os.walk(a.merge):
            for name in names:
                if re.fullmatch(r"part-\d+\.json", name):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        results += json.load(f)
        if len(results) != len(todo):
            sys.exit("mutation: the parts hold %d results for %d changes" % (len(results), len(todo)))
        report(results, a.min_score)
        return
    if a.part:
        k, n = (int(x) for x in a.part.split("/"))
        todo = todo[k - 1::n]
    if not todo:
        sys.exit("mutation: nothing to test")
    need_sandbox()
    print("mutation: %d changes, %d at a time" % (len(todo), a.workers), flush=True)
    results = test_all(todo, a.workers)
    if a.part:
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, "part-%d.json" % k), "w", encoding="utf-8") as f:
            json.dump(results, f, indent=0)
        print("%d of %d survived" % (sum(r["verdict"] == "survived" for r in results), len(results)))
    else:
        report(results, 0.0 if a.only else a.min_score)    # the floor is for all the tools together


if __name__ == "__main__":
    main()
