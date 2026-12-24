# Mutation testing

Mutation testing changes the code one small step at a time (a `<` becomes `<=`, a `+` becomes a `-`, a 4 becomes a 5) and runs the tests against each changed copy, which is called a mutant. A mutant that makes a test fail is caught; one that passes every test shows something the tests do not check.

This page says what is mutated, how to run it, what the score is, and why each mutant that is still alive was left alone.

## What is run

```bash
make mutation
```

The mutants come from the operators of [Cosmic Ray](https://github.com/sixty-north/cosmic-ray) 8.9.0, pinned in the [`Makefile`](../Makefile). [`scripts/mutation.py`](../scripts/mutation.py) applies them one at a time, runs the tests, prints the table below and writes `.mutation/report.txt` with the diff of every mutant that was not caught. The first run makes its own virtual environment in `.mutation/`, and your working tree is never changed: each worker has a copy of the repository in a temporary folder.

```bash
make mutation MUTATION_WORKERS=4                        # four mutants at a time instead of two
make mutation MUTATION_FLAGS="--only budget"            # one tool
make mutation MUTATION_FLAGS="--only budget.fit_plan"   # one function
```

## Changed code can delete files

The tests make temporary folders and delete them again, and `archive.py` walks whole trees. One condition turned round, or one path cut short, and a mutant deletes something it was never meant to reach, with your rights. So a mutant never runs loose on your machine. Every test run is shut in with [bubblewrap](https://github.com/containers/bubblewrap):

- The whole file system is read-only, the tested copy as well, so one mutant cannot spoil the copy for the next.
- The home folder, `/tmp`, `/var/tmp` and `/run` are empty ones in memory that end with the test run. Your files are not even visible there.
- There is no network, and no other process can be seen.
- The sandbox dies with the run that started it, and everything in it dies with the sandbox.

Before the first mutant the script tries the sandbox out: it has to start, and it must not let a file through. If bubblewrap is missing or does not work, as on macOS and Windows, `make mutation` stops there and says why. The one exception is a GitHub-hosted runner, a machine that is deleted after the job; there the tests run directly, and at the end each worker runs them once more on the unchanged tools, because a mutant that broke its copy would make every later one look caught.

```bash
make sandbox-check
```

proves it. It plants a change that deletes the home folder, `/tmp`, the checkout and the folder around it, and sends it through the same code as every other mutant. That happens inside a second, outer sandbox with made-up folders, each holding a marker file. Without the inner sandbox all four markers are gone, so the planted change does work; with it all four are still there.

## The scope

**What is mutated.** Everything in `tools/` that decides a result:

| Module | What it decides |
| --- | --- |
| `beatmap.py` | Tempo, beats, bars, onsets, hits, phrases and silences, the ranking of takes, and which cut goes on which beat |
| `budget.py` | What a shot costs, the reserve, and which shots to drop when the credits run short |
| `shotlist.py` | What is wrong with a shot list, its times and its statistics |
| `ledger.py` | Which prompts keep the continuity locks, and what the lint says about them |
| `production.py` | Whether a gate is open, what may be spent, and the one next action |
| `contact_sheet.py` | The colour, exposure and palette measurements |
| `archive.py` | What goes into the pack, what is missing, and whether a copy is the same |
| `forgekit.py` | Reading YAML, natural order, tables, times, and which file holds a shot's painting |

**What is not.** The drawing code: `render_png` in `beatmap.py`, `build` in `contact_sheet.py`, and the theme, fonts and text fitting in `forgekit.py`. What those decide is how a picture looks, and no test here can judge that. The tests check that the pictures are written and have the right size. `install.py` copies files and has its own check, `make install-check`.

**Which changes.** Cosmic Ray can put ten other operators in the place of a `+`. Half of them crash on the first float and the rest are nearly always caught together, so testing them all only flatters the score. Each operator gets its nearest counterparts: `+` and `-`, `*` and `/`, the neighbour and the opposite of a comparison. Numbers go up and down by one, conditions are inverted, `and` and `or` change places, loops run zero times, and `except` clauses catch something else. Strings are not changed, because Cosmic Ray has no operator for them; the terminal sessions in the documentation hold the wording.

**Which tests run.** All of them, in up to three steps, and the first failure settles it: the test files of the changed tool, then every other test file that imports it, then the documented terminal sessions. One session is skipped where it cannot matter: the accuracy table of the beat tracker is most of that step's work and runs only `beatmap.py` and `forgekit.py`, so it runs for those two. A mutant may run four times as long as its tests take unchanged, plus ten seconds; after that it is stopped and counts as caught, which is what an endless loop deserves. Nothing needs root, a container or the network.

## The result

| | Mutants | Failed a test | Ran out of time | Survived | Score |
| --- | --- | --- | --- | --- | --- |
| First run, 56 tests | 4,087 | 1,965 | 8 | 2,114 | 48.3% |
| Now, 198 tests | 4,092 | 3,805 | 6 | 281 | **93.1%** |

The score is the share of mutants that were caught, by a failed test or by the time limit. The six that ran out of time are all loops that no longer end. Two more endless loops also fill the memory, so on another machine they may hit the time limit first; on GitHub the row reads 3,803 and 8, with the same 281 survivors. By module:

| Module | Mutants | Survived | First score | Score now |
| --- | --- | --- | --- | --- |
| `beatmap.py` | 1,932 | 189 | 52.4% | 90.2% |
| `budget.py` | 357 | 19 | 46.3% | 94.7% |
| `shotlist.py` | 421 | 7 | 48.4% | 98.3% |
| `ledger.py` | 364 | 24 | 42.9% | 93.4% |
| `production.py` | 300 | 6 | 50.5% | 98.0% |
| `contact_sheet.py` | 122 | 3 | 38.5% | 97.5% |
| `archive.py` | 201 | 11 | 47.7% | 94.5% |
| `forgekit.py` | 395 | 22 | 36.4% | 94.4% |

The first score was low because the tests ran the tools the way a film does and compared the outcome: a wrong threshold or a wrong sum inside went unseen as long as the example came out right. The new tests work each price, finding, gate and cut plan out by hand, and take the beat tracker apart function by function. Writing them turned up ten faults in the tools. They are fixed, each with its test, and listed in the [changelog](../CHANGELOG.md).

`make mutation` fails under 92%, the floor in the [`Makefile`](../Makefile).

## The mutants that are still alive

I read all 281. They fall into nine groups. Most give the same answer as the original code. The groups marked with a star can give a slightly different one, and I left them because a test would only repeat the number that is in the code.

| Group | Count | Why it is alive |
| --- | --- | --- |
| Limits and defaults that are never reached, or the same result by another way | 92 | `reshape(-2, 3)` does what `reshape(-1, 3)` does. `max(1, i - 3)` differs from `max(0, i - 3)` only at the very first frame. A missing `fps` counts as 24, and the check only asks whether it is positive |
| `<` against `<=`, `>` against `>=` | 52 | The two differ only when both sides are exactly equal. Here one side is a measured level, time or colour, or equality gives the same result either way |
| The search for the tempo, the beats and the palette \* | 38 | How far around the best tempo to look, how far back to look for the last beat and when to give up on it, which colours the clustering starts from and how many rounds it gets. A slightly wider or narrower search finds the same peak |
| Slack for rounding and division by zero | 28 | `1e-12` added to a divisor, `1e-9` added to a sum of credits. Its sign or its edge changes nothing that is printed |
| Speed only | 18 | The size of the blocks a file is hashed in, the number of threads, and which 1,500 beats of a very long piece are used |
| Tuning numbers moved by a small step \* | 17 | Beat tightness 100 or 101, a 256 or 257 pixel copy for the exposure check, lines of YAML 110 or 111 wide. The behaviour is tested, the last digit is not |
| A curve multiplied by a constant | 15 | Only the place of its highest point is used, and that does not move |
| `sys.path.insert(0, ...)` at another position | 14 | The tools find `forgekit.py` from any place in the list |
| Numbers that only set an order | 7 | "Infinity" is 1e18 in the cut planner. The precision ranks of hits, beats and pins are only compared, and these changes leave every comparison that happens as it was |

## The weekly run

[`mutation.yml`](../.github/workflows/mutation.yml) runs all of it once a week and on request, never on a push. The mutants are shared among eight jobs, at most five at a time. A last job puts the outcomes together, checks the floor and keeps the report as the artifact `mutation-report`. The same can be done by hand on several machines:

```bash
make mutation MUTATION_FLAGS="--part 1/8"     # writes .mutation/part-1.json
make mutation MUTATION_FLAGS="--merge parts"  # when all eight files are in the folder parts/
```
