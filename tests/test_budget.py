import os

from helpers import FIXTURES, ROOT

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
