#!/usr/bin/env python3
"""beat_accuracy.py: measure beatmap.py against signals whose tempo and beat times are known.

  python3 tests/beat_accuracy.py

Every signal is synthesised here from a fixed seed, so the true beat times are exact and the table is the same on
every run. The measures are the usual ones for beat tracking:
  tempo    the worst error of the reported tempo, over the tempi of the row
  F        the beat F-measure: a reported beat is right when it is within 70 ms of a true one (mean over the row)
  timing   how far the reported beats sit from the true attacks (median and 90th centile, all tempi pooled)
  bar      in how many of the signals beat one of the bar was found
The last rows are the known limit: the tempo search is centred on --bpm-hint (90 by default), so a pulse faster
than about 127 BPM is read at half tempo until the hint or --bpm says otherwise.

This is a measurement on synthetic signals. It says the arithmetic is right; it is not a score on recorded music.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import click_track, plucked_track, tmpdir  # noqa: E402

import beatmap as B  # noqa: E402

TOLERANCE = 0.07                                   # seconds: the window of the standard beat F-measure
IN_RANGE = (60, 66, 72, 80, 90, 100, 110, 120)     # within an octave of the default hint
FAST = (140, 160, 180)
DUR = 40.0


def f_measure(found, truth, tol=TOLERANCE):
    """Each true beat may be matched by one reported beat within tol. Returns (F, precision, recall)."""
    found, truth = np.asarray(found, float), np.asarray(truth, float)
    if len(found) == 0 or len(truth) == 0:
        return 0.0, 0.0, 0.0
    used, hits = set(), 0
    for t in truth:
        j = int(np.argmin(np.abs(found - t)))
        if abs(found[j] - t) <= tol and j not in used:
            used.add(j)
            hits += 1
    p, r = hits / len(found), hits / len(truth)
    return (2 * p * r / (p + r) if p + r else 0.0), p, r


def measure(make, bpm, meter=4, **analyse_args):
    """Synthesise one signal, analyse it, compare with the truth."""
    with tmpdir() as d:
        path = os.path.join(d, "signal.wav")
        truth = np.array(make(path, bpm))
        an = B.analyse(path, meter=meter, **analyse_args)
    beats = np.array(an["beats"])
    f, p, r = f_measure(beats, truth)
    timing = np.array([np.min(np.abs(truth - b)) for b in beats]) if len(beats) else np.array([])
    bars = truth[::meter]
    down = np.array(an["downbeats"])
    bar_ok = bool(len(down)) and float(np.median([np.min(np.abs(bars - t)) for t in down])) <= TOLERANCE
    tempo = an["tempo"]["bpm"] or 0.0
    return dict(bpm=bpm, tempo=tempo, tempo_err=abs(tempo - bpm) / bpm, f=f, precision=p, recall=r, timing=timing,
                bar_ok=bar_ok)


SIGNALS = [
    ("clicks", IN_RANGE, lambda p, bpm: click_track(p, bpm=bpm, dur=DUR, lead=0.5), {}),
    ("plucked band, floor -50 dB", IN_RANGE, lambda p, bpm: plucked_track(p, bpm=bpm, dur=DUR, seed=bpm), {}),
    ("the same, played 8 ms loose", IN_RANGE,
     lambda p, bpm: plucked_track(p, bpm=bpm, dur=DUR, jitter_ms=8.0, seed=bpm), {}),
    ("the same, floor -30 dB", IN_RANGE,
     lambda p, bpm: plucked_track(p, bpm=bpm, dur=DUR, jitter_ms=8.0, noise_db=-30.0, seed=bpm), {}),
    ("clicks, fast, no hint", FAST, lambda p, bpm: click_track(p, bpm=bpm, dur=DUR, lead=0.5), {}),
    ("clicks, fast, --bpm-hint 160", FAST, lambda p, bpm: click_track(p, bpm=bpm, dur=DUR, lead=0.5),
     {"bpm_hint": 160.0}),
]


def run():
    rows = []
    for name, tempi, make, args in SIGNALS:
        res = [measure(make, bpm, **args) for bpm in tempi]
        timing = np.concatenate([r["timing"] for r in res]) * 1000.0
        rows.append(dict(name=name, tempi=f"{tempi[0]}-{tempi[-1]}", n=len(res),
                         tempo_err=max(r["tempo_err"] for r in res), f=float(np.mean([r["f"] for r in res])),
                         precision=float(np.mean([r["precision"] for r in res])),
                         recall=float(np.mean([r["recall"] for r in res])),
                         median_ms=float(np.median(timing)), p90_ms=float(np.percentile(timing, 90)),
                         bars=sum(r["bar_ok"] for r in res)))
    return rows


def main():
    rows = run()
    print(f"beatmap.py on synthetic signals of known tempo ({DUR:.0f} s each, beats right within {TOLERANCE * 1000:.0f} ms)")
    print()
    print(f"{'signal':<29} {'BPM':>7}  {'tempo':>6}  {'F':>4}  {'prec':>4}  {'rec':>4}  {'timing ms':>10}  {'bar':>3}")
    print(f"{'':<29} {'':>7}  {'error':>6}  {'':>4}  {'':>4}  {'':>4}  {'med    p90':>10}")
    print("-" * 29 + " " + "-" * 7 + "  " + "-" * 6 + "  ----  ----  ----  " + "-" * 10 + "  ---")
    for r in rows:
        print(f"{r['name']:<29} {r['tempi']:>7}  {r['tempo_err'] * 100:5.2f}%  {r['f']:4.2f}  {r['precision']:4.2f}  "
              f"{r['recall']:4.2f}  {r['median_ms']:4.1f}  {r['p90_ms']:4.1f}  {r['bars']}/{r['n']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
