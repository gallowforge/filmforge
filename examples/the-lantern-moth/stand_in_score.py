#!/usr/bin/env python3
"""stand_in_score.py: write a stand-in for this film's score, so the score tools have something to measure.

  python3 stand_in_score.py score/score.wav

The repository ships no audio. This synthesises 40 seconds built from the numbers in score-brief.md, and nothing
else: 120 BPM in 4/4, a drone with one low pulse a bar until 0:12, plucked notes on the eighths until 0:23.5,
half a second of complete silence, one deep hit at 0:24 with a pulse on every beat after it, and a chord fading
from 0:36 to 0:40. It is a test signal with the brief's structure, not music. Needs numpy.
"""
import os
import sys
import wave

import numpy as np

SR, LENGTH, BEAT = 22050, 40.0, 0.5              # 120 BPM
CHORD = (220.0, 261.63, 329.63)                  # A minor
MAJOR = (220.0, 277.18, 329.63)                  # A major, after the lamp lights


def main(path):
    n = int(LENGTH * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)

    def note(at, freqs, amp, decay):
        i = int(round(at * SR))
        k = np.arange(min(n - i, int(4 * decay * SR)))
        env = np.minimum(1.0, k / (0.004 * SR)) * np.exp(-k / (decay * SR))
        x[i:i + len(k)] += amp * env * sum(np.sin(2 * np.pi * f * h * k / SR) / h for f in freqs for h in (1, 2, 3))

    for bar in np.arange(0.0, 23.0, 4 * BEAT):                       # the dark, then the choice: a pulse a bar
        note(bar, (55.0,), 0.5, 0.30)
    for k, at in enumerate(np.arange(12.0, 23.25, BEAT / 2)):        # the choice: plucked eighths
        note(at, (CHORD[k % 3] * 2,), 0.22 if k % 2 else 0.34, 0.12)
    note(24.0, (55.0, 110.0), 1.4, 0.60)                             # the one hit: the lamp
    for k, at in enumerate(np.arange(24.0, 36.0, BEAT)):             # the light: a pulse on every beat
        note(at, MAJOR, 0.50 if k % 4 else 0.75, 0.20)
    x += 0.05 * (np.sin(2 * np.pi * 55.0 * t) + np.sin(2 * np.pi * 110.0 * t)) * (t < 23.5)      # the drone
    x += 0.10 * sum(np.sin(2 * np.pi * f * t) for f in MAJOR) * (t >= 24.0) * np.clip((40.0 - t) / 4.0, 0, 1)
    x[(t >= 23.5) & (t < 24.0)] = 0.0                                # the held breath
    x = 0.9 * x / np.abs(x).max()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    print(f"wrote {path}: {LENGTH:.0f} s, 120 BPM, silence 23.5 to 24.0 s, the hit at 24.0 s")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    main(sys.argv[1])
