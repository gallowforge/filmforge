# Changelog

Every release, newest first. Versions follow [Semantic Versioning](https://semver.org/).

## 2.2.0 (2026-12-24)

New for anyone who works on the tools: `make mutation`. No earlier version had it. It changes the tools and runs the tests on the changed code, so on your own machine it runs only inside a sandbox (Linux with bubblewrap) and refuses to start without one.

### Added

- [CONTRIBUTING.md](CONTRIBUTING.md): how to set up a clone, where things are, what each test suite needs, what CI runs and what a change needs before it is merged.
- The tools are mutation-tested. `make mutation` changes them one small step at a time and runs the tests against every change; [docs/mutation-testing.md](docs/mutation-testing.md) has the scope, the score and the reason for every change the tests do not catch. A workflow runs it once a week and on request, and fails if the score drops. Because a changed tool can delete files, the tests run only inside a bubblewrap sandbox on your own machine, and `make sandbox-check` proves that it holds.
- The test suite grew from 56 tests to 206, written against the changes the first mutation run let through: every price, gate, finding and cut plan worked by hand, the beat tracker's parts one by one, the module the tools share, and what the installer must leave alone.

- `archive.py` names the symbolic links it passes by, in `build`, `verify` and `compare`. What is archived has not changed: links never were, and nothing said so.

### Changed

- `budget.reserve_pct` in `production.yaml` is now the reserve everywhere. `budget.py --production` ignored it and used the price table's, and `production.py` showed 5% in `status` and `spend` when the key was missing, while its story gate used the price table's. The order is `--reserve` on the command line, then the production, then the price table, then 5%.
- The installers replace or remove a folder only if it is directly inside the skills folder, is not a link, and carries the installer's marker. The marker alone used to be enough.

### Fixed

- `shotlist.py validate` stopped with a traceback on the two mistakes it is there to report: a duration that is not a number, such as `dur: 4s`, and a file that is not a shot list at all.
- `shotlist.py stats` stopped with a traceback on a list with characters or narration and no durations yet.
- `budget.py`, `shotlist.py stats`, `shotlist.py retime` and `beatmap.py --shotlist` stopped with a traceback, or with a message from Python, on a duration that is not a number. They now name the shot in the words `validate` uses.
- `beatmap.py` said only that no cut plan fits when a shot has no length. It now names the shot.
- Beat tracker: a file that ends in the middle of a tone got a false attack at its very end, at full strength, and with it false beats and a false hit. It is now read like the same file faded out.
- The findings of `ledger.py check`, and the shots `shotlist.py validate` misses in the ledger, came in another order on every run. They now keep the order of the files.
- A time just under a full minute printed as `0:60.0`. It is now `1:00.0`.
- The newest version of a painting is used when the first one has no number: with `s04.png` and `s04-v2.png` in the folder, the tools picked `s04.png`.
- `archive.py build --require` counted an indented comment in the list of required files as one more required file that is there.
- `archive.py verify` stopped with a traceback on a damaged line in `MANIFEST.sha256`. It now reports the manifest as changed, or names the line.
- `archive.py verify` on a pack without its `manifest.json` added "the build recorded missing deliverables", though there was no record to read it from.
- An empty `budget:` or `stages:` key in `production.yaml` stopped `production.py`, and an empty `budget:` stopped `budget.py`, with a traceback. An empty key now means the same as a missing one.
- `install.py` stopped with a traceback when a `forge-*` entry in the skills folder was a dead link, or a link to a folder with the marker. It now leaves the link alone and says so.
- The score skill's reference said that `tempo.bpm` comes from the median beat interval. It is the median slope of beat time against beat number.

## 2.1.0 (2026-12-24)

### Added

- `make verify` runs everything CI runs except the external link check: the docs check, the lints, every tool's `--help`, the tests under pytest and under the plain runner, and both installers.
- Another provider or plan: a production can name its own price table. The order is `--prices FILE` on the command line, then `budget.prices` in `production.yaml`, then the `FORGE_PRICES` environment variable, then the table that ships. The unit is whatever you are billed in.
- `tests/beat_accuracy.py` measures the beat tracker on synthetic signals of known tempo and prints tempo error, beat F-measure, timing error and bar phase. Nine new tests hold the tracker to those numbers.
- `examples/the-lantern-moth/stand_in_score.py` writes a test signal with the tempo, the silence and the hit the example's brief asks for, so the score stage runs from end to end with no music model.
- Every terminal session in the README, the example's README and `docs/method.md` is run again by the tests and compared with what the page prints.
- `scripts/install_check.sh` proves both installers in an empty home folder: nine skills in, the tools run from the installed copy, a folder the installer did not make is left alone, and the uninstall leaves nothing.
- A 4K master command for the software encoder (libx265) that runs on any machine, beside the VAAPI one.
- `SECURITY.md`, this changelog, `.editorconfig` and a `Makefile`.

### Changed

- The README is rebuilt around real output. Its images are one terminal session and one pipeline diagram, drawn from what the tools print by `make shots`.
- The brief gate no longer passes on an untouched template. A placeholder such as `<Title>` counts as empty, and the template's credit ceiling starts at 0.
- Findings from the prompt lint and the shot list check wrap at 88 columns with a hanging indent.
- The tools need Python 3.10 or newer (was 3.9). CI tests Python 3.10 with the oldest dependencies `requirements.txt` allows and Python 3.15 with the newest.
- The price table that ships says plainly that it is one provider's prices, kept as a worked example.

### Fixed

- Beat tracker, tempo: the reported tempo was rounded to the analysis hop, up to 1% off. It is now the slope of beat time against beat number, within 0.03% on the benchmark.
- Beat tracker, beats: no beat is placed after the last note or on a cut-off ending, and none in a noisy lead-in before the music starts.
- Beat tracker, bars: beat one was a beat late at 56 and 60 BPM. Beat strength is now read as the peak near each beat.
- Beat tracker, hits: a hit after a silence could be dropped by a tie in the ranking.
- A trailing silence could end after the end of the file.
- The list of other possible tempi could name the same tempo twice.
- Text in the contact sheet and the beat map now uses the first font of the preference list that is installed, not the first one found on disk.

## 2.0.0 (2026-11-09)

- The technique as nine Claude Code skills: director, story, style lock, score, painter, frame QA, motion, sound and deliver.
- Seven command-line tools that check the work at every gate: `production.py`, `budget.py`, `shotlist.py`, `beatmap.py`, `ledger.py`, `contact_sheet.py` and `archive.py`.
- The Lantern Moth, a worked example in text.
- Tests, CI and two installers (`install.sh`, `install.py`).
