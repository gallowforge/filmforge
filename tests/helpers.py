"""Shared helpers for the tests: synthetic audio with known beats, temporary folders, tool imports."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import wave
from contextlib import contextmanager

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOLS = os.path.join(ROOT, "tools")
EXAMPLE = os.path.join(ROOT, "examples", "the-lantern-moth")
FIXTURES = os.path.join(HERE, "fixtures")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


@contextmanager
def tmpdir():
    d = tempfile.mkdtemp(prefix="forge-test-")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def said(call, *args, **kw):
    """Run a tool's function and return (what it returned, or its exit code when it stopped the program; stdout;
    stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = call(*args, **kw)
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


@contextmanager
def environment(**values):
    """Set environment variables for a moment; None removes one."""
    before = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        yield
    finally:
        for k, v in before.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def write(folder, name, text=""):
    """Write a small text file, folders included, and return its path."""
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def write_wav(path, x, sr=22050):
    x = np.clip(x / (np.abs(x).max() + 1e-9) * 0.9, -1, 1)
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path


def click_track(path, bpm=100.0, dur=30.0, sr=22050, accent=4, silence=None, change_at=None, seed=0, lead=0.0):
    """Clicks on every beat (beat one of each bar louder, with a low thump), optional silence span and a timbre
    change (a sustained chord enters) at change_at. The first click is `lead` seconds in. Returns the true beat
    times."""
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    x = np.zeros(n)
    t = np.arange(n) / sr
    period = 60.0 / bpm
    beats = []
    k = 0
    while lead + k * period < dur - 0.05:
        tb = lead + k * period
        if not (silence and silence[0] <= tb < silence[1]):
            i = int(round(tb * sr))
            m = min(n - i, int(0.05 * sr))
            env = np.exp(-np.arange(m) / (0.004 * sr))
            amp = 1.0 if k % accent == 0 else 0.5
            x[i:i + m] += amp * rng.standard_normal(m) * env
            if k % accent == 0:
                mm = min(n - i, int(0.25 * sr))
                x[i:i + mm] += 0.8 * np.sin(2 * np.pi * 55 * np.arange(mm) / sr) * np.exp(-np.arange(mm) / (0.08 * sr))
            beats.append(tb)
        k += 1
    if change_at is not None:
        pad = sum(0.08 * np.sin(2 * np.pi * f * t) for f in (220.0, 277.2, 329.6))
        x += np.where(t >= change_at, pad, 0.0)
    if silence:
        x[(t >= silence[0]) & (t < silence[1])] = 0.0
    write_wav(path, x, sr)
    return beats


def plucked_track(path, bpm=90.0, dur=40.0, sr=22050, meter=4, jitter_ms=0.0, noise_db=-50.0, lead=0.5, seed=0):
    """A small band with a known pulse: a plucked chord on every beat (4 ms attack; beat one of each bar adds a
    low note), a soft pluck on every off-beat, a held pad under everything and a white-noise floor. With
    jitter_ms, every beat is played early or late by a random amount, as a player would. The first beat is
    `lead` seconds in. Returns the true beat times."""
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    x = np.zeros(n)
    t = np.arange(n) / sr
    period = 60.0 / bpm
    chords = [(220.0, 277.18, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (196.0, 246.94, 293.66)]

    def pluck(at, freqs, amp, decay):
        i = int(round(at * sr))
        m = min(n - i, int(1.2 * sr))
        if m <= 0:
            return
        k = np.arange(m)
        env = np.minimum(1.0, k / (0.004 * sr)) * np.exp(-k / (decay * sr))
        x[i:i + m] += amp * env * sum(np.sin(2 * np.pi * f * h * k / sr) / h for f in freqs for h in (1, 2, 3))

    beats = []
    k = 0
    while lead + k * period < dur - 0.3:
        tb = lead + k * period + (rng.normal(0.0, jitter_ms / 1000.0) if jitter_ms else 0.0)
        chord = chords[(k // meter) % len(chords)]
        pluck(tb, chord, 0.5, 0.18)
        if k % meter == 0:
            pluck(tb, (chord[0] / 4,), 1.2, 0.30)
        pluck(tb + period / 2, (chord[2] * 2,), 0.18, 0.08)
        beats.append(tb)
        k += 1
    x += 0.04 * sum(np.sin(2 * np.pi * f * t) for f in (110.0, 164.81))
    x /= np.abs(x).max()
    x += 10 ** (noise_db / 20.0) * rng.standard_normal(n)
    write_wav(path, x, sr)
    return beats


def copy_example(dst):
    """A writable copy of the worked example (without generated audio or outputs)."""
    target = os.path.join(dst, "film")
    shutil.copytree(EXAMPLE, target, ignore=shutil.ignore_patterns("out", "*.wav", "__pycache__", "MANIFEST.sha256",
                                                                   "manifest.json"))
    return target


def paint_stand_ins(folder, faults=True):
    """Six flat stand-in paintings for the example's shots (the repository holds no generated images). With faults:
    s02 carries a band of warm gold before the lamp is lit, and s04 sits well over two stops under s03."""
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    night, dawn = (20, 27, 38), (233, 160, 122)
    cols = {"s01": night, "s02": (26, 34, 48), "s03": (40, 48, 60), "s04": (40, 48, 60), "s05": (28, 34, 46), "s06": dawn}
    names = {"s01": "s01_dead_lighthouse", "s02": "s02_last_match", "s03": "s03_moth_on_finger",
             "s04": "s04_opens_her_hands", "s05": "s05_the_beam", "s06": "s06_dawn"}
    for sid, c in cols.items():
        im = Image.new("RGB", (640, 360), c)
        if faults and sid == "s02":
            im.paste((242, 192, 64), (0, 0, 640, 30))                   # about 8% warm gold
        if faults and sid == "s04":
            im = Image.new("RGB", (640, 360), (9, 11, 14))
        im.save(os.path.join(folder, names[sid] + ".png"))
    return folder
