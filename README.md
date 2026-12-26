# filmforge

The technique for making painted films with AI image and video models, written as nine Claude Code skills and held in place by seven small tools that price, check and measure every stage.

[![CI](https://github.com/gallowforge/filmforge/actions/workflows/ci.yml/badge.svg)](https://github.com/gallowforge/filmforge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/tag/gallowforge/filmforge?label=release&sort=semver)](https://github.com/gallowforge/filmforge/tags)
[![Licence](https://img.shields.io/github/license/gallowforge/filmforge)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/hero-dark.webp">
  <img src="docs/readme/hero-light.webp" alt="A terminal session on the worked example. The shot list validates with no problems. The budget fits, with 27.42 credits to spare. The prompt lint reports one error: shot s03 is missing the moth's scale lock. A spend of 2.75 credits for s03 is refused because the prompts do not pass the lint. The archive tool hashes 18 files, finds 10 of 10 required deliverables and reports the pack complete." width="840">
</picture>

<p align="center"><a href="#quickstart">Quickstart</a> &nbsp;·&nbsp; <a href="#how-it-works">How it works</a> &nbsp;·&nbsp; <a href="docs/method.md">The method in full</a> &nbsp;·&nbsp; <a href="examples/the-lantern-moth">The worked example</a> &nbsp;·&nbsp; <a href="#how-it-is-tested">How it is tested</a></p>

## The problem

A film made with image and video models fails in the same few ways. The credits run out before the story is finished, because nothing was priced. A hood changes colour between two shots and a creature shrinks to a speck, because every prompt was written fresh. The cuts ignore the music. And at the end nobody can say whether the folder holds everything.

filmforge is the answer written down as rules, and every rule has a check that runs before the money moves. The story is priced before anything is generated. One look is locked and checked word for word in every prompt. The score is measured and the cuts are placed on it. Every deliverable is verified, and the finished folder is hashed so anyone can prove it complete later. The skills tell Claude Code how to run each stage; the tools are plain Python command lines that answer yes or no.

The repository keeps the method, not the pictures: it ships no generated image, audio or video. Every terminal session on this page is the tools running on [The Lantern Moth](examples/the-lantern-moth), a 36-second film in six shots written through every stage up to the paint gate. The tests run each session again and compare it with what this page prints.

## The film is priced before anything is generated

Every sheet, plate, painting and cue is priced against the credits, with a retake buffer per kind and a reserve that is never planned into. If the plan does not fit, `budget.py` prints the cheapest changes that make it fit, and exits with code 2.

```console
$ cd examples/the-lantern-moth
$ python3 ../../tools/budget.py shotlist.yaml --production production.yaml
The Lantern Moth: 6 shots, 0:36.2  (prices: prices.yaml)

item            kind      model                      qty  unit  base  retake  planned  stage
--------------  --------  ---------------------  -------  ----  ----  ------  -------  -----
sheet_girl      sheet     gpt-image-2.5-high-2k        1  2.75  2.75     50%     4.12  style
sheet_moth      sheet     gpt-image-2.5-high-2k        1  2.75  2.75     50%     4.12  style
plate_headland  plate     gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  style
score           music     elevenlabs-music-v2.5  1 x 40s  5.80  5.80      0%     5.80  score
s01             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint
s02             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint
s03             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint
s04             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint
s05             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint
s06             painting  gpt-image-2.5-high-2k        1  2.75  2.75     30%     3.58  paint

stage   base  with retakes
-----  -----  ------------
style   8.25         11.82
score   5.80          5.80
paint  16.50         21.45
total  30.55         39.08

tiers: full plan 39.08 (fits)   painted holds only 39.08 (fits)   must-haves only 39.08 (fits)
credits 70.00, reserve 5% -> spendable 66.50; spent so far 33.30, left 36.70
FITS: 27.42 credits to spare (room for 7 more paintings with retakes)
```

How the plan is priced: [the budget, in full](skills/forge-director/references/budget.md) and [the price table](config/prices.yaml).

## Every prompt is linted before it costs a credit

A prompt has twelve slots in a fixed order, so a missing one shows. `ledger.py prompts` checks each prompt against the style lock and the continuity ledger: the look sentence word for word, every character's handle and scale lock, every prop and state, the forbidden-colour clause, the avoid tail and the length. One of the example's six prompts lost a lock on purpose:

```console
$ cd examples/the-lantern-moth
$ python3 ../../tools/ledger.py prompts continuity.yaml --prompts prompts \
    --style style-lock.yaml --shotlist shotlist.yaml
ERROR   s03: moth's scale lock is missing ("its wingspan equals a child's open hand,
        never smaller than a palm and never larger than a face")
prompts (6 checked): 1 error(s), 0 warning(s)
$ python3 ../../tools/production.py spend 2.75 --item s03 --production production.yaml
REFUSED: the prompts do not pass the lint
  fix the gate first, or pass --force "reason" (the reason is logged)
```

That clause is the difference between a moth the size of a palm and a speck nobody can see. Caught here it costs nothing; caught in frame QA it costs a repaint. The spend is refused because no credit moves in a stage while its gate, or any earlier one, is failing.

How a prompt is built: [the grammar, slot by slot](skills/forge-style-lock/references/prompt-grammar.md) and [the example's six prompts](examples/the-lantern-moth/prompts).

## The score is measured, and the cuts land on it

The music comes before the edit. `beatmap.py` measures the score (tempo, beat grid, downbeats, onsets, hits, silences, phrases), then places every cut on it: each shot as close to its planned length as the music allows, each cut on a phrase, a silence, a hit, a downbeat or a beat, with the story's pinned moments as hard constraints.

The repository ships no audio, so the example has a stand-in: a test signal synthesised from the numbers in its [music brief](examples/the-lantern-moth/score-brief.md) (120 BPM, silence from 23.5 s, one hit at 24.0 s). The tools find those numbers again, and the cut plan lands on the cuts the shot list records:

```console
$ cd examples/the-lantern-moth
$ python3 stand_in_score.py score/score.wav
wrote score/score.wav: 40 s, 120 BPM, silence 23.5 to 24.0 s, the hit at 24.0 s
$ python3 ../../tools/beatmap.py score/score.wav --shotlist shotlist.yaml --end 36.1667 \
    --intent intent.yaml --json score/beatmap.json
score.wav: 0:40.0, 120.01 BPM (4/4, confidence 0.98; also possible [60.01, 80.01, 180.03])
  68 beats, 17 bars, 79 onsets, 5 hits, 2 silences, 5 phrases
  hits:     12.00s, 16.00s, 18.00s, 20.00s, 24.00s
  silences: 23.55-24.00s, 39.44-40.00s
phrase  start    end   secs  bars  level dB
------  -----  -----  -----  ----  --------  -------
P1       0.00  12.00  12.00   5.0     -36.1
P2      12.00  23.55  11.54   6.0     -32.2
P3      23.55  24.00   0.45   0.0     -99.2  silence
P4      24.00  39.44  15.44   6.0     -27.2
P5      39.44  40.00   0.56   0.0     -54.0  silence

cut plan (6 shots, 0.00-36.17s):
shot  start    end   dur  target  delta  cut on
----  -----  -----  ----  ------  -----  --------
s01    0.00   6.00  6.00    6.00  -0.00  downbeat
s02    6.00  12.00  6.00    6.00  +0.00  phrase
s03   12.00  18.00  6.00    6.00  +0.00  hit
s04   18.00  24.00  6.00    6.00  -0.00  silence
s05   24.00  30.00  6.00    6.00  +0.00  downbeat
s06   30.00  36.17  6.17    6.17  -0.00  end

intent: shape r=0.78  mean error=0.151  score=1.28
  hit wanted at 24.00s -> nearest 23.999s (-1 ms)

wrote score/beatmap.json
```

`beatmap.py` is a beat tracker written from scratch in NumPy, with no audio library under it: a log-mel spectral-flux onset curve, the tempo from its autocorrelation with a prior centred on a hint, the beats by dynamic programming (Ellis, 2007), each beat then moved to the true attack on a 1.5 ms envelope, downbeats from the bass, phrase boundaries from a Foote novelty curve on beat-synchronous features. A second dynamic program places the cuts. This is its measured accuracy on signals whose beat times are known exactly:

```console
$ python3 tests/beat_accuracy.py
beatmap.py on synthetic signals of known tempo (40 s each, beats right within 70 ms)

signal                            BPM   tempo     F  prec   rec   timing ms  bar
                                        error                    med    p90
----------------------------- -------  ------  ----  ----  ----  ----------  ---
clicks                         60-120   0.00%  1.00  1.00  1.00   1.3   2.0  8/8
plucked band, floor -50 dB     60-120   0.00%  1.00  1.00  1.00   1.2   2.5  8/8
the same, played 8 ms loose    60-120   0.02%  1.00  1.00  1.00   1.4   2.8  8/8
the same, floor -30 dB         60-120   0.03%  1.00  1.00  1.00  16.6  29.5  8/8
clicks, fast, no hint         140-180  50.00%  0.67  0.99  0.50   1.3   2.0  3/3
clicks, fast, --bpm-hint 160  140-180   0.00%  1.00  1.00  1.00   1.3   2.0  3/3
```

Inside an octave of the tempo hint the tempo is exact to a few hundredths of a percent and every beat is found. A loud noise floor costs timing (17 ms at the median, still inside one frame of a 24 fps film). A pulse faster than about 127 BPM is read at half tempo until `--bpm-hint` or `--bpm` says otherwise: every beat it reports is a real one, and it reports every second one. A bare steady tone has no attacks, so hits reported in one are only its own ripple and mean nothing. These are synthetic signals. They show the arithmetic is right; the tracker has not been scored on a benchmark of recorded music.

## One file says where the film stands

`production.yaml` holds the credits, every spend, the stage and the gates passed. `production.py status` reads it and names the one next action:

```console
$ python3 tools/production.py status examples/the-lantern-moth/production.yaml
The Lantern Moth  (stage: paint)

stage    status  skill
-------  ------  ------------------------------  -------
brief    passed  forge-director
story    passed  forge-story
style    passed  forge-style-lock
score    passed  forge-score
paint    open    forge-painter + forge-frame-qa  <- here
motion   open    forge-motion
sound    open    forge-sound
deliver  open    forge-deliver
retro    open    forge-director

credits: 70.00 available, 33.30 spent, 36.70 left (reserve 5% = 3.50); plan 39.08 (fits)
spent by stage: style 11.00, score 5.80, paint 16.50

gate 'paint':
  [ ] every prompt passes the lint (1 error in 6 prompts)
  [ ] every painting exists (0/6)
  [x] every painting has a QA verdict
  [ ] no repaint is outstanding (s03)
  [ ] every code fix is applied (s02, s04)

NEXT: [paint] every prompt passes the lint (1 error in 6 prompts): NO.
  do: forge-painter: python3 scripts/ledger.py prompts continuity.yaml --prompts prompts --style style-lock.yaml --shotlist shotlist.yaml
  skill: forge-painter + forge-frame-qa
```

## The finished folder proves itself

`archive.py build` hashes every file into a manifest in plain `sha256sum -c` format and reports COMPLETE only when everything on the required list is there. `verify` hashes it all again, today or any day later, and `compare` proves a backup byte for byte. A symbolic link is not archived: all three commands name the links they pass by, so copy the file itself into the folder if the pack has to hold it.

```console
$ cd examples/the-lantern-moth
$ python3 ../../tools/archive.py build . --require archive-required.txt
18 files, 40.1 KB hashed into ./MANIFEST.sha256
  required deliverables: 10/10 present
manifest digest ed69e4eb99a17662...  COMPLETE
$ python3 ../../tools/archive.py verify .
OK: 18 files checked, 0 missing, 0 changed, 0 not in the manifest
$ echo 'one more word' >> prompts/s01.md
$ python3 ../../tools/archive.py verify .
CHANGED  prompts/s01.md
FAIL: 18 files checked, 0 missing, 1 changed, 0 not in the manifest
```

## What is different

- **The rules are enforced by code, not by a prompt.** A skill can tell a model to check the budget; `production.py` refuses the spend. Each gate is a function that returns pass or fail with the one thing to fix, and it has tests.
- **The documentation is tested.** The hero image and the 12 terminal sessions in this README, the example's page and the method are run again by the test suite and compared character for character. A page cannot drift from what the tools print.
- **The measuring is written here, and measured.** The beat tracker is NumPy only, and its accuracy table above is printed by a script in the repository, not quoted from somewhere else.
- **Nothing leaves your machine.** No tool opens a network connection or holds an account. They read your YAML, audio and images and print an answer, so they work with any provider and any plan.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/pipeline-dark.svg">
  <img src="docs/readme/pipeline-light.svg" alt="The nine stages of a production in order: brief, story, style, score, paint, motion, sound, deliver, retro. A gate follows each stage. Credits are spent in style, score and paint, and in motion only when the plan has video." width="840">
</picture>

A production moves through nine stages. Each belongs to one skill and ends at a gate that `production.py gate` checks, and no credit is spent in a stage until every earlier gate has passed.

| Stage | Skill | The gate passes when | Checked with |
| --- | --- | --- | --- |
| brief | forge-director | title, format, credit ceiling and its approver, deliverables are set | `production.py` |
| story | forge-story | bible, screenplay and shot list exist; the shot list validates; the plan fits the credits minus the reserve | `shotlist.py`, `budget.py` |
| style | forge-style-lock | the style lock has its look and avoid tail; every character has a sheet; the ledger is consistent; sheets and proofs pass QA; signed off | `ledger.py` |
| score | forge-score | the brief and the score exist; the score is measured with a cut plan; every shot is retimed to the music | `beatmap.py`, `shotlist.py` |
| paint | forge-painter, forge-frame-qa | every prompt lints; every painting exists and has a verdict; no repaint is outstanding; every fix is applied; the colour checks pass | `ledger.py` |
| motion | forge-motion | every painted shot has a motion plan; the preview exists; signed off | `production.py` |
| sound | forge-sound | no narration line is too fast for its shot; the mix exists | `shotlist.py` |
| deliver | forge-deliver | the deliverables exist; the archive verifies and is complete; signed off | `archive.py` |
| retro | forge-director | the lessons are written | `production.py` |

[The stages, one by one](skills/forge-director/references/stages.md).

### The technique on one page

1. **Story before credits.** A premise becomes a story bible, a timed screenplay and a shot list built on six engines: one relationship, a flaw with a price, a choice that breaks your heart, a twist, a mirror, and one image used twice. Nothing is generated until the story works on paper.
2. **Price the whole film first.** Every sheet, plate, painting, cue and clip is priced against the credit ceiling, with a retake buffer per stage and a reserve that is never spent. If it doesn't fit, cut nice-to-haves, never the story's spine.
3. **One model, one setting, one look.** The model is chosen once per film. A single look sentence goes into every prompt unchanged, with the palette, the colour rules and the forbidden colours.
4. **Sheets before shots.** Every character gets a sheet with a scale bar, and every recurring place a plate, each proven in three real scenes before any shot is painted.
5. **Handles, never names.** Prompts describe people by a fixed handle and anchor ("the girl in the red knitted hood"). A model paints names as text, and named identities get refused.
6. **Twelve slots, every time.** Look, references, shot, subject and scale, moment, setting, light, colour, text area, continuity, locks, avoid. The order never changes, so a missing slot shows.
7. **Lint before you paint.** Every prompt is checked against the style lock and the continuity ledger: the look word for word, every anchor and scale lock, every prop and state, the forbidden-colour clause, the avoid tail and the length.
8. **Batches of four, judged at full size.** Each batch is read at 100% against the sheets before the next is painted, so a fault in batch one is fixed in the prompts of batch two.
9. **Fix in post before you repaint.** Colour, exposure, levels and framing are grades, not paintings. A repaint is for what post can't fix (scale, anatomy, identity), and only once its root cause and its corrected prompt are written down.
10. **When a result gets worse, take away.** Remove the last addition instead of adding more text. Describe what you want positively, and mention every attached reference in the prompt.
11. **Music first, then cut on it.** The score is briefed and measured before the edit (tempo, phrases, hits, silences), and every cut is planned onto it with the story's hits pinned.
12. **Paintings hold; life comes in post.** A painting is held like a film frame and given life in post: fog, particles, light, handwritten words. A five-second clip costs more than five paintings and rarely matches the shot beside it, so paid video is kept for the moments where motion is the story.
13. **Deliver everything, and prove it.** Master, posting copy at -14 LUFS, phone copy, stills and print, each checked for streams, loudness and sync, then an archive with a SHA-256 manifest anyone can re-verify.

The method in full, stage by stage with its rules and gates, is in [docs/method.md](docs/method.md).

### The nine skills

| Skill | What it does |
| --- | --- |
| [forge-director](skills/forge-director/SKILL.md) | Runs the production through its gates, keeps the state file and the credit ledger, prices the plan, and always names the one next action |
| [forge-story](skills/forge-story/SKILL.md) | Premise to story bible, timed screenplay and a shot list sized to the credits |
| [forge-style-lock](skills/forge-style-lock/SKILL.md) | One model and setting, one look, the palette and colour rules, character sheets with scale bars, the prompt grammar |
| [forge-score](skills/forge-score/SKILL.md) | The music brief, then the score measured, ranked against the story's shape and cut on |
| [forge-painter](skills/forge-painter/SKILL.md) | Every shot's prompt in the twelve slots with its continuity anchors, linted, painted in batches of four |
| [forge-frame-qa](skills/forge-frame-qa/SKILL.md) | Every painting at full size, scored on nine criteria: accept, fix in post, or repaint with the root cause and the corrected prompt |
| [forge-motion](skills/forge-motion/SKILL.md) | Each shot's life planned in post instead of credits, and when paid video is worth it |
| [forge-sound](skills/forge-sound/SKILL.md) | Narration timed in film time, sound design keyed to the shots, a mix to delivery loudness |
| [forge-deliver](skills/forge-deliver/SKILL.md) | Every deliverable with exact encode settings, checked, then the archive with its proof |

### The seven tools

They check, price and measure; they generate nothing. Each is one file in [`tools/`](tools) with `--help`, and they share one helper module, `forgekit.py`.

| Tool | What it answers |
| --- | --- |
| [`production.py`](tools/production.py) | Where does the film stand, does this gate pass, may this credit be spent, what is the one next action |
| [`budget.py`](tools/budget.py) | What does the plan cost, does it fit the credits, and what is the cheapest way to make it fit |
| [`shotlist.py`](tools/shotlist.py) | Is the shot list valid; how long is each scene and each character on screen; the shot list retimed onto the music, exact to the frame |
| [`beatmap.py`](tools/beatmap.py) | The score's tempo, beats, downbeats, hits, silences and phrases; where every cut should land; which take fits the story's shape |
| [`ledger.py`](tools/ledger.py) | Is the continuity ledger consistent; does every prompt carry its locks; do the paintings keep the palette, the exposure and the colour rules |
| [`contact_sheet.py`](tools/contact_sheet.py) | The QA sheet of every painting with its verdict, and crops at 100% for reading them |
| [`archive.py`](tools/archive.py) | Is the folder complete, has anything changed since, and is the backup a byte-exact copy |

## Quickstart

Requirements: Python 3.10 or newer with NumPy, Pillow and PyYAML; [Claude Code](https://claude.com/claude-code) to use the skills; ffmpeg only to read audio that is not a PCM WAV, and for the delivery encodes.

```bash
git clone https://github.com/gallowforge/filmforge.git && cd filmforge
python3 -m pip install -r requirements.txt     # numpy, Pillow, PyYAML
./install.sh                                   # the nine skills into ~/.claude/skills, each with its tools
```

Then, in Claude Code:

```text
use forge-director to start a production
```

The director asks for the credit ceiling, makes the production folder from [`templates/`](templates/) and starts the story. Each installed skill carries its own copy of the tools, the price table and the templates, so it runs from its own folder. `./install.sh --dest DIR` installs somewhere else, `./install.sh --uninstall` removes only the folders it made, and `python3 install.py` does the same copying with no shell (for Windows).

The tools need no Claude Code and no installation: they run from a clone, as in every session above. [docs/method.md](docs/method.md) is the same method written for people.

### Another provider, another plan

The skills name the image, video and music models the method was worked out on, and the price table that ships lists one provider's credit prices as an example. Neither is required: any image model that takes reference images works, and the tools only add and compare numbers. Write your own models and prices into a `prices.yaml` in the same format, in whatever unit you are billed in, and name it once in the film's `production.yaml` (`budget.prices`), on the command line (`--prices`) or in `FORGE_PRICES`. The example film again, on an invented provider billed in dollars, with a ceiling of 2 (the reports say "credits" for whatever the unit is):

```console
$ python3 tools/budget.py examples/the-lantern-moth/shotlist.yaml --credits 2 \
    --prices tests/fixtures/other_prices.yaml | tail -10
stage  base  with retakes
-----  ----  ------------
style  0.24          0.34
score  0.16          0.16
paint  0.48          0.60
total  0.88          1.10

tiers: full plan 1.10 (fits)   painted holds only 1.10 (fits)   must-haves only 1.10 (fits)
credits 2.00, reserve 10% -> spendable 1.80
FITS: 0.70 credits to spare (room for 7 more paintings with retakes)
```

## How it is tested

One command runs everything CI runs except the external link check: `make verify`. Beside the tools' three packages it needs pytest, shellcheck and Node (for markdownlint).

| Suite | Count | Command |
| --- | --- | --- |
| Tool tests: state file and gates, pricing, shot list, beat tracker, ledger and prompt lint, contact sheet, archive; what the installer leaves alone; and the terminal sessions in the documentation | 206 tests | `python3 -m pytest -q tests` |
| Of those, the beat tracker against signals of known tempo and beat times | 17 tests | `python3 -m pytest -q tests/test_beatmap.py` |
| Of those, every terminal session shown in the documentation, run again and compared | 2 tests over 13 sessions | `python3 -m pytest -q tests/test_readme_sessions.py` |
| All 206 tests again without pytest | 206 tests | `python3 tests/run_tests.py` |
| Docs: every relative link, anchor and image, the README images and their generator, size budgets, no machine paths or private addresses | 47 Markdown files | `python3 scripts/check_docs.py` |
| Installer: nine skills into a throwaway home folder, the tools run from there, and out again | 2 installers | `make install-check` |
| Lint: every Python file compiles, shellcheck, markdownlint | | `make lint` |
| External links (CI only) | | lychee |

CI runs the tests on Python 3.10 with the oldest versions of the dependencies that `requirements.txt` allows, and on Python 3.15 with the newest. `make shots` runs every documented session again, writes what it prints into the pages and redraws the two README images from it ([`docs/readme/src`](docs/readme/src)).

## Limits

- **It generates nothing.** The tools price, check and measure. The paintings, the score and any video come from your own access to image, music and video models, driven through the skills in Claude Code.
- **It ships no media.** The worked example is text, plus a stand-in score that is a test signal, not music.
- **The prices are an example.** The table that ships holds one provider's credit prices as they stood when each line was read. Check your own before a first spend.
- **The beat tracker is measured on synthetic signals only.** It assumes one tempo per file and four beats in a bar unless `--meter` says otherwise; a score that changes tempo is tracked at one. A pulse faster than about 127 BPM reads at half tempo until hinted. A note on the very first sample of a file is not seen as an onset, so that one beat is missed.
- **Loudness and mastering are commands, not tools.** The delivery loudness (EBU R128, -14 LUFS by a two-pass linear loudnorm) and the 4K HEVC master are exact ffmpeg commands in the deliver and sound skills. The tests do not run them. They were run by hand on Linux with ffmpeg 9.1, with the software encoder (libx265) and with a GPU encoder through VAAPI; other hardware encoders are named but not proven.
- **Motion is a written plan.** The motion vocabulary (fog, embers, light sweeps, handwritten words) is carried out in your own editor or compositor. The repository holds no renderer.
- **Platforms.** Proven: Linux on x86-64, Python 3.10 to 3.15. Not tested: macOS and Windows. The tools are plain Python with no operating-system calls and `install.py` needs no shell, so they are expected to work there, but nothing in CI proves it; the session tests need bash and skip without it.

## Security, changelog, licence

Reporting a vulnerability: [SECURITY.md](SECURITY.md). What changed in each version: [CHANGELOG.md](CHANGELOG.md). Issues and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says how to set up a clone, run the tests and send a change.

MIT, see [LICENSE](LICENSE). The film artwork, frames, pages, music and stories shown in `docs/` are not covered by it: see [NOTICE](NOTICE).

Made by Ali Husain: [gallowforge.dev](https://gallowforge.dev).
