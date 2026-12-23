import json
import os

import numpy as np

from helpers import click_track, plucked_track, tmpdir

import beatmap as B
from beat_accuracy import f_measure, measure


def _nearest_err(found, truth):
    found = np.array(found)
    return np.array([np.min(np.abs(found - t)) for t in truth])


def test_tempo_beats_and_downbeats():
    with tmpdir() as d:
        truth = click_track(os.path.join(d, "a.wav"), bpm=100, dur=30)
        an = B.analyse(os.path.join(d, "a.wav"))
        assert abs(an["tempo"]["bpm"] - 100) < 1.0, an["tempo"]
        err = _nearest_err(an["beats"], truth[2:-2])
        assert np.median(err) < 0.008, np.median(err)          # beats snap to the true attack
        bars = truth[::4]
        assert np.median(_nearest_err(an["downbeats"], bars[1:-1])) < 0.01   # beat one found


def test_tempo_and_beats_at_known_tempi():
    """Clicks at six tempi inside the default search range: the tempo to a fifth of a percent, every beat found
    and none invented, beat one of the bar on the bar."""
    for bpm in (60, 72, 84, 96, 110, 126):
        r = measure(lambda p, b: click_track(p, bpm=b, dur=30, lead=0.5), bpm)
        assert r["tempo_err"] < 0.002, r
        assert r["precision"] == 1.0 and r["recall"] == 1.0, r
        assert np.median(r["timing"]) < 0.004, r
        assert r["bar_ok"], r


def test_plucked_notes_played_loosely():
    """Pitched notes with a 4 ms attack, off-beats, a pad, and every beat 8 ms early or late at random."""
    for bpm in (66, 90, 120):
        r = measure(lambda p, b: plucked_track(p, bpm=b, dur=30, jitter_ms=8.0, seed=b), bpm)
        assert r["tempo_err"] < 0.003, r
        assert r["f"] >= 0.97, r
        assert np.median(r["timing"]) < 0.005, r
        assert r["bar_ok"], r


def test_a_loud_noise_floor_costs_timing_but_stays_inside_a_frame():
    r = measure(lambda p, b: plucked_track(p, bpm=b, dur=30, jitter_ms=8.0, noise_db=-30.0, seed=b), 90)
    assert r["tempo_err"] < 0.003 and r["f"] >= 0.97, r
    assert np.percentile(r["timing"], 90) < 1 / 24, r                  # one frame of a 24 fps film


def test_downbeat_at_slow_tempi():
    """Beat one is read from the peak near each beat, not the single frame under it (which misses at 56 and 60)."""
    for bpm in (56, 60, 64):
        with tmpdir() as d:
            truth = click_track(os.path.join(d, "a.wav"), bpm=bpm, dur=40)
            an = B.analyse(os.path.join(d, "a.wav"))
        assert np.median(_nearest_err(truth[::4], an["downbeats"])) < 0.01, (bpm, an["downbeats"][:3])


def test_no_beat_before_the_music_or_after_it():
    """Two seconds of noise floor before the first note and silence after the last: the grid starts on the first
    note and ends on the last, with neither stepped over."""
    with tmpdir() as d:
        truth = plucked_track(os.path.join(d, "a.wav"), bpm=100, dur=30, noise_db=-40.0, lead=2.0)
        an = B.analyse(os.path.join(d, "a.wav"))
    assert abs(an["beats"][0] - truth[0]) < 0.07, an["beats"][:3]
    assert abs(an["beats"][-1] - truth[-1]) < 0.07, an["beats"][-3:]
    assert len(an["beats"]) == len(truth)


def test_last_note_cut_off_by_the_end_of_the_file():
    """The click of a note cut off at the end of the file is not a beat, and the real last beat is kept."""
    for bpm, dur in ((61, 20), (73, 20), (109, 20)):
        with tmpdir() as d:
            truth = click_track(os.path.join(d, "a.wav"), bpm=bpm, dur=dur)
            an = B.analyse(os.path.join(d, "a.wav"))
        assert abs(an["beats"][-1] - truth[-1]) < 0.01, (bpm, an["beats"][-3:], truth[-1])


def test_a_fast_pulse_reads_half_tempo_until_hinted():
    """The search is centred on the hint. At 160 BPM with the default hint the grid is 80: every beat reported is
    a real one, every second real one is missing. The hint or a forced tempo gives the full grid."""
    with tmpdir() as d:
        truth = click_track(os.path.join(d, "a.wav"), bpm=160, dur=30, lead=0.5)
        half = B.analyse(os.path.join(d, "a.wav"))
        hinted = B.analyse(os.path.join(d, "a.wav"), bpm_hint=160)
        forced = B.analyse(os.path.join(d, "a.wav"), bpm_force=160)
    assert abs(half["tempo"]["bpm"] - 80) < 0.2 and 160.0 in [round(a) for a in half["tempo"]["alternatives"]]
    _, precision, recall = f_measure(half["beats"], truth)
    assert precision >= 0.97 and 0.45 < recall < 0.55, (precision, recall)
    for an in (hinted, forced):
        assert abs(an["tempo"]["bpm"] - 160) < 0.3, an["tempo"]
        assert f_measure(an["beats"], truth)[0] >= 0.98


def test_a_note_on_the_first_sample_is_the_one_beat_missed():
    """Known limit: nothing comes before the first sample, so a note there is not an onset. The rest is exact."""
    with tmpdir() as d:
        truth = click_track(os.path.join(d, "a.wav"), bpm=100, dur=30)
        an = B.analyse(os.path.join(d, "a.wav"))
    _, precision, _ = f_measure(an["beats"], truth)
    assert precision == 1.0
    assert f_measure(an["beats"], truth[1:])[2] == 1.0


def test_grid_tempo_is_not_quantised_and_counts_gaps():
    beats = np.r_[np.arange(0, 20, 0.5), np.arange(22, 40, 0.5)]        # 120 BPM with four beats dropped
    assert abs(B.grid_tempo(beats) - 120.0) < 1e-9
    nudged = beats.copy()
    nudged[7] += 0.03                                                    # one misplaced beat does not move it
    assert abs(B.grid_tempo(nudged) - 120.0) < 1e-9


def test_onsets_refined_to_the_attack():
    with tmpdir() as d:
        truth = click_track(os.path.join(d, "a.wav"), bpm=120, dur=12)
        an = B.analyse(os.path.join(d, "a.wav"))
        err = _nearest_err([o[0] for o in an["onsets"]], truth)
        assert np.percentile(err, 90) < 0.006, err


def test_silence_and_phrase_boundaries():
    with tmpdir() as d:
        click_track(os.path.join(d, "a.wav"), bpm=120, dur=32, silence=(20.0, 21.0), change_at=12.0)
        an = B.analyse(os.path.join(d, "a.wav"))
        assert any(abs(a - 20.0) < 0.1 and abs(b - 21.0) < 0.06 for a, b in an["silences"]), an["silences"]
        ts = [b["t"] for b in an["boundaries"]]
        assert any(abs(t - 12.0) < 0.6 for t in ts), ts            # the chord entering is a phrase change
        assert any(abs(t - 21.0) < 0.03 for t in ts), ts           # the music re-entering, on its attack


def test_cut_plan_lands_on_beats_and_fills_the_span():
    with tmpdir() as d:
        truth = click_track(os.path.join(d, "a.wav"), bpm=120, dur=20)
        an = B.analyse(os.path.join(d, "a.wav"))
        plan = B.plan_cuts(an, [1.0] * 5, start=0.0, end=20.0)
        shots = plan["shots"]
        assert len(shots) == 5
        assert abs(shots[0]["start"]) < 1e-9 and abs(shots[-1]["end"] - 20.0) < 1e-6
        cuts = [s["end"] for s in shots[:-1]]
        assert np.max([np.min(np.abs(np.array(truth) - c)) for c in cuts]) < 0.01
        assert all(1.5 <= s["dur"] <= 12 for s in shots)


def test_pins_are_hard_constraints():
    with tmpdir() as d:
        click_track(os.path.join(d, "a.wav"), bpm=120, dur=24)
        an = B.analyse(os.path.join(d, "a.wav"))
        plan = B.plan_cuts(an, [4, 4, 4, 4, 4, 4], ids=list("abcdef"), start=0, end=24,
                           pins=[None, None, 9.0, None, None, None])
        c = next(s for s in plan["shots"] if s["id"] == "c")
        assert abs(c["start"] - 9.0) <= B.PIN_TOL


def test_default_end_is_where_the_music_stops():
    with tmpdir() as d:
        click_track(os.path.join(d, "a.wav"), bpm=120, dur=20, silence=(16.0, 20.0))
        an = B.analyse(os.path.join(d, "a.wav"))
        plan = B.plan_cuts(an, [1.0] * 4)
        assert 15.5 < plan["end"] < 16.0, plan["end"]                # after the last click (15.5 s), before 16
        assert plan["end"] == an["silences"][-1][0]


def test_intent_ranks_the_take_that_matches():
    with tmpdir() as d:
        click_track(os.path.join(d, "a.wav"), bpm=120, dur=24, change_at=12.0)     # gets louder at 12 s
        an = B.analyse(os.path.join(d, "a.wav"))
        rising = B.intent_match(an, {"points": [[0, 0.2], [11.9, 0.2], [12.1, 0.9], [24, 0.9]]})
        falling = B.intent_match(an, {"points": [[0, 0.9], [11.9, 0.9], [12.1, 0.2], [24, 0.2]]})
        assert rising["score"] > falling["score"]


def test_cli_writes_json_and_png():
    with tmpdir() as d:
        wav = os.path.join(d, "a.wav")
        click_track(wav, bpm=90, dur=16)
        js, png = os.path.join(d, "a.json"), os.path.join(d, "a.png")
        B.main([wav, "--shots", "4", "--json", js, "--png", png])
        data = json.load(open(js))
        for k in ("tempo", "beats", "downbeats", "onsets", "hits", "silences", "phrases", "boundaries", "cut_plan"):
            assert k in data
        assert len(data["cut_plan"]["shots"]) == 4
        from PIL import Image
        assert Image.open(png).size[0] == 2400
