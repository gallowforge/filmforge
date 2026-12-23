# The Lantern Moth (worked example)

A fictional 36-second painted film in six shots, written through every stage of the method up to the paint gate.
On a black winter coast, a lighthouse girl whose great lamp has died gives away the only warm thing she has, a moth
made of embers, to bring a lost boat home.

It is all text: the plan, the prompts and the decisions. That is the part of a film the technique controls, and the
part every tool checks. There are no paintings and no music in it.

## What is here

| File | Stage | What it is |
| --- | --- | --- |
| `production.yaml` | director | the state file: credits, spends, stage, gates passed, decisions |
| `story-bible.md`, `screenplay.md` | story | premise, the six engines, characters, colour script; the timed screenplay |
| `shotlist.yaml` | story, score, motion | six shots, retimed onto the score (`cut:` says what each cut landed on), each with its `motion` plan |
| `style-lock.yaml` | style | one model, one look, the avoid tail, the twelve-slot prompt grammar |
| `continuity.yaml` | paint | handles, anchors, the moth's scale lock, the lantern's span, the soot, the colour script, the no-gold rule |
| `score-brief.md`, `intent.yaml` | score | the music brief and the shape the story wants from it |
| `stand_in_score.py` | score | writes a stand-in for the score: a test signal with the brief's tempo, silence and hit, so the score tools can be run |
| `prompts/` | paint | one prompt per shot, in the grammar (s03 is missing its scale lock on purpose) |
| `qa.yaml` | frame QA | the decision format: accept, fix in post with the exact call, or repaint with the root cause and the corrected prompt |
| `archive-required.txt` | deliver | what the pre-production pack must hold before a credit is spent on paintings |

## Run the tools on it

From this folder:

```bash
T=../../tools
python3 $T/production.py status production.yaml                  # where the film stands, and the one next action
python3 $T/shotlist.py validate shotlist.yaml --ledger continuity.yaml
python3 $T/budget.py shotlist.yaml --production production.yaml  # 39.08 credits planned of 66.50 spendable
python3 $T/ledger.py prompts continuity.yaml --prompts prompts --style style-lock.yaml --shotlist shotlist.yaml
python3 $T/archive.py build . --require archive-required.txt     # hash the pack and prove it complete
```

The film stands at the paint gate, stopped by the one prompt that lost a lock:

```console
$ python3 ../../tools/production.py gate --production production.yaml
[ ] every prompt passes the lint (1 error in 6 prompts)
      do: forge-painter: python3 scripts/ledger.py prompts continuity.yaml --prompts prompts --style style-lock.yaml --shotlist shotlist.yaml
[ ] every painting exists (0/6)
      do: forge-painter: paint the rest in batches of four
[x] every painting has a QA verdict
[ ] no repaint is outstanding (s03)
      do: forge-painter: repaint with the corrected prompt from qa.yaml, then QA again
[ ] every code fix is applied (s02, s04)
      do: forge-motion: apply the fixes named in qa.yaml (module + parameters), then set fix.done: true
gate 'paint': FAIL
```

## Run the score stage on a stand-in

The repository ships no audio. `stand_in_score.py` synthesises a test signal from the numbers in `score-brief.md`
(120 BPM, silence from 23.5 s, one hit at 24.0 s), so the score tools have something to measure. It is not music.
The tools find the brief's numbers again, every cut lands on the music, and the score gate passes:

```console
$ python3 stand_in_score.py score/score.wav
wrote score/score.wav: 40 s, 120 BPM, silence 23.5 to 24.0 s, the hit at 24.0 s
$ python3 ../../tools/beatmap.py score/score.wav --shotlist shotlist.yaml --end 36.1667 \
    --intent intent.yaml --json score/beatmap.json | tail -3
  hit wanted at 24.00s -> nearest 23.999s (-1 ms)

wrote score/beatmap.json
$ python3 ../../tools/shotlist.py stats shotlist.yaml --beatmap score/beatmap.json | tail -9
score: score.wav 0:40.0, film starts at 0.00s of the score; the score covers 100% of the film
cuts on the music: 5/5 within 60 ms  (phrase 2, hit 1, downbeat 2)
cut after      at  lands on  offset
---------  ------  --------  ------
s01         6.000  downbeat   +1 ms
s02        12.000  phrase     -1 ms
s03        18.000  hit        -1 ms
s04        24.000  phrase     +1 ms
s05        30.000  downbeat   -1 ms
$ python3 ../../tools/production.py gate score --production production.yaml
[x] music brief exists (score-brief.md)
[x] the score exists (score/score.wav)
[x] the score is measured (score/beatmap.json)
[x] the beatmap holds a cut plan
[x] every shot is retimed to the music
gate 'score': PASS
```

## The next actions, in order (what the director would do)

1. Put QA's corrected prompt into `prompts/s03.md`; the lint passes.
2. Paint in batches of four, each judged at full size against the sheets before the next.
3. Apply the fixes in post that QA wrote for s02 and s04, re-measure with `ledger.py palette`, set `done: true`.
4. The paint gate passes; `production.py advance` moves the film to motion.
