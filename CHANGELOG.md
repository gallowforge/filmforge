# Changelog

Every release, newest first. Versions follow [Semantic Versioning](https://semver.org/).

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
