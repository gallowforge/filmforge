"""The parts of beatmap.py one by one: small inputs whose answers are worked by hand, a cut planner that is checked
against every possible plan, and whole analyses held to a record.

  python3 tests/test_beatmap_units.py --record     # write tests/fixtures/analyses.json again

Record again only when a change to the tracker is meant to move its numbers, and read the difference first.
"""
import itertools
import json
import os
import struct
import subprocess
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import EXAMPLE, FIXTURES, click_track, plucked_track, said, tmpdir, write, write_wav  # noqa: E402

import beatmap as B  # noqa: E402

RECORD = os.path.join(FIXTURES, "analyses.json")


def _near(a, b, tol=1e-9):
    return np.shape(a) == np.shape(b) and np.allclose(a, b, rtol=0, atol=tol)


# ---- reading audio -----------------------------------------------------------------------------------------------------

def test_resampling_by_hand():
    a = np.array([0.0, 1.0, 2.0, 3.0])
    assert B._resample(a, 8, 8) is a
    assert _near(B._resample(a, 2, 4), [0, 0.5, 1, 1.5, 2, 2.5, 3, 3])              # twice the points, the last one held
    assert _near(B._resample(np.array([1.0, 3, 5, 7]), 4, 2), [0.5, 4])             # pairs averaged first, then every other
    assert _near(B._resample(np.arange(6.0), 3, 2), [0, 1, 2.5, 4])                 # 1.5 rounds up: a mean of two


def _wav(path, width, channels, rate, raw):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(raw)
    return path


def test_every_width_of_pcm():
    with tmpdir() as d:
        p = os.path.join(d, "a.wav")
        assert _near(B.read_wav(_wav(p, 1, 1, 100, bytes([0, 64, 128, 255])), 100), [-1, -0.5, 0, 127 / 128])
        assert _near(B.read_wav(_wav(p, 2, 1, 100, struct.pack("<4h", -32768, -1, 0, 16384)), 100), [-1, -1 / 32768, 0, 0.5])
        three = b"".join(v.to_bytes(3, "little", signed=True) for v in (-(1 << 23), -1, 0, 0x123456, (1 << 23) - 1))
        assert _near(B.read_wav(_wav(p, 3, 1, 100, three), 100),
                     [-1, -1 / (1 << 23), 0, 0x123456 / (1 << 23), ((1 << 23) - 1) / (1 << 23)], 1e-15)
        assert _near(B.read_wav(_wav(p, 4, 1, 100, struct.pack("<3i", -(1 << 31), 1 << 30, 1)), 100), [-1, 0.5, 2.0 ** -31], 1e-15)
        stereo = struct.pack("<4h", 16384, 0, -16384, -32768)
        assert _near(B.read_wav(_wav(p, 2, 2, 100, stereo), 100), [0.25, -0.75])      # the mean of the two channels
        assert _near(B.read_wav(_wav(p, 2, 1, 50, struct.pack("<2h", 0, 16384)), 100), [0, 0.25, 0.5, 0.5])
        assert len(B.read_wav(_wav(p, 2, 1, 44100, bytes(8820)))) == 2205             # 22,050 a second unless told


def test_other_formats_go_through_ffmpeg():
    calls = []

    def ffmpeg(args, **kw):
        calls.append(args)
        assert kw == dict(capture_output=True, check=True)
        return subprocess.CompletedProcess(args, 0, stdout=np.array([0.5, -0.25], np.float32).tobytes())

    def absent(args, **kw):
        raise FileNotFoundError

    def broken(args, **kw):
        raise subprocess.CalledProcessError(1, args, stderr=b" bad \xff" + b"x" * 400)
    real = subprocess.run
    with tmpdir() as d:
        mp3 = write(d, "a.mp3", "not really")
        wav = write(d, "b.WAV", "RIFF nonsense")
        tone = write_wav(os.path.join(d, "c.wav"), np.ones(50))
        five = write(d, "d.wav")
        with open(five, "wb") as f:                                                # a 40-bit PCM file
            f.write(b"RIFF" + struct.pack("<I", 46) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 100, 500, 5, 40)
                    + b"data" + struct.pack("<I", 10) + bytes(10))
        try:
            subprocess.run = ffmpeg
            for path in (mp3, wav, five):
                assert _near(B.decode(path, 100), [0.5, -0.25])
                assert calls.pop() == ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "100", "-f", "f32le", "-"]
            assert len(B.decode(tone)) == 50 and calls == []                       # a PCM WAV needs no ffmpeg
            subprocess.run = absent
            assert said(B.decode, mp3) == (1, "", "error: ffmpeg is needed to read this file (or convert it to a PCM WAV first)\n")
            subprocess.run = broken
            code, _, err = said(B.decode, mp3)
            assert code == 1 and err == f"error: ffmpeg could not read {mp3}: bad \ufffd" + "x" * 295 + "\n", err
        finally:
            subprocess.run = real
        assert said(B.decode, os.path.join(d, "no.wav")) == (1, "", f"error: audio file not found: {d}/no.wav\n")


# ---- the features ------------------------------------------------------------------------------------------------------

def test_the_mel_bands():
    """Forty triangles evenly spaced in mel between 30 Hz (47.29 mel) and 8 kHz (2840.02 mel): one step is 68.115 mel."""
    fb, centres = B.mel_bank()
    assert fb.shape == (40, 1025) and centres.shape == (40,)
    edges = 700 * (10 ** ((47.294 + 68.1153 * np.arange(42)) / 2595) - 1)
    assert np.allclose(centres, edges[1:-1], rtol=1e-3)
    mel = 2595 * np.log10(1 + centres / 700)
    first, last = (2595 * np.log10(1 + hz / 700) for hz in (30, 8000))
    assert _near(mel, first + (last - first) * np.arange(1, 41) / 41, 1e-6)
    hz = np.arange(1025) * 22050 / 2048
    for i in (0, 7, 20, 39):
        lo, c, hi = edges[i:i + 3]
        want = np.interp(hz, [lo, c, hi], [0, 1, 0])
        assert np.abs(fb[i] - want).max() < 0.02, i
        assert fb[i].min() == 0


def test_the_level_and_the_flux_of_a_step():
    """Silence, then a steady tone: the level is the tone's RMS, and the only flux is where it starts."""
    n = 256 * 60
    t = np.arange(n) / B.SR
    x = np.where(np.arange(n) >= 256 * 30, 0.5 * np.sin(2 * np.pi * 1000 * t), 0.0)
    f = B.features(x)
    assert f["n"] == 61 and f["mel_db"].shape == (61, 40) and len(f["flux"]) == len(f["bass"]) == 61
    # frame 27 is the first to reach the tone, and from frame 34 on every window is full of it; the last four frames see
    # the mirrored end of the file
    assert abs(f["rms_db"][45] - 20 * np.log10(0.5 / np.sqrt(2))) < 0.02 and f["rms_db"][10] < -115
    assert f["flux"][0] == 0 and np.all(f["flux"][:27] == 0) and 24 < f["flux"][27] < 25.5
    assert f["flux"][34:57].max() < 0.01 and f["flux"].min() >= 0
    assert abs(f["mel_db"].max() - f["mel_db"].min() - 80) < 1e-3                    # 80 dB of range is kept
    low = B.features(np.where(np.arange(n) >= 256 * 30, 0.5 * np.sin(2 * np.pi * 100 * t), 0.0))
    assert low["bass"][27] > 1.6 * low["flux"][27] and f["bass"][27] < 0.5 * f["flux"][27]
    # up to half a window there is nothing to mirror: the ends are padded with silence, and half of frame 0 is empty
    assert abs(B.features(np.ones(1024))["rms_db"][0] + 3.01) < 0.01 and abs(B.features(np.ones(1025))["rms_db"][0]) < 0.01
    assert B.features(np.zeros(1000))["n"] == 4                                     # shorter than half a window


def test_smoothing():
    x = np.array([0, 0, 4.0, 0, 0])
    assert B.smooth(x, 1.9) is x and B.smooth(x, 0) is x
    assert _near(B.smooth(x, 3), [0, 1, 2, 1, 0])                                   # a raised cosine: 1/4, 1/2, 1/4
    assert _near(B.smooth(x, 2), [0, 2, 2, 0, 0]) or _near(B.smooth(x, 2), [0, 0, 2, 2, 0])


# ---- tempo and beats ---------------------------------------------------------------------------------------------------

def _pulse(period, n=1800, first=20, pattern=(1.0,), width=1.0):
    """An onset curve with a narrow bump every `period` frames, its heights following `pattern`."""
    x = np.arange(n)
    out = np.zeros(n)
    for k, at in enumerate(np.arange(first, n - 5, period)):
        out += pattern[k % len(pattern)] * np.exp(-0.5 * ((x - at) / width) ** 2)
    return out


def test_the_tempo_of_a_bare_pulse():
    for period in (43.0, 51.68, 60.4, 77.25):
        bpm, conf, alts, rival = B.estimate_tempo(_pulse(period))
        assert abs(bpm - 60 * B.FPS / period) < 0.25, (period, bpm)
        assert 0.9 < conf <= 1.0
        assert [round(a / bpm, 1) for a in alts[:3] if a > bpm][:1] in ([2.0], [1.5]), alts
    assert B.estimate_tempo(np.zeros(1000)) == (None, 0.0, [], None)
    assert B.estimate_tempo(_pulse(50, n=344)) == (None, 0.0, [], None)             # under four seconds
    assert B.estimate_tempo(_pulse(50, n=345))[0] is not None


def _tempo_by_the_formula(curve, hint=90.0, lo=40.0, hi=220.0):
    """estimate_tempo written out again from its description, with the correlations summed one by one."""
    x = np.maximum(curve - B.smooth(curve, B.FPS), 0)
    n = len(x)
    ac = np.array([np.dot(x[:n - k], x[k:]) for k in range(n)]) / np.dot(x, x)

    def at(lag):
        return np.interp(lag, np.arange(n), ac) if lag < n - 1 else 0.0
    bpms = np.arange(lo, hi + 0.01, 0.25)
    score = np.array([sum(w * at(m * 60 * B.FPS / b) for w, m in ((1, 1), (0.5, 2), (0.25, 4))) for b in bpms])
    score = score * np.exp(-0.5 * np.log2(bpms / hint) ** 2)
    best = int(np.argmax(score))
    near = int(round(60 * B.FPS / bpms[best]))
    peak = max(range(max(1, near - 3), min(n - 1, near + 4)), key=lambda k: ac[k])
    a, b, c = np.polyfit([-1, 0, 1], ac[peak - 1:peak + 2], 2)
    bpm = 60 * B.FPS / (peak - b / (2 * a))
    others = np.where(np.abs(np.log(bpms / bpms[best])) > np.log(1.04), score, -1)
    rival = float(bpms[int(np.argmax(others))])
    alts = [round(bpm * m, 2) for m in (0.5, 2, 2 / 3, 1.5) if lo <= bpm * m <= hi]
    if all(abs(rival - a) > 0.01 * a for a in alts):
        alts.append(round(rival, 2))
    return bpm, 1 - np.median(score) / score[best], alts, rival if others.max() >= 0.95 * score[best] else None


def _same_tempo(curve, **args):
    want, got = _tempo_by_the_formula(curve, **args), B.estimate_tempo(curve, **args)
    assert abs(got[0] - want[0]) < 1e-3 and abs(got[1] - want[1]) < 1e-6 and _near(got[2], want[2], 0.011) and got[3] == want[3], (got, want)
    return got


def test_the_tempo_against_the_formula():
    """Loose, noisy and short pulses at tempi all over the range, every other one with a second pulse beside the first."""
    rng = np.random.default_rng(2)
    for k in range(40):
        n = int(rng.integers(360, 1500))
        curve = _pulse(float(rng.uniform(24, 125)), n=n, pattern=tuple(rng.uniform(0.2, 1, 4)), width=1.5) + 0.05 * rng.random(n)
        if k % 2:
            curve = curve + _pulse(float(rng.uniform(24, 125)), n=n, width=1.5)
        _same_tempo(curve, **({} if k % 3 else dict(hint=float(rng.uniform(60, 180)))))


def test_a_pulse_that_could_be_two_tempi_is_said_to_be():
    """An even pulse at 120, searched for around ever lower tempi: at some point 60 is as good an answer, and near that
    point, and only there, the other one is named."""
    curve = _pulse(B.FPS / 2)
    named = [_same_tempo(curve, hint=120 * 2 ** -x)[3] for x in np.linspace(0.3, 1.1, 33)]
    told = [r for r in named if r]
    assert 2 <= len(told) <= 8 and named[0] is None and named[-1] is None, named
    assert {round(r) for r in told} == {60, 120}, named


def test_the_beats_of_a_bare_pulse():
    for period, first in ((43, 20), (60, 300), (77, 5)):
        want = np.arange(first, 1795, period)
        got = B.track_beats(_pulse(period, first=first), 60 * B.FPS / period)
        assert got.tolist() == want.tolist(), (period, got[:4], got[-3:])
    # four beats missing: the grid carries on through the gap and lands on the next one
    assert B.track_beats(_pulse(50, first=0), 60 * B.FPS / 50).tolist() == list(range(0, 1795, 50))    # on the first frame
    gap = _pulse(50)
    gap[400:600] = 0
    assert B.track_beats(gap, 60 * B.FPS / 50).tolist() == list(range(20, 1795, 50))
    # a tempo that is a little off is pulled onto the notes
    assert B.track_beats(_pulse(50), 60 * B.FPS / 51).tolist() == list(range(20, 1795, 50))
    assert B.track_beats(np.zeros(500), 100).tolist() == [] and B.track_beats(_pulse(50, n=500, width=0.1) * 0 + 1, 100) is not None


def test_a_very_long_grid_is_thinned():
    assert abs(B.grid_tempo(np.arange(4000) * 0.5) - 120) < 1e-9
    assert B.grid_tempo(np.array([0, 0.5, 1.0, 2.0])) == 120.0
    # two beats almost together still count as two: ten slopes, 0.9 s and 0.95 s in the middle
    assert abs(B.grid_tempo(np.array([0, 0.1, 1.0, 2.0, 3.0])) - 60 / 0.925) < 1e-9


def test_onsets_are_peaks_above_their_surroundings():
    """Eighty-six frames a second: peaks within 3 frames of a higher one, closer than 5 frames to the last onset, under
    0.08 of the loudest, or less than 0.07 above the mean around them are not onsets."""
    def at(n=400, floor=0.0, **peaks):
        x = np.full(n, floor)
        for k, v in peaks.items():
            x[int(k[1:])] = v
        x[[10, 11, 12]] = 1.0 + floor * 0                                           # three loud frames hold the scale at 1
        return [(round(t * B.FPS), round(s, 6)) for t, s in B.pick_onsets(x)]
    assert at(f100=0.5) == [(10, 1.0), (100, 0.5)]
    assert at(f100=0.5, f103=0.6) == [(10, 1.0), (103, 0.6)] and at(f100=0.6, f103=0.5) == [(10, 1.0), (100, 0.6)]
    assert at(f100=0.5, f104=0.6) == [(10, 1.0), (100, 0.5)]                        # a peak, but only 46 ms after the last
    assert at(f100=0.5, f105=0.6) == [(10, 1.0), (100, 0.5), (105, 0.6)]
    assert at(f100=0.081) == [(10, 1.0), (100, 0.081)] and at(f100=0.079) == [(10, 1.0)]
    assert at(f1=0.5)[0] == (1, 0.5) and at(f0=0.5) == [(10, 1.0)] and at(f399=0.5) == [(10, 1.0)]
    assert at(f398=0.5)[-1] == (398, 0.5)
    # a floor of 0.2 round a peak of 0.29: 0.085 above the mean of its 17 frames; 0.27 is 0.066 above, too little
    assert [o for o in at(floor=0.2, f100=0.29) if 90 < o[0] < 110] == [(100, 0.29)]
    assert [o for o in at(floor=0.2, f100=0.27) if 95 < o[0] < 105] == []
    assert B.pick_onsets(np.array([0, 0, 5.0, 0, 0] * 1 + [0] * 1000))[0][1] == 1.0  # capped at 1


def test_onsets_move_to_the_attack():
    rng = np.random.default_rng(0)
    x = 1e-4 * rng.standard_normal(22050)
    x[11025:] += rng.standard_normal(11025) * 0.5                                    # an attack at exactly half a second
    for guess in (0.46, 0.5, 0.54):
        (t, s), = B.refine_onsets(x, [(guess, 0.7)])
        assert abs(t - 0.5) < 0.0025 and s == 0.7, (guess, t)
    (t, _), = B.refine_onsets(x, [(0.40, 1.0)])                                      # out of reach: 50 ms each way
    assert 0.35 <= t <= 0.4525
    assert B.refine_onsets(x, [(2.0, 0.3)]) == [(2.0, 0.3)]                          # past the end: left where it was
    past, inside = B.refine_onsets(x, [(2.0, 0.3), (0.5, 0.7)])                      # and the next one is still moved
    assert past == (2.0, 0.3) and inside != (0.5, 0.7) and abs(inside[0] - 0.5) < 0.0025
    assert B.refine_onsets(x, []) == [] and B.refine_onsets(x[:255], [(0.0, 1)]) == [(0.0, 1)]
    assert B.refine_onsets(x[:256], [(0.0, 1)]) != [(0.0, 1)]


# ---- silences ----------------------------------------------------------------------------------------------------------

def _spans(rms, **kw):
    return [(round(a * B.FPS), round(b * B.FPS)) for a, b in B.silences(np.asarray(rms, float), **kw)]


def _level(n=1000, **dips):
    x = np.full(n, -10.0)
    for k, (a, b) in dips.items():
        x[a:b] = -float(k[1:])
    return x


def test_what_counts_as_a_silence():
    assert _spans(_level(d70=(300, 400))) == [(300, 400)]
    assert _spans(_level(d46=(300, 400))) == [(300, 400)] and _spans(_level(d44=(300, 400))) == []  # 35 dB under the loud parts
    quiet = _level(d58=(300, 400)) - 10                                             # loud parts at -20: the limit is -50, not -55
    assert _spans(np.where(quiet < -60, -52, quiet)) == [(300, 400)]
    hushed = np.where(np.arange(1000) < 300, -40.0, -59.0)                            # everything is soft: only under -50 counts
    assert _spans(hushed) == [(300, 1000)]
    assert _spans(np.full(400, -61.0)) == [(0, 400)] and _spans(np.full(400, -30.0)) == []
    assert _spans(np.full(400, -61.0), floor=-90, rel=90) == [(0, 400)]              # under -60 is silence whatever the limits
    # a second or more (86.13 frames) stands by itself; a third of a second (30.1) needs music on both sides
    assert _spans(_level(d70=(300, 331))) == [(300, 331)] and _spans(_level(d70=(300, 330))) == []
    gaps = _level(d70=(300, 360), d71=(370, 430), d72=(440, 500))
    assert _spans(gaps) == []                                                        # the gaps of a sparse texture
    assert _spans(_level(d70=(300, 387), d71=(397, 484))) == [(300, 387), (397, 484)]
    assert _spans(_level(d70=(300, 386), d71=(396, 482))) == []
    assert _spans(_level(d70=(0, 50))) == [(0, 50)] and _spans(_level(d70=(950, 1000))) == [(950, 1000)]
    # one side is mostly silent: 52 of the 172 frames before it (30.2%); 51 of them (29.7%) are let pass
    assert (300, 340) not in _spans(_level(d70=(300, 340), d71=(200, 252)))
    assert (300, 340) in _spans(_level(d70=(300, 340), d71=(200, 251)))
    assert (300, 340) in _spans(_level(d70=(300, 340), d71=(76, 170)))                # 42 of the 94 are out of earshot
    assert _spans(_level(n=71, d70=(20, 51))) == []                                  # twenty frames a side say nothing


def test_the_limits_of_a_silence():
    assert _spans(_level(d45=(300, 400))) == [] and _spans(np.where(_level(d1=(300, 400)) == -1, -44.5, -10)) == []
    # the loud part is the 95th percentile: 55 frames of 1000 at -10 dB set it, 45 do not
    for loud, want in ((55, [(300, 400)]), (45, [])):
        x = np.full(1000, -30.0)
        x[300:400], x[1000 - loud:] = -47, -10
        assert _spans(x) == want, loud
    assert _spans(np.full(400, -59.5), floor=-90, rel=90) == [] and _spans(np.full(400, -60.0), floor=-90, rel=90) == []
    assert _spans(np.full(100, -70.0), always=100 / B.FPS, min_len=9) == [(0, 100)]   # exactly long enough is long enough
    assert _spans(_level(d70=(300, 340)), always=9, min_len=40 / B.FPS) == [(300, 340)]
    # a hundred frames before it, thirty of them silent, are too many; twenty-nine are not
    assert _spans(_level(d70=(100, 140), d71=(20, 50))) == [] and _spans(_level(d70=(100, 140), d71=(20, 49))) == [(100, 140)]


def test_in_silence():
    spans = [(1.0, 2.0), (3.0, 4.0)]
    assert [B.in_silence(t, spans) for t in (0.99, 1.0, 2.0, 2.01, 3.5)] == [False, True, True, False, True]
    assert B.in_silence(0.95, spans, 0.05) and B.in_silence(2.05, spans, 0.05) and not B.in_silence(0.9, spans, 0.05)
    assert not B.in_silence(1.0, spans, -0.05) and not B.in_silence(1.97, spans, -0.05) and not B.in_silence(1, [])


# ---- bars and phrases --------------------------------------------------------------------------------------------------

def test_the_peak_near_a_frame():
    assert B._peak_near(np.array([1.0, 0, 0, 5, 0, 0, 0]), 2).tolist() == [1, 5, 5, 5, 5, 5, 0]


def test_beat_one_is_where_the_bass_is():
    beats = np.arange(10, 400, 20)
    flux = np.zeros(420)
    flux[beats] = 1.0

    def bass(phase, late):
        x = np.zeros(420)
        for k in range(3):
            x[beats[phase::4] + late + k] = 2.0
        return x
    for phase in range(4):
        got, conf = B.downbeat_phase(beats, bass(phase, 4), flux, 4)                 # four frames late is still that beat
        assert got == phase and abs(conf - 2 / 3) < 1e-9                             # 1 + 1/2 against 1/2
        assert B.downbeat_phase(beats, bass(phase, 5), flux, 4)[1] == 0              # five is not
    for k in range(3):
        flux[beats[2::4] + k] = 2.0                                                  # no bass: the accent decides
    none = np.zeros(420)
    phase, conf = B.downbeat_phase(beats, none, flux, 4)
    assert phase == 2 and abs(conf - 0.5) < 1e-9
    assert B.downbeat_phase(beats[:7], none, flux, 4) == (0, 0.0) and B.downbeat_phase(beats[:8], none, flux, 4)[0] == 2
    assert B.downbeat_phase(beats, none, flux, 1) == (0, 0.0)
    flux[:] = 0
    flux[beats[1::2]] = 1.0
    assert B.downbeat_phase(beats, none, flux, 2) == (1, 1.0) or abs(B.downbeat_phase(beats, none, flux, 2)[1] - 1) < 1e-9


def test_a_phrase_boundary_is_where_the_music_changes():
    a, b, c = np.eye(3)
    F = np.array([a] * 16 + [b] * 12 + [c] * 20)
    peaks, nov = B.novelty_boundaries(F, None, 4)
    assert [i for i, _ in peaks] == [16, 28] and len(nov) == 48 and nov.max() == 1 and nov.min() == 0
    assert all(0.8 < s <= 1 for _, s in peaks)
    assert B.novelty_boundaries(F[:15], None, 4)[0] == [] and B.novelty_boundaries(F[:15], None, 4)[1].tolist() == [0] * 15
    assert len(B.novelty_boundaries(F[:16], None, 4)[1]) == 16
    peaks, nov = B.novelty_boundaries(np.ones((20, 5)), None, 4)
    assert peaks == [] and nov.tolist() == [0] * 20                                  # one unchanging sound has no phrases


def test_boundaries_are_the_peaks_of_the_novelty_curve():
    """Whatever the features, a boundary is the highest point of the curve within a bar on each side, at 0.25 or more
    and at least half a standard deviation above the mean."""
    rng = np.random.default_rng(4)
    for k in range(30):
        n, meter = int(rng.integers(12, 60)), int(rng.integers(2, 5))
        F = np.cumsum(rng.standard_normal((n, 6)), 0) + 4 * rng.standard_normal((n // 8 + 1, 6))[np.arange(n) // 8]
        peaks, nov = B.novelty_boundaries(F, None, meter)
        if n < 4 * meter:
            assert peaks == [] and not nov.any()
            continue
        assert nov.max() == 1
        limit = max(0.25, nov.mean() + nov.std() / 2)
        want = [i for i in range(1, n - 1) if nov[i] >= limit and all(nov[i] >= v for v in nov[max(0, i - meter):i + meter + 1])]
        assert [i for i, _ in peaks] == want and [s for _, s in peaks] == [nov[i] for i in want], k
    # four sections of three beats in bars of two: a change three beats from a stronger one is still a boundary
    sections = np.repeat(np.eye(4), 3, axis=0)
    assert [i for i, _ in B.novelty_boundaries(sections, None, 2)[0]] == [3, 6, 9]
    change = np.array([[1.0, 0]] * 7 + [[0, 1.0]] * 9)
    assert not B.novelty_boundaries(change[:15], None, 4)[1].any() and B.novelty_boundaries(change, None, 4)[1].max() == 1


# ---- the cut plan ------------------------------------------------------------------------------------------------------

def _music(duration=20.0, **events):
    return dict(dict(duration=duration, silences=[], boundaries=[], hits=[], downbeats=[], onsets=[], beats=[]), **events)


def test_the_places_a_cut_may_land():
    an = _music(boundaries=[{"t": 4.02, "kind": "novelty"}, {"t": 9.0, "kind": "silence-start"}], hits=[[4.0, 1.0], [6.0, 0.7]],
                downbeats=[4.01, 8.0], onsets=[[5.0, 0.5], [5.5, 0.49], [8.03, 0.9], [2.0, 1.0]], beats=[2.0, 4.03, 4.5, 6.05, 8.01, 0.0, 20.0])
    times, kinds = B.candidates(an, 0.0, 20.0)
    # around 4 s: the phrase is worth most and the hit is the most exact; around 8 s the bar line, timed by the attack
    assert list(zip(times.tolist(), kinds)) == [(2.0, "accent"), (4.0, "phrase"), (4.5, "beat"), (5.0, "accent"), (6.0, "hit"),
                                                (8.03, "downbeat"), (9.0, "silence")]
    times, kinds = B.candidates(an, 2.0, 8.03)                                       # neither edge is a cut
    assert times.tolist() == [4.0, 4.5, 5.0, 6.0, 8.0] and kinds[-1] == "downbeat"
    pinned = B.candidates(an, 0.0, 20.0, [7.0, 6.11, 6.13, None, 25.0])
    assert [t for t, k in zip(*pinned) if k == "pin"] == [6.13, 7.0, 25.0]           # only where no event is within 120 ms
    apart = _music(beats=[1.0, 1.0599, 3.0, 3.0601])
    assert B.candidates(apart, 0, 20)[0].tolist() == [1.0, 3.0, 3.0601]              # 60 ms apart or it is one place
    assert B.candidates(_music(beats=[3.03, 2.98]), 0, 20)[0].tolist() == [3.03]
    assert B.candidates(_music(beats=[2.98, 3.03]), 0, 20)[0].tolist() == [2.98]
    assert B.candidates(_music(beats=[3.04, 2.99]), 0, 20)[0].tolist() == [3.04]    # on either side of a 60 ms step
    # a phrase or a silence is timed by the beat or the bar line near it
    for kind in ("beats", "downbeats"):
        for edge, name in (("novelty", "phrase"), ("silence-start", "silence"), ("silence-end", "silence")):
            an = _music(boundaries=[{"t": 5.0, "kind": edge}], **{kind: [5.02]})
            assert B.candidates(an, 0, 20)[0].tolist() == [5.02] and B.candidates(an, 0, 20)[1] == [name], (kind, edge)
    # of two equally exact events the first keeps its time: a hit and another attack, a phrase and a silence
    an = _music(hits=[[6.0, 0.7]], onsets=[[6.02, 0.9]])
    assert B.candidates(an, 0, 20)[0].tolist() == [6.0] and B.candidates(an, 0, 20)[1] == ["hit"]
    for edges in (("novelty", "silence-start"), ("silence-start", "novelty")):
        an = _music(boundaries=[{"t": 5.0, "kind": edges[0]}, {"t": 5.02, "kind": edges[1]}])
        assert B.candidates(an, 0, 20)[0].tolist() == [5.0] and B.candidates(an, 0, 20)[1] == ["phrase"], edges
    at_limit = B.candidates(_music(hits=[[0.12, 1.0]]), 0, 20, [0.24])
    assert at_limit[0].tolist() == [0.12]                                            # exactly 120 ms away is near enough
    assert B.candidates(_music(beats=[0.001, 0.0011, 19.999, 19.9989]), 0, 20)[0].tolist() == [0.0011, 19.9989]


WANT = {"phrase": "phrase silence", "downbeat": "downbeat phrase silence hit", "beat": "beat downbeat phrase silence hit accent",
        "hit": "hit", "silence": "silence", "accent": "", None: None, "free": None}
WORTH = {"phrase": 1.0, "silence": 0.9, "hit": 0.8, "downbeat": 0.6, "accent": 0.45, "beat": 0.3, "pin": 0.0}


def _best_plan(an, targets, prefs, start, end, lo, hi, snap, pins):
    """Every possible plan, priced from the formula in the documentation: the cheapest cost and its cuts."""
    n = len(targets)
    marks = [(0, start)] + [(i, p) for i, p in enumerate(pins) if p is not None and i] + [(n, end)]
    goal = list(targets)
    for (i0, t0), (i1, t1) in zip(marks, marks[1:]):                                 # each stretch between pins is scaled to fill it
        for i in range(i0, i1):
            goal[i] = targets[i] * (t1 - t0) / sum(targets[i0:i1])
    times, kinds = B.candidates(an, start, end, [p for p in pins[1:] if p is not None])
    best = None
    for combo in itertools.combinations(range(len(times)), n - 1):
        at = [start] + [times[j] for j in combo] + [end]
        lengths = np.diff(at)
        if lengths.min() < lo - 1e-9 or lengths.max() > hi + 1e-9:
            continue
        if any(p is not None and i and abs(at[i] - p) > 0.12 for i, p in enumerate(pins)):
            continue
        cost = sum(((d - g) / g) ** 2 for d, g in zip(lengths, goal))
        for i, j in enumerate(combo):
            want = WANT[prefs[i]]
            cost -= snap * WORTH[kinds[j]] * (1 if want is None else 1.5 if kinds[j] in want.split() else 0.5)
        if best is None or cost < best[0]:
            best = (cost, [round(float(times[j]), 3) for j in combo], [kinds[j] for j in combo], goal)
    return best


def test_the_planner_finds_the_best_of_all_plans():
    """Two hundred random scores, small enough to try every plan: the planner must find one that costs as little."""
    rng = np.random.default_rng(11)
    seen = {"none": 0, "pinned": 0, "plan": 0}
    for _ in range(200):
        t = np.sort(rng.uniform(0, 20, 14)).round(2)
        an = _music(boundaries=[{"t": t[0], "kind": "novelty"}, {"t": t[3], "kind": "silence-end"}], hits=[[t[1], 1.0], [t[9], 1.0]],
                    downbeats=[t[2], t[5], t[10]], onsets=[[t[4], 0.8], [t[7], 0.6]], beats=list(t[6:]))
        n = int(rng.integers(2, 6))
        targets = rng.uniform(1, 6, n).round(1).tolist()
        prefs = [list(WANT)[int(k)] for k in rng.integers(0, len(WANT), n)]
        pins = [None] * n
        if rng.random() < 0.4:
            i = int(rng.integers(0, n))
            pins[i] = round(float(rng.uniform(4, 14)), 2)
        start, end = float(rng.choice([0.0, 0.7])), float(rng.choice([20.0, 17.3]))
        lo, hi, snap = float(rng.choice([0.5, 1.5])), float(rng.choice([7.0, 12.0])), float(rng.choice([0.08, 0.4]))
        want = _best_plan(an, targets, prefs, start, end, lo, hi, snap, pins)
        got = B.plan_cuts(an, targets, None, prefs, start, end, lo, hi, snap, pins=pins)
        assert (got is None) == (want is None), (want, got)
        if want is None:
            seen["none"] += 1
            continue
        seen["plan"] += 1
        seen["pinned"] += any(p is not None for p in pins[1:])
        shots = got["shots"]
        assert abs(got["cost"] - want[0]) < 6e-5, (want, got)
        assert [s["end"] for s in shots[:-1]] == want[1] and [s["cut"] for s in shots] == want[2] + ["end"], (want, got)
        assert _near([s["target"] for s in shots], want[3], 6e-4)
        assert [s["id"] for s in shots] == ["s%02d" % (i + 1) for i in range(n)]
        assert shots[0]["start"] == start and shots[-1]["end"] == end == got["end"] and got["start"] == start and got["snap"] == snap
        assert _near([s["dur"] for s in shots], [s["end"] - s["start"] for s in shots], 1.1e-3)
    assert min(seen.values()) >= 15, seen


def test_the_edges_of_the_plan():
    beats = _music(beats=[float(b) for b in range(1, 20)])
    plan = B.plan_cuts(beats, [1, 1], ["a", "b"])
    assert plan == dict(start=0.0, end=20.0, cost=plan["cost"], snap=0.08,
                        shots=[dict(id="a", start=0.0, end=10.0, dur=10.0, target=10.0, cut="beat"),
                               dict(id="b", start=10.0, end=20.0, dur=10.0, target=10.0, cut="end")])
    assert abs(plan["cost"] + 0.024) < 1e-9                                         # nothing off target, one beat at 0.08 x 0.3
    one = B.plan_cuts(beats, [3], ["only"], start=2)
    assert one == dict(start=2, end=20.0, shots=[dict(id="only", start=2, end=20.0, dur=18.0, target=18.0, cut="end")])
    assert B.plan_cuts(beats, [3], scale=False)["shots"][0] == dict(id="s01", start=0.0, end=20.0, dur=20.0, target=3.0, cut="end")
    assert B.plan_cuts(beats, []) is None and B.plan_cuts(beats, [1], start=20) is None
    assert B.plan_cuts(beats, [1, 1], end=99)["end"] == 20.0                        # never past the end of the score
    unscaled = B.plan_cuts(beats, [4, 5], scale=False, end=10)["shots"]
    assert [(s["end"], s["target"]) for s in unscaled] == [(4.0, 4.0), (10.0, 5.0)] or unscaled[0]["end"] == 5.0
    held = B.plan_cuts(beats, [4, 5], scale=False, end=10, pins=[None, 7.0])["shots"]
    assert [(s["end"], s["target"]) for s in held] == [(7.0, 4.0), (10, 5.0)]
    assert B.plan_cuts(_music(beats=[10.0]), [1, 1, 1]) is None                     # fewer places than cuts
    assert B.plan_cuts(_music(beats=[10.0]), [1, 1])["shots"][0]["end"] == 10.0
    assert B.plan_cuts(beats, [1, 1], max_shot=10)["shots"][0]["end"] == 10.0 and B.plan_cuts(beats, [1, 1], max_shot=9.9) is None
    assert B.plan_cuts(beats, [1, 1], min_shot=10)["shots"][0]["end"] == 10.0 and B.plan_cuts(beats, [1, 1], min_shot=10.1) is None
    assert B.plan_cuts(_music(5.0, beats=[1.5, 3.0]), [1, 2.4])["shots"][0]["end"] == 1.5    # shots of 1.5 to 12 s unless told
    assert B.plan_cuts(_music(5.0, beats=[1.4, 3.6]), [1, 2.4]) is None
    assert B.plan_cuts(_music(14.0, beats=[2.0]), [1, 6]) is not None and B.plan_cuts(_music(14.0, beats=[1.9]), [1, 6]) is None
    assert B.plan_cuts(beats, [1], start=19)["shots"][0]["dur"] == 1.0
    assert B.plan_cuts(beats, [0])["shots"][0]["target"] == 0.0                      # no duration given: nothing to scale
    assert [s["target"] for s in B.plan_cuts(beats, [0.4, 0.4])["shots"]] == [10, 10]
    assert B.plan_cuts(beats, [0.5, 10], pins=[None, 9.0])["shots"][0]["target"] == 9.0
    assert [s["target"] for s in B.plan_cuts(beats, [1, 1], pins=[0.0, 9.0])["shots"]] == [9, 11]
    assert B.plan_cuts(beats, [7.3, 12.7], pins=[7.3, None], max_shot=15, snap=0)["shots"][0]["end"] == 7.0    # the first shot starts at the start
    held = B.plan_cuts(_music(hits=[[0.12, 1.0]]), [1, 1], pins=[None, 0.24], end=1.0, min_shot=0.1)
    assert [s["end"] for s in held["shots"]] == [0.12, 1.0]                          # 120 ms from the pin is near enough
    assert B.plan_cuts(dict(beats, silences=[[15.0, 19.95]]), [1, 1])["end"] == 15.0
    # the film ends where a trailing silence begins, but not at a silence the music comes back from
    for silence, end in (([15.0, 20.0], 15.0), ([15.0, 19.96], 15.0), ([15.0, 19.94], 20.0)):
        assert B.plan_cuts(dict(beats, silences=[[2.0, 3.0], silence]), [1, 1])["end"] == end, silence


def _decimals(*values):
    """The most decimals any of the numbers is written with."""
    return max(len(repr(float(v)).partition(".")[2].rstrip("0")) for v in values)


def test_a_plan_is_written_to_the_millisecond():
    thirds = _music(20 - 1 / 7, beats=[k + 1 / 3 for k in range(1, 19)])
    plan = B.plan_cuts(thirds, [3.1, 4.7, 5.3], start=1 / 9)
    assert _decimals(plan["cost"]) == 4 and plan["start"] == 0.111 and plan["end"] == 19.857
    for key in ("start", "end", "dur", "target"):
        assert _decimals(*[s[key] for s in plan["shots"]]) == 3, key
    one, = B.plan_cuts(thirds, [2 / 3], start=1 / 7, scale=False)["shots"]
    assert one == dict(id="s01", start=0.143, end=19.857, dur=19.714, target=0.667, cut="end")


# ---- comparing takes ---------------------------------------------------------------------------------------------------

def test_a_take_against_the_story_s_curve():
    db = [-40.0] * 4 + [-30.0] * 4 + [-20.0] * 4
    an = dict(loudness=dict(hop=0.5, db=db), hits=[[2.0, 1.0]], onsets=[[4.5, 0.5], [3.1, 0.49]], duration=6.0)
    out = B.intent_match(an, {"points": [[0, 0], [5.5, 1]]})
    t = np.arange(12) * 0.5
    level = np.repeat([0.0, 0.5, 1.0], 4)
    assert out == dict(shape_r=round(float(np.corrcoef(level, t)[0, 1]), 3), shape_mae=round(float(np.abs(level - t / 5.5).mean()), 3),
                       score=out["shape_r"]), out
    # only the stretch the curve covers is compared: from 2 s to 3.5 s the level is flat, so there is no shape to match
    flat = B.intent_match(an, {"points": [[2, 0.5], [3.5, 0.7]]})
    assert flat == dict(shape_r=0.0, shape_mae=0.1, score=0.0), flat
    assert B.intent_match(an, {"points": [[1.5, 0], [2.0, 1], [3.0, 1]]})["shape_r"] == 1.0          # four points are enough
    assert B.intent_match(an, {"points": [[1.5, 0], [2.0, 1], [2.5, 1]]})["shape_r"] == 0.0          # three are not
    assert B.intent_match(an, {"points": [[0, 0.4], [5.5, 0.4]]})["shape_r"] == 0.0                 # nothing asked for
    assert B.intent_match(an, {"points": [[0, 1]]}) == dict(score=0.0) and B.intent_match(an, {}) == dict(score=0.0)
    assert B.intent_match(an, {"points": [[0, 1], [5.5, 0]]})["shape_r"] == -out["shape_r"]


def test_the_level_a_take_is_compared_at():
    """The level runs from the 5th to the 95th percentile of the take: here 100 to 118 of the values 99 to 119."""
    db = np.arange(99.0, 120.0)
    an = dict(loudness=dict(hop=1.0, db=db.tolist()), hits=[], onsets=[], duration=21.0)
    level = np.clip((db - 100) / 18, 0, 1)
    want = B.intent_match(an, {"points": [[0, 0.2], [20, 0.2]]})
    assert want["shape_mae"] == round(float(np.abs(level - 0.2).mean()), 3)
    soft = dict(an, loudness=dict(hop=1.0, db=(db / 100).tolist()))                    # a take that hardly moves is stretched as well
    assert B.intent_match(soft, {"points": [[0, 0.2], [20, 0.2]]}) == want
    assert B.intent_match(an, {"points": [[0, 0.5], [20, 0.5]]})["shape_r"] == 0.0
    one_level = dict(an, loudness=dict(hop=1.0, db=[-20.0] * 21))
    assert B.intent_match(one_level, {"points": [[0, 0.2], [20, 0.4]]})["shape_mae"] == 0.3
    out = B.intent_match(dict(an, hits=[[2.34567, 1.0]], duration=20.98765), {"hits": [2.0], "length": 21})
    assert out["hits"][0]["got"] == 2.346 and out["length_off_s"] == -0.01


def test_a_take_against_the_hits_and_the_length():
    an = dict(loudness=dict(hop=0.5, db=[-20.0]), hits=[[2.0, 1.0]], onsets=[[4.5, 0.5], [3.1, 0.49]], duration=6.0)
    out = B.intent_match(an, {"hits": [2.25, 4.0, 3.1], "length": 8})
    assert out["hits"] == [dict(want=2.25, got=2.0, off_ms=-250), dict(want=4.0, got=4.5, off_ms=500), dict(want=3.1, got=2.0, off_ms=-1100)]
    assert out["hits_ok"] == 1 and out["length_off_s"] == -2.0 and out["score"] == round(0.5 / 3 - 0.25, 3)
    assert B.intent_match(an, {"hits": [2.3, 4.0], "hit_tolerance_ms": 500})["hits_ok"] == 2
    assert B.intent_match(an, {"hits": [2.251]})["hits_ok"] == 0
    assert B.intent_match(an, {"length": 2})["score"] == -0.5                       # never worse than half a point
    assert B.intent_match(an, {"length": 5})["score"] == -0.2
    silent = dict(an, hits=[], onsets=[])
    assert B.intent_match(silent, {"hits": [1.0]}) == dict(hits=[dict(want=1.0, got=None, off_ms=None)], hits_ok=0, score=0.0)


# ---- what is printed ---------------------------------------------------------------------------------------------------

def _analysis(**over):
    return dict(dict(file="a.wav", duration=65.0, bars=1, beats=[1, 2], onsets=[[1.0, 0.5]], hits=[], silences=[], phrases=[],
                     tempo=dict(bpm=90.0, meter=4, confidence=0.5, alternatives=[45.0], ambiguous_with=None)), **over)


def test_the_summary():
    empty = "phrase  start  end  secs  bars  level dB\n------  -----  ---  ----  ----  --------"
    text = B.summary(_analysis())
    assert text == ("a.wav: 1:05.0, 90.00 BPM (4/4, confidence 0.50; also possible [45.0])\n"
                    "  2 beats, 1 bars, 1 onsets, 0 hits, 0 silences, 0 phrases\n" + empty), text
    none = dict(bpm=None, meter=4, confidence=0, alternatives=[], ambiguous_with=None)
    assert B.summary(_analysis(tempo=none)).startswith("a.wav: 1:05.0, no steady pulse found\n")
    text = B.summary(_analysis(
        tempo=dict(bpm=90.0, meter=3, confidence=0.5, alternatives=[], ambiguous_with=60.0), hits=[[1.0, 1.0], [2.5, 0.6]], silences=[[3.0, 4.5]],
        phrases=[dict(index=1, start=0.0, end=3.0, bars=1.5, level_db=-20.0, silent=False), dict(index=2, start=3.0, end=4.5, bars=0.0, level_db=-90.0, silent=True)],
        cut_plan=dict(start=0.0, end=9.0, shots=[dict(id="s1", start=0.0, end=4.0, dur=4.0, target=4.5, cut="hit"),
                                                 dict(id="s2", start=4.0, end=9.0, dur=5.0, target=4.5, cut="end")]),
        intent=dict(score=0.5, shape_r=0.25, shape_mae=0.1, hits=[dict(want=1.0, got=1.02, off_ms=20)])))
    assert text == """\
a.wav: 1:05.0, 90.00 BPM (3/4, confidence 0.50; also possible [])
  2 beats, 1 bars, 1 onsets, 2 hits, 1 silences, 2 phrases
  note: the pulse is ambiguous between 90.00 and 60.00 BPM (a triplet or 3-against-2 feel). Pass --bpm to pick the grid; cuts also land on accents and phrases either way.
  hits:     1.00s, 2.50s
  silences: 3.00-4.50s
phrase  start   end  secs  bars  level dB
------  -----  ----  ----  ----  --------  -------
P1       0.00  3.00  3.00   1.5     -20.0
P2       3.00  4.50  1.50   0.0     -90.0  silence

cut plan (2 shots, 0.00-9.00s):
shot  start   end   dur  target  delta  cut on
----  -----  ----  ----  ------  -----  ------
s1     0.00  4.00  4.00    4.50  -0.50  hit
s2     4.00  9.00  5.00    4.50  +0.50  end

intent: shape r=0.25  mean error=0.1  score=0.5
  hit wanted at 1.00s -> nearest 1.02s (20 ms)""", text
    assert B.strip({"a": 1, "_wave": 2}) == {"a": 1}


# ---- the command line --------------------------------------------------------------------------------------------------

def test_plans_from_the_command_line():
    with tmpdir() as d:
        wav, js, sl = os.path.join(d, "a.wav"), os.path.join(d, "a.json"), os.path.join(d, "sl.yaml")
        click_track(wav, bpm=120, dur=24)

        def plan(*args):
            code, out, err = said(B.main, [wav, "--json", js, *args])
            data = json.load(open(js))
            assert f"wrote {js}\n" in out and "_wave" not in data
            return data, out, err
        data, out, err = plan()
        assert "cut_plan" not in data and "intent" not in data and err == "" and data["title"] == "a" and data["tempo"]["meter"] == 4
        assert open(js).read().startswith('{\n "tool": "beatmap"')
        data, _, _ = plan("--shots", "3", "--title", "Take one", "--start", "2", "--end", "20", "--meter", "3")
        assert data["title"] == "Take one" and data["tempo"]["meter"] == 3 and not data["tempo"]["forced"]
        shots = data["cut_plan"]["shots"]
        assert [round(s["target"], 3) for s in shots] == [6, 6, 6] and shots[0]["start"] == 2 and shots[-1]["end"] == 20
        assert data["cut_plan"]["snap"] == 0.08
        data, _, _ = plan("--shots", "3", "--bpm", "60", "--snap", "0.5")
        assert abs(data["tempo"]["bpm"] - 60) < 0.05 and data["tempo"]["forced"] and data["cut_plan"]["snap"] == 0.5
        assert abs(plan("--bpm-hint", "220")[0]["tempo"]["bpm"] - 240) > 1
        write(d, "sl.yaml", "shots: [{id: 1, dur: 4}, {id: b, dur: 6}, {id: c, dur: 4, pin: 1.0}, {id: d, dur: 4}]\n")
        data, _, err = plan("--shotlist", sl, "--end", "22")
        assert data["cut_plan"] is None and err == "warning: no cut plan fits 4 shots between 1.5s and 12.0s in this span\n"
        write(d, "sl.yaml", "shots: [{id: 1, dur: 4}, {id: b, dur: 6, cut_on: downbeat}, {id: c, dur: 4, pin: 12.0}, {id: d, dur: 4}]\n")
        shots = plan("--shotlist", sl, "--end", "22")[0]["cut_plan"]["shots"]
        assert [s["id"] for s in shots] == ["1", "b", "c", "d"] and abs(shots[2]["start"] - 12) < 0.01
        assert _near([s["target"] for s in shots], [4.8, 7.2, 5, 5], 1e-3)
        shots = plan("--shotlist", sl, "--no-scale", "--end", "22")[0]["cut_plan"]["shots"]
        assert [s["target"] for s in shots] == [4, 6, 4, 4]
        assert plan("--shots", "4", "--min-shot", "7")[0]["cut_plan"] is None and plan("--shots", "2", "--max-shot", "7")[0]["cut_plan"] is None
        # shots without a length are named: no plan can place them
        rule = "dur must be a positive number of seconds"
        data, _, err = plan("--shotlist", write(d, "short.yaml", "shots: [{id: a, dur: 1}, {id: b, dur: 1}, {id: c, dur: 1}]\n"), "--end", "22")
        assert len(data["cut_plan"]["shots"]) == 3 and err == ""                    # one second is a length
        for shots, who in (("{id: s01, dur: 5}, {id: s02, dur: 0}, {id: s03, dur: 5}", "shot s02"),
                           ("{id: s01, dur: 0}, {id: s02, dur: 5}", "shot s01"),
                           ("{id: s01, dur: 5}, {id: s02, dur: 5}, {id: s03, dur: 5}, {id: s04}", "shot s04"),
                           ("{id: s01, dur: -1}, {id: s02, dur: 9}, {id: s03, dur: null}", "shots s01, s03")):
            data, _, err = plan("--shotlist", write(d, "zero.yaml", f"shots: [{shots}]\n"), "--end", "22")
            assert data["cut_plan"] is None and err == f"warning: no cut plan: {who}: {rule}\n", err
        assert said(B.main, [wav, "--shotlist", write(d, "bad.yaml", "shots: [{id: s01, dur: 5}, {id: s02, dur: 4s}]\n")]) == (
            1, "", f"error: shot s02: {rule}\n")
        assert said(B.main, [wav, "--shotlist", write(d, "none.yaml", "title: x\n")]) == (1, "", f"error: {d}/none.yaml has no shots\n")


def test_what_the_command_line_asks_for_unless_told():
    asked, real = [], B.analyse
    with tmpdir() as d:
        try:
            B.analyse = lambda path, **kw: asked.append((path, kw)) or dict(_analysis(), title="a", downbeats=[], boundaries=[], loudness={},
                                                                           beats=[float(t) for t in range(2, 64)])
            assert said(B.main, ["a.wav"])[2] == ""
            assert asked == [("a.wav", dict(meter=4, bpm_hint=90.0, title=None, bpm_force=None))]

            def targets(*args):
                out = os.path.join(d, "a.json")
                said(B.main, ["a.wav", "--no-scale", "--max-shot", "99", "--json", out, *args])
                return [s["target"] for s in json.load(open(out))["cut_plan"]["shots"]]
            assert targets("--shots", "2") == [1, 1]
            assert targets("--shotlist", write(d, "sl.yaml", "shots: [{id: a}]\n")) == [0]
            assert targets("--shotlist", write(d, "sl.yaml", "shots: [{id: a, dur: null}]\n")) == [0]
        finally:
            B.analyse = real


def test_ranking_takes_from_the_command_line():
    with tmpdir() as d:
        a, b, out = os.path.join(d, "a.wav"), os.path.join(d, "b.wav"), os.path.join(d, "out")
        click_track(a, bpm=120, dur=12)
        click_track(b, bpm=120, dur=16, change_at=8.0)
        for option in ("--json", "--png"):
            assert said(B.main, [a, b, option, "x"]) == (1, "", "error: with several inputs use --out-dir instead of --json/--png\n")
        intent = write(d, "i.yaml", "points: [[0, 0.1], [7.9, 0.1], [8.1, 0.9], [16, 0.9]]\nhits: [8.0, 30]\nlength: 16\n")
        code, text, _ = said(B.main, [a, b, "--intent", intent, "--out-dir", out, "--title", "ignored"])
        assert sorted(os.listdir(out)) == ["a.json", "a.png", "b.json", "b.png"] and f"wrote {out}/b.png\n" in text
        ja, jb = (json.load(open(os.path.join(out, n))) for n in ("a.json", "b.json"))
        assert ja["title"] == "a" and jb["intent"]["score"] > ja["intent"]["score"]
        ranking = text.split("takes ranked against the intent:\n")[1].split("\n")
        assert text.split("takes ranked")[0].endswith("\n\n") and ranking[0].split() == "rank take score shape r hits length off s".split()
        assert ranking[2].split()[:2] == ["1", "b.wav"] and ranking[3].split()[:2] == ["2", "a.wav"]
        assert ranking[2].split()[-2:] == ["1/2", "0.0"] and ranking[3].split()[-2:] == ["1/2", "-4.0"]
        assert "takes ranked" not in said(B.main, [a, "--intent", intent])[1] and "takes ranked" not in said(B.main, [a, b])[1]


# ---- the rules between the parts ---------------------------------------------------------------------------------------

def _frame(t):
    return int(t * B.FPS)


def _analyse(beats=(), onsets=(), refined=None, silences=(), level=(), bpm=60.0, phase=0, peaks=(), dur=60.0, grid=None, **args):
    """analyse() with every measurement given: what is left is how it turns them into hits, phrases and bars.
    beats are frames; level is [(from, to, dB)] over a flat -20."""
    n = _frame(dur) + 1
    rms = np.full(n, -20.0)
    for a, b, db in level:
        rms[_frame(a):_frame(b)] = db
    mel = np.tile(np.arange(40.0), (n, 1)) + np.arange(n)[:, None]
    seen = {}

    def novelty(F, times, meter):
        seen["F"] = F
        return list(peaks), np.arange(len(F)) / 7
    given = dict(decode=lambda path: np.zeros(int(dur * B.SR)),
                 features=lambda a: dict(n=n, mel_db=mel, rms_db=rms, flux=np.zeros(n), bass=np.zeros(n)),
                 silences=lambda r: list(silences), estimate_tempo=lambda o, hint: (bpm, 1 / 3, [90.0], None),
                 track_beats=lambda o, b: np.array(beats, int), pick_onsets=lambda o: list(onsets),
                 refine_onsets=lambda a, o: list(refined or o), downbeat_phase=lambda *a: (phase, 1 / 7),
                 novelty_boundaries=novelty, smooth=lambda x, w: x)
    if grid:
        given["grid_tempo"] = lambda b: grid
    real = {k: getattr(B, k) for k in given}
    try:
        for k, f in given.items():
            setattr(B, k, f)
        return dict(B.analyse("x.wav", **args), F=seen.get("F"))
    finally:
        for k, f in real.items():
            setattr(B, k, f)


def test_which_onsets_are_hits():
    """A hit is an onset of 0.55 with a rise of 3 dB, one of 0.9 whatever the level does, or one of 0.3 that ends a
    silence. Its strength is 0.6 of the onset's and 0.4 of the rise, full at 12 dB; a silence before it adds 0.2."""
    def hit(s, rise, **kw):
        found = _analyse(onsets=[(10.0, s)], level=[(10.0, 10.3, -20.0 + rise)], **kw)["hits"]
        assert not found or found[0][0] == 10.0
        return found[0][1] if found else None
    assert hit(0.55, 3.0) == 0.43 and hit(0.549, 12) is None and hit(0.55, 2.9) is None and hit(0.8, -5) is None
    assert hit(0.9, 0) == 0.54 and hit(0.899, 0) is None and hit(0.9, -30) == 0.54 and hit(1.0, 12) == 1.0 == hit(1.0, 30)
    assert hit(0.3, 0, silences=[(8.0, 10.0)]) == 0.38 and hit(0.29, 0, silences=[(8.0, 10.0)]) is None
    assert hit(0.3, 0, silences=[(8.0, 9.9)]) == 0.38 and hit(0.3, 0, silences=[(8.0, 9.87)]) is None
    assert hit(1.0, 30, silences=[(8.0, 10.0)]) == 1.0                              # never above 1
    # nothing after the end of the file to measure: no hit, and the next onset is still looked at
    for t in (70.0, 60.05):
        assert _analyse(onsets=[(t, 1.0), (10.0, 1.0)])["hits"] == [[10.0, 0.6]], t


def test_hits_close_together_are_one():
    def hits(*onsets, **kw):
        return _analyse(onsets=onsets, **kw)["hits"]
    assert hits((0.14, 1.0), (0.15, 1.0)) == [[0.15, 0.6]]                          # the first 150 ms are not a hit
    assert hits((0.15, 1.0), (0.3, 1.0)) == [[0.15, 0.6], [0.3, 0.6]]               # 150 ms apart are two
    assert hits((5, 0.9), (8, 0.9), (10, 0.92), (10.14, 1.0)) == [[5, 0.54], [8, 0.54], [10.14, 0.6]]
    assert hits((5, 0.95), (10, 0.92), (10.14, 1.0), (20, 0.9)) == [[5, 0.57], [10.14, 0.6], [20, 0.54]]
    assert hits((5, 0.95), (10, 1.0), (10.14, 0.92), (20, 0.9)) == [[5, 0.57], [10, 0.6], [20, 0.54]]
    assert hits((5, 0.95), (10, 1.0), (10.14, 1.0)) == [[5, 0.57], [10, 0.6]]       # equally strong: the first
    assert hits((5, 0.95), (10, 1.0), (10.16, 1.0)) == [[5, 0.57], [10, 0.6], [10.16, 0.6]]
    # one for every eight seconds, and four in the shortest file; the strongest stay, in the order they are played
    many = [(t, 0.9 + t / 1000) for t in range(2, 38, 2)]
    assert [t for t, _ in hits(*many, dur=40.0)] == [28, 30, 32, 34, 36] and [t for t, _ in hits(*many[:7], dur=16.0)] == [8, 10, 12, 14]


def test_beats_and_silences_settle_on_the_attacks():
    frames = [_frame(t) for t in (10, 11, 12, 13, 14)]
    at = [f / B.FPS for f in frames]
    # every attack is found 20 ms after its flux peak: a beat takes the attack within 40 ms, and the usual 20 ms if there is none
    raw = [(t, 0.4) for t in at[:3]] + [(at[3] - 0.05, 0.4)]
    an = _analyse(frames, raw, [(t + 0.02, s) for t, s in raw], phase=1, meter=2)
    assert _near(an["beats"], [at[0] + 0.02, at[1] + 0.02, at[2] + 0.02, at[3] + 0.02, at[4] + 0.02], 6e-4)
    assert an["downbeats"] == an["beats"][1::2] and an["bars"] == 2
    an = _analyse(frames, raw, [(at[0] + 0.05, 0.4), (at[1] + 0.02, 0.4), (at[2] + 0.02, 0.4), (at[3] - 0.03, 0.4)])
    assert _near(an["beats"][0], at[0] + 0.05, 6e-4)                                # 30 ms from where the beat should be
    quiet = _analyse(frames, phase=1, meter=2)                                       # no onsets: the beats stay where they are
    assert _near(quiet["beats"], at, 6e-4) and quiet["downbeats"] == quiet["beats"][1::2]
    # the tempo is the grid's from four beats on, and the estimate's before that
    assert abs(_analyse(frames[:4], bpm=100.0)["tempo"]["bpm"] - 60) < 0.5 and _analyse(frames[:3], bpm=100.0)["tempo"]["bpm"] == 100
    assert _analyse(bpm=None)["tempo"]["bpm"] is None

    def end(*onsets):
        return _analyse(onsets=[(t, 0.1) for t in onsets], silences=[(20.0, 25.0)])["silences"][0][1]
    assert end(24.91) == 25.0 and end(24.93) == 24.93 and end(25.11) == 25.11 and end(25.13) == 25.0 and end(26) == 25.0
    assert end(24.95, 25.1) == 24.95                                                # the first attack ends it
    assert _analyse(silences=[(50.0, 60.01)])["silences"] == [[50.0, 60.0]]          # never past the end of the file


def _bars(n=40, first=0.0):
    return [int(round((first + k) * B.FPS)) for k in range(n)]


def test_where_the_phrases_begin():
    """At 60 BPM in four a bar is 4 s: a change within 2 s of a silence's edge is that edge, and two changes less than
    3.6 s apart are the stronger one."""
    frames = _bars()

    def bounds(peaks, **kw):
        found = _analyse(frames, peaks=peaks, grid=60.0, **kw)["boundaries"]
        return [(round(b["t"], 1), b["kind"], b["strength"]) for b in found]
    assert bounds([(9, 0.5)]) == [(9.0, "novelty", 0.5)]
    assert bounds([(20, 0.5)], silences=[(20 + 1.9, 45.0)]) == [(21.9, "silence-start", 1.0), (45.0, "silence-end", 1.0)]
    for gap, kept in ((1.98, False), (2.02, True)):
        kinds = [k for _, k, _ in bounds([(20, 0.9), (30, 0.4)], silences=[(20 + gap, 25.0)])]
        assert kinds == ["novelty"] * kept + ["silence-start", "silence-end", "novelty"], gap
    three = [(10, 0.4), (13, 0.9), (17, 0.5), (20, 0.45)]
    assert bounds(three) == [(13.0, "novelty", 0.9), (17.0, "novelty", 0.5)]
    # a change every 3.6 s is kept, and one frame less is not
    for frames_apart, n in ((311, 2), (309, 1)):
        close = frames[:20] + [frames[19] + frames_apart, frames[19] + frames_apart + 90]
        assert len(_analyse(close, peaks=[(19, 0.9), (20, 0.8)], grid=60.0)["boundaries"]) == n, frames_apart
    # the edges of the file are not phrases
    assert bounds([], silences=[(0.4, 5.0), (30.0, 59.6)]) == [(5.0, "silence-end", 1.0), (30.0, "silence-start", 1.0)]
    assert bounds([], silences=[(0.5, 59.5)]) == []
    assert bounds([], silences=[(1.0, 59.0)]) == [(1.0, "silence-start", 1.0), (59.0, "silence-end", 1.0)]
    # more than four bars of beats, or there is no curve to read
    assert _analyse(frames[:16], peaks=[(8, 1.0)])["boundaries"] == [] and len(_analyse(frames[:17], peaks=[(8, 1.0)])["boundaries"]) == 1
    an = _analyse(frames, peaks=[(8, 0.5), (11, 0.4)], grid=100.0)
    assert [b["on_downbeat"] for b in an["boundaries"]] == [True, False]
    moved, = _analyse(frames, peaks=[(9, 0.5)], grid=20.0)["boundaries"]             # half a beat is 1.5 s there: the bar line, 1 s away
    assert round(moved["t"], 1) == 8.0 and moved["on_downbeat"]


def test_what_a_phrase_is_told_apart_by():
    """One row for each beat: the mean of every band from this beat to the next, and twice the mean level."""
    F = _analyse(_bars(20), level=[(0, 5, -30.0)])["F"]
    edges = _bars(20) + [_bars(20)[-1] + 86]
    assert F.shape == (20, 41) and _near(F[:, 40], [-60.0] * 5 + [-40.0] * 15, 0.3)
    assert _near(F[:, 0], [(a + b - 1) / 2 for a, b in zip(edges, edges[1:])], 0.51) and _near(F[:, 7] - F[:, 0], [7] * 20)


def test_the_phrases_between_the_boundaries():
    an = _analyse(_bars(20, 0.5), silences=[(10.0, 10.2), (30.0, 40.0)], level=[(0, 10, -12.0), (30, 40, -70.0)], dur=50.0)
    assert [(p["index"], p["start"], p["end"], p["beats"], p["bars"], p["level_db"], p["silent"]) for p in an["phrases"]] == [
        (1, 0.0, 10.0, 10, 2.5, -12.0, False), (2, 10.2, 30.0, 10, 2.5, -20.0, False), (3, 30.0, 40.0, 0, 0.0, -70.0, True),
        (4, 40.0, 50.0, 0, 0.0, -20.0, False)], an["phrases"]                        # a fifth of a second is no phrase
    assert an["loudness"]["hop"] == 0.5 and an["loudness"]["db"] == [-12.0] * 20 + [-20.0] * 40 + [-70.0] * 20 + [-20.0] * 20


def test_a_quarter_of_a_second_is_a_phrase():
    starts = [p["start"] for p in _analyse(silences=[(10.0, 10.25)])["phrases"]]
    assert starts == [0.0, 10.0, 10.25]


def test_an_analysis_is_written_to_the_millisecond():
    """Times and strengths have three decimals and tempi two: the numbers here all have more."""
    frames = [int(k * 71.3) for k in range(1, 40)]
    an = _analyse(frames, [(t + 1 / 7, 0.9 + t / 7000) for t in range(2, 40)], silences=[(41 + 1 / 7, 50 + 1 / 9)], bpm=72.34567, meter=3,
                  level=[(9, 60, -20 - 1 / 7)], peaks=[(9, 1 / 7), (20, 2 / 7)], dur=59 + 1 / 7, bpm_hint=1)
    three = {"duration": [an["duration"]], "fps": [an["analysis_fps"]], "confidence": [an["tempo"]["confidence"]],
             "downbeat": [an["tempo"]["downbeat_confidence"]], "beats": an["beats"], "downbeats": an["downbeats"],
             "onset times": [t for t, _ in an["onsets"]], "onsets": [s for _, s in an["onsets"]], "hit times": [t for t, _ in an["hits"]],
             "hits": [s for _, s in an["hits"]], "from": [a for a, _ in an["silences"]], "to": [b for _, b in an["silences"]],
             "boundaries": [b["t"] for b in an["boundaries"]], "strengths": [b["strength"] for b in an["boundaries"]],
             "curve times": [t for t, _ in an["novelty"]], "curve": [v for _, v in an["novelty"]],
             "starts": [p["start"] for p in an["phrases"]], "ends": [p["end"] for p in an["phrases"]]}
    assert {k: _decimals(*v) for k, v in three.items()} == dict.fromkeys(three, 3)
    assert _decimals(an["tempo"]["bpm"]) == 2 and an["tempo"]["acf_bpm"] == 72.35
    assert _decimals(*[p["bars"] for p in an["phrases"]]) == 2 and _decimals(*[p["level_db"] for p in an["phrases"]]) == 1
    assert an["analysis_fps"] == 86.133 and an["duration"] == 59.143


# ---- whole analyses, held to a record ----------------------------------------------------------------------------------

def _flams(path):
    """Notes in pairs 80 ms apart, a rest of 0.6 s, a note under a loud one, and a fade: the crowded cases."""
    sr, rng = 22050, np.random.default_rng(5)
    x = np.zeros(20 * sr)
    times = [0.1, 0.5, 0.58, 1.5, 2.5, 2.58, 3.5, 4.5, 5.5, 5.58, 6.5, 7.1, 8.5, 9.5, 9.62, 10.5, 11.5, 12.5, 12.58, 13.5, 14.5, 15.5,
             16.5, 17.5, 18.5, 19.95]
    for k, t in enumerate(times):
        i = int(t * sr)
        m = min(len(x) - i, int(0.5 * sr))
        x[i:i + m] += (1.0, 0.3, 0.7, 0.15)[k % 4] * rng.standard_normal(m) * np.exp(-np.arange(m) / (0.05 * sr))
    x += 0.003 * rng.standard_normal(len(x))
    x[int(13.6 * sr):int(14.2 * sr)] = 0
    write_wav(path, x)


def _swells(path):
    """Two-second chords at three loudnesses over eighth notes at 132: phrases, and levels to match an intent against."""
    sr = 22050
    t = np.arange(36 * sr) / sr
    level = np.interp(t, [0, 9, 9.1, 20, 20.1, 28, 28.1, 36], [0.1, 0.1, 0.5, 0.5, 0.2, 0.2, 0.9, 0.9])
    chord = np.where(t < 9, 220, np.where(t < 20, 330, np.where(t < 28, 165, 440)))
    beat = (t * 132 / 60) % 1
    eighth = (t * 132 / 30) % 1
    x = np.sin(2 * np.pi * chord * t) * (0.3 + np.exp(-beat * 9) + 0.4 * np.exp(-eighth * 12))
    write_wav(path, level * x)


def _stand_in(path):
    import runpy
    said(runpy.run_path(os.path.join(EXAMPLE, "stand_in_score.py"))["main"], path)


SIGNALS = {
    "stand-in": (_stand_in, {}),
    "clicks with a rest and a new chord": (lambda p: click_track(p, bpm=100, dur=32, silence=(20.4, 21.6), change_at=9.6, lead=0.3), {}),
    "a waltz played loosely": (lambda p: plucked_track(p, bpm=84, dur=30, meter=3, jitter_ms=10, noise_db=-40, lead=1.3, seed=3), {"meter": 3}),
    "pairs of notes": (_flams, {}),
    "swells": (_swells, {"bpm_hint": 120.0, "title": "Swells"}),
    "forced": (lambda p: click_track(p, bpm=70, dur=20, silence=(9, 9.6), seed=2), {"bpm_force": 140}),
    "hiss": (lambda p: write_wav(p, np.random.default_rng(1).standard_normal(22050 * 6)), {}),
    "nothing": (lambda p: _wav(p, 2, 1, 22050, bytes(44100 * 5)), {}),
    "one short note": (lambda p: write_wav(p, np.exp(-np.arange(22050) / 900) * np.random.default_rng(1).standard_normal(22050)), {}),
}


def _analyses():
    out = {}
    with tmpdir() as d:
        path = os.path.join(d, "a.wav")
        for name, (make, args) in SIGNALS.items():
            make(path)
            out[name] = json.loads(json.dumps(B.strip(B.analyse(path, **args))))
    return out


def _differences(a, b, where=""):
    """Where two analyses differ: times by more than 2 ms, levels and strengths by more than half a hundredth."""
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return [f"{where}: {sorted(a)} against {sorted(b)}"]
        return [x for k in a for x in _differences(a[k], b[k], f"{where}.{k}")]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{where}: {len(a)} against {len(b)}"]
        return [x for i, (p, q) in enumerate(zip(a, b)) for x in _differences(p, q, f"{where}[{i}]")]
    if isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
        tol = 0.11 if ".db[" in where or "level_db" in where else 0.02 if "bpm" in where or "alternatives" in where else 0.005
        return [] if abs(a - b) <= tol else [f"{where}: {a} against {b}"]
    return [] if a == b else [f"{where}: {a!r} against {b!r}"]


def test_whole_analyses_against_the_record():
    with open(RECORD, encoding="utf-8") as f:
        record = json.load(f)
    found = _differences(_analyses(), record)
    assert not found, "\n".join(found[:20])


def _held_note(path, cut):
    """Seventeen notes, one every half second. The last is held to the end of the file: cut off there, or faded out."""
    x = np.zeros(int(9.3 * B.SR))
    for k in range(17):
        s = int((0.5 + 0.5 * k) * B.SR)
        n = len(x) - s if k == 16 else B.SR // 2
        t = np.arange(n) / B.SR
        x[s:s + n] += 0.4 * np.sin(2 * np.pi * (220 if k % 4 else 330) * t) * np.minimum(1, t / 0.004) * (np.exp(-4 * t) if k < 16 else 1)
    if not cut:
        x[-B.SR // 5:] *= np.linspace(1, 0, B.SR // 5)
    write_wav(path, x)


def test_a_file_that_ends_in_mid_tone_has_no_attack_at_its_end():
    with tmpdir() as d:
        path = os.path.join(d, "a.wav")
        found = []
        for cut in (False, True):
            _held_note(path, cut)
            found.append(B.analyse(path))
        faded, cut = found
        assert len(faded["beats"]) == 17 and abs(faded["onsets"][-1][0] - 8.5) < 0.01
        for key in ("beats", "downbeats", "onsets", "hits", "silences"):
            assert cut[key] == faded[key], key


def test_only_the_windows_that_run_past_the_end_are_left_out():
    """Noise that grows louder all the time rises somewhere in every frame, up to the last one that is all in the file."""
    n = 86 * B.HOP                                  # a whole number of steps: one window ends exactly with the file
    x = np.random.default_rng(0).standard_normal(n) * np.linspace(0.01, 0.3, n)
    f = B.features(x)
    inside = [i * B.HOP + B.NFFT // 2 <= len(x) for i in range(f["n"])]
    assert 0 < inside.count(False) < 6
    assert (f["flux"][1:] > 0).tolist() == inside[1:] and not f["bass"][[not i for i in inside]].any()


if __name__ == "__main__" and "--record" in sys.argv:
    with open(RECORD, "w", encoding="utf-8") as f:
        json.dump(_analyses(), f, separators=(",", ":"))
    print(f"wrote {RECORD}")
