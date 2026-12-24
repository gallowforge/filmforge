import copy
import json
import os

from helpers import EXAMPLE, said, tmpdir, write

import forgekit as fk
import shotlist as SL

EX = fk.load_yaml(os.path.join(EXAMPLE, "shotlist.yaml"))


def test_example_validates_clean():
    E, W = SL.validate(EX, fk.load_yaml(os.path.join(EXAMPLE, "continuity.yaml")))
    assert E == [] and W == [], (E, W)


def test_errors_are_caught():
    sl = copy.deepcopy(EX)
    sl["shots"][1]["id"] = "s01"                  # duplicate id
    sl["shots"][2]["scene"] = "S9"                # unknown scene
    sl["shots"][3]["dur"] = -1                    # bad duration
    sl["shots"][4]["refs"] = ["nope"]             # unknown asset
    sl["shots"][5]["kind"] = "hologram"           # bad kind
    sl["shots"][0]["cut_on"] = "vibe"             # bad cut point
    E, _ = SL.validate(sl)
    text = "\n".join(E)
    for needle in ("used twice", "S9", "positive number", "'nope'", "hologram", "vibe"):
        assert needle in text, (needle, text)


def test_craft_warnings():
    sl = copy.deepcopy(EX)
    sl["shots"][0]["dur"] = 1.0                                         # too short to read
    sl["shots"][2]["narration"] = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
    sl["shots"][3]["refs"] = ["sheet_moth"]                             # the girl's sheet is missing
    _, W = SL.validate(sl)
    text = "\n".join(W)
    assert "shorter than the eye" in text
    assert "words in" in text
    assert "sheet_girl is not attached" in text


def test_retime_is_frame_exact():
    sl = copy.deepcopy(EX)
    plan = {"start": 0.0, "end": 36.15, "shots": [
        {"id": s["id"], "start": 0, "end": e, "dur": 0, "target": 6, "cut": "beat"}
        for s, e in zip(sl["shots"], [6.01, 11.98, 18.02, 24.0, 30.013, 36.15])]}
    out, changes = SL.retime(sl, {"cut_plan": plan})
    durs = [s["dur"] for s in out["shots"]]
    for d in durs:
        assert abs(d * 24 - round(d * 24)) < 1e-3                      # whole frames
    assert abs(sum(durs) - round(36.15 * 24) / 24) < 1e-3              # no drift


def test_stats_measure_cuts_on_the_music():
    bm = {"file": "x.wav", "duration": 37.0, "beats": [i * 0.5 for i in range(80)], "downbeats": [i * 2.0 for i in range(20)],
          "boundaries": [{"t": 12.0}, {"t": 24.0}], "hits": [[6.0, 1.0]], "onsets": []}
    text, res = SL.stats(EX, bm)
    assert res["on_music"] == res["cuts"] == 5
    assert "cuts on the music: 5/5" in text


def test_cli_validate_exit_codes():
    with tmpdir() as d:
        bad = os.path.join(d, "bad.yaml")
        fk.dump_yaml({"title": "x", "shots": [{"id": "a"}]}, bad)
        assert SL.main(["validate", bad]) == 1
        assert SL.main(["validate", os.path.join(EXAMPLE, "shotlist.yaml")]) == 0


# ---- every rule of the validator, one fault at a time ------------------------------------------------------------------

def _film(**over):
    """A shot list with nothing wrong with it; `shot`, `asset` and `scene` change the one entry of that kind."""
    sl = {"title": "T", "scenes": [{"id": "A"}], "characters": ["girl"],
          "assets": [{"id": "sheet", "kind": "sheet", "character": "girl"}],
          "shots": [dict({"id": "s1", "scene": "A", "dur": 4, "beat": "b"}, **over.pop("shot", {}))]}
    sl["assets"][0].update(over.pop("asset", {}))
    sl["scenes"][0].update(over.pop("scene", {}))
    sl.update(over)
    return {k: v for k, v in sl.items() if v != "GONE"}


FRAMINGS = ("aerial, close, extreme-close, extreme-wide, insert, medium, medium-close, medium-wide, over-shoulder, pov, "
            "two-shot, wide")
MOTION = ("ashc, bolts, crack, crop, emberc, fire, flick, fog, fogc, life, note, sand, shake, shim, sweep, threads, tin, "
          "title, tout, words")


def test_every_error_the_validator_can_find():
    other = {"id": "s2", "scene": "A", "dur": 4, "beat": "b"}
    first = {"id": "s1", "scene": "A", "dur": 4, "beat": "b"}
    cases = [
        (_film(title="GONE"), "missing top-level 'title'"),
        (_film(fps=0), "fps must be a positive number"), (_film(fps="24"), "fps must be a positive number"),
        (_film(fps=True), "fps must be a positive number"),
        (_film(scenes=["A"], shot={"scene": "A"}), "scene entry without an id: 'A'"),
        (_film(scenes=[{"id": "A"}, {"name": "x"}, {"id": "B"}]), "scene entry without an id: {'name': 'x'}"),
        (_film(scenes=[{"id": "A"}, {"id": "A"}]), "scene id 'A' is used twice"),
        (_film(assets=["x"]), "asset entry without an id: 'x'"),
        (_film(assets=[{"kind": "plate"}, {"id": "p", "kind": "plate"}], shot={"refs": ["p"]}),
         "asset entry without an id: {'kind': 'plate'}"),
        (_film(assets=[{"id": "p", "kind": "plate"}] * 2), "asset id 'p' is used twice"),
        (_film(asset={"kind": "prop"}), "asset sheet: kind 'prop' is not one of ['code', 'music', 'other', 'plate', 'proof',"
                                        " 'sheet', 'video', 'voice']"),
        (_film(asset={"character": ["girl", "moth"]}), "asset sheet: character 'moth' is not declared"),
        (_film(asset={"kind": "music"}), "asset sheet: music needs seconds"),
        (_film(asset={"kind": "voice", "seconds": "9"}), "asset sheet: voice needs seconds"),
        (_film(shots=[]), "shots must be a non-empty list"), (_film(shots={"s1": {}}), "shots must be a non-empty list"),
        (_film(shots=["x", first]), "shot #1 is not a mapping"),
        (_film(shots=[first, {"scene": "A", "dur": 4, "beat": "b"}]), "shot #2 has no id"),
        (_film(shots=[first, other, first]), "shot s1: id used twice"),
        (_film(shot={"scene": "Z"}), "shot s1: scene 'Z' is not declared"),
        (_film(shot={"dur": 0}), "shot s1: dur must be a positive number of seconds"),
        (_film(shot={"dur": None}), "shot s1: dur must be a positive number of seconds"),
        (_film(shot={"dur": "4s"}), "shot s1: dur must be a positive number of seconds"),       # a typo, not a crash
        (_film(shot={"kind": "gif"}), "shot s1: kind 'gif' is not one of ['code', 'painting', 'reuse', 'video']"),
        (_film(shot={"beat": "  "}), "shot s1: beat is empty (what happens, in one line)"),
        (_film(shot={"characters": ["moth"]}), "shot s1: character 'moth' is not declared"),
        (_film(shot={"refs": ["map"]}), "shot s1: ref 'map' is not an asset"),
        (_film(shot={"cut_on": "vibe"}), "shot s1: cut_on 'vibe' is not one of ['accent', 'beat', 'downbeat', 'free', 'hit',"
                                         " 'phrase', 'silence']"),
        (_film(shot={"status": "done"}), "shot s1: status 'done' is not one of ['accepted', 'cut', 'fixed', 'painted',"
                                         " 'planned', 'prompted', 'rendered', 'repaint']"),
        (_film(shot={"priority": 0}), "shot s1: priority must be 1 (must), 2 or 3 (nice to have)"),
        (_film(shot={"priority": 4}), "shot s1: priority must be 1 (must), 2 or 3 (nice to have)"),
        (_film(shot={"pin": -1}), "shot s1: pin must be the score time (seconds) where this shot starts"),
        (_film(shot={"pin": "9"}), "shot s1: pin must be the score time (seconds) where this shot starts"),
        (_film(shot={"poses": 0}), "shot s1: poses must be a whole number of paintings, 1 or more"),
        (_film(shot={"poses": 1.5}), "shot s1: poses must be a whole number of paintings, 1 or more"),
        (_film(shot={"kind": "reuse"}), "shot s1: a reuse shot needs reuse_of: <shot id>"),
        (_film(shot={"kind": "reuse", "reuse_of": "s9"}), "shot s1: reuse_of 's9' is not a shot"),
        (_film(shot={"motion": "fog"}), "shot s1: motion must be a mapping of effect: value (or 'none')")]
    for sl, want in cases:
        assert SL.validate(sl) == ([want], []), (want, SL.validate(sl))
    # a broken entry does not hide what comes after it
    two = _film(scenes=[{"id": "A"}, {"name": "x"}, {"id": "B"}], shots=["x", dict(first, scene="B", dur=0)])
    assert SL.validate(two)[0] == ["scene entry without an id: {'name': 'x'}", "shot #1 is not a mapping",
                                   "shot s1: dur must be a positive number of seconds"]
    assert SL.validate(_film(shot={"dur": 0, "narration": "words"})) == (["shot s1: dur must be a positive number of seconds"], [])
    assert SL.validate(["x"]) == (["the file is not a YAML mapping"], [])
    assert SL.validate({}) == (["missing top-level 'title'", "missing top-level 'shots'", "shots must be a non-empty list"], [])


def test_every_warning_the_validator_can_give():
    long = "one two three four five six seven eight nine ten"                                 # ten words
    cases = [
        (_film(asset={"character": None}), "asset sheet: a sheet should name its character (character: ...)"),
        (_film(scenes=[], shots=[{"id": "s1", "dur": 4, "beat": "b"}]), "shot s1: no scene"),
        (_film(shot={"framing": "huge"}), f"shot s1: framing 'huge' is not a standard size ({FRAMINGS})"),
        (_film(shot={"motion": {"fog": 1, "glow": 2}}), f"shot s1: motion key 'glow' is not a motion field ({MOTION})"),
        (_film(shot={"dur": 1.49}), "shot s1: a 1.49s painted hold is shorter than the eye needs to read a painting (1.5s)"),
        (_film(shot={"dur": 10.5}), "shot s1: a 10.5s painted hold is long; give it life in code (fog, particles, a sweep) or"
                                    " split it"),
        (_film(shot={"dur": 10.5, "kind": "video"}), "shot s1: 10.5s of video is past most models' single-clip length; split it"),
        (_film(shot={"characters": ["girl"]}), "shot s1: girl is in frame but their sheet sheet is not attached (style lock:"
                                               " every sheet, every prompt)"),
        (_film(shot={"characters": ["girl"], "kind": "video", "refs": []}),
         "shot s1: girl is in frame but their sheet sheet is not attached (style lock: every sheet, every prompt)"),
        (_film(shot={"narration": long}), "shot s1: narration is 10 words in 4s (2.5/s; keep it under 2.4/s or let it run"
                                          " across the cut)"),
        (_film(shot={"narration": "it's a cold night"}, narration_wps=0.9),
         "shot s1: narration is 4 words in 4s (1.0/s; keep it under 0.9/s or let it run across the cut)"),
        (_film(runtime_target=1), "shots add up to 4.0s but runtime_target is 1s (+300%)"),
        (_film(runtime_target=5), "shots add up to 4.0s but runtime_target is 5s (-20%)"),
        (_film(runtime_target=3.5), "shots add up to 4.0s but runtime_target is 3.5s (+14%)")]
    for sl, want in cases:
        assert SL.validate(sl) == ([], [want]), (want, SL.validate(sl))
    assert SL.validate(_film(), {"shots": {"s2": {}}}) == ([], ["shot s1 has no entry in the continuity ledger"])
    assert SL.validate(_film(), {"names": []}) == ([], ["shot s1 has no entry in the continuity ledger"])


def test_what_the_validator_lets_pass():
    ok = [_film(), _film(fps=23.976), _film(characters={"girl": {}}, shot={"characters": ["girl"], "refs": ["sheet"]}),
          _film(characters=[], shot={"characters": ["anyone"]}), _film(characters=[], assets=[]),
          _film(scenes="GONE"), _film(asset={"kind": "music", "seconds": 9}), _film(shot={"dur": 1.5}), _film(shot={"dur": 10}),
          _film(shot={"dur": 10, "kind": "video"}), _film(shot={"dur": 1, "kind": "video"}), _film(shot={"dur": 30, "kind": "code"}),
          _film(shot={"kind": "code", "characters": ["girl"]}), _film(shot={"motion": "none"}), _film(shot={"motion": {"fog": 1}}),
          _film(shot={"framing": "pov", "cut_on": "free", "status": "cut", "pin": 0, "poses": 1}),
          _film(shot={"priority": 1}), _film(shot={"priority": 2}), _film(shot={"priority": 3}),
          _film(shot={"narration": "a b c d", "dur": 2}, narration_wps=2), _film(runtime_target=0), _film(runtime_target=4.4),
          _film(runtime_target="60"), _film(runtime_target=10, shot={"dur": 11, "kind": "code"}), _film(fps=1),
          _film(shot={"dur": 0.3, "kind": "code"}),
          _film(shots=[{"id": "s1", "scene": "A", "dur": 4, "beat": "b"},
                       {"id": "s2", "scene": "A", "dur": 4, "beat": "b", "kind": "reuse", "reuse_of": "s1"}])]
    for sl in ok:
        assert SL.validate(sl, {"shots": {"s1": 1, "s2": 1}}) == ([], []), (sl, SL.validate(sl))


# ---- the numbers -------------------------------------------------------------------------------------------------------

def test_the_nearest_music_event():
    assert SL.nearest(5, []) == (None, None)
    for t, want in ((0, (1, -1)), (1, (1, 0)), (1.9, (1, 0.9)), (2.1, (3, -0.9)), (2, (1, 1)), (9, (4, 5))):
        got = SL.nearest(t, [1, 3, 4])
        assert got[0] == want[0] and abs(got[1] - want[1]) < 1e-9, (t, got)


STATS = {"title": "Small", "scenes": [{"id": "A", "name": "Night"}, {"id": "B"}],
         "assets": [{"kind": "sheet"}, {"kind": "plate"}, {"kind": "proof"}, {"kind": "music"}],
         "shots": [{"id": "s1", "scene": "A", "dur": 4, "characters": ["girl"], "narration": "it's so cold"},
                   {"id": "s2", "scene": "A", "dur": 6, "poses": 3, "characters": ["girl", "moth"]},
                   {"id": "s3", "scene": "B", "dur": 5, "kind": "video"}, {"id": "s4", "scene": "A", "dur": 5, "narration": "go"},
                   {"id": "s5"}]}
HEAD = """\
Small: 5 shots, 0:20.0 (20.00s)
  average shot 4.00s, shortest 0.00s, longest 6.00s
  kinds: painting 4, video 1
  paintings to make: 6 (plus 3 sheets, plates and proofs)

scene  name   starts  shots   secs   avg
-----  -----  ------  -----  -----  ----
A      Night  0:00.0      3  15.00  5.00
B             0:10.0      1   5.00  5.00
-             0:20.0      1   0.00  0.00

screen time: girl 10.0s (50%), moth 6.0s (30%)
narration: 2 lines, 4 words, 0.20 words/s over the film"""


def test_the_whole_of_stats():
    text, res = SL.stats(STATS)
    assert text == HEAD, text
    assert res == {"total": 20.0, "shots": 5}
    assert SL.stats({"shots": []})[0].startswith("untitled: 0 shots, 0:00.0 (0.00s)\n  kinds: \n")


def test_stats_before_any_shot_has_a_duration():
    text, res = SL.stats({"title": "T", "shots": [{"id": "a", "characters": ["girl"], "narration": "two words"}]})
    assert text.endswith("screen time: girl 0.0s (0%)\nnarration: 1 lines, 2 words") and res["total"] == 0
    assert SL.stats({"shots": [{"id": "a"}]}, {"duration": 9})[1]["coverage"] == 0


def test_where_each_cut_sits_on_the_score():
    # the film starts 1 s into the score: its cuts, at 4, 10, 15 and 20, are at 5, 11, 16 and 21 of the score
    bm = {"file": "x.wav", "duration": 16, "cut_plan": {"start": 1.0}, "boundaries": [{"t": 11.05}, {"t": 5.0}],
          "hits": [[5.0, 1], [11.0, 1]], "downbeats": [16.02], "beats": [16.0, 20.5], "onsets": [[21.06, 0.5], [21.0, 0.49]]}
    text, res = SL.stats(STATS, bm)
    assert text == HEAD + """

score: x.wav 0:16.0, film starts at 1.00s of the score; the score covers 75% of the film
cuts on the music: 4/4 within 60 ms  (phrase 2, downbeat 1, accent 1)
cut after      at  lands on  offset
---------  ------  --------  ------
s1          4.000  phrase     +0 ms
s2         10.000  phrase    -50 ms
s3         15.000  downbeat  -20 ms
s4         20.000  accent    -60 ms""", text
    assert res == dict(total=20.0, shots=5, cuts=4, on_music=4, coverage=75.0,
                       tally={"phrase": 2, "hit": 0, "downbeat": 1, "beat": 0, "accent": 1, "off-grid": 0})
    text, res = SL.stats(STATS, bm, tol=0.01)
    assert res["tally"] == {"phrase": 1, "hit": 1, "downbeat": 0, "beat": 1, "accent": 0, "off-grid": 1}
    assert text.endswith("s4         20.000  off-grid  +500 ms") and "cuts on the music: 3/4 within 10 ms" in text
    # no plan: the offset recorded in the shot list; no music at all: nothing to measure against
    text, res = SL.stats(dict(STATS, score_offset=2.0), {"file": "y", "duration": 30})
    assert "film starts at 2.00s of the score; the score covers 100% of the film" in text
    assert text.endswith("s4         20.000  off-grid       -") and res["on_music"] == 0
    assert "film starts at 0.00s" in SL.stats(STATS, {"beats": []})[0] and SL.stats(STATS, {"beats": []})[1]["coverage"] == 0
    assert "film starts at 0.00s" in SL.stats(dict(STATS, score_offset=2.0), {"cut_plan": {"end": 5}})[0]


def test_a_shot_without_a_duration_takes_no_time():
    text = SL.stats({"shots": [{"id": "s1", "scene": "A", "dur": 4, "characters": ["girl"]}, {"id": "s2", "scene": "B"},
                               {"id": "s3", "scene": "C", "dur": None, "characters": ["girl"]}, {"id": "s4", "scene": "D"}]})[0]
    assert [line.split()[1] for line in text.split("\n")[7:11]] == ["0:00.0", "0:04.0", "0:04.0", "0:04.0"], text
    assert text.endswith("screen time: girl 4.0s (100%)")


def test_the_tolerance_and_a_score_that_is_too_short():
    two = {"shots": [{"id": "s1", "dur": 4}, {"id": "s2", "dur": 4}]}
    text, res = SL.stats(two, {"duration": 4, "beats": [10.0], "cut_plan": {"start": 5.0}}, tol=1.0)
    assert res["on_music"] == 1 and res["coverage"] == 0 and "covers 0% of the film" in text      # a beat exactly at the limit
    assert "cuts on the music: 1/1 within 1000 ms" in text and text.endswith("s1         4.000  beat      -1000 ms"), text


def test_retime_rounds_each_cut_to_a_frame():
    sl = {"fps": 10, "shots": [{"id": 1, "dur": 3}, {"id": "b"}]}
    plan = {"start": 0.52, "shots": [{"id": "1", "end": 3.04, "cut": "beat"}, {"id": "b", "end": 5.16, "cut": "end"}]}
    out, changes = SL.retime(copy.deepcopy(sl), {"cut_plan": plan})
    assert out == {"fps": 10, "score_offset": 0.52, "shots": [{"id": 1, "dur": 2.5, "cut": "beat"}, {"id": "b", "dur": 2.2, "cut": "end"}]}
    assert changes == [(1, 3.0, 2.5, "beat"), ("b", 0.0, 2.2, "end")]
    assert SL.retime(copy.deepcopy(sl), {"cut_plan": plan}, fps=100)[0]["shots"][0]["dur"] == 2.52
    film = SL.retime({"shots": [{"id": "a"}]}, {"cut_plan": {"start": 0, "shots": [{"id": "a", "end": 1.02, "cut": "end"}]}})[0]
    odd = SL.retime({"shots": [{"id": "a"}]}, {"cut_plan": {"start": 0, "shots": [{"id": "a", "end": 1.04, "cut": "end"}]}})[0]
    assert odd["shots"][0]["dur"] == 1.0417                                     # 25 frames
    assert film["shots"][0]["dur"] == 1.0                                       # 24 frames a second unless told
    assert said(SL.retime, sl, {})[2] == "error: the beatmap JSON has no cut_plan: run beatmap.py with --shotlist first\n"
    code, _, err = said(SL.retime, sl, {"cut_plan": dict(plan, shots=plan["shots"][::-1])})
    assert code == 1 and err == ("error: the cut plan's shots do not match this shot list (ids or order differ): re-run "
                                 "beatmap.py --shotlist\n")


# ---- the command line --------------------------------------------------------------------------------------------------

def test_validate_from_the_command_line():
    with tmpdir() as d:
        path, led = os.path.join(d, "sl.yaml"), write(d, "led.yaml", "shots: {}\n")
        fk.dump_yaml(_film(), path)
        assert said(SL.main, ["validate", path]) == (0, "ok: 1 shots, no problems\n", "")
        warned = "warning shot s1 has no entry in the continuity ledger\n0 error(s), 1 warning(s) in 1 shots\n"
        assert said(SL.main, ["validate", path, "--ledger", led]) == (0, warned, "")
        assert said(SL.main, ["validate", path, "--ledger", led, "--strict"]) == (1, warned, "")
        fk.dump_yaml(_film(shot={"dur": 0}), path)
        assert said(SL.main, ["validate", path]) == (
            1, "ERROR   shot s1: dur must be a positive number of seconds\n1 error(s), 0 warning(s) in 1 shots\n", "")
        assert said(SL.main, ["validate", write(d, "list.yaml", "- a\n")]) == (
            1, "ERROR   the file is not a YAML mapping\n1 error(s), 0 warning(s) in 0 shots\n", "")


def test_stats_and_retime_from_the_command_line():
    with tmpdir() as d:
        path, out = os.path.join(d, "sl.yml"), os.path.join(d, "out.json")
        fk.dump_yaml(STATS, path)
        assert said(SL.main, ["stats", path]) == (0, HEAD + "\n", "")
        ends = zip(("s1", "s2", "s3", "s4", "s5"), (4, 10.5, 15, 20, 21))
        plan = {"start": 0, "shots": [{"id": i, "end": e, "cut": "beat"} for i, e in ends]}
        bm = write(d, "bm.json", json.dumps({"duration": 21, "beats": [4.05, 10.05, 15.05, 20.05], "cut_plan": plan}))
        code, text, _ = said(SL.main, ["stats", path, "--beatmap", bm, "--json", out])
        assert code == 0 and "4/4 within 60 ms" in text
        assert json.load(open(out))["on_music"] == 4 and open(out).read().startswith('{\n "total"')
        assert "0/4 within 40 ms" in said(SL.main, ["stats", path, "--beatmap", bm, "--tolerance", "0.04"])[1]
        before = open(path).read()
        code, text, _ = said(SL.main, ["retime", path, "--beatmap", bm])
        assert code == 0 and open(path).read() == before and text == (
            "shot    was    now  change  cut on\n----  -----  -----  ------  ------\n"
            "s1    4.000  4.000  +0.000  beat\ns2    6.000  6.500  +0.500  beat\ns3    5.000  4.500  -0.500  beat\n"
            f"s4    5.000  5.000  +0.000  beat\ns5    0.000  1.000  +1.000  beat\nwrote {d}/sl.retimed.yaml\n"), text
        assert fk.load_yaml(os.path.join(d, "sl.retimed.yaml"))["shots"][1]["dur"] == 6.5
        named = os.path.join(d, "named.yaml")
        assert said(SL.main, ["retime", path, "--beatmap", bm, "--out", named])[1].endswith(f"wrote {named}\n")
        assert os.path.exists(named) and open(path).read() == before
        assert said(SL.main, ["retime", path, "--beatmap", bm, "--in-place"])[1].endswith(f"wrote {path}\n")
        assert fk.load_yaml(path)["shots"][1]["dur"] == 6.5


def test_stats_and_retime_name_a_duration_that_is_not_a_number():
    want = "shot s02: dur must be a positive number of seconds"
    with tmpdir() as d:
        path = write(d, "sl.yaml", "title: t\nshots:\n  - {id: s01, scene: A, dur: 4, beat: a}\n"
                                   "  - {id: s02, scene: A, dur: 4s, beat: b}\n")
        assert want in SL.validate(fk.load_yaml(path))[0]
        assert said(SL.main, ["stats", path]) == (1, "", f"error: {want}\n")
        plan = {"start": 0, "shots": [{"id": "s01", "end": 4, "cut": "beat"}, {"id": "s02", "end": 8, "cut": "end"}]}
        bm = write(d, "bm.json", json.dumps({"cut_plan": plan}))
        assert said(SL.main, ["retime", path, "--beatmap", bm]) == (1, "", f"error: {want}\n")


def test_shots_missing_from_the_ledger_are_listed_in_film_order():
    names = ["s%02d" % n for n in (7, 3, 12, 1, 9, 5, 11, 2, 10, 4, 8, 6)]
    sl = {"title": "t", "shots": [{"id": n, "scene": "A", "dur": 4, "beat": "a"} for n in names]}
    W = SL.validate(sl, {"shots": {"other": {}}})[1]
    assert [w for w in W if "ledger" in w] == [f"shot {n} has no entry in the continuity ledger" for n in names]
