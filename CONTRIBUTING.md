# Contributing to filmforge

filmforge is a way of making painted films with AI image and video models: nine Claude Code skills, and seven small Python tools that price, check and measure every stage.

Welcome:

- **A tool that gets something wrong**: a wrong price, a beat in the wrong place, a cut plan that could be better, a faulty prompt the lint lets through, a good one it stops. The file that shows it helps most.
- **A rule that is only written down.** If a skill asks for something a tool could check, the check is worth more than the sentence.
- **Another provider or plan** that the price table format cannot express.
- **Proof on macOS or Windows**, which nothing tests yet: the output of `make test` there.
- **A sentence in the skills or the docs that is unclear or no longer true.**

For a new command, a new gate or a change to the technique, open an issue first, so the rule is agreed before it is written in three places.

Not taken, because the README and [SECURITY.md](SECURITY.md) promise the opposite:

- **A tool that generates anything, opens a network connection or holds an account or a key.** The tools read files and print an answer.
- **A new dependency for the tools.** NumPy, Pillow and PyYAML are the whole list, and the beat tracker is written on NumPy alone.
- **Generated media.** The repository holds no paintings, music or video. The worked example is text, and its score is a test signal made by a script.
- **A gate that passes on a warning**, or a way past one that is not logged.
- **A terminal session or a number in the docs that the tools did not print.**

## What you need

- Python 3.10 or newer. CI runs 3.10 with the oldest NumPy, Pillow and PyYAML that `requirements.txt` allows, and 3.15 with the newest.
- `git`, `bash` and `make`.
- [ShellCheck](https://www.shellcheck.net) and Node.js with `npx` for `make lint`. CI uses Node 24.
- Only for mutation testing: Linux and [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`), the sandbox it runs in. I use 0.13.

Claude Code, ffmpeg and a model account are not needed: no test generates anything, and nothing costs a credit.

## Your first change

```bash
git clone https://github.com/gallowforge/filmforge.git && cd filmforge
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -r requirements.txt pytest
make verify
```

`make verify` is everything CI runs except the external link check. It ends with `verify: all checks passed`. The only thing it downloads is markdownlint, through `npx`.

Then run a tool on the worked example, a production stopped in the middle of its paint stage with a few faults planted in it:

```bash
python tools/production.py status examples/the-lantern-moth/production.yaml
```

It prints the nine stages, the credits and the gate that is open, and ends with the one next action: a prompt that does not pass the lint.

To change a rule, find the function that holds it in `tools/`, add a case to that tool's test file, see it fail, change the function, and run the file again:

```bash
python -m pytest -q tests/test_shotlist.py
```

## Where things are

| Path | What it holds |
| --- | --- |
| `tools/` | The seven tools, one file each, and `forgekit.py`, the module they share: YAML, tables, colour, fonts |
| `skills/` | The nine skills. Each has a `SKILL.md` and its `references/` |
| `config/prices.yaml` | The price table that ships, one provider's prices as an example |
| `templates/` | The files a new production starts from |
| `examples/the-lantern-moth/` | The worked example. The tests and the documented sessions run on it |
| `tests/` | The tests, `helpers.py` with the synthetic music, and `beat_accuracy.py`, which prints the accuracy table |
| `scripts/` | The docs check, the installer check, the mutation run and the check of its sandbox |
| `docs/method.md` | The method written for people. `docs/readme/` holds the README's images and their generator |
| `install.sh`, `install.py` | Copy each skill, with the tools, the prices and the templates, into a skills folder |

The installers put a copy of `tools/` inside every skill as `scripts/`. That is why the skills say `python3 scripts/budget.py` and why a tool may import nothing from the repository but its neighbours.

## The tests

| Suite | Command |
| --- | --- |
| All of them, with pytest and again with the plain runner | `make test` |
| One tool | `python -m pytest -q tests/test_budget.py` |
| The beat tracker on music of known tempo, then its parts one by one | `python -m pytest -q tests/test_beatmap.py tests/test_beatmap_units.py` |
| Every documented terminal session, run again and compared | `python -m pytest -q tests/test_readme_sessions.py` |
| The beat tracker's accuracy table | `python tests/beat_accuracy.py` |
| Links, anchors, images, size budgets | `make docs` |
| Python compiles, ShellCheck, markdownlint | `make lint` |
| Both installers, each into an empty home folder | `make install-check` |
| Mutation testing, and the proof of its sandbox | `make mutation` and `make sandbox-check`, see below |

No test needs root, a container, a network or a sound file: the music is synthesised from fixed seeds, so the true beat times are known. Everything is written under temporary folders.

A test is a plain function with plain asserts. The same files have to run without pytest (`python tests/run_tests.py`), so there are no fixtures and no parametrised tests.

Two kinds of recorded output guard against drift, and each has a command that writes it again. Read the difference before you commit it:

- The terminal sessions in the README, the example's page and `docs/method.md`. If you change what a tool prints, `make shots` runs them all again, writes the output into the pages and redraws the README's images.
- `tests/fixtures/analyses.json`, whole analyses of nine synthetic signals. If you change the tracker on purpose, `python tests/test_beatmap_units.py --record` writes it again.

### Mutation testing

`make mutation` changes the tools one small step at a time and runs the tests against each change. A change that no test notices is a gap. [docs/mutation-testing.md](docs/mutation-testing.md) has the score and the reason for every change that is left.

**Changed code can delete files.** The tests clean up after themselves, and one condition turned round is enough to send a clean-up to the wrong folder. So `make mutation` runs the tests only inside a bubblewrap sandbox: the whole file system is read-only, the home folder and `/tmp` are empty throwaway ones, and there is no network. Where there is no such sandbox, macOS and Windows included, it refuses and says why; use the workflow on GitHub instead. Never apply a mutant to your checkout by hand and run the tests on it.

```bash
make mutation MUTATION_FLAGS="--only budget"            # one tool
make mutation MUTATION_FLAGS="--only budget.fit_plan"   # one function
make mutation MUTATION_WORKERS=4                        # all of it, four changes at a time
```

The first run makes its own virtual environment in `.mutation/`. One function takes a minute or two; all of it is best left to the weekly workflow. The survivors are in `.mutation/report.txt`, each with its diff. If your change adds one, write the test that catches it, or add it to the table in the doc with the reason it cannot be caught.

## What CI runs

[`ci.yml`](.github/workflows/ci.yml) runs on every push and pull request:

- **docs, links and scripts**: `make docs`, `make lint`, and lychee on the external links, which is the one check `make verify` leaves out.
- **tools, tests and installers**, once on each of the two Pythons above: every tool answers `--help`, the tests with pytest and without it, and `make install-check`.

[`mutation.yml`](.github/workflows/mutation.yml) runs `make mutation` once a week and on request, never on a push. It needs no sandbox there, because GitHub throws the machine away after the job. It fails if the score drops under the floor in the [`Makefile`](Makefile).

## Before a change is merged

- **A test that fails without it.** Work the expected value out by hand where you can, and say how in a comment.
- **`make verify` passes.**
- **The rule is the same everywhere it is written**: in the tool, in its skill under `skills/`, and in [docs/method.md](docs/method.md).
- **The README's numbers are true.** Its test table counts the tests; update it when you add one.
- **A line in [CHANGELOG.md](CHANGELOG.md)** under `Unreleased`, saying what changed for someone who uses filmforge.

Keep a pull request to one change. Commit messages are plain sentences that say what is now true, such as `Beat tracker: measured on signals of known tempo, and corrected`.

## Bugs and security

Report a bug as a [GitHub issue](https://github.com/gallowforge/filmforge/issues): the command, what it printed, what you expected, your Python version, and the smallest YAML or sound file that shows it.

Do not open an issue for a vulnerability. [SECURITY.md](SECURITY.md) says how to report one and what counts.

## Licence

The code, the skills and the documentation are under the [MIT licence](LICENSE), and contributions are accepted under the same licence. The film artwork in `docs/` is not: see [NOTICE](NOTICE).
