import json
import os

from helpers import FIXTURES, ROOT, environment, said, tmpdir, write

import budget as B
import forgekit as fk

PRICES = fk.load_yaml(os.path.join(ROOT, "config", "prices.yaml"))


def test_reproduces_a_finish_plan_to_the_cent():
    # 13 paintings + two score cues: the plan's own total was 66.26 of 70.71 credits
    sl = fk.load_yaml(os.path.join(FIXTURES, "finish_plan.yaml"))
    res = B.compute(sl, PRICES, credits=70.71, reserve_pct=0, retake=0)
    assert abs(res["total"] - 66.26) < 0.02, res["total"]
    assert res["fits"] and abs(res["margin"] - 4.45) < 0.02
    assert abs(res["by_stage"]["paint"][1] - 35.75) < 1e-6


def test_default_buffer_warns_and_exit_code_is_2():
    path = os.path.join(FIXTURES, "finish_plan.yaml")
    res = B.compute(fk.load_yaml(path), PRICES, credits=70.71)
    assert not res["fits"]
    assert B.main([path, "--credits", "70.71"]) == 2
    assert B.main([path, "--credits", "70.71", "--retake", "0", "--reserve", "0"]) == 0


def _sl(shots, assets=()):
    return {"title": "t", "scenes": [{"id": "A"}], "assets": list(assets), "shots": shots}


def test_video_costs_keyframe_plus_whole_clips():
    sl = _sl([{"id": "v", "scene": "A", "dur": 7, "kind": "video", "beat": "x"}])
    items = B.line_items(sl, PRICES, retake=0)
    clip = next(i for i in items if i["kind"] == "video")
    key = next(i for i in items if i["kind"] == "painting")
    assert abs(clip["base"] - 2 * 16.25) < 1e-9          # 7 s on a 5 s model = two clips
    assert abs(key["base"] - 2.75) < 1e-9


def test_fit_plan_converts_video_first_and_tiers():
    sl = _sl([{"id": "s01", "scene": "A", "dur": 5, "kind": "painting", "beat": "a"},
              {"id": "s02", "scene": "A", "dur": 5, "kind": "video", "beat": "b", "priority": 2},
              {"id": "s03", "scene": "A", "dur": 5, "kind": "painting", "beat": "c", "priority": 3}],
             [{"id": "score", "kind": "music", "seconds": 20}])
    res = B.compute(sl, PRICES, credits=20)
    assert not res["fits"]
    steps = res["fit_plan"]["steps"]
    assert "s02" in steps[0]["action"] and "painted key poses" in steps[0]["action"]
    assert res["fit_plan"]["fits"]
    names = [t["name"] for t in res["tiers"]]
    assert names == ["full plan", "painted holds only", "must-haves only"]
    assert res["tiers"][1]["total"] < res["tiers"][0]["total"]


def test_example_fits_its_credits():
    from helpers import EXAMPLE
    sl = fk.load_yaml(os.path.join(EXAMPLE, "shotlist.yaml"))
    res = B.compute(sl, PRICES, credits=70)
    assert res["fits"] and res["room_paintings"] >= 1


def test_another_provider_and_unit_from_its_own_price_table():
    """A film on other models, billed in dollars: named on the command line, or once in production.yaml."""
    other = os.path.join(FIXTURES, "other_prices.yaml")
    sl = {"title": "t", "assets": [{"id": "sheet_a", "kind": "sheet"}, {"id": "score", "kind": "music", "seconds": 60}],
          "shots": [{"id": "a", "dur": 4, "kind": "painting", "beat": "x"},
                    {"id": "b", "dur": 10, "kind": "video", "beat": "y"}]}
    res = B.compute(sl, fk.load_yaml(other), credits=10)
    by = {i["id"]: i for i in res["items"]}
    assert by["a"]["model"] == "example-image-pro" and abs(by["a"]["with_retakes"] - 0.08 * 1.25) < 1e-9
    assert abs(by["score"]["base"] - 0.24) < 1e-9
    video = [i for i in res["items"] if i["kind"] == "video"][0]
    assert abs(video["base"] - 2.40) < 1e-9                       # 10 s on an 8 s model is two whole clips
    assert abs(res["spendable"] - 9.0) < 1e-9 and res["fits"]     # this table's own 10% reserve


def test_room_for_more_paintings_is_a_whole_count_on_every_python():
    """0.70 to spare at 0.10 a painting is room for 7. Summing floats can leave 0.6999999; the count must not drop."""
    from helpers import EXAMPLE
    sl = fk.load_yaml(os.path.join(EXAMPLE, "shotlist.yaml"))
    res = B.compute(sl, fk.load_yaml(os.path.join(FIXTURES, "other_prices.yaml")), credits=2)
    assert abs(res["margin"] - 0.70) < 1e-9 and res["room_paintings"] == 7


def test_a_production_names_its_price_table_once():
    import shutil

    from helpers import copy_example, tmpdir

    import production as P
    with tmpdir() as d:
        film = copy_example(d)
        prod = os.path.join(film, "production.yaml")
        assert fk.prices_path(production=prod) == fk.default_prices()
        shutil.copy(os.path.join(FIXTURES, "other_prices.yaml"), os.path.join(film, "my-prices.yaml"))
        state = fk.load_yaml(prod)
        state["budget"]["prices"] = "my-prices.yaml"
        fk.dump_yaml(state, prod)
        sl = fk.load_yaml(os.path.join(film, "shotlist.yaml"))
        for item in sl.get("assets", []) + sl["shots"]:
            item.pop("model", None)                                # the example names no model; make sure of it
        fk.dump_yaml(sl, os.path.join(film, "shotlist.yaml"))
        assert fk.prices_path(production=prod) == os.path.join(film, "my-prices.yaml")
        assert fk.prices_path("explicit.yaml", prod) == "explicit.yaml"
        text = P.cmd_status(P.Prod(prod))
        # two sheets 0.24, the plate 0.10, 40 s of score 0.16, six paintings 0.60: 1.10 in this table's unit
        assert "plan 1.10" in text, text
        assert B.main([os.path.join(film, "shotlist.yaml"), "--production", prod]) == 0


# ---- each rule by itself, on a price table small enough to work by hand ------------------------------------------------

SMALL = {"models": {"img": {"per": "image", "credits": 2, "live": True, "use": "paintings"},
                    "mus": {"per": "second", "credits": 0.5, "live": True},
                    "vid": {"per": "clip", "seconds": 4, "credits": 10, "live": False},
                    "free": {}, "odd": {"per": "moon", "credits": 1}, "clip": {"per": "clip", "credits": 3}},
         "defaults": {"painting": "img", "sheet": "img", "music": "mus", "video": "vid"},
         "policy": {"reserve_pct": 10, "min_retake": 0.1, "retake": {"painting": 0.5, "sheet": 1.0, "video": 0.5, "music": 0.3}}}
SMALL["models"]["code"] = {"credits": 0}


def _raises(kind, call, *args):
    try:
        call(*args)
    except kind as e:
        return str(e)
    raise AssertionError(f"no {kind.__name__}")


def test_what_one_unit_costs():
    assert B.unit_cost(SMALL, "img") == 2 and B.unit_cost(SMALL, "img", 9) == 2 and B.unit_cost(SMALL, "free") == 0
    assert B.unit_cost(SMALL, "mus", 7) == 3.5
    assert [B.unit_cost(SMALL, "vid", s) for s in (0.5, 4, 4.01, 8, 8.5, 12)] == [10, 10, 20, 20, 30, 30]
    assert B.unit_cost(SMALL, "clip", 5) == 3 and B.unit_cost(SMALL, "clip", 5.5) == 6        # five seconds unless told
    assert B.unit_cost({"models": {"m": {"per": "clip", "seconds": 0.1, "credits": 1}}}, "m", 0.3) == 3    # not 4
    assert "'nope' is not in the price table" in _raises(KeyError, B.unit_cost, SMALL, "nope")
    assert _raises(ValueError, B.unit_cost, SMALL, "mus") == "model 'mus' is priced per second; the item needs seconds"
    assert _raises(ValueError, B.unit_cost, SMALL, "odd", 1) == "unknown pricing unit 'moon' for odd"


FILM = {"title": "Small", "assets": [
    {"id": "girl", "kind": "sheet", "count": 2, "takes": 3}, {"id": "cue", "kind": "music", "seconds": 8, "takes": 2},
    {"id": "extra", "model": "img", "stage": "sound", "priority": 3}, {"kind": "code"}],
    "shots": [{"id": "s1", "dur": 4}, {"id": "s2", "dur": 5, "poses": 3, "priority": 2, "model": "clip2"},
              {"id": "s3", "dur": 6, "kind": "video", "priority": 2, "takes": 2},
              {"id": "s4", "kind": "video", "video_seconds": 8, "keyframes": 0, "poses": 4, "dur": 3},
              {"id": "s5", "kind": "code", "dur": 2}, {"id": "s6", "kind": "reuse", "dur": 2, "priority": 3}]}
SMALL["models"]["clip2"] = {"per": "image", "credits": 1}


def _row(i):
    return (i["id"], i["kind"], i["model"], i["qty"], i["unit"], i["base"], i["retake"], round(i["with_retakes"], 9),
            i["stage"], i["priority"], i["seconds"], i["source"])


def test_every_billable_line_of_a_shot_list():
    items = B.line_items(FILM, SMALL)
    assert [_row(i) for i in items] == [
        ("girl", "sheet", "img", 6, 2, 12, 1.0, 24, "style", 1, None, "asset"),
        ("cue", "music", "mus", 2, 4, 8, 0.3, 10.4, "score", 1, 8, "asset"),
        ("extra", "other", "img", 1, 2, 2, 0.0, 2, "sound", 3, None, "asset"),
        ("?", "code", "code", 1, 0, 0, 0.0, 0, "motion", 1, None, "asset"),
        ("s1", "painting", "img", 1, 2, 2, 0.5, 3, "paint", 1, None, "shot"),
        ("s2", "painting", "clip2", 3, 1, 3, 0.5, 4.5, "paint", 2, None, "shot"),
        ("s3 keyframe", "painting", "img", 1, 2, 2, 0.5, 3, "paint", 2, None, "shot"),
        ("s3", "video", "vid", 2, 20, 40, 0.5, 60, "motion", 2, 6.0, "shot"),
        ("s4", "video", "vid", 1, 20, 20, 0.5, 30, "motion", 1, 8.0, "shot"),
        ("s5", "code", "code", 1, 0, 0, 0.0, 0, "motion", 1, None, "shot"),
        ("s6", "reuse", "code", 1, 0, 0, 0.0, 0, "paint", 3, None, "shot")]
    by = {i["id"]: i for i in items}
    assert (by["s3"]["poses_if_painted"], by["s3"]["keyframes"]) == (2, 1)
    assert (by["s4"]["poses_if_painted"], by["s4"]["keyframes"]) == (4, 0)
    # one retake figure for everything but the music, whose takes are planned
    assert [i["retake"] for i in B.line_items(FILM, SMALL, retake=0.2)] == [0.2, 0, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0, 0]
    # a video shot with nothing said is five seconds of one take, in a table with no policy at all
    bare = {"models": SMALL["models"], "defaults": SMALL["defaults"]}
    assert [_row(i)[3:8] for i in B.line_items({"shots": [{"id": "v", "kind": "video"}]}, bare)] == [
        (1, 2, 2, 0.0, 2), (1, 20, 20, 0.0, 20)]
    assert [_row(i)[9:11] for i in B.line_items({"shots": [{"id": "v", "kind": "video"}]}, bare)] == [(1, None), (1, 5.0)]
    keyed = B.line_items({"shots": [{"id": "v", "kind": "video", "dur": 4, "keyframes": 2, "keyframe_model": "clip2",
                                     "model": "clip"}]}, SMALL)
    assert [_row(i)[:6] for i in keyed] == [("v keyframe", "painting", "clip2", 2, 1, 2), ("v", "video", "clip", 1, 3, 3)]


def test_totals_by_stage():
    by, base, full = B.totals(B.line_items(FILM, SMALL) + [dict(stage="press", base=1.0, with_retakes=2.0)])
    assert {k: [round(x, 9) for x in v] for k, v in by.items()} == {
        "style": [12, 24], "score": [8, 10.4], "paint": [7, 10.5], "motion": [60, 90], "sound": [2, 2], "press": [1, 2]}
    assert abs(base - 90) < 1e-9 and abs(full - 138.9) < 1e-9


def test_video_told_in_painted_poses():
    items = B.line_items(FILM, SMALL)
    holds = {i["id"]: i for i in B.painted_holds(items, SMALL)}
    # s3 has a keyframe already, so two poses are one more painting; s4 has none, so four are four
    assert _row(holds["s3"])[1:9] == ("painting", "img", 1, 2, 2, 0.5, 3, "paint")
    assert _row(holds["s4"])[1:9] == ("painting", "img", 4, 2, 8, 0.5, 12, "paint")
    assert holds["s3"]["converted"] and holds["s1"] is items[4]
    lean = {i["id"]: i for i in B.painted_holds(B.line_items(FILM, SMALL, retake=0.2), SMALL)}
    assert lean["s4"]["retake"] == 0.2 and abs(lean["s4"]["with_retakes"] - 9.6) < 1e-9    # the smaller buffer is kept
    none = {i["id"]: i for i in B.painted_holds(B.line_items(FILM, SMALL, retake=0), SMALL)}
    assert none["s4"]["retake"] == 0.5                                                    # no buffer: the painting's own
    clip = dict(kind="video", retake=0.4)
    assert (B.painted_holds([clip], SMALL)[0]["qty"], B.painted_holds([dict(clip, keyframes=5)], SMALL)[0]["qty"]) == (2, 0)
    assert B.painted_holds([clip], {"models": SMALL["models"], "defaults": SMALL["defaults"]})[0]["retake"] == 0.3


def test_the_verdict_against_the_credits():
    res = B.compute(FILM, SMALL, credits=200)
    assert abs(res["spendable"] - 180) < 1e-9 and abs(res["margin"] - 43.1) < 1e-9 and res["fits"]
    assert res["room_paintings"] == 14 and "fit_plan" not in res                 # 43.1 at 3 a painting
    assert res["reserve_pct"] == 10 and res["spent"] == 0.0
    # painted: s3 costs 3 for 60 and s4 12 for 30; must-haves: the sheets, the cue, s1 and s4
    assert res["tiers"] == [dict(name="full plan", total=136.9, items=11, fits=True),
                            dict(name="painted holds only", total=61.9, items=11, fits=True),
                            dict(name="must-haves only", total=49.4, items=6, fits=True)]
    tight = B.compute(FILM, SMALL, credits=61.9, reserve_pct=0)
    assert not tight["fits"] and [t["fits"] for t in tight["tiers"]] == [False, True, True]
    assert tight["room_paintings"] == 0
    assert B.compute(FILM, SMALL, credits=136.9, reserve_pct=0)["fits"]          # exactly enough is enough
    assert not B.compute(FILM, SMALL, credits=136.89, reserve_pct=0)["fits"]
    no_credits = B.compute(FILM, SMALL)
    assert "fits" not in no_credits and "fits" not in no_credits["tiers"][0]
    bare = {"models": {"img": {"credits": 1}, "nil": {}}, "defaults": {"painting": "img"}}
    res = B.compute({"shots": [{"id": "a"}]}, bare, credits=100)                 # no policy: 5% held, 30% a repaint
    assert res["reserve_pct"] == 5 and res["room_paintings"] == int(94 / 1.3)
    assert B.compute({"shots": []}, dict(bare, defaults={"painting": "nil"}), credits=1)["room_paintings"] is None
    cheap = {"models": {"img": {"credits": 0.5}}, "defaults": {"painting": "img"}}
    assert B.compute({"shots": []}, cheap, credits=10, reserve_pct=0)["room_paintings"] == 15    # 10 at 0.65


def _plan(spendable, sl=FILM):
    return B.fit_plan(B.line_items(sl, SMALL), SMALL, spendable)


def test_the_cheapest_way_to_fit_in_a_director_s_order():
    def steps(plan):
        return [(s["action"], s["saved"]) for s in plan["steps"]]
    s3 = ("tell s3 in 2 painted key poses instead of video (motion in code)", 57.0)
    s4 = ("tell s4 in 4 painted key poses instead of video (motion in code)", 18.0)
    assert _plan(136.9) == dict(steps=[], total=136.9, fits=True, short_by=0.0)
    p = _plan(79.9)                                       # the optional clip alone is enough
    assert steps(p) == [s3] and p["total"] == 79.9 and p["fits"]
    p = _plan(62)
    assert steps(p) == [s3, s4] and p["total"] == 61.9 and p["fits"]
    p = _plan(45.9)
    # 6 sheets 12 x 0.9 = 10.8, the cue 8 x 0.2 = 1.6, paintings (2 + 3 + 2 + 2 + 8) x 0.4 = 6.8
    assert steps(p)[:2] == [s3, s4] and steps(p)[2] == ("lower the retake buffer to 10% (fix more slips in code)", 19.2)
    assert p["total"] == 42.7 and p["fits"] and len(p["steps"]) == 3
    p = _plan(38)                                         # then optional shots, dearest first, then optional assets
    assert steps(p)[3:] == [("drop optional shot s2 (priority 2)", 3.3), ("drop optional shot s3 keyframe (priority 2)", 2.2)]
    assert p["total"] == 37.2 and p["fits"]
    p = _plan(10)
    assert steps(p)[3:] == [("drop optional shot s2 (priority 2)", 3.3), ("drop optional shot s3 keyframe (priority 2)", 2.2),
                            ("drop optional shot s3 (priority 2)", 2.2), ("drop optional asset extra (priority 3)", 2.0)]
    assert p == dict(steps=p["steps"], total=33.0, fits=False, short_by=23.0)


def test_the_order_of_the_changes():
    """Priority 3 goes before priority 2 and the dearest first, for clips and for what is dropped."""
    clips = {"shots": [{"id": "a", "kind": "video", "dur": 4, "priority": 1}, {"id": "b", "kind": "video", "dur": 4, "priority": 3},
                       {"id": "c", "kind": "video", "dur": 8, "priority": 3}, {"id": "d", "kind": "video", "dur": 4, "priority": 2}]}
    assert [s["action"].split()[1] for s in _plan(0, clips)["steps"][:4]] == ["c", "b", "d", "a"]
    holds = {"shots": [{"id": "a"}, {"id": "b", "priority": 2, "poses": 5}, {"id": "c", "priority": 3}, {"id": "d", "priority": 3, "poses": 2},
                       {"id": "e", "priority": 3, "kind": "code"}]}
    assert [s["action"] for s in _plan(0, holds)["steps"][1:]] == [
        "drop optional shot d (priority 3)", "drop optional shot c (priority 3)", "drop optional shot b (priority 2)"]
    lean = dict(SMALL, policy={"retake": {"painting": 0.15}})
    plan = B.fit_plan(B.line_items({"shots": [{"id": "a"}]}, lean), lean, 0)
    assert plan["steps"] == [] and plan["short_by"] == 2.3                      # already at the lowest buffer: no step


FINE = {"models": {"img": {"credits": 1.1234}, "vid": {"per": "clip", "seconds": 4, "credits": 10.1}, "tiny": {"credits": 0.4567}},
        "defaults": {"painting": "img", "video": "vid"},
        "policy": {"reserve_pct": 0, "min_retake": 0.6, "retake": {"painting": 1.0, "video": 1.0}}}
THREE = {"shots": [{"id": "a", "dur": 4}, {"id": "b", "kind": "video", "dur": 4}, {"id": "c", "priority": 2, "model": "tiny"}]}


def test_sums_are_kept_exact_and_shown_to_the_cent():
    """a costs 1.1234 x 2 = 2.2468, b a clip at 20.2 and a keyframe at 2.2468, c 0.9134: 25.607 in all. Painting b saves
    20.2 - 2.2468 = 17.9532. A buffer of 60% saves 0.4 x (3 x 1.1234 + 0.4567) = 1.53076. Then c still costs 0.73072, and
    without it the plan is 3 x 1.1234 x 1.6 = 5.39232."""
    res = B.compute(THREE, FINE, credits=5)
    assert [t["total"] for t in res["tiers"]] == [25.61, 7.65, 6.74]
    assert res["fit_plan"] == dict(total=5.39, fits=False, short_by=0.39, steps=[
        dict(action="tell b in 2 painted key poses instead of video (motion in code)", saved=17.95),
        dict(action="lower the retake buffer to 60% (fix more slips in code)", saved=1.53),
        dict(action="drop optional shot c (priority 2)", saved=0.73)])
    enough = B.compute(THREE, FINE, credits=5.4)["fit_plan"]
    assert enough["fits"] and enough["short_by"] == 0.0 and len(enough["steps"]) == 3
    assert [t["fits"] for t in B.compute(THREE, FINE, credits=7)["tiers"]] == [False, False, True]
    unsaid = dict(FINE, policy={"retake": {"painting": 1.0, "video": 1.0}})                  # no minimum: 15% stays
    assert B.compute(THREE, unsaid, credits=5)["fit_plan"]["steps"][1]["action"].startswith("lower the retake buffer to 15%")


def test_what_the_report_leaves_out_of_a_line():
    sl = {"assets": [{"id": "hum", "kind": "music", "model": "img"}, {"id": "map", "kind": "plate", "model": "img", "seconds": 3}],
          "shots": [{"id": "a", "dur": 4}, {"id": "b"}, {"id": "c", "dur": None}]}
    lines = B.report(sl, B.compute(sl, FINE), FINE, "p.yaml").split("\n")
    assert lines[0] == "untitled: 3 shots, 0:04.0  (prices: p.yaml)"             # a shot without a duration adds nothing
    # seconds are shown for music and video only, and only when they are known
    assert [line.split()[3] for line in lines[4:7]] == ["1", "1", "1"] and lines[6].split()[4:8] == ["1.12", "1.12", "100%", "2.25"], lines
    six = dict(FINE, policy={"retake": {"painting": 0.6}})
    assert B.report(sl, B.compute(sl, six), six, "p.yaml").split("\n")[6].split()[6] == "60%"


def test_the_whole_report_of_a_plan_that_does_not_fit():
    sl = {"title": "Two shots", "assets": [{"id": "cue", "kind": "music", "seconds": 8.5}],
          "shots": [{"id": "s1", "dur": 4}, {"id": "s2", "dur": 57.5, "video_seconds": 6, "kind": "video", "priority": 2}]}
    assert B.report(sl, B.compute(sl, SMALL, credits=20, spent=1.5), SMALL, "/x/mine.yaml") == """\
Two shots: 2 shots, 1:01.5  (prices: mine.yaml)

item         kind      model       qty    unit   base  retake  planned  stage
-----------  --------  -----  --------  ------  -----  ------  -------  ------  --
cue          music     mus    1 x 8.5s    4.25   4.25     30%     5.53  score
s1           painting  img           1    2.00   2.00     50%     3.00  paint
s2 keyframe  painting  img           1    2.00   2.00     50%     3.00  paint   p2
s2           video     vid      1 x 6s  ~20.00  20.00     50%    30.00  motion  p2

stage    base  with retakes
------  -----  ------------
score    4.25          5.53
paint    4.00          6.00
motion  20.00         30.00
total   28.25         41.52
~ = estimated price, not read from the live list: re-quote before spending

tiers: full plan 41.52 (over)   painted holds only 14.53 (fits)   must-haves only 8.53 (fits)
credits 20.00, reserve 10% -> spendable 18.00; spent so far 1.50, left 18.50
WARNING: OVER BUDGET by 23.52 credits. Do not spend until the plan fits.
cheapest way to fit:
  1. tell s2 in 2 painted key poses instead of video (motion in code)  (saves 27.00)
  -> fits at 14.53"""


def test_the_last_lines_of_the_report():
    one = {"shots": [{"id": "s1", "dur": 4}]}

    def tail(credits, sl=one, n=1):
        return B.report(sl, B.compute(sl, SMALL, credits, 0), SMALL, "p.yaml").split("\n")[-n:]
    assert tail(6) == ["FITS: 3.00 credits to spare (room for 1 more painting with retakes)"]
    assert tail(9) == ["FITS: 6.00 credits to spare (room for 2 more paintings with retakes)"]
    assert tail(3) == ["FITS: 0.00 credits to spare"]
    assert tail(1, n=5) == ["credits 1.00, reserve 0% -> spendable 1.00",
                            "WARNING: OVER BUDGET by 2.00 credits. Do not spend until the plan fits.", "cheapest way to fit:",
                            "  1. lower the retake buffer to 10% (fix more slips in code)  (saves 0.80)",
                            "  -> still short by 1.20: needs more credits, or a shorter film"]
    assert tail(None) == ["tiers: full plan 3.00   painted holds only 3.00   must-haves only 3.00"]
    text = B.report({"shots": [{"id": "x", "kind": "code"}, {"id": "y", "dur": None}]},
                    B.compute({"shots": [{"id": "x", "kind": "code"}]}, SMALL), SMALL, "p.yaml")
    assert text.startswith("untitled: 2 shots, 0:00.0") and "motion" in text and "\nmotion " not in text and "~" not in text
    lean = dict(SMALL, policy={"retake": {"painting": 0.1}, "min_retake": 0.1})
    assert B.report(one, B.compute(one, lean, 1, 0), lean, "p").split("\n")[-2:] == [
        "WARNING: OVER BUDGET by 1.20 credits. Do not spend until the plan fits.",
        "  -> still short by 1.20: needs more credits, or a shorter film"]


# ---- the command line --------------------------------------------------------------------------------------------------

def test_the_price_table_is_printed():
    with tmpdir() as d:
        table = os.path.join(d, "p.yaml")
        fk.dump_yaml({"models": {k: SMALL["models"][k] for k in ("img", "mus", "vid")}}, table)
        want = ("model  per     credits            use\n"
                "-----  ------  -------  --------  ---------\n"
                "img    image         2  live      paintings\n"
                "mus    second  0.5 / s  live\n"
                "vid    clip    10 / 4s  estimate\n")
        with environment(FORGE_PRICES=table):
            assert said(B.main, ["--prices"]) == (0, want, "") and said(B.main, []) == (0, want, "")
            assert said(B.main, ["ignored.yaml", "--prices"]) == (0, want, "")


def test_credits_reserve_and_spend_come_from_the_production():
    with tmpdir() as d:
        table, sl, plan = (os.path.join(d, n) for n in ("prices.yaml", "sl.yaml", "plan.json"))
        fk.dump_yaml(SMALL, table)
        fk.dump_yaml({"title": "T", "shots": [{"id": "s1", "dur": 4}]}, sl)
        prod = os.path.join(d, "production.yaml")

        def run(budget, *args):
            fk.dump_yaml({"budget": dict(budget, prices="prices.yaml")}, prod)
            code, out, err = said(B.main, [sl, "--production", prod, *args])
            assert err == "", err
            return code, out.rstrip("\n").split("\n")[-2:]
        spent = [{"credits": 1.5}, {"item": "free"}, {"credits": 2}]
        assert run({"credits_available": 5, "reserve_pct": 40, "spent": spent}) == (
            0, ["credits 5.00, reserve 40% -> spendable 3.00; spent so far 3.50, left 1.50", "FITS: 0.00 credits to spare"])
        assert run({"credits_available": 5, "reserve_pct": 41})[0] == 2          # the production's reserve is kept
        assert run({"credits_available": 5, "reserve_pct": 41}, "--reserve", "0") == (
            0, ["credits 5.00, reserve 0% -> spendable 5.00", "FITS: 2.00 credits to spare"])
        assert run({"credits_available": 5})[1][0] == "credits 5.00, reserve 10% -> spendable 4.50"
        assert run({"credits_available": 5}, "--credits", "10")[1][0].startswith("credits 10.00")
        write(d, "production.yaml", "budget: {prices: prices.yaml}\n")             # no ceiling yet is no credits
        code, out, _ = said(B.main, [sl, "--production", prod])
        assert code == 2 and "\ncredits 0.00, reserve 10% -> spendable 0.00\nWARNING: OVER BUDGET by 3.00" in out, out
        assert run({})[0] == 2                                                  # no ceiling set: nothing fits
        assert said(B.main, [sl, "--prices", table])[0] == 0                    # and without credits there is no verdict
        code, out, _ = said(B.main, [sl, "--prices", table, "--credits", "9", "--retake", "0", "--json", plan])
        assert code == 0 and out.endswith(f"wrote {plan}\n")
        saved = json.load(open(plan))
        assert saved["total"] == 2 and saved["fits"] and saved["items"][0]["id"] == "s1"
        assert open(plan).read().startswith('{\n "items": [\n  {\n')
        fk.dump_yaml({"shots": [{"id": "s1", "model": "nope"}]}, sl)
        assert said(B.main, [sl, "--prices", table]) == (1, "", "error: \"model 'nope' is not in the price table\"\n")


def test_a_duration_that_is_not_a_number_is_named_in_the_words_of_validate():
    want = "error: shot s02: dur must be a positive number of seconds\n"
    with tmpdir() as d:
        for kind in ("painting", "video"):
            path = write(d, "sl.yaml", "title: t\nshots:\n  - {id: s01, dur: 4}\n  - {id: s02, dur: 4s, kind: %s}\n" % kind)
            assert said(B.main, [path]) == (1, "", want), kind
    # a video with no duration yet is priced at the usual five seconds, an empty `dur:` as well
    five = B.line_items({"shots": [{"id": "v", "kind": "video", "dur": 5}]}, PRICES)
    for shot in ({"id": "v", "kind": "video"}, {"id": "v", "kind": "video", "dur": None},
                 {"id": "v", "kind": "video", "dur": 9, "video_seconds": 5}, {"id": "v", "kind": "video", "dur": "9s", "video_seconds": 5}):
        assert B.line_items({"shots": [shot]}, PRICES) == five, shot
