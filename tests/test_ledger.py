import copy
import os

from PIL import Image

from helpers import EXAMPLE, paint_stand_ins, said, tmpdir, write

import forgekit as fk
import ledger as LG

LED = fk.load_yaml(os.path.join(EXAMPLE, "continuity.yaml"))
SL = fk.load_yaml(os.path.join(EXAMPLE, "shotlist.yaml"))
STYLE = fk.load_yaml(os.path.join(EXAMPLE, "style-lock.yaml"))


def test_example_continuity_is_consistent():
    E, W = LG.check(LED, SL)
    assert E == [] and W == [], (E, W)


def test_prop_missing_inside_its_span_is_drift():
    led = copy.deepcopy(LED)
    led["shots"]["s03"]["props"] = []
    E, _ = LG.check(led, SL)
    assert any("s03" in e and "lantern is missing" in e for e in E), E


def test_prop_outside_its_span_is_drift():
    led = copy.deepcopy(LED)
    led["shots"]["s05"]["props"] = ["lantern"]
    E, _ = LG.check(led, SL)
    assert any("s05" in e and "outside its span" in e for e in E), E


def test_state_must_follow_its_character():
    led = copy.deepcopy(LED)
    led["shots"]["s04"]["states"] = []
    E, _ = LG.check(led, SL)
    assert any("s04" in e and "soot" in e for e in E), E


def test_forbidden_colour_is_measured():
    rule = {"hue": [38, 58], "min_sat": 0.3, "min_val": 0.2}
    img = Image.new("RGB", (100, 100), (20, 26, 38))
    img.paste((242, 192, 64), (0, 0, 100, 10))                        # a 10% band of warm gold
    assert abs(LG.forbidden_fraction(img, rule) - 0.10) < 0.01
    img2 = Image.new("RGB", (100, 100), (20, 26, 38))
    img2.paste((232, 116, 59), (0, 0, 100, 30))                       # ember orange is allowed
    assert LG.forbidden_fraction(img2, rule) < 0.005


def test_measure_finds_a_gold_leak_and_an_exposure_jump():
    with tmpdir() as d:
        rows, E, W, measured = LG.measure(LED, SL, paint_stand_ins(os.path.join(d, "paintings")))
        assert any(e.startswith("s02") and "gold" in e for e in E), E       # the gold leak
        assert any(w.startswith("s04") and "stops darker" in w for w in W), W   # the exposure jump
        assert not any(w.startswith("s06") for w in W)                      # dawn is an expected jump
        assert set(measured) == {"s01", "s02", "s03", "s04", "s05", "s06"}


def test_prompt_lint_finds_exactly_the_missing_scale_lock():
    E, W, n = LG.lint_prompts(LED, SL, STYLE, os.path.join(EXAMPLE, "prompts"))
    assert n == 6
    assert len(E) == 1 and E[0].startswith("s03") and "scale lock" in E[0], E


def test_prompt_lint_catches_names_and_a_paraphrased_lock():
    with tmpdir() as d:
        src = open(os.path.join(EXAMPLE, "prompts", "s01.md")).read()
        bad = src.replace("A frame from a hand-painted storybook film", "A painting from a storybook film")
        bad = bad.replace("The lighthouse stands", "Nell watches as the lighthouse stands")
        for sid in ("s01",):
            open(os.path.join(d, sid + ".md"), "w").write(bad)
        sl = copy.deepcopy(SL)
        sl["shots"] = [s for s in sl["shots"] if s["id"] == "s01"]
        E, _, _ = LG.lint_prompts(LED, sl, STYLE, d)
        text = "\n".join(E)
        assert "style lock" in text and "'Nell'" in text, text


# ---- the rules, one by one ---------------------------------------------------------------------------------------------

ORDER = {"s1": 0, "s2": 1, "s3": 2, "s4": 3}


def _where(test, rule):
    return "".join(sid[1] for sid in ORDER if test(rule, ORDER, sid))


def test_the_shots_a_colour_rule_covers():
    for rule, want in (({}, "1234"), ({"from": "s2"}, "234"), ({"until": "s3"}, "12"), ({"from": "s2", "until": "s4"}, "23"),
                       ({"through": "s3"}, "123"), ({"from": "s2", "through": "s3"}, "23"), ({"shots": ["s4", "s1"]}, "14"),
                       ({"from": "s9"}, "1234"), ({"until": "s9"}, "1234"), ({"through": "s9"}, "1234"),
                       ({"from": "s1", "until": "s1"}, "")):
        assert _where(LG._window, rule) == want, rule
        assert LG._window(rule, ORDER, "s9") is False


def test_the_shots_a_prop_or_a_state_covers():
    for item, want in (({}, "1234"), ({"from": "s2"}, "234"), ({"until": "s3"}, "123"), ({"from": "s2", "until": "s2"}, "2"),
                       ({"from": "s9"}, "1234"), ({"until": "s9"}, "1234")):
        assert _where(LG._span, item) == want, item
        assert LG._span(item, ORDER, "s9") is False


def _small():
    led = {"characters": {"girl": {"handle": "the girl", "scale": "a head taller than the post"}, "moth": {}},
           "props": {"lamp": {"holder": "girl", "from": "s1", "until": "s2", "anchor": "a brass lamp"}},
           "states": [{"id": "soot", "who": "girl", "anchor": "soot on her hands", "from": "s2"}],
           "shots": {"s1": {"characters": ["girl"], "props": ["lamp"]},
                     "s2": {"characters": ["girl"], "props": ["lamp"], "states": ["soot"]},
                     "s3": {"characters": ["moth"]}}}
    sl = {"shots": [{"id": "s1", "characters": ["girl"]}, {"id": "s2", "characters": ["girl"]}, {"id": "s3", "characters": ["moth"]}]}
    return led, sl


def test_every_finding_of_the_continuity_check():
    assert LG.check(*_small()) == ([], [])
    assert LG.check({}, {"shots": [{"id": "s1"}]}) == (["s1: no ledger entry"], [])

    def with_change(change):
        led, sl = _small()
        change(led, sl)
        return LG.check(led, sl)
    lamp_missing = "s2: DRIFT, lamp is missing (girl carries it from s1 to s2)"
    cases = [
        (lambda led, sl: led["shots"].pop("s2"), ["s2: no ledger entry"], []),
        (lambda led, sl: sl["shots"].pop(), [], ["s3: in the ledger but not in the shot list"]),
        (lambda led, sl: led["props"]["lamp"].update(until="s9", holder=None),
         ["prop lamp: until 's9' is not a shot", "s3: DRIFT, lamp is missing (it carries it from s1 to s9)"], []),
        (lambda led, sl: led["props"]["lamp"].update({"from": "s8"}), ["prop lamp: from 's8' is not a shot"], []),
        (lambda led, sl: led["props"]["lamp"].update(holder="cat"), ["prop lamp: holder 'cat' is not a character"], []),
        (lambda led, sl: led["states"][0].update(who="cat"), ["state soot: 'cat' is not a character"], []),
        (lambda led, sl: led["shots"]["s3"].update(characters=["moth", "cat"]),
         ["s3: character 'cat' is not in the ledger"], ["s3: ledger has ['cat', 'moth'] but the shot list has ['moth']"]),
        (lambda led, sl: led["shots"]["s3"].update(props=["rope"]), ["s3: prop 'rope' is not in the ledger"], []),
        (lambda led, sl: led["shots"]["s2"].update(props=[]), [lamp_missing], []),
        (lambda led, sl: led["shots"]["s3"].update(props=["lamp"]), ["s3: DRIFT, lamp appears outside its span (s1..s2)"], []),
        (lambda led, sl: led["props"].update(rope={}),
         [f"s{n}: DRIFT, rope is missing (it carries it from the start to the end)" for n in (1, 2, 3)], []),
        (lambda led, sl: led["shots"]["s1"].update(states=["wet"]), ["s1: state 'wet' is not in the ledger"], []),
        (lambda led, sl: led["shots"]["s2"].update(states=[]), ["s2: DRIFT, girl should have 'soot' (soot on her hands) from s2"], []),
        (lambda led, sl: led["shots"]["s1"].update(states=["soot"]), ["s1: DRIFT, 'soot' shows outside its span (s2..end)"], []),
        (lambda led, sl: led["states"].append({"id": "wet", "who": "moth", "until": "s1"}), [], []),
        (lambda led, sl: led["states"].extend(["junk", {"who": "girl"}]), [], []),
        (lambda led, sl: (led["states"].append({"id": "wet", "who": "moth", "until": "s1"}), led["shots"]["s3"].update(states=["wet"])),
         ["s3: DRIFT, 'wet' shows outside its span (start..s1)"], [])]
    for k, (change, E, W) in enumerate(cases):
        assert with_change(change) == (E, W), (k, with_change(change))


def test_the_limits_of_a_forbidden_colour():
    gold = Image.new("RGB", (10, 10), (204, 153, 102))                           # hue 30, saturation 0.5, value 0.8
    for rule, want in (({"hue": [20, 40]}, 1), ({"hue": [31, 40]}, 0), ({"hue": [340, 30.001]}, 1),
                       ({"hue": [20, 40], "min_sat": 0.51}, 0), ({"hue": [20, 40], "min_sat": 0.49}, 1),
                       ({"hue": [20, 40], "min_val": 0.81}, 0), ({"hue": [20, 40], "min_val": 0.8}, 1)):
        assert LG.forbidden_fraction(gold, rule) == want, rule
    pale, dark = Image.new("RGB", (4, 4), (150, 125, 100)), Image.new("RGB", (4, 4), (45, 30, 15))
    assert LG.forbidden_fraction(pale, {"hue": [20, 40]}) == 0                  # saturation 0.33 is under the default 0.35
    assert LG.forbidden_fraction(dark, {"hue": [20, 40]}) == 0                  # value 0.18 is under the default 0.2


GREYS = {"shots": [{"id": "s1", "scene": "A"}, {"id": "s2", "scene": "A"}, {"id": "s3", "scene": "A", "kind": "code"},
                   {"id": "s4", "scene": "A"}, {"id": "s5", "scene": "B"}, {"id": "s6", "scene": "B"},
                   {"id": "s7", "scene": "B", "kind": "reuse", "reuse_of": "s1"}, {"id": "s8", "scene": "B", "painting": "x.png"}]}


def _greys(d, **levels):
    for sid, g in levels.items():
        Image.new("RGB", (32, 18), (g, g, g)).save(os.path.join(d, sid + ".png"))
    return d


def test_the_measurements_of_every_painting():
    """Flat greys, so every figure can be worked by hand: grey 128 is L* 53.6 and 2.21 stops under white, grey 64 is
    L* 27.1 and 4.28 stops under, and two greys are as far apart as their L*."""
    with tmpdir() as d:
        _greys(d, s1_a=128, s2_a=64, s4_a=64, s5_a=128, x=128)
        led = {"colour": {"tolerance": 26, "neighbour_jump": 26, "script": {"A": ["#808080"]}}}
        rows, E, W, m = LG.measure(led, GREYS, d)
        far = "26 delta E"
        assert E == [f"{s}: palette is {far} from scene A's colour script (limit 26)" for s in ("s2", "s4")], E
        darker = "(fix in code with an exposure grade or the matched grade's levels, not a repaint)"
        assert W == [f"s2: palette jumps {far} from the previous shot in the same scene",
                     f"s2: 2.1 stops darker than the previous shot in the same scene {darker}",
                     f"s6: no painting found in {d}"], W
        assert rows == [["s1", "A", "s1_a.png", "#808080", "-2.2", "0", "ok"],
                        ["s2", "A", "s2_a.png", "#404040", "-4.3", "26",
                         "off colour script (26 > 26); palette jump 26; exposure -2.1 stops"],
                        ["s4", "A", "s4_a.png", "#404040", "-4.3", "26", "off colour script (26 > 26)"],
                        ["s5", "B", "s5_a.png", "#808080", "-2.2", "-", "ok"],
                        ["s7", "B", "s1_a.png", "#808080", "-2.2", "-", "ok"],
                        ["s8", "B", "x.png", "#808080", "-2.2", "-", "ok"]], rows
        assert m["s2"] == dict(file="s2_a.png", palette=["#404040"], weights=[1.0], lightness=27.1, script_distance=26.5)
        assert m["s5"]["script_distance"] is None and sorted(m) == ["s1", "s2", "s4", "s5", "s7", "s8"]


def test_the_limits_of_the_colour_measurements():
    two = {"shots": [{"id": "s1", "scene": "A"}, {"id": "s2", "scene": "A"}]}

    def flags(first, second, **colour):
        with tmpdir() as d:
            rows, E, W, _ = LG.measure({"colour": colour} if colour else {}, two, _greys(d, s1=first, s2=second))
            return rows[1][-1], len(E), len(W)
    assert flags(128, 79) == ("ok", 0, 0)                                       # 1.47 stops and 20.0 delta E
    assert flags(128, 77) == ("exposure -1.5 stops", 0, 1)                      # 1.54 stops: past the default 1.5
    assert flags(77, 128) == ("exposure +1.5 stops", 0, 1)
    assert flags(255, 192) == ("palette jump 22", 0, 1)                         # 22.3 delta E: past the default 22
    assert flags(255, 193) == ("ok", 0, 0)                                      # 21.9
    assert flags(128, 64, expected_jumps=["s2"]) == ("ok", 0, 0)
    assert flags(128, 64, exposure_stops=3, neighbour_jump=30) == ("ok", 0, 0)
    assert flags(100, 77, exposure_stops=0.5) == ("exposure -0.8 stops", 0, 1)
    assert flags(128, 60, exposure_stops=3, neighbour_jump=30, script={"A": ["#808080"]}) == ("off colour script (28 > 28)", 1, 0)
    assert flags(128, 61, exposure_stops=3, neighbour_jump=30, script={"A": ["#808080"]}) == ("ok", 0, 0)


def test_the_exposure_between_two_shots():
    """Grey 8 is on the straight part of the sRGB curve and reflects 8 / 255 / 12.92 = 0.0024282 of white; grey 128 is on
    the power part and reflects 0.2158605. With the 0.000001 that keeps black finite they are 6.4735 stops apart."""
    two = {"shots": [{"id": "s1", "scene": "A"}, {"id": "s2", "scene": "A"}]}
    with tmpdir() as d:
        _greys(d, s1=8, s2=128)
        for limit, warned in ((6.4730, True), (6.4740, False)):
            rows, _, W, _ = LG.measure({"colour": {"exposure_stops": limit, "neighbour_jump": 99}}, two, d)
            assert bool(W) is warned and rows[0][4] == "-8.7", (limit, W, rows)
        assert LG.measure({"colour": {"exposure_stops": 6, "neighbour_jump": 99}}, two, d)[2][0].startswith("s2: 6.5 stops brighter than")
        for first, second, word in ((100, 77, "darker"), (77, 100, "brighter")):
            _greys(d, s1=first, s2=second)
            assert LG.measure({"colour": {"exposure_stops": 0.5}}, two, d)[2][0].startswith(f"s2: 0.8 stops {word} than")


SEVEN = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255), (255, 255, 255)]


def _bands(path, shares):
    im, x = Image.new("RGB", (120, 40)), 0
    for w, c in zip(shares, SEVEN):
        im.paste(c, (x, 0, x + w, 40))
        x += w
    im.save(path)


def test_the_palette_that_is_stored_and_shown():
    with tmpdir() as d:
        _bands(os.path.join(d, "s1.png"), (40, 30, 20, 15, 10, 5))
        sl = {"shots": [{"id": "s1"}]}
        rows, _, _, m = LG.measure({}, sl, d)
        assert m["s1"]["palette"] == ["#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff", "#ff00ff"]
        assert m["s1"]["weights"] == [0.333, 0.25, 0.167, 0.125, 0.083, 0.042]
        assert rows[0][3] == "#ff0000 #00ff00 #0000ff #ffff00"                     # the four largest
        _bands(os.path.join(d, "s1.png"), (30, 25, 20, 15, 12, 10, 8))
        assert len(LG.measure({}, sl, d)[3]["s1"]["palette"]) == 6                 # six colours unless told
        L, S = write(d, "led.yaml", "{}\n"), os.path.join(d, "sl.yaml")
        fk.dump_yaml(sl, S)
        assert said(LG.main, ["palette", L, "--shotlist", S, "--paintings", d, "--write"])[0] == 0
        assert len(fk.load_yaml(L)["shots"]["s1"]["palette"]) == 6


def test_a_forbidden_colour_is_reported_with_its_share():
    with tmpdir() as d:
        im = Image.new("RGB", (100, 100), (20, 26, 38))
        im.paste((242, 192, 64), (0, 0, 100, 2))
        im.save(os.path.join(d, "s1.png"))
        im.paste((242, 192, 64), (0, 0, 100, 3))
        im.save(os.path.join(d, "s2.png"))
        im.save(os.path.join(d, "s3.png"))
        sl = {"shots": [{"id": s, "scene": s} for s in ("s1", "s2", "s3")]}
        rule = {"id": "gold", "hue": [38, 58], "until": "s3"}
        rows, E, W, _ = LG.measure({"colour": {"forbid": [rule]}}, sl, d)
        assert E == ["s2: gold: 3.0% of the frame (limit 2.0%)"] and W == []     # 2% is allowed; s3 is past the rule
        assert [r[-1] for r in rows] == ["ok", "gold 3.0%", "ok"]
        im.paste((242, 192, 64), (0, 0, 100, 80))
        im.save(os.path.join(d, "s2.png"))
        rows, E, _, _ = LG.measure({"colour": {"forbid": [dict(rule, max_fraction=0.7)]}}, sl, d)
        assert E == ["s2: gold: 80.0% of the frame (limit 70.0%)"] and rows[1][-1] == "gold 80.0%"
        im.paste((20, 26, 38), (0, 3, 100, 100))
        im.save(os.path.join(d, "s2.png"))
        rule.update(name="no gold yet", max_fraction=0.01)
        rows, E, _, _ = LG.measure({"colour": {"forbid": [dict(rule, id=None), {"hue": [38, 58], "shots": ["s3"]}]}}, sl, d, k=2)
        assert E == ["s1: no gold yet: 2.0% of the frame (limit 1.0%)", "s2: no gold yet: 3.0% of the frame (limit 1.0%)",
                     "s3: None: 3.0% of the frame (limit 2.0%)"], E
        assert [r[-1] for r in rows] == ["None 2.0%", "None 3.0%", "forbid 3.0%"] and rows[0][3] == "#141a26 #f2c040"


# ---- the prompt lint ---------------------------------------------------------------------------------------------------

STYLES = {"looks": {"ink": "An ink drawing.", "wash": "A pale wash."}, "avoid": "No text.", "max_chars": 200}


def _lint(prompt, shot=None, entry=None, style=STYLES, led=None, name="s1.md"):
    ledger, _ = _small()
    ledger["shots"] = {"s1": entry} if entry is not None else {}
    ledger.update(led or {})
    with tmpdir() as d:
        if prompt is not None:
            write(d, name, prompt)
        E, W, n = LG.lint_prompts(ledger, {"shots": [dict({"id": "s1"}, **(shot or {}))]}, style, d)
        return [e.replace(d, "DIR") for e in E], W, n


def test_every_finding_of_the_prompt_lint():
    ok = "An ink drawing. The hill at night. No text."
    girl = "An ink drawing. The girl, a head taller than the post, with a brass lamp and soot on her hands. No text."
    assert _lint(ok) == ([], [], 1) and _lint(ok, name="s1.txt") == ([], [], 1)
    assert _lint(None) == (["s1: no prompt file (s1.md) in DIR"], [], 0)
    assert _lint(None, {"kind": "code"}) == ([], [], 0) and _lint(ok, {"kind": "video"}) == ([], [], 1)
    assert _lint(ok, {"kind": "painting"}) == ([], [], 1)
    assert _lint("# s1\n\nnotes\n\n```text\n" + ok + "\n```\nmore notes\n") == ([], [], 1)      # only the fenced block counts
    assert _lint("AN  INK\ndrawing.  The hill. NO TEXT.") == ([], [], 1)                         # case and spacing do not
    assert _lint("The hill. No text.")[0] == ["s1: does not open with the 'ink' style lock, word for word"]
    assert _lint("An ink drawing. No text. The hill.")[0] == ["s1: does not end with the avoid tail, word for word"]
    assert _lint(ok, {"look": "wash"})[0] == ["s1: does not open with the 'wash' style lock, word for word"]
    assert _lint("A pale wash. No text.", style=dict(STYLES, default_look="wash")) == ([], [], 1)
    assert _lint("The hill.", {"look": "oil"}, style={"looks": STYLES["looks"]}) == ([], [], 1)
    assert _lint("The hill.", style={}) == ([], [], 1)
    everything = {"characters": ["girl"], "props": ["lamp"], "states": ["soot"]}
    assert _lint(girl, entry=everything) == ([], [], 1)
    assert _lint(ok, entry=everything)[0] == [
        "s1: girl's handle is missing (\"the girl\")", "s1: girl's scale lock is missing (\"a head taller than the post\")",
        "s1: prop lamp's anchor is missing (\"a brass lamp\")", "s1: state soot's anchor is missing (\"soot on her hands\")"]
    assert len(_lint(ok, {"characters": ["girl"]})[0]) == 2                                      # the shot list names her
    assert _lint(ok, entry={"characters": ["moth", "ghost"], "props": ["x"], "states": ["y"]}) == ([], [], 1)
    rule = {"id": "gold", "prompt": "no gold", "shots": ["s1"]}
    assert _lint(ok, led={"colour": {"forbid": [rule]}})[0] == ["s1: the 'gold' clause is missing (\"no gold\")"]
    assert _lint(ok, led={"colour": {"forbid": [dict(rule, shots=["s2"]), {"id": "x"}]}}) == ([], [], 1)
    assert _lint("An ink drawing. No gold. No text.", led={"colour": {"forbid": [rule]}}) == ([], [], 1)
    assert _lint("An ink drawing. Hill walks. No text.", led={"names": ["Hill", None, "Al", "Walk"]})[0] == [
        "s1: uses the name 'Hill'; prompts use visual handles (names can be painted as text)"]


def test_the_lint_goes_on_after_a_missing_prompt_and_a_broken_state():
    led, sl = _small()
    led["states"] += ["junk", {"who": "girl"}]
    sl["shots"].insert(0, {"id": "s0", "kind": "code"})                            # a shot in code has no prompt
    with tmpdir() as d:
        write(d, "s2.md", "The girl, a head taller than the post, a brass lamp, soot on her hands.")
        E, _, n = LG.lint_prompts(led, sl, {}, d)
        assert n == 1 and [e.split(" in ")[0] for e in E] == ["s1: no prompt file (s1.md)", "s3: no prompt file (s3.md)"]


def test_the_length_limit_of_a_prompt():
    plain = {"max_chars": 20}
    assert _lint("x" * 20, style=plain) == ([], [], 1)
    assert _lint("x" * 21, style=plain)[1] == ["s1: 21 characters, over the 20 limit set in the style lock"]
    assert _lint("x" * 4000, style={}) == ([], [], 1)
    assert _lint("x" * 4001, style={})[1] == ["s1: 4001 characters, over the 4000 limit set in the style lock"]


def test_typographic_quotes_and_dashes_do_not_count_as_differences():
    assert LG._norm("  The girl’s ‘red’\n“hood” — a – b ") == "the girl's 'red' \"hood\" - a - b"


# ---- the command line --------------------------------------------------------------------------------------------------

def test_the_ledger_from_the_command_line():
    with tmpdir() as d:
        led, sl = _small()
        led["shots"]["s1"]["palette"] = ["#111111", "#222222", "#333333", "#444444"]
        led["colour"] = {"forbid": [{"id": "gold", "name": "no gold", "hue": [38, 58], "until": "s3"},
                                     {"id": "red", "hue": [350, 10], "shots": ["s9"]}]}
        sl["shots"][0]["scene"] = "A"
        L, S = os.path.join(d, "led.yaml"), os.path.join(d, "sl.yaml")
        fk.dump_yaml(led, L)
        fk.dump_yaml(sl, S)
        assert said(LG.main, ["check", L, "--shotlist", S]) == (0, "continuity: ok\n", "")
        assert said(LG.main, ["show", L, "--shotlist", S]) == (0, """\
shot  scene  characters  props  states  measured palette
----  -----  ----------  -----  ------  -----------------------
s1    A      girl        lamp   -       #111111 #222222 #333333
s2           girl        lamp   soot
s3           moth        -      -
rule gold: no gold  (applies to s1, s2)
rule red:   (applies to no shots)
""", "")
        _greys(d, s1=128, s2=20)
        code, out, _ = said(LG.main, ["palette", L, "--paintings", d, "--shotlist", S])
        gone = fk.finding("warning", f"s3: no painting found in {d}")                # wrapped where the folder's name is long
        assert code == 0 and out.endswith(f"\n\n{gone}\ncolour: 0 error(s), 1 warning(s)\n"), out
        assert out.startswith("shot  scene  file    palette  stops  dE  flags\n") and "palette" not in fk.load_yaml(L)["shots"]["s2"]
        led["colour"] = {"script": {"A": ["#ffffff"]}}
        fk.dump_yaml(led, L)
        code, out, _ = said(LG.main, ["palette", L, "--paintings", d, "--shotlist", S, "--write", "--k", "1"])
        assert code == 1 and f"\nstored 2 palettes in {L}\nERROR   s1: palette is 46 delta E" in out, out
        after = fk.load_yaml(L)["shots"]
        assert after["s2"]["palette"] == ["#141414"] and after["s2"]["lightness"] == 6.3 and after["s2"]["props"] == ["lamp"]
        write(d, "s1.md", "Hello")
        style = write(d, "style.yaml", "avoid: No text.\n")
        code, out, _ = said(LG.main, ["prompts", L, "--prompts", d, "--style", style, "--shotlist", S])
        assert code == 1 and "ERROR   s1: does not end with the avoid tail" in out
        assert out.endswith("prompts (1 checked): 6 error(s), 0 warning(s)\n"), out


def test_unknown_names_are_reported_in_the_order_of_the_ledger():
    """A set would list them in another order on every run."""
    names = ["n%02d" % n for n in (7, 3, 12, 1, 9, 5, 11, 2, 10, 4, 8, 6)]
    led = {"shots": {"s01": {"characters": names + names[:2], "props": names, "states": names}}}
    E, _ = LG.check(led, {"shots": [{"id": "s01", "characters": names}]})
    assert E == ([f"s01: character '{n}' is not in the ledger" for n in names]
                 + [f"s01: prop '{n}' is not in the ledger" for n in names]
                 + [f"s01: state '{n}' is not in the ledger" for n in names])
